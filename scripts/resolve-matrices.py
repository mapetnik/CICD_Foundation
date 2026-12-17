#!/usr/bin/env python3
import argparse
import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path, PurePosixPath

from environment_config import load_config, load_git_config
from deployment_contract import deployment_tiers, environment_registry, workflow_environment


STACK_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
VALIDATOR = re.compile(r"scripts/[a-z][a-z0-9-]*\.sh")


def sources(directory: Path) -> set[Path]:
    result = set()
    for path in sorted(directory.iterdir()) if directory.is_dir() else ():
        if not path.is_file() or not path.name.endswith((".tf", ".tf.json")):
            continue
        with path.open(encoding="utf-8-sig") as file:
            if path.name.endswith(".tf.json"):
                calls = json.load(file).get("module", {})
                modules = [calls] if isinstance(calls, dict) else calls
            else:
                import hcl2

                modules = hcl2.load(file).get("module", [])
        for block in modules:
            for call in block.values():
                source = call.get("source")
                if isinstance(source, str) and source.startswith(("./", "../")):
                    result.add((directory / source).resolve())
    return result


def module_changes(files):
    return {Path(*path.parts[1:3]) for path in files
            if len(path.parts) > 3 and path.parts[0] == "modules"}


def affected_stacks(root, stacks, files):
    changed_modules = module_changes(files)
    module_root = root / "modules"
    graph: dict[Path, set[Path]] = {}

    def uses_changed_module(stack: Path) -> bool:
        pending = [stack]
        seen = set()
        while pending:
            directory = pending.pop()
            if directory in seen:
                continue
            seen.add(directory)
            if directory.is_relative_to(module_root):
                parts = directory.relative_to(module_root).parts
                if len(parts) >= 2 and Path(*parts[:2]) in changed_modules:
                    return True
            if directory.is_relative_to(root):
                if directory not in graph:
                    graph[directory] = sources(directory)
                pending.extend(graph[directory])
        return False

    return {
        name for name, directory in stacks.items()
        if any(path.parts[:2] == ("stacks", name) for path in files)
        or (changed_modules and uses_changed_module(directory))
    }


def resolve(root: Path, changed: set[str] | None, scopes: list[str]) -> dict:
    registered = environment_registry()["scopes"]
    if any(name != "tenant" and (name not in registered or not registered[name]["enabled"]) for name in scopes):
        raise ValueError("Unknown or disabled environment")
    stacks = {
        path.name: path.resolve()
        for path in (root / "stacks").iterdir()
        if STACK_NAME.fullmatch(path.name) and path.is_dir() and (path / "main.tf").is_file()
    }
    files = {PurePosixPath(path) for path in changed or ()}
    changed_modules = module_changes(files)
    module_root = root / "modules"
    affected = affected_stacks(root, stacks, files)
    validate = set(affected)
    plans = []
    for environment in scopes:
        configuration_scope = registered[environment]["configuration_scope"] if environment != "tenant" else environment
        directory = f"scopes/{configuration_scope}"
        config_path = f"{directory}/env.yaml"
        config = load_config(root / "scopes" / "global.yaml", root / config_path, root / directory)
        if config.get("global", {}).get("environment") != configuration_scope:
            raise ValueError(f"{config_path}: expected matching global.environment")
        if environment != "tenant":
            # Subscription domains use the workload selector below.
            continue
        stack_sources = {
            "identity": ("scopes", "tenant", "identity"),
            "security": ("scopes", "tenant", "security"),
            "endpoint": ("scopes", "tenant", "endpoint"),
        }
        if not isinstance(config.get("stacks"), dict):
            raise ValueError(f"{config_path}: expected a stacks mapping")
        enabled: dict[str, set[str]] = {}
        for key, entry in config["stacks"].items():
            if not isinstance(entry, dict):
                raise ValueError(f"{config_path}: stacks.{key} must be a mapping")
            stack = entry.get("stack")
            if not isinstance(stack, str) or not STACK_NAME.fullmatch(stack) or stack not in stacks:
                raise ValueError(f"{config_path}: stacks.{key}.stack must name an existing stack")
            if type(entry.get("enabled")) is not bool:
                raise ValueError(f"{config_path}: stacks.{key}.enabled must be a boolean")
            validator = entry.get("validation_script", "")
            if not isinstance(validator, str) or (validator and (
                not VALIDATOR.fullmatch(validator) or not (root / validator).is_file()
            )):
                raise ValueError(f"{config_path}: invalid stacks.{key}.validation_script")
            if entry["enabled"]:
                validators = enabled.setdefault(stack, set())
                if validator:
                    validators.add(validator)

        config_changed = PurePosixPath(config_path) in files or PurePosixPath("scopes/global.yaml") in files
        if config_changed:
            validate.update(enabled)
        for stack, validators in sorted(enabled.items()):
            if len(validators) > 1:
                raise ValueError(f"{config_path}: conflicting validation scripts for {stack}")
            fragment_changed = any(path.parts[:3] == stack_sources.get(stack) for path in files)
            if fragment_changed:
                validate.add(stack)
            if changed is None or config_changed or fragment_changed or stack in affected:
                plans.append({
                    "stack": f"stacks/{stack}",
                    "stack_name": stack,
                    "environment": environment,
                    "github_plan_environment": workflow_environment(environment, "plan"),
                    "validation_script": next(iter(validators), ""),
                })

    return {
        "stacks": [f"stacks/{name}" for name in sorted(validate)],
        "modules": (
            [
                path.relative_to(root).as_posix()
                for path in sorted(module_root.glob("*/*"))
                if path.is_dir() and any(path.glob("*.tf"))
            ]
            if changed is None else [
                f"modules/{name.as_posix()}" for name in sorted(changed_modules)
                if any(path.is_file() and path.name.endswith((".tf", ".tf.json"))
                        for path in (module_root / name).glob("*.tf*"))
            ]
        ),
        "plans": plans,
        **{environment: [plan for plan in plans if plan["environment"] == environment]
           for environment in scopes},
    }


