"""Load repository YAML fragments with strict, recursive mapping merges."""

import argparse
import json
from pathlib import Path
import re
import subprocess

import yaml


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
                raise ValueError(f"{key_node.start_mark}: duplicate YAML key {key!r}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


EnvironmentLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), "tTfF"
)


def merge(target, fragment, source, prefix=()):
    for key, value in fragment.items():
        path = (*prefix, str(key))
        if key not in target:
            target[key] = value
        elif isinstance(target[key], dict) and isinstance(value, dict):
            merge(target[key], value, source, path)
        else:
            raise ValueError(f"{source}: duplicate configuration path {'.'.join(path)}")


def load_config(*paths):
    files = sorted({
        file
        for path in map(Path, paths)
        for file in (path.rglob("*.yaml") if path.is_dir() else (path,))
    })
    if not files:
        raise ValueError(f"No YAML fragments in {', '.join(map(str, paths))}")
    config = {}
    for path in files:
        with path.open(encoding="ascii") as stream:
            merge_document(config, stream, path)
    return config


def merge_document(config, stream, source):
    fragment = yaml.load(stream, Loader=EnvironmentLoader)
    if not isinstance(fragment, dict):
        raise ValueError(f"{source}: expected a YAML mapping")
    merge(config, fragment, source)


def load_git_config(ref, *paths):
    files = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", "-z", ref, "--", *paths])
    config = {}
    for path in files.decode("ascii").split("\0"):
        if path.endswith(".yaml"):
            source = f"{ref}:{path}"
            stream = subprocess.check_output(["git", "show", source]).decode("ascii")
            merge_document(config, stream, source)
    return config


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--git-ref", choices=["HEAD"], help="Read the committed workflow snapshot.")
    args = parser.parse_args()
    try:
        config = load_git_config(args.git_ref, *args.paths) if args.git_ref else load_config(*args.paths)
        print(json.dumps(config))
    except (OSError, ValueError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
