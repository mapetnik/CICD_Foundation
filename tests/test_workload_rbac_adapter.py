import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from resolve_workload_scopes import resolve
from workload_rbac_adapter import WorkloadRbacAdapter
from deployment_contract import operator_role_name


def uid(n):
    return f"00000000-0000-0000-0000-{n:012d}"


class WorkloadRbacAdapterTest(unittest.TestCase):
    def test_reconcile_rerun_authorization_and_backend_exclusion(self):
        tenant = {"tenant": {"naming_standards": {"prefixes": {"resource_group": "rg", "avd": "avd", "w365": "w365"},
                  "region_short_codes": {"westeurope": "weu"}}}}
        config = {"global": {"environment": "test", "company_code": "example", "subscription_id": uid(1),
                             "tenant_id": uid(2), "location": "westeurope", "state_backend": {"resource_group_name": "rg-state"}},
                  "network": {"hubs": {"westeurope": {"hub": {"enabled": True}}}}}
        inventory = resolve("test", config, tenant)
        template = ROOT / "bootstrap" / "azure-custom-role.json"
        role = json.loads(template.read_text())
        assignments, calls = [], []
        denied = [False]
        def invoke(command, **kwargs):
            calls.append(command)
            args = command[1:]
            if denied[0]:
                raise subprocess.CalledProcessError(1, command)
            if args[:2] == ["account", "show"]:
                data = {"id": uid(1), "tenantId": uid(2), "environmentName": "AzureCloud",
                        "user": {"type": "servicePrincipal", "name": uid(3)}}
            elif args[:3] == ["ad", "sp", "show"]:
                client = args[args.index("--id") + 1]
                data = {"id": {uid(3): uid(4), uid(5): uid(8), uid(6): uid(9), uid(7): uid(10)}[client]}
            elif args[:2] == ["group", "exists"]:
                data = True
            elif args[:3] == ["role", "definition", "list"]:
                self.assertEqual(args[args.index("--name") + 1], operator_role_name("test"))
                data = [{"name": uid(11), "roleName": operator_role_name("test"), "roleType": "CustomRole",
                         "assignableScopes": [f"/subscriptions/{uid(1)}"], "permissions": [{k[0].lower() + k[1:]: role[k]
                    for k in ("Actions", "NotActions", "DataActions", "NotDataActions")}]}]
            elif args[:3] == ["role", "assignment", "list"]:
                data = assignments
            elif args[:3] == ["role", "assignment", "create"]:
                get = lambda key: args[args.index(key) + 1]
                assignments.append({"scope": get("--scope"), "principalId": get("--assignee-object-id"),
                                    "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/" + get("--role")})
                data = {}
            else:
                raise AssertionError(args)
            return subprocess.CompletedProcess(command, 0, json.dumps(data), "")

        with TemporaryDirectory() as directory:
            adapter = WorkloadRbacAdapter("test", config, tenant, admin_client_id=uid(3), admin_object_id=uid(4),
                provisioner_client_id=uid(5), plan_client_id=uid(6), apply_client_id=uid(7),
                provisioner_object_id=uid(8), plan_object_id=uid(9), apply_object_id=uid(10),
                azure_config_dir=directory, template=template, invoke=invoke)
            self.assertEqual(adapter.pending(inventory), [])
            self.assertEqual(adapter.reconcile(inventory)["assigned"], [inventory[0]["scope"]])
            self.assertEqual(len(assignments), 2)
            adapter.reconcile(inventory)
            self.assertEqual(len(assignments), 2)
            invalid = [dict(inventory[0], name="rg-state")]
            before = len(calls)
            with self.assertRaises(ValueError): adapter.reconcile(invalid)
            self.assertEqual(len(calls), before)
            denied[0] = True
            with self.assertRaises(subprocess.CalledProcessError): adapter.reconcile(inventory)


if __name__ == "__main__":
    unittest.main()