def git_changes(root, revision):
    base = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"],
        cwd=root, text=True,
    ).strip()
    diff = subprocess.check_output(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD", "--"], cwd=root,
    )
    return base, set(diff.decode("utf-8").split("\0")) - {""}


def enabled(node):
    if isinstance(node, dict):
        return node.get("enabled") is True or any(enabled(value) for value in node.values())
    return isinstance(node, list) and any(enabled(value) for value in node)


def workload_matrix(root, args):
    # Read committed templates, never private values or a modified working tree.
    registry = environment_registry(root / "scopes/registry.yml")
    scopes = {name: entry for name, entry in registry["scopes"].items() if entry["enabled"]}
    bindings = registry["bindings"]
    domains = set(registry["domains"]) - set(bindings["tenant"])
    if args.environment != "all" and args.environment not in scopes:
        raise ValueError(f"Unknown or disabled environment: {args.environment}")
    if args.domain and args.domain != "all" and args.domain not in domains:
        raise ValueError(f"Unknown workload domain: {args.domain}")
    selected = {name: set() for name in scopes
                if args.environment in ("all", name)}
    @lru_cache(maxsize=None)
    def config(scope, ref="HEAD"):
        alias = scopes[scope]["configuration_scope"]
        data = load_git_config(ref, "scopes/global.yaml", f"scopes/{alias}/env.yaml", f"scopes/{alias}")
        if ref == "HEAD" and data.get("global", {}).get("environment") != alias:
            raise ValueError(f"{scope}: expected global.environment {alias}")
        return data

    @lru_cache(maxsize=None)
    def features(scope):
        data = config(scope)
        platform = data.get("platform_ops", {})
        ai = platform.get("ai", {})
        runners = any(item.get("enabled") is True for item in (platform.get("github_vmss_runners") or {}).values())
        compute = any(item.get("enabled") is True
                      for group in data.get("compute_vms", {}).values() for item in group.values())
        ai_on = ai.get("enabled") is True
        platform_on = platform.get("enabled") is True
        budgets = data.get("global", {}).get("platform_management", {}).get("budgets", {})
        gallery = data.get("compute_gallery", {})
        active = {domain for domain in domains - {"platform", "services"}
                  if enabled(data.get(domain, {}))}
        if platform_on or budgets.get("enabled") is True or gallery.get("enabled") is True:
            active.add("platform")
        if runners or compute or ai_on:
            active.add("services")
        needs_network = runners or compute or (
            platform_on and ai_on and ai.get("private_endpoint_subnet_ref") is not None)
        if needs_network:
            active.add("network")
        return active, needs_network, runners or compute or (platform_on and ai_on)

    def select_all():
        for scope in selected:
            selected[scope].update(bindings[scope])

    def select_enabled(targets):
        for scope in targets:
            selected[scope].update(features(scope)[0])

    if args.enabled:
        select_enabled(selected)
    elif args.domain:
        for scope in selected:
            selected[scope].update(bindings[scope] if args.domain == "all" else [args.domain])
            # Keep the existing explicit-domain prerequisite contract.
            if "services" in selected[scope]:
                selected[scope].add("platform")
                if features(scope)[1]:
                    selected[scope].add("network")
            if selected[scope] & {"avd", "w365"}:
                selected[scope].add("network")
    elif set(args.base) == {"0"}:
        select_all()
    else:
        base, changed = git_changes(root, args.base)
        shared = {
            "scripts/environment_config.py", "scripts/scope_values.py",
            "scripts/resolve_deploy_targets.py", "scripts/with-scope-values.sh",
            ".github/actions/inject-scope-values/action.yml", "scripts/domain-matrix.sh",
            "scripts/resolve-matrices.py", "scripts/deployment_contract.py",
            "scripts/resolve-domain-runners.sh", "scripts/runner-topology.jq",
            "scripts/domain-state-moves.py", "scripts/validate-domain-config.sh",
            "scripts/validate-network-egress.py", "scripts/ci-requirements.txt",
            ".github/workflows/deploy.yml", "scopes/registry.yml",
        }
        # A local module may be consumed by several roots, regardless of its folder name.
        roots = {domain: root / "stacks" / domain for domain in domains}
        affected = affected_stacks(root, roots, {PurePosixPath(path) for path in changed})
        for scope in selected:
            selected[scope].update(affected)
        for path in sorted(changed):
            parts = PurePosixPath(path).parts
            if path in shared or parts[0] == "values":
                select_all()
            elif path in ("scopes/global.yaml", "scopes/tenant/env.yaml") or parts[:3] == ("scopes", "tenant", "identity"):
                select_enabled(selected)
            elif len(parts) >= 3 and parts[0] == "scopes":
                targets = [scope for scope in selected if scopes[scope]["configuration_scope"] == parts[1]]
                if parts[2] == "env.yaml":
                    select_enabled(targets)
                    for scope in targets:
                        budgets = config(scope, base).get("global", {}).get("platform_management", {}).get("budgets", {})
                        if budgets.get("enabled") is True:
                            selected[scope].add("platform")
                    continue
                domain = parts[2].removesuffix(".yaml")
                if domain not in domains:
                    continue
                for scope in targets:
                    if parts[2:4] == ("services", "shared-images"):
                        selected[scope].update(("platform", "avd", "services"))
                        continue
                    if domain in ("avd", "w365") and not (
                        enabled(config(scope).get(domain, {})) or
                        enabled(config(scope, base).get(domain, {}))
                    ):
                        continue
                    selected[scope].add(domain)
                    if domain == "platform" and features(scope)[1]:
                        selected[scope].add("network")
                    if domain == "network" and features(scope)[2]:
                        selected[scope].add("services")
            elif len(parts) >= 3 and parts[0] in ("stacks", "modules"):
                # Retain conservative routing for changes under a domain's own folder.
                for scope in selected:
                    selected[scope].update({parts[1]} & domains)

    entries = [
        {"env": scope, "domain": domain, "path": f"stacks/{domain}", "stack": domain,
         "stack_name": domain, **{key: scopes[scope][key] for key in
                                ("github_plan_environment", "github_apply_environment", "state_writer_queue")}}
        for scope in selected for domain in bindings[scope] if domain in selected[scope]
    ]
    return {f"tier{index}": [entry for entry in entries if entry["domain"] in tier]
            for index, tier in enumerate(deployment_tiers(registry["dependencies"]), 1)}


