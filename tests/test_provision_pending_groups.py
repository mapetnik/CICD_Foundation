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
            exists = False
            delegated = False

            def verify_authorization(self, evidence):
                self_test.assertIs(evidence, True)

            def pending(self, inventory):
                events.append("pending")
                return [] if self.exists else [inventory[0]["scope"]]

            def reconcile(self, inventory):
                events.append("admin-reconcile")
                if not self.delegated:
                    raise ValueError("Missing scoped delegation")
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
        admin = Admin()
        admin.delegated = True
        result = provision("test", config, tenant, admin=admin, terraform=terraform)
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

        # Protected TEST Greenfield: no write attempt until authorized bootstrap.
        terraform.unsafe = False
        admin.delegated = False
        kwargs = dict(admin=admin, terraform=terraform, authorization_evidence=True,
                      defer_new_group_rbac=True)
        for forbidden_scope in ("prod", "tenant"):
            with self.assertRaisesRegex(ValueError, "protected TEST"):
                provision(forbidden_scope, config, tenant, **kwargs)
        with self.assertRaisesRegex(ValueError, "creation is incomplete"):
            provision("test", config, tenant, **kwargs)
        self.assertNotIn("admin-reconcile", events)

        original_apply = terraform.apply
        def create_group(*args, **kw):
            original_apply(*args, **kw)
            admin.exists = True
        terraform.apply = create_group
        events.clear()
        report = provision("test", config, tenant, **kwargs)
        self.assertEqual(report, {"status": "authorization-required", "pending_rbac": [group["scope"]]})
        self.assertEqual(events.count("apply"), 1)
        self.assertNotIn("admin-reconcile", events)
        events.clear()
        with self.assertRaisesRegex(ValueError, "Missing scoped delegation"):
            provision("test", config, tenant, **kwargs)
        self.assertNotIn("apply", events)
        admin.delegated = True
        report = provision("test", config, tenant, **kwargs)
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["assigned"], [group["scope"]])
        self.assertNotIn("apply", events)


if __name__ == "__main__":
    unittest.main()
