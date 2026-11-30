from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from provision_pending_groups import provision
from resolve_workload_scopes import resolve


class ProvisionPendingGroupsTest(unittest.TestCase):
    def test_mocked_sequence_and_reject_unrelated_change(self):
        subscription = "11111111-1111-1111-1111-111111111111"
        config = {"global": {"environment": "test", "company_code": "example", "subscription_id": subscription,
                             "location": "westeurope", "state_backend": {"resource_group_name": "rg-state",
                             "storage_account_name": "statetest", "container_name": "tfstate"}},
                  "network": {"hubs": {"westeurope": {"hub": {"enabled": True}}}}}
        tenant = {"tenant": {"naming_standards": {"prefixes": {"resource_group": "rg", "avd": "avd", "w365": "w365"},
                             "region_short_codes": {"westeurope": "weu"}}}}
        group = resolve("test", config, tenant)[0]
        events = []

        class Admin:
            def pending(self, inventory):
                events.append("pending")
                return [inventory[0]["scope"]]

            def reconcile(self, inventory):
                events.append("admin-reconcile")
                return {"pending": [], "assigned": [item["scope"] for item in inventory]}

        class Terraform:
            unsafe = False
            def require_controls(self, scope, root, backend):
                events.append("controls")
                self_test.assertEqual(backend["key"], "greenfield/test/network.tfstate")

            def snapshot(self, scope, root, backend, scope_config):
                events.append("snapshot")
                return {"state": {"backend": backend, "lineage": "lineage", "serial": 1,
                                   "content_sha256": "hash", "etag": "etag"}, "dependencies": {}}

            def plan(self, scope, root, backend, expected, *, lock):
                self_test.assertTrue(lock)
                events.append("plan")
                return "saved-plan", self.show(scope, root, "saved-plan")

            def show(self, scope, root, saved):
                events.append("show")
                change = {"address": group["terraform_address"], "mode": "managed", "type": "azurerm_resource_group",
                          "change": {"actions": ["delete"] if self.unsafe else ["create"], "before": None,
                                     "after": {"name": group["name"]}}}
                return {"resource_changes": [change]}

            def apply(self, scope, root, backend, saved, *, lock):
                self_test.assertTrue(lock)
                self_test.assertEqual(saved, "saved-plan")
                events.append("apply")

        self_test = self
        terraform = Terraform()
        result = provision("test", config, tenant, admin=Admin(), terraform=terraform)
        self.assertEqual(result["pending"], [])
        self.assertLess(events.index("plan"), events.index("apply"))
        self.assertLess(events.index("apply"), events.index("admin-reconcile"))
        self.assertEqual(events.count("controls"), 2)
        events.clear()
        terraform.unsafe = True
        with self.assertRaises(ValueError):
            provision("test", config, tenant, admin=Admin(), terraform=terraform)
        self.assertNotIn("apply", events)
        self.assertNotIn("admin-reconcile", events)


if __name__ == "__main__":
    unittest.main()
