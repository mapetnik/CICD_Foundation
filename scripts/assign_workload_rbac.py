"""Reconcile role assignments on resolved workload resource groups."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from resolve_workload_scopes import pending_plan_mappings
from deployment_contract import operator_role_name

UUID = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
GROUP = re.compile(r"^[A-Za-z0-9_.()\-]{1,90}$")
READER = "acdd72a7-3385-48ef-bd42-f606fba81ae7"


def run(args, data=None):
    executable = shutil.which("az")
    if not executable:
        raise OSError("Azure CLI executable was not found")
    result = subprocess.run([executable, *args, "--only-show-errors", "--output", "json"],
                            input=data, text=True, capture_output=True, check=True)
    return json.loads(result.stdout) if result.stdout.strip() else None


def operator_definition(scope, subscription, template, invoke=run, *, create=False):
    """Resolve the same reviewed role used in the conditional admin grant."""
    if not UUID.fullmatch(subscription):
        raise ValueError("Invalid subscription")
    name = operator_role_name(scope)
    expected = json.loads(Path(template).read_text(encoding="ascii"))
    if expected.get("Name") != name.rsplit(" (", 1)[0]:
        raise ValueError("Unexpected workload role template")
    expected["Name"] = name
    return role_definition(subscription, expected, invoke, create=create)


def role_definition(subscription, expected, invoke=run, *, create=False):
    if not UUID.fullmatch(subscription):
        raise ValueError("Invalid subscription")
    name = expected["Name"]
    expected = dict(expected, AssignableScopes=[f"/subscriptions/{subscription}"])
    definitions = invoke(["role", "definition", "list", "--subscription", subscription, "--name", name])
    if not isinstance(definitions, list) or len(definitions) > 1:
        raise ValueError("Ambiguous workload role definition")
    if not definitions:
        if not create:
            raise ValueError(f"Missing reviewed role: {name}; run authorized bootstrap")
        invoke(["role", "definition", "create", "--subscription", subscription,
                "--role-definition", "@-"], json.dumps(expected))
        return role_definition(subscription, expected, invoke)
    role = definitions[0]
    permissions = role.get("permissions", [])
    if (role.get("roleName") != name or role.get("roleType") != "CustomRole"
            or sorted(x.lower() for x in role.get("assignableScopes", [])) !=
               sorted(x.lower() for x in expected["AssignableScopes"])
            or len(permissions) != 1 or any(
                sorted(x.lower() for x in permissions[0].get(field[0].lower() + field[1:], [])) !=
                sorted(x.lower() for x in expected[field])
                for field in ("Actions", "NotActions", "DataActions", "NotDataActions"))):
        raise ValueError("Existing workload role differs from template")
    role_id = role.get("name")
    if not isinstance(role_id, str) or not UUID.fullmatch(role_id):
        raise ValueError("Invalid workload role definition ID")
    return role_id


def migrate_legacy_operator(subscription, scope, apply, template, invoke=run, *, approved=False):
    """Remove only the reviewed unconditional subscription-level APPLY grant."""
    from deployment_contract import environment_registry
    if (environment_registry()["scopes"].get(scope, {}).get("security_profile") != "nonproduction"
            or not UUID.fullmatch(subscription) or not UUID.fullmatch(apply)):
        raise ValueError("Legacy migration requires a registered nonproduction scope and valid IDs")
    role_id = operator_definition(scope, subscription, template, invoke)
    target = f"/subscriptions/{subscription}"
    def inventory():
        rows = invoke(["role", "assignment", "list", "--subscription", subscription,
                       "--all", "--fill-principal-name", "false"])
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Invalid role assignment inventory")
        return [row for row in rows if str(row.get("roleDefinitionId", "")).lower().endswith("/" + role_id.lower())
                and str(row.get("scope", "")).lower() == target.lower()]
    rows = inventory()
    if not rows:
        return
    if len(rows) != 1:
        raise ValueError("Ambiguous legacy operator assignments")
    row = rows[0]
    name = row.get("name", "")
    if (not UUID.fullmatch(str(name)) or str(row.get("principalId", "")).lower() != apply.lower()
            or row.get("principalType") != "ServicePrincipal" or row.get("condition") is not None
            or row.get("conditionVersion") is not None):
        raise ValueError("Unexpected legacy operator assignment; manual review required")
    if not approved:
        raise ValueError("Legacy operator assignment requires explicit migration approval")
    assignment_id = f"{target}/providers/Microsoft.Authorization/roleAssignments/{name}"
    invoke(["role", "assignment", "delete", "--subscription", subscription,
            "--ids", assignment_id])
    if inventory():
        raise ValueError("Legacy operator assignment removal not verified")


def assignment_exists(invoke, subscription, scope, principal, role_id):
    assignments = invoke(["role", "assignment", "list", "--subscription", subscription,
                          "--assignee", principal, "--scope", scope, "--role", role_id])
    if not isinstance(assignments, list):
        raise ValueError("Invalid role assignment response")
    return any(str(a.get("scope", "")).lower() == scope.lower()
               and str(a.get("principalId", "")).lower() == principal.lower()
               and str(a.get("roleDefinitionId", "")).lower().endswith("/" + role_id.lower())
               and not a.get("condition") for a in assignments)


def reconcile(subscription, backend, groups, plan, apply, template, invoke=run, *, scope):
    if not all(isinstance(v, str) and UUID.fullmatch(v) for v in (subscription, plan, apply)):
        raise ValueError("Invalid subscription or principal object ID")
    if plan.lower() == apply.lower() or not isinstance(backend, str) or not GROUP.fullmatch(backend):
        raise ValueError("Invalid backend or non-distinct principals")
    if not isinstance(groups, list):
        raise ValueError("Invalid workload inventory")
    target_scope = scope
    targets, seen = [], set()
    for group in groups:
        name = group.get("name") if isinstance(group, dict) else None
        if not isinstance(name, str) or not GROUP.fullmatch(name) or name.lower() == backend.lower():
            raise ValueError("Invalid or backend resource group in workload inventory")
        scope = f"/subscriptions/{subscription}/resourceGroups/{name}"
        if not isinstance(group.get("scope"), str) or group["scope"].lower() != scope.lower():
            raise ValueError("Workload scope does not match its resource group")
        if scope.lower() in seen:
            raise ValueError("Duplicate workload scope")
        seen.add(scope.lower())
        targets.append((name, scope))
    existing, pending = [], []
    for name, scope in targets:
        exists = invoke(["group", "exists", "--subscription", subscription, "--name", name])
        if type(exists) is not bool:
            raise ValueError("Invalid resource group existence response")
        (existing if exists else pending).append(scope)
    if existing:
        role_id = operator_definition(target_scope, subscription, template, invoke)
        for scope in existing:
            for principal, role_guid in ((plan, READER), (apply, role_id)):
                if not assignment_exists(invoke, subscription, scope, principal, role_guid):
                    invoke(["role", "assignment", "create", "--subscription", subscription,
                            "--assignee-object-id", principal, "--assignee-principal-type", "ServicePrincipal",
                            "--role", role_guid, "--scope", scope])
                    if not assignment_exists(invoke, subscription, scope, principal, role_guid):
                        raise ValueError("Required workload assignment not verified")
    return {"assigned": existing, "pending": pending}


if __name__ == "__main__":
    try:
        if len(sys.argv) == 6 and sys.argv[1] in ("--migrate-legacy-operator", "--check-legacy-operator"):
            scope, subscription, apply, template = sys.argv[2:]
            migrate_legacy_operator(subscription, scope, apply, template, approved=sys.argv[1] == "--migrate-legacy-operator")
            sys.exit(0)
        if len(sys.argv) == 5 and sys.argv[1] == "--ensure-role":
            print(operator_definition(sys.argv[2], sys.argv[3], sys.argv[4], create=True))
            sys.exit(0)
        if len(sys.argv) == 5 and sys.argv[1] == "--ensure-admin-read":
            # These are metadata-only calls already made by verify_authorization.
            # No wildcard read, resource data access or role-assignment write.
            target, subscription, principal = sys.argv[2:]
            operator_role_name(target)  # Require a registered, enabled workload scope.
            if not UUID.fullmatch(principal):
                raise ValueError("Invalid administrator principal")
            definition = {
                "Name": f"CICD Foundation RBAC Verification Reader ({target})",
                "Description": "Read only the metadata required for deployment authorization.",
                "IsCustom": True,
                "Actions": [
                    "Microsoft.Authorization/policyDefinitions/read",
                    "Microsoft.Authorization/policyAssignments/read",
                    "Microsoft.Authorization/policyExemptions/read",
                    "Microsoft.Authorization/locks/read",
                    "Microsoft.Authorization/roleDefinitions/read",
                    "Microsoft.Authorization/roleAssignments/read",
                    "Microsoft.Resources/subscriptions/resourceGroups/read",
                ],
                "NotActions": [], "DataActions": [], "NotDataActions": [],
            }
            role_id = role_definition(subscription, definition, create=True)
            scope = f"/subscriptions/{subscription}"
            if not assignment_exists(run, subscription, scope, principal, role_id):
                run(["role", "assignment", "create", "--subscription", subscription,
                     "--assignee-object-id", principal, "--assignee-principal-type", "ServicePrincipal",
                     "--role", role_id, "--scope", scope])
                if not assignment_exists(run, subscription, scope, principal, role_id):
                    raise ValueError("RBAC verification reader assignment not verified")
            sys.exit(0)
        request = json.load(sys.stdin)
        pending_plan_mappings(request["scope"], request["groups"],
                              [group["scope"] for group in request["groups"]], request["backend"])
        report = reconcile(request["subscription"], request["backend"], request["groups"],
                           request["plan"], request["apply"], sys.argv[1], scope=request["scope"])
        report["pending_plans"] = pending_plan_mappings(request["scope"], request["groups"],
                                                        report["pending"], request["backend"])
        print(json.dumps(report, separators=(",", ":")))
        if report["pending"]:
            print("Workload RBAC pending Terraform resource group provisioning.", file=sys.stderr)
            sys.exit(2)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Workload RBAC reconciliation failed: {exc}", file=sys.stderr)
        sys.exit(1)
