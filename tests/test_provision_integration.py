from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from provision_pending_groups import execute_configured
from resolve_workload_scopes import resolve
from state_integrity_guard import CONTROLS
from state_security_evidence import EXTERNAL_FIELDS


def uid(n): return f"00000000-0000-0000-0000-{n:012d}"


class ProvisionIntegrationTest(unittest.TestCase):
    def test_concrete_adapters_with_mocked_subprocess_and_restart(self):
        scope = "test"
        config = {"global": {"environment": scope, "company_code": "example", "subscription_id": uid(1),
                  "tenant_id": uid(2), "location": "westeurope", "state_backend": {
                  "resource_group_name": "rg-state", "storage_account_name": "statetest", "container_name": "tfstate"}},
                  "network": {"hubs": {"westeurope": {"hub": {"enabled": True}}}}}
        tenant = {"tenant": {"naming_standards": {"prefixes": {"resource_group": "rg", "avd": "avd", "w365": "w365"},
                  "region_short_codes": {"westeurope": "weu"}}}}
        identities = {"admin_client_id": uid(3), "admin_object_id": uid(4), "provisioner_client_id": uid(5),
                      "plan_client_id": uid(6), "apply_client_id": uid(7), "provisioner_object_id": uid(8),
                      "plan_object_id": uid(9), "apply_object_id": uid(10)}
        group = resolve(scope, config, tenant)[0]
        backend = dict(config["global"]["state_backend"], subscription_id=uid(1), key="greenfield/test/network.tfstate")
        now = datetime.now(timezone.utc)
        stamp = lambda dt: dt.isoformat().replace("+00:00", "Z")
        approval = {"approval_id": "CHANGE-123", "repository_id": 42, "commit_sha": "a" * 40,
                    "environment": "test-rg-provisioner", "scope": scope, "stack": "network",
                    "apply_client_id": uid(5), "backend": backend, "dependencies": {},
                    "controls": dict.fromkeys(CONTROLS, True), "reviewed_at": stamp(now - timedelta(minutes=1)),
                    "expires_at": stamp(now + timedelta(hours=1))}
        approvals = json.dumps({"network": approval})
        role = json.loads((ROOT / "bootstrap" / "azure-custom-role.json").read_text())
        provisioner_role = json.loads((ROOT / "bootstrap" / "resource-group-provisioner-role.json").read_text())
        policy = json.loads((ROOT / "bootstrap" / "backend-resource-group-policy.json").read_text())
        policy_base = f"/subscriptions/{uid(1)}/providers/Microsoft.Authorization"
        definition_id = policy_base + "/policyDefinitions/cicd-state-backend-rg-deny"
        policy_assignment_id = policy_base + "/policyAssignments/cicd-state-backend-rg-deny"
        definition = {"id": definition_id, "properties": policy}
        policy_assignment = {"id": policy_assignment_id, "properties": {
            "scope": f"/subscriptions/{uid(1)}", "policyDefinitionId": definition_id,
            "enforcementMode": "Default", "notScopes": [], "parameters": {"backendResourceGroup": {"value": "rg-state"}}}}
        provisioner_assignment = {"scope": f"/subscriptions/{uid(1)}", "principalId": uid(8),
            "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/" + uid(12), "condition": None}
        evidence = {"source_id": "fixture", "collected_at": stamp(now),
                    "coverage": dict.fromkeys(("assignments", "ancestry", "denies", "groups", "privileged_paths"), True),
                    "targets": {"test/network": {"backend": backend, "management_groups": [], "identities": {},
                        "external_paths": dict.fromkeys(EXTERNAL_FIELDS, False), "indirect_principals": {}}},
                    "role_definitions": {uid(12): {"name": "Provisioner", "permissions": [{
                        "actions": provisioner_role["Actions"], "notActions": [], "dataActions": [], "notDataActions": []}]}},
                    "assignments": [{"principal_id": uid(8), "principal_type": "ServicePrincipal",
                                     "scope": f"/subscriptions/{uid(1)}", "role_id": uid(12), "conditional": False}],
                    "deny_assignments": [], "groups": {}}
        state, assignments, calls = {"exists": False, "serial": 1}, [], []
        def snapshot(scope, stack, backend, config):
            return {"state": {"backend": backend, "lineage": "same", "serial": state["serial"],
                              "content_sha256": str(state["serial"]), "etag": str(state["serial"])}, "dependencies": {}}
        def terraform(command, **kwargs):
            args = command[2:]
            calls.append(args[0])
            if args[0] == "version": data = {"terraform_version": "1.9.5"}
            elif args[0] == "plan":
                Path(next(arg[5:] for arg in args if arg.startswith("-out="))).write_bytes(b"plan")
                data = {}
            elif args[0] == "show":
                data = {"resource_changes": [{"address": group["terraform_address"], "mode": "managed",
                    "type": "azurerm_resource_group", "change": {"actions": ["create"], "before": None,
                    "after": {"name": group["name"]}}}]}
            elif args[0] == "apply":
                self.assertIn("-lock=true", args)
                state.update(exists=True, serial=2)
                data = {}
            else: data = {}
            return subprocess.CompletedProcess(command, 0, json.dumps(data).encode())
        def az(command, **kwargs):
            args = command[1:]
            if args[:2] == ["account", "show"]:
                data = {"id": uid(1), "tenantId": uid(2), "environmentName": "AzureCloud",
                        "user": {"type": "servicePrincipal", "name": uid(3)}}
            elif args[:3] == ["ad", "sp", "show"]:
                client = args[args.index("--id") + 1]
                data = {"id": {uid(3): uid(4), uid(5): uid(8), uid(6): uid(9), uid(7): uid(10)}[client]}
            elif args[:2] == ["group", "exists"]: data = state["exists"]
            elif args[:2] == ["rest", "--method"]:
                path = args[args.index("--url") + 1].split("?", 1)[0]
                if path.endswith("/policyDefinitions"): data = {"value": [definition]}
                elif path.endswith("/policyAssignments"): data = {"value": [policy_assignment]}
                elif path.endswith("/policyExemptions"): data = {"value": []}
                elif path.endswith(definition_id): data = definition
                elif path.endswith(policy_assignment_id): data = policy_assignment
                else: raise AssertionError(path)
            elif args[:2] == ["lock", "list"]:
                data = [{"id": f"/subscriptions/{uid(1)}/resourceGroups/rg-state/providers/Microsoft.Authorization/locks/cicd-state-backend-protection", "level": "CanNotDelete"}]
            elif args[:3] == ["role", "definition", "list"]:
                selected = provisioner_role if args[args.index("--name") + 1] == provisioner_role["Name"] else role
                data = [{"name": uid(12) if selected is provisioner_role else uid(11),
                         "roleName": args[args.index("--name") + 1], "roleType": "CustomRole",
                         "assignableScopes": [f"/subscriptions/{uid(1)}"], "permissions": [{k[0].lower() + k[1:]: selected[k]
                    for k in ("Actions", "NotActions", "DataActions", "NotDataActions")}]}]
            elif args[:3] == ["role", "assignment", "list"]:
                data = [provisioner_assignment] if args[args.index("--assignee") + 1] == uid(8) else assignments
            elif args[:3] == ["role", "assignment", "create"]:
                get = lambda key: args[args.index(key) + 1]
                assignments.append({"scope": get("--scope"), "principalId": get("--assignee-object-id"),
                    "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/" + get("--role")})
                data = {}
            else: raise AssertionError(args)
            return subprocess.CompletedProcess(command, 0, json.dumps(data), "")
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"ARM_CLIENT_ID": uid(5), "USERPROFILE": directory, "HOME": directory}, clear=True):
            evidence_path = Path(directory) / "evidence.json"
            evidence_path.write_text(json.dumps({"export": evidence, "policy_enforcement": {
                "effective": True, "verified_at": stamp(now), "assignment_id": policy_assignment_id}}), encoding="utf-8")
            kwargs = dict(root=ROOT, admin_directory=directory, admin_invoke=az, terraform_invoke=terraform,
                          read_snapshot=snapshot, verify_backend=lambda *args: None, authorization_evidence=evidence_path)
            context = {"repository_id": 42, "commit_sha": "a" * 40}
            result = execute_configured(scope, config, tenant, identities, approvals, context, **kwargs)
            self.assertEqual(result["pending"], [])
            self.assertEqual(len(assignments), 2)
            self.assertEqual(calls.count("apply"), 1)
            policy_assignment["properties"]["enforcementMode"] = "DoNotEnforce"
            with self.assertRaises(ValueError):
                execute_configured(scope, config, tenant, identities, approvals, context, **kwargs)
            self.assertEqual(calls.count("apply"), 1)
            policy_assignment["properties"]["enforcementMode"] = "Default"
            evidence["collected_at"] = stamp(now - timedelta(hours=1))
            evidence_path.write_text(json.dumps({"export": evidence, "policy_enforcement": {
                "effective": True, "verified_at": stamp(now), "assignment_id": policy_assignment_id}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "stale"):
                execute_configured(scope, config, tenant, identities, approvals, context, **kwargs)
            evidence["collected_at"] = stamp(now)
            evidence_path.write_text(json.dumps({"export": evidence, "policy_enforcement": {
                "effective": True, "verified_at": stamp(now), "assignment_id": policy_assignment_id}}), encoding="utf-8")
            execute_configured(scope, config, tenant, identities, approvals, context, **kwargs)
            self.assertEqual(len(assignments), 2)
            self.assertEqual(calls.count("apply"), 1)


if __name__ == "__main__": unittest.main()
