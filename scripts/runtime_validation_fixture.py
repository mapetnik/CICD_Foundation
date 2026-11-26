"""Fail-closed inventory check for the disposable Phase 2B validation fixture."""

import argparse
from pathlib import Path

from deployment_contract import STACKS, binding
from plan_manifest import strict_json

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/phase-2b-runtime.json"
EXPECTED = {
    "mode": "offline",
    "repository": "runtime-validation.invalid/disposable-ci",
    "storage_account_name": "phase2bmockstorage",
    "container_name": "phase2b-disposable",
    "key": "runtime-validation/disposable-only.tfstate",
    "plan_identity": "mock-plan",
    "apply_identity": "mock-apply",
    "plan_environment": "runtime-validation-plan",
    "apply_environment": "runtime-validation-apply",
}


def validate_fixture(path):
    configuration = strict_json(path.read_bytes())
    regular_keys = {
        binding(scope, stack)[1]
        for scope, stacks in (("tenant", STACKS[:2]), ("test", STACKS[2:]), ("prod", STACKS[2:]))
        for stack in stacks
    }
    if configuration != EXPECTED or configuration["key"] in regular_keys:
        raise ValueError("Unrecognized or unsafe disposable runtime configuration")
    return configuration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    args = parser.parse_args()
    if args.mode == "live":
        parser.exit(2, "Live execution is disabled. Separate approval and an isolated target are required.\n")
    try:
        validate_fixture(args.fixture)
    except (OSError, ValueError):
        parser.exit(1, "Unrecognized or unsafe disposable runtime configuration.\n")
    print("Disposable Phase 2B fixture validated in offline mode.")


if __name__ == "__main__":
    main()
