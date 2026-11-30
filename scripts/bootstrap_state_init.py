"""Create missing greenfield Terraform states without overwriting existing blobs."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from deployment_contract import STACKS, TERRAFORM_VERSION, binding
from plan_manifest import check_backend, strict_json
from scope_values import ROOT, load_scope


def bindings(test, prod):
    result = []
    for scope, stacks in (("tenant", STACKS[:2]), ("test", STACKS[2:]), ("prod", STACKS[2:])):
        for stack in stacks:
            storage_scope, key = binding(scope, stack)
            document = test if storage_scope == "test" else prod
            settings = document["global"]
            backend = {field: settings["state_backend"][field] for field in
                       ("resource_group_name", "storage_account_name", "container_name")}
            backend.update(subscription_id=settings["subscription_id"], key=key)
            check_backend(backend, key)
            result.append((scope, stack, backend))
    if len(result) != 10 or len({(row[2]["storage_account_name"], row[2]["key"]) for row in result}) != 10:
        raise ValueError("Expected ten distinct backend bindings")
    if test["global"]["subscription_id"].lower() == prod["global"]["subscription_id"].lower():
        raise ValueError("TEST and PROD must use distinct subscriptions")
    if test["global"]["state_backend"]["storage_account_name"] == prod["global"]["state_backend"]["storage_account_name"]:
        raise ValueError("TEST and PROD must use distinct storage accounts")
    return result


def initialize(targets, *, invoke=subprocess.run):
    """Use Entra auth and an atomic create-only precondition for each missing key."""
    outcomes = []
    for scope, stack, backend in targets:
        options = ["--auth-mode", "login", "--account-name", backend["storage_account_name"],
                   "--container-name", backend["container_name"], "--name", backend["key"],
                   "--subscription", backend["subscription_id"], "--only-show-errors"]
        result = invoke(["az", "storage", "blob", "exists", *options, "--output", "json"],
                        capture_output=True, check=True)
        payload = strict_json(result.stdout)
        if not isinstance(payload, dict) or type(payload.get("exists")) is not bool:
            raise ValueError("Blob existence response is invalid")
        if payload["exists"]:
            outcomes.append((scope, stack, "EXISTS"))
            continue
        state = {"version": 4, "terraform_version": TERRAFORM_VERSION, "serial": 0,
                 "lineage": str(uuid4()), "outputs": {}, "resources": []}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "initial.tfstate"
            path.write_text(json.dumps(state, separators=(",", ":")) + "\n", encoding="utf-8")
            invoke(["az", "storage", "blob", "upload", *options, "--file", str(path),
                    "--type", "block", "--if-none-match", "*", "--overwrite", "false",
                    "--output", "none", "--no-progress"], capture_output=True, check=True)
        outcomes.append((scope, stack, "CREATED"))
    return outcomes


def main():
    try:
        test, prod = (load_scope(ROOT, scope, require_values=True) for scope in ("test", "prod"))
        for scope, stack, status in initialize(bindings(test, prod)):
            print(f"{scope}/{stack}: {status}")
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        print("State initialization failed; no existing blob was overwritten.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
