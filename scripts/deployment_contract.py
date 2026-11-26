"""Validate the existing Terraform deployment bindings and toolchain."""

import argparse
import json
import subprocess
import sys


TERRAFORM_VERSION = "1.9.5"
STACKS = (
    "00-tenant-identity-sec", "01-tenant-intune-mgmt", "02-network",
    "03-platform-ops", "04-avd", "05-w365",
)


def binding(scope, stack):
    if stack in STACKS[:2] and scope == "tenant":
        return "prod", f"{stack}.tfstate"
    if stack in STACKS[2:] and scope in {"test", "prod"}:
        prefix = "greenfield/test" if scope == "test" else "greenfield"
        return scope, f"{prefix}/{stack[3:]}.tfstate"
    raise ValueError("Unsupported scope and stack binding")


def check_terraform(executable):
    details = json.loads(subprocess.check_output([executable, "version", "-json"]))
    if details["terraform_version"] != TERRAFORM_VERSION:
        raise ValueError(f"Terraform {TERRAFORM_VERSION} is required")
    return details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    lookup = commands.add_parser("binding")
    lookup.add_argument("scope")
    lookup.add_argument("stack")
    execute = commands.add_parser("terraform")
    execute.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.command == "binding":
            storage_scope, key = binding(args.scope, args.stack)
            print(json.dumps({"storage_scope": storage_scope, "key": key}))
            return 0
        arguments = args.args[1:] if args.args[:1] == ["--"] else args.args
        if not arguments:
            parser.error("Terraform arguments are required")
        positional = arguments[1:] if arguments[0].startswith("-chdir=") else arguments
        operation, *options = positional or [""]
        safe_init = (operation == "init" and options.count("-backend=false") == 1
                     and set(options) <= {"-backend=false", "-input=false", "-lockfile=readonly"})
        if not safe_init and positional != ["test"] and operation not in {"validate", "version", "fmt"}:
            raise ValueError("Only offline Terraform wrapper operations are supported")
        check_terraform("terraform")
        return subprocess.call(["terraform", *arguments])
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
