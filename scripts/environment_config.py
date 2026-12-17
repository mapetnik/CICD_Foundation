"""Load repository YAML fragments with strict, recursive mapping merges."""

import argparse
import json
from pathlib import Path
import re
import subprocess

import yaml


class DuplicateYamlKey(ValueError):
    def __init__(self, key, mark):
        self.mark = mark
        super().__init__(f"{mark}: duplicate YAML key {key!r}")


class EnvironmentLoader(yaml.SafeLoader):
    # Match Terraform's YAML boolean syntax.
    yaml_implicit_resolvers = {
        first: [(tag, pattern) for tag, pattern in resolvers if tag != "tag:yaml.org,2002:bool"]
        for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise DuplicateYamlKey(key, key_node.start_mark)
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


EnvironmentLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), "tTfF"
)


def merge(target, fragment, source, prefix=(), *, allow_identical=False):
    for key, value in fragment.items():
        path = (*prefix, str(key))
        if key not in target:
            target[key] = value
        elif isinstance(target[key], dict) and isinstance(value, dict):
            merge(target[key], value, source, path, allow_identical=allow_identical)
        elif not (allow_identical and type(target[key]) is type(value) and target[key] == value):
            message = "Conflicting domain configuration at" if allow_identical else f"{source}: duplicate configuration path"
            raise ValueError(f"{message} {'.'.join(path)}")


def record_sources(node, source, sources, path=()):
    if path:
        sources[path] = source
    if isinstance(node, dict):
        for key, value in node.items():
            record_sources(value, source, sources, (*path, str(key)))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            record_sources(value, source, sources, (*path, str(index)))


def load_config(*paths, sources=None):
    files = sorted({
        file
        for path in map(Path, paths)
        for file in (path.rglob("*.yaml") if path.is_dir() else (path,))
    })
    if not files:
        raise ValueError(f"No YAML fragments in {', '.join(map(str, paths))}")
    return load_fragments(files, sources=sources)


def load_fragments(files, *, sources=None, runner_instances=False):
    """Merge ordered local fragments, optionally recording their provenance."""
    config = {}
    for path in files:
        with path.open(encoding="ascii") as stream:
            fragment = merge_document(config, stream, path, runner_instances=runner_instances)
        if sources is not None:
            record_sources(fragment, path, sources)
    return config


def merge_document(config, stream, source, *, runner_instances=False, logical_path=None):
    fragment = yaml.load(stream, Loader=EnvironmentLoader)
    if not isinstance(fragment, dict):
        raise ValueError(f"{source}: expected a YAML mapping")
    parts = Path(logical_path or source).parts
    if runner_instances and len(parts) >= 4 and parts[-4] == "runners" and parts[-1] == "runner.yaml":
        fragment = {"platform_ops": {"github_vmss_runners": {
            f"{parts[-3]}/{parts[-2]}": fragment["platform_ops"]["github_vmss_runners"]}}}
    merge(config, fragment, source)
    return fragment


def load_git_config(ref, *paths):
    files = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", "-z", ref, "--", *paths])
    config = {}
    for path in files.decode("ascii").split("\0"):
        if path.endswith(".yaml"):
            source = f"{ref}:{path}"
            stream = subprocess.check_output(["git", "show", source]).decode("ascii")
            merge_document(config, stream, source, runner_instances=True, logical_path=path)
    return config


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--git-ref", choices=["HEAD"], help="Read the committed workflow snapshot.")
    parser.add_argument("--scope")
    parser.add_argument("--domain")
    parser.add_argument("--all-domains", action="store_true")
    parser.add_argument("--bootstrap-context", action="store_true", help="Resolve only shared and environment backend settings.")
    parser.add_argument("--values-file", type=Path)
    parser.add_argument("--require-values", action="store_true")
    parser.add_argument("--test-preparation", action="store_true")
    args = parser.parse_args()
    try:
        if args.scope:
            from scope_values import ROOT, load_scope, load_scope_domains
            if args.git_ref:
                parser.error("--scope requires working-tree templates")
            if args.all_domains:
                if args.domain or args.paths or args.bootstrap_context:
                    parser.error("--all-domains cannot be combined with a domain or template paths")
                config = load_scope_domains(ROOT, args.scope, args.values_file, args.require_values,
                                           test_preparation=args.test_preparation)
            else:
                config = load_scope(ROOT, args.scope, args.values_file, args.require_values,
                                    domain=args.domain, paths=args.paths, test_preparation=args.test_preparation,
                                    bootstrap_context=args.bootstrap_context)
        else:
            if args.values_file or args.require_values or args.bootstrap_context:
                parser.error("--values-file and --require-values require --scope")
            if not args.paths:
                parser.error("supply template paths or --scope")
            config = load_git_config(args.git_ref, *args.paths) if args.git_ref else load_config(*args.paths)
        print(json.dumps(config, separators=(",", ":")))
    except (OSError, ValueError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
