import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from provision_pending_groups import run_live


def uid(n): return f"00000000-0000-0000-0000-{n:012d}"


class ProvisionCliTest(unittest.TestCase):
    def test_loads_scope_and_validates_provisioner_before_coordinator(self):
        config = {"global": {"environment": "test", "tenant_id": uid(1), "subscription_id": uid(2),
                              "state_backend": {"resource_group_name": "rg-state"}}}
        tenant = {"global": {"environment": "tenant"}}
        loaded = []
        module = types.ModuleType("scope_values")
        module.ROOT = ROOT
        module.security_gate = lambda root: loaded.append("gate")
        def load_scope(root, scope, require_values, *, test_preparation=False):
            self.assertEqual(test_preparation, scope == "tenant")
            loaded.append(scope)
            return config if scope == "test" else tenant
        module.load_scope_domains = load_scope
        env = {"GITHUB_REF": "refs/heads/main", "GITHUB_REF_PROTECTED": "true", "GITHUB_RUN_ATTEMPT": "1",
               "GITHUB_ENVIRONMENT": "test-rg-provisioner", "GITHUB_REPOSITORY_ID": "42", "GITHUB_SHA": "a" * 40,
               "ARM_CLIENT_ID": uid(3), "ARM_CLIENT_ID_RG_PROVISIONER": uid(3), "RG_PROVISIONER_OBJECT_ID": uid(4),
               "RBAC_ADMIN_CLIENT_ID": uid(5), "RBAC_ADMIN_OBJECT_ID": uid(6), "PLAN_CLIENT_ID": uid(7),
               "PLAN_OBJECT_ID": uid(8), "APPLY_CLIENT_ID": uid(9), "APPLY_OBJECT_ID": uid(10),
               "ARM_TENANT_ID": uid(1), "ARM_SUBSCRIPTION_ID": uid(2), "RBAC_ADMIN_AZURE_CONFIG_DIR": str(ROOT),
               "STATE_INTEGRITY_APPROVALS": "{}", "RG_PROVISIONER_EVIDENCE_FILE": "evidence"}
        account = {"environmentName": "AzureCloud", "user": {"type": "servicePrincipal", "name": uid(3)},
                   "id": uid(2), "tenantId": uid(1)}
        def invoke(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, json.dumps({"id": uid(4)} if args[1:4] == ["ad", "sp", "show"] else account), "")
        with patch.dict(sys.modules, {"scope_values": module}), patch("provision_pending_groups.resolve", return_value=[]), patch("provision_pending_groups.TerraformGroupAdapter"), patch("provision_pending_groups.provision", return_value={"pending_rbac": []}) as execute:
            self.assertEqual(run_live("test", env=env, root=ROOT, invoke=invoke), {"pending_rbac": []})
            self.assertEqual(loaded, ["gate", "test", "tenant"])
            self.assertEqual(execute.call_args.args[:3], ("test", config, tenant))
            self.assertIs(execute.call_args.kwargs["defer_new_group_rbac"], True)
            account["user"]["name"] = uid(7)
            with self.assertRaisesRegex(ValueError, "identity"):
                run_live("test", env=env, root=ROOT, invoke=invoke)
            self.assertEqual(execute.call_count, 1)


if __name__ == "__main__": unittest.main()
