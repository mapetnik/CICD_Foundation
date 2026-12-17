import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from assign_workload_rbac import reconcile
from pending_group_plan import validate
from resolve_workload_scopes import resolve, pending_plan_mappings

SUB = "11111111-1111-1111-1111-111111111111"
PLAN = "22222222-2222-2222-2222-222222222222"
APPLY = "33333333-3333-3333-3333-333333333333"


class PendingMappingTest(unittest.TestCase):
    def test_pending_inventory_maps_to_canonical_root_and_validator(self):
        tenant = {"tenant": {"naming_standards": {"prefixes": {"resource_group": "rg", "avd": "avd", "w365": "w365"},
                  "region_short_codes": {"westeurope": "weu"}}}}
        config = {"global": {"environment": "test", "company_code": "example", "subscription_id": SUB,
                             "location": "westeurope", "state_backend": {"resource_group_name": "rg-state"}},
                  "network": {"hubs": {"westeurope": {"hub": {"enabled": True}}}}}
        groups = resolve("test", config, tenant)
        report = reconcile(SUB, "rg-state", groups, PLAN, APPLY, "unused", lambda args: False, scope="test")
        mapping = pending_plan_mappings("test", groups, report["pending"], "rg-state")
        result = mapping["network"]
        self.assertEqual(result["backend_binding"], {"storage_scope": "test", "key": "greenfield/test/network.tfstate"})
        address = 'azurerm_resource_group.network["westeurope"]'
        self.assertEqual(result["expected"], {address: "rg-example-network-test-weu-001"})
        plan = {"resource_changes": [{"address": address, "mode": "managed", "type": "azurerm_resource_group",
                 "change": {"actions": ["create"], "before": None, "after": {"name": groups[0]["name"]}}}]}
        self.assertTrue(validate(plan, result["expected"]))
        bad = copy.deepcopy(groups)
        bad[0]["backend_binding"]["key"] = "wrong.tfstate"
        with self.assertRaisesRegex(ValueError, "binding"):
            pending_plan_mappings("test", bad, report["pending"], "rg-state")
        bad = copy.deepcopy(groups)
        bad[0]["terraform_address"] = 'azurerm_resource_group.unknown[0]'
        with self.assertRaisesRegex(ValueError, "address"):
            pending_plan_mappings("test", bad, report["pending"], "rg-state")


if __name__ == "__main__":
    unittest.main()
