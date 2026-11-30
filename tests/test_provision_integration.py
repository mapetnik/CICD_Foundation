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
                    "environment": "test-rg-provisioner", "scope": scope, "stack": "02-network",
                    "apply_client_id": uid(5), "backend": backend, "dependencies": {},
                    "controls": dict.fromkeys(CONTROLS, True), "reviewed_at": stamp(now - timedelta(minutes=1)),
                    "expires_at": stamp(now + timedelta(hours=1))}
        approvals = json.dumps({"02-network": approval})
        role = json.loads((ROOT / "bootstrap" / "azure-custom-role.json").read_text())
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
            elif args[:3] == ["ad", "sp", "show"]: data = {"id": uid(4)}
            elif args[:2] == ["group", "exists"]: data = state["exists"]
            elif args[:3] == ["role", "definition", "list"]:
                data = [{"name": uid(11), "permissions": [{k[0].lower() + k[1:]: role[k]
                    for k in ("Actions", "NotActions", "DataActions", "NotDataActions")}]}]
            elif args[:3] == ["role", "assignment", "list"]: data = assignments
            elif args[:3] == ["role", "assignment", "create"]:
                get = lambda key: args[args.index(key) + 1]
                assignments.append({"scope": get("--scope"), "principalId": get("--assignee-object-id"),
                    "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/" + get("--role")})
                data = {}
            else: raise AssertionError(args)
            return subprocess.CompletedProcess(command, 0, json.dumps(data), "")
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"ARM_CLIENT_ID": uid(5), "USERPROFILE": directory, "HOME": directory}, clear=True):
            kwargs = dict(root=ROOT, admin_directory=directory, admin_invoke=az, terraform_invoke=terraform,
                          read_snapshot=snapshot, verify_backend=lambda *args: None)
            context = {"repository_id": 42, "commit_sha": "a" * 40}
            result = execute_configured(scope, config, tenant, identities, approvals, context, **kwargs)
            self.assertEqual(result["pending"], [])
            self.assertEqual(len(assignments), 2)
            self.assertEqual(calls.count("apply"), 1)
            execute_configured(scope, config, tenant, identities, approvals, context, **kwargs)
            self.assertEqual(len(assignments), 2)
            self.assertEqual(calls.count("apply"), 1)


if __name__ == "__main__": unittest.main()
