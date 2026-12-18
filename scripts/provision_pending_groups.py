"""Coordinate restricted pending-group provisioning with injected execution adapters."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from deployment_contract import binding, deployment_order, rg_provisioner_environment, environment_registry
from pending_group_plan import validate
from resolve_workload_scopes import pending_plan_mappings, resolve
from state_fingerprint import require_same_snapshot
from state_fingerprint import dependency_keys
from terraform_group_adapter import TerraformGroupAdapter
from workload_rbac_adapter import WorkloadRbacAdapter


def provision(scope, config, tenant, *, admin=None, terraform, authorization_evidence=None, pending=None,
              defer_new_group_rbac=False):
    """Provision via Terraform and reconcile RBAC using separate adapters.

    Adapters supply the authenticated operations; Terraform's adapter must
    return a saved-plan handle and its JSON representation and implement the
    existing write-exclusion approval and state fingerprint controls.
    """
    if defer_new_group_rbac and (scope != "test" or admin is None or authorization_evidence is not True):
        raise ValueError("Deferred authorization is limited to the protected TEST preparation path")
    inventory = resolve(scope, config, tenant)
    backend_group = config["global"]["state_backend"]["resource_group_name"]
    if authorization_evidence is not None:
        admin.verify_authorization(authorization_evidence)
    pending = admin.pending(inventory) if pending is None and admin is not None else pending
    if not isinstance(pending, list):
        raise ValueError("Missing resource group inventory")
    mappings = pending_plan_mappings(scope, inventory, pending, backend_group)
    for root in deployment_order(environment_registry()["dependencies"]):
        if root not in mappings:
            continue
        spec = mappings[root]
        if authorization_evidence is not None:
            admin.verify_authorization(authorization_evidence)
        if spec["backend_binding"] != dict(zip(("storage_scope", "key"), binding(scope, root))):
            raise ValueError("Unexpected backend binding")
        backend = dict(config["global"]["state_backend"], subscription_id=config["global"]["subscription_id"],
                       key=spec["backend_binding"]["key"])
        terraform.require_controls(scope, root, backend)
        # Terraform may canonicalize a newly initialized empty state while
        # creating its locked saved plan.  The saved plan's state generation,
        # rather than the pre-plan representation, is the apply baseline.
        terraform.snapshot(scope, root, backend, config)
        saved, plan = terraform.plan(scope, root, backend, spec["expected"], lock=True)
        validate(plan, spec["expected"])
        baseline = terraform.snapshot(scope, root, backend, config)
        expected = spec["expected"]
        if authorization_evidence is not None:
            admin.verify_authorization(authorization_evidence)
        terraform.require_controls(scope, root, backend)
        require_same_snapshot(baseline, terraform.snapshot(scope, root, backend, config), generation=True)
        validate(terraform.show(scope, root, saved), expected)
        terraform.apply(scope, root, backend, saved, lock=True)
    if authorization_evidence is not None:
        admin.verify_authorization(authorization_evidence)
    if defer_new_group_rbac and pending:
        # Bootstrap cannot grant group-scoped delegation before a group exists.
        # Do not attempt RBAC writes or claim authorization for new groups.
        if admin.pending(inventory) != []:
            raise ValueError("Resource group creation is incomplete")
        return {"status": "authorization-required", "pending_rbac": pending}
    if admin is None:
        return {"pending_rbac": [item["scope"] for item in inventory]}
    report = admin.reconcile(inventory)
    if not isinstance(report, dict) or report.get("pending") != []:
        raise ValueError("Pending workload groups or assignments remain")
    expected_scopes = {item["scope"].lower() for item in inventory}
    assigned = report.get("assigned")
    if not isinstance(assigned, list) or {str(item).lower() for item in assigned} != expected_scopes:
        raise ValueError("Workload assignments are incomplete")
    return dict(report, status="verified")


def execute_configured(scope, config, tenant, identities, approvals, context, *, root,
                       admin_directory, authorization_evidence, admin_invoke=subprocess.run, terraform_invoke=subprocess.run,
                       read_snapshot=None, verify_backend=None):
    """Instantiate both concrete adapters with separately authenticated contexts."""
    if scope not in environment_registry()["scopes"] or config["global"]["environment"] != scope:
        raise ValueError("Unexpected scope configuration")
    if not authorization_evidence:
        raise ValueError("Independent authorization evidence is required")
    def manifest(scope_name, stack, backend):
        dependencies = {name: {"backend": dict(backend, key=key)}
                        for name, key in dependency_keys(scope_name, stack, config).items()}
        return {"repository_id": context["repository_id"], "commit_sha": context["commit_sha"],
                "scope": scope_name, "stack": stack, "backend": backend, "dependencies": dependencies}
    admin = WorkloadRbacAdapter(scope, config, tenant, admin_client_id=identities["admin_client_id"],
        admin_object_id=identities["admin_object_id"], provisioner_client_id=identities["provisioner_client_id"],
        provisioner_object_id=identities["provisioner_object_id"], plan_client_id=identities["plan_client_id"],
        apply_client_id=identities["apply_client_id"], plan_object_id=identities["plan_object_id"],
        apply_object_id=identities["apply_object_id"], azure_config_dir=admin_directory,
        template=Path(root) / "bootstrap" / "azure-custom-role.json", invoke=admin_invoke)
    kwargs = {"invoke": terraform_invoke, "verify_backend": verify_backend}
    if read_snapshot is not None:
        kwargs["read_snapshot"] = read_snapshot
    with TerraformGroupAdapter(root, config, tenant, identities["provisioner_client_id"], approvals, manifest, **kwargs) as terraform:
        return provision(scope, config, tenant, admin=admin, terraform=terraform,
                         authorization_evidence=authorization_evidence)


def run_live(scope, *, env=None, root=None, invoke=subprocess.run):
    """Run from the protected resource-group provisioning workflow."""
    from scope_values import ROOT, load_scope_domains, security_gate
    values = os.environ if env is None else env
    root = Path(root or ROOT).resolve()
    expected_environment = rg_provisioner_environment(scope)
    if scope == "tenant":
        raise ValueError("Expected a workload environment")
    test_provision_exception = (
        scope == "test" and expected_environment == "test-rg-provisioner"
        and values.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and values.get("SINGLE_MAINTAINER_TEST_PROVISION_APPROVAL") == "true"
    )
    if (values.get("GITHUB_REF") != "refs/heads/main"
            or values.get("GITHUB_RUN_ATTEMPT") != "1"
            or values.get("GITHUB_ENVIRONMENT") != expected_environment
            or (values.get("GITHUB_REF_PROTECTED") != "true" and not test_provision_exception)):
        raise ValueError("Unexpected provisioning workflow context")
    repository = values.get("GITHUB_REPOSITORY_ID", "")
    commit = values.get("GITHUB_SHA", "")
    if not repository.isdecimal() or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid repository or commit identity")
    identity_variables = {
        "provisioner_client_id": "ARM_CLIENT_ID_RG_PROVISIONER", "provisioner_object_id": "RG_PROVISIONER_OBJECT_ID",
        "admin_client_id": "RBAC_ADMIN_CLIENT_ID", "admin_object_id": "RBAC_ADMIN_OBJECT_ID",
        "plan_client_id": "PLAN_CLIENT_ID", "plan_object_id": "PLAN_OBJECT_ID",
        "apply_client_id": "APPLY_CLIENT_ID", "apply_object_id": "APPLY_OBJECT_ID",
    }
    identities = {name: values[variable] for name, variable in identity_variables.items()}
    if values.get("ARM_CLIENT_ID", "").lower() != identities["provisioner_client_id"].lower():
        raise ValueError("Unexpected provisioning identity")
    approvals = ""
    security_gate(root)
    config = load_scope_domains(root, scope, require_values=True)
    tenant = load_scope_domains(root, "tenant", require_values=True, test_preparation=True)
    if (values.get("ARM_TENANT_ID", "").lower() != config["global"]["tenant_id"].lower() or
            values.get("ARM_SUBSCRIPTION_ID", "").lower() != config["global"]["subscription_id"].lower()):
        raise ValueError("Provisioning tenant or subscription does not match configuration")
    result = invoke(["az", "account", "show", "--output", "json", "--only-show-errors"],
                    capture_output=True, check=True, text=True)
    account = json.loads(result.stdout)
    if (account.get("environmentName") != "AzureCloud" or account.get("user", {}).get("type") != "servicePrincipal"
            or str(account.get("user", {}).get("name", "")).lower() != identities["provisioner_client_id"].lower()
            or str(account.get("id", "")).lower() != config["global"]["subscription_id"].lower()
            or str(account.get("tenantId", "")).lower() != config["global"]["tenant_id"].lower()):
        raise ValueError("Unexpected active provisioning Azure identity")
    context = {"repository_id": int(repository), "commit_sha": commit}
    inventory = resolve(scope, config, tenant)
    pending = []
    for group in inventory:
        result = invoke(["az", "group", "exists", "--subscription", config["global"]["subscription_id"],
                         "--name", group["name"], "--output", "json", "--only-show-errors"],
                        capture_output=True, check=True, text=True)
        exists = json.loads(result.stdout)
        if type(exists) is not bool:
            raise ValueError("Invalid resource group existence response")
        if not exists:
            pending.append(group["scope"])
    admin = WorkloadRbacAdapter(scope, config, tenant, admin_client_id=identities["admin_client_id"],
        admin_object_id=identities["admin_object_id"], provisioner_client_id=identities["provisioner_client_id"],
        provisioner_object_id=identities["provisioner_object_id"], plan_client_id=identities["plan_client_id"],
        apply_client_id=identities["apply_client_id"], plan_object_id=identities["plan_object_id"],
        apply_object_id=identities["apply_object_id"], azure_config_dir=values["RBAC_ADMIN_AZURE_CONFIG_DIR"],
        template=root / "bootstrap" / "azure-custom-role.json")
    def manifest(scope_name, stack, backend):
        dependencies = {name: {"backend": dict(backend, key=key)}
                        for name, key in dependency_keys(scope_name, stack, config).items()}
        return {**context, "scope": scope_name, "stack": stack, "backend": backend, "dependencies": dependencies}
    with TerraformGroupAdapter(root, config, tenant, identities["provisioner_client_id"], approvals, manifest) as terraform:
        return provision(scope, config, tenant, admin=admin, terraform=terraform, pending=pending,
                         authorization_evidence=True, defer_new_group_rbac=scope == "test")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run_live(args.scope), separators=(",", ":")))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        print(f"Resource group provisioning failed: {exc}", file=sys.stderr)
        sys.exit(1)
