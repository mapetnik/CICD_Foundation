"""Create missing greenfield Terraform states without overwriting existing blobs."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from deployment_contract import STACKS, TERRAFORM_VERSION, binding, environment_registry, rg_provisioner_environment
from plan_manifest import check_backend, strict_json
from scope_values import ROOT, load_scope


def scope_bindings(scope, document):
    """Resolve an enabled workload environment's five State keys."""
    if scope not in environment_registry()["scopes"]:
        raise ValueError("Unknown environment")
    settings = document["global"]
    result = []
    for stack in STACKS[3:]:
        storage_scope, key = binding(scope, stack)
        if storage_scope != scope:
            raise ValueError("Unexpected workload storage scope")
        backend = {field: settings["state_backend"][field] for field in
                   ("resource_group_name", "storage_account_name", "container_name")}
        backend.update(subscription_id=settings["subscription_id"], key=key)
        check_backend(backend, key)
        result.append((scope, stack, backend))
    if len(result) != 5 or len({row[2]["key"] for row in result}) != 5:
        raise ValueError("Expected five distinct backend bindings")
    return result


def test_bindings(test):
    return scope_bindings("test", test)


def bindings(test, prod):
    result = []
    for scope, stacks in (("tenant", STACKS[:3]), ("test", STACKS[3:]), ("prod", STACKS[3:])):
        for stack in stacks:
            storage_scope, key = binding(scope, stack)
            document = test if storage_scope == "test" else prod
            settings = document["global"]
            backend = {field: settings["state_backend"][field] for field in
                       ("resource_group_name", "storage_account_name", "container_name")}
            backend.update(subscription_id=settings["subscription_id"], key=key)
            check_backend(backend, key)
            result.append((scope, stack, backend))
    if len(result) != 13 or len({(row[2]["storage_account_name"], row[2]["key"]) for row in result}) != 13:
        raise ValueError("Expected thirteen distinct backend bindings")
    if test["global"]["subscription_id"].lower() == prod["global"]["subscription_id"].lower():
        raise ValueError("TEST and PROD must use distinct subscriptions")
    if test["global"]["state_backend"]["storage_account_name"] == prod["global"]["state_backend"]["storage_account_name"]:
        raise ValueError("TEST and PROD must use distinct storage accounts")
    return result


def initialize(targets, *, invoke=subprocess.run):
    """Use Entra auth and an atomic create-only precondition for each missing key."""
    seen = set()
    for scope, stack, backend in targets:
        _, key = binding(scope, stack)
        check_backend(backend, key)
        identity = (backend["subscription_id"].lower(), backend["storage_account_name"],
                    backend["container_name"], key)
        if identity in seen:
            raise ValueError("Duplicate State binding")
        seen.add(identity)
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True)
    args = parser.parse_args()
    try:
        test_initialization_exception = (
            args.scope == "test" and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_REF") == "refs/heads/main" and os.environ.get("GITHUB_RUN_ATTEMPT") == "1"
            and os.environ.get("SINGLE_MAINTAINER_TEST_STATE_INITIALIZATION_APPROVAL") == "true"
        )
        if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
                or os.environ.get("GITHUB_REF") != "refs/heads/main"
                or (os.environ.get("GITHUB_REF_PROTECTED") != "true" and not test_initialization_exception)
                or os.environ.get("GITHUB_RUN_ATTEMPT") != "1"
                or os.environ.get("GITHUB_ENVIRONMENT") != rg_provisioner_environment(args.scope)
                or not os.environ.get("ARM_CLIENT_ID_RG_PROVISIONER")
                or os.environ.get("ARM_CLIENT_ID", "").lower() != os.environ["ARM_CLIENT_ID_RG_PROVISIONER"].lower()):
            raise ValueError("State initialization requires the protected provisioner workflow")
        document = load_scope(ROOT, args.scope, require_values=True, domain="network")
        if (os.environ.get("ARM_TENANT_ID", "").lower() != document["global"]["tenant_id"].lower()
                or os.environ.get("ARM_SUBSCRIPTION_ID", "").lower() != document["global"]["subscription_id"].lower()):
            raise ValueError("State initialization identity does not match the selected environment")
        account = strict_json(subprocess.run(
            ["az", "account", "show", "--output", "json", "--only-show-errors"],
            capture_output=True, check=True).stdout)
        if (account.get("environmentName") != "AzureCloud" or account.get("user", {}).get("type") != "servicePrincipal"
                or str(account.get("user", {}).get("name", "")).lower() != os.environ["ARM_CLIENT_ID"].lower()
                or str(account.get("tenantId", "")).lower() != document["global"]["tenant_id"].lower()
                or str(account.get("id", "")).lower() != document["global"]["subscription_id"].lower()):
            raise ValueError("Unexpected State initialization Azure identity")
        targets = scope_bindings(args.scope, document)
        for scope, stack, status in initialize(targets):
            print(f"{scope}/{stack}: {status}")
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        print("State initialization failed; no existing blob was overwritten.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
