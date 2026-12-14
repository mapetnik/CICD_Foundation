#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

import hcl2

from environment_config import load_config
from deployment_contract import environment_registry, workflow_environment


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
                modules = hcl2.load(file).get("module", [])
        for block in modules:
            for call in block.values():
                source = call.get("source")
                if isinstance(source, str) and source.startswith(("./", "../")):
                    result.add((directory / source).resolve())
    return result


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
    changed_modules = {Path(*path.parts[1:3]) for path in files if len(path.parts) > 3 and path.parts[0] == "modules"}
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

    affected = {
        name for name, directory in stacks.items()
        if any(path.parts[:2] == ("stacks", name) for path in files)
        or (changed_modules and uses_changed_module(directory))
    }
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
            # Subscription domains are selected by domain-matrix.sh.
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
                if path.is_dir() and (path / ".terraform.lock.hcl").is_file()
                and any(path.glob("*.tf"))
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Resolve Terraform CI/CD matrices.")
    parser.add_argument("--base", help="Base revision; omit for all enabled deployments")
    parser.add_argument("--all-modules", action="store_true",
                        help="Select every independently locked module")
    parser.add_argument("--output", type=Path, help="Append GitHub Actions outputs to this file")
    parser.add_argument("--scopes", nargs="+", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    changed = None
    if args.base and args.base != "0" * 40 and not args.all_modules:
        base = subprocess.check_output(
            ["git", "rev-parse", "--verify", "--end-of-options", f"{args.base}^{{commit}}"],
            cwd=root, text=True,
        ).strip()
        diff = subprocess.check_output(
            ["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD", "--"],
            cwd=root,
        )
        changed = set(diff.decode("utf-8").split("\0")) - {""}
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

