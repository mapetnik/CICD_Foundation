import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from resolve_workload_scopes import pending_plan_mappings, resolve


class WorkloadScopesTest(unittest.TestCase):
    def test_regional_and_conditional_groups_and_backend_exclusion(self):
        tenant = {"tenant": {"naming_standards": {"prefixes": {
            "resource_group": "rg", "avd": "avd", "w365": "w365"},
            "region_short_codes": {"westeurope": "weu", "northeurope": "neu"}}}}
        config = {"global": {"environment": "test", "company_code": "example",
                             "subscription_id": "11111111-1111-1111-1111-111111111111",
                             "location": "westeurope", "state_backend": {"resource_group_name": "rg-state"}},
                  "network": {"hubs": {"westeurope": {"hub": {"enabled": True}}},
                              "security_groups": {"northeurope": {"nsg": {"enabled": True}}}},
                  "avd": {"hostpools": {"northeurope": {"pool": {"enabled": True}}}},
                  "w365": {"provisioning_policies": {"westeurope": {"p": {
                      "enabled": True, "storage": {"enabled": True}}}}},
                  "platform_ops": {"enabled": True, "logging": {"enabled": True},
                                   "github_vmss_runners": {"enabled": True}},
                  "compute_gallery": {"enabled": True, "name": "gallery",
                                      "resource_group": "gallery-rg", "location": "westeurope"}}
        result = resolve("test", config, tenant)
        services = next(group for group in result if group["name"] == "rg-example-test-weu-services")
        mapping = pending_plan_mappings("test", result, [services["scope"]], "rg-state")
        self.assertEqual(mapping["services"]["expected"], {"azurerm_resource_group.platform[0]": services["name"]})
        names = {group["name"] for group in result}
        self.assertEqual(names, {"rg-example-network-test-weu-001", "rg-example-network-test-neu-001",
                                 "rg-example-avd-test-neu-001", "rg-example-w365-test-weu-001",
                                 "rg-example-test-weu-platform-ops", "rg-example-test-weu-github-runners",
                                 "rg-example-test-weu-services",
                                 "gallery-rg"})
        config["global"]["state_backend"]["resource_group_name"] = "GALLERY-RG"
        with self.assertRaisesRegex(ValueError, "overlaps"):
            resolve("test", config, tenant)

        config["global"]["state_backend"]["resource_group_name"] = "rg-state"
        config["platform_ops"] = {"enabled": True, "ai": {"enabled": True}}
        groups = {item["name"] for item in resolve("test", config, tenant)}
        self.assertIn("rg-example-test-weu-services", groups)
        self.assertNotIn("rg-example-test-weu-platform-ops", groups)


if __name__ == "__main__":
    unittest.main()
