"""Reconcile role assignments on resolved workload resource groups."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from resolve_workload_scopes import pending_plan_mappings

UUID = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
GROUP = re.compile(r"^[A-Za-z0-9_.()\-]{1,90}$")
READER = "acdd72a7-3385-48ef-bd42-f606fba81ae7"
ROLE = "CICD Foundation Terraform Operator"


def run(args, data=None):
    executable = shutil.which("az")
    if not executable:
        raise OSError("Azure CLI executable was not found")
    result = subprocess.run([executable, *args, "--only-show-errors", "--output", "json"],
                            input=data, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


def reconcile(subscription, backend, groups, plan, apply, template, invoke=run):
    if not all(isinstance(v, str) and UUID.fullmatch(v) for v in (subscription, plan, apply)):
        raise ValueError("Invalid subscription or principal object ID")
    if plan.lower() == apply.lower() or not isinstance(backend, str) or not GROUP.fullmatch(backend):
        raise ValueError("Invalid backend or non-distinct principals")
    if not isinstance(groups, list):
        raise ValueError("Invalid workload inventory")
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
        definitions = invoke(["role", "definition", "list", "--subscription", subscription, "--name", ROLE])
        if not isinstance(definitions, list) or len(definitions) > 1:
            raise ValueError("Ambiguous workload role definition")
        expected = json.loads(Path(template).read_text(encoding="utf-8"))
        if expected.get("Name") != ROLE:
            raise ValueError("Unexpected workload role template")
        if definitions:
            role = definitions[0]
            permissions = role.get("permissions", [])
            if len(permissions) != 1 or any(
                    sorted(x.lower() for x in permissions[0].get(field[0].lower() + field[1:], [])) !=
                    sorted(x.lower() for x in expected[field])
                    for field in ("Actions", "NotActions", "DataActions", "NotDataActions")):
                raise ValueError("Existing workload role differs from template")
        else:
            expected["AssignableScopes"] = [f"/subscriptions/{subscription}"]
            role = invoke(["role", "definition", "create", "--subscription", subscription,
                           "--role-definition", "@-"], json.dumps(expected))
        role_id = role.get("name")
        if not isinstance(role_id, str) or not UUID.fullmatch(role_id):
            raise ValueError("Invalid workload role definition ID")
        for scope in existing:
            for principal, role_guid in ((plan, READER), (apply, role_id)):
                assignments = invoke(["role", "assignment", "list", "--subscription", subscription,
                                      "--assignee", principal, "--scope", scope, "--role", role_guid])
                if not isinstance(assignments, list):
                    raise ValueError("Invalid role assignment response")
                exact = [a for a in assignments if str(a.get("scope", "")).lower() == scope.lower()
                         and str(a.get("principalId", "")).lower() == principal.lower()
                         and str(a.get("roleDefinitionId", "")).lower().endswith("/" + role_guid.lower())
                         and not a.get("condition")]
                if not exact:
                    invoke(["role", "assignment", "create", "--subscription", subscription,
                            "--assignee-object-id", principal, "--assignee-principal-type", "ServicePrincipal",
                            "--role", role_guid, "--scope", scope])
    return {"assigned": existing, "pending": pending}


if __name__ == "__main__":
    try:
        request = json.load(sys.stdin)
        pending_plan_mappings(request["scope"], request["groups"],
                              [group["scope"] for group in request["groups"]], request["backend"])
        report = reconcile(request["subscription"], request["backend"], request["groups"],
                           request["plan"], request["apply"], sys.argv[1])
        report["pending_plans"] = pending_plan_mappings(request["scope"], request["groups"],
                                                        report["pending"], request["backend"])
        print(json.dumps(report, separators=(",", ":")))
        if report["pending"]:
            print("Workload RBAC pending Terraform resource group provisioning.", file=sys.stderr)
            sys.exit(2)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Workload RBAC reconciliation failed: {exc}", file=sys.stderr)
        sys.exit(1)