def workload_main(root, arguments):
    parser = argparse.ArgumentParser(description="Resolve registered workload deployment waves.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--enabled", action="store_true")
    mode.add_argument("--domain")
    mode.add_argument("--base")
    parser.add_argument("--environment", default="all")
    args = parser.parse_args(arguments)
    try:
        os.chdir(root)
        print(json.dumps(workload_matrix(root, args), separators=(",", ":")))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


def main() -> None:
    import sys

    root = Path(__file__).resolve().parent.parent
    if sys.argv[1:2] == ["--workload"]:
        workload_main(root, sys.argv[2:])
        return
    parser = argparse.ArgumentParser(description="Resolve Terraform CI/CD matrices.")
    parser.add_argument("--base", help="Base revision; omit for all enabled deployments")
    parser.add_argument("--all-modules", action="store_true",
                        help="Select every tracked Terraform module directory")
    parser.add_argument("--output", type=Path, help="Append GitHub Actions outputs to this file")
    parser.add_argument("--scopes", nargs="+", required=True)
    args = parser.parse_args()
    changed = None
    if args.base and args.base != "0" * 40 and not args.all_modules:
        _, changed = git_changes(root, args.base)
    elif not args.all_modules and args.base:
        changed = set()
    matrices = resolve(root, changed, args.scopes)
    if args.output:
        with args.output.open("a", encoding="utf-8") as file:
            for name, matrix in matrices.items():
                print(f"{name}={json.dumps(matrix, separators=(',', ':'))}", file=file)
    else:
        print(json.dumps(matrices, indent=2))


if __name__ == "__main__":
    main()

