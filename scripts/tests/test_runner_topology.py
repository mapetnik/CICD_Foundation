import copy
import json
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PLATFORM = "11111111-1111-1111-1111-111111111111"
CONNECTIVITY = "22222222-2222-2222-2222-222222222222"


class RunnerTopologyTest(unittest.TestCase):
    def setUp(self):
        self.config = {
            "global": {
                "subscription_id": PLATFORM, "location": "westeurope",
                "tags": {"cost_center": "ci", "owner": "platform"},
                "contacts": {"budget_alert_emails": ["ci@example.org"]},
            },
            "network": {
                "connectivity": {"subscription_id": CONNECTIVITY},
                "private_dns_zones": {"runner": {"resource_group_name": "rg-dns", "subscription_ref": "platform"}},
                "external_runner_spokes": {"spokes.westeurope.workload": {
                    "resource_group_name": "rg-workload", "name": "vnet-workload",
                    "subnets": ["runner", "functions", "endpoints"],
                }},
            },
            "platform_ops": {
                "subscription_budget": {"enabled": True},
                "github_vmss_runners": {
                    "enabled": True, "image_key": "runner",
                    "monitoring": {"vm_sku_hourly_eur": 0.2442},
                    "network": {
                        "private_dns_zone_ref": "runner",
                        "runner_subnet_ref": "spokes.westeurope.workload.runner",
                        "functions_subnet_ref": "spokes.westeurope.workload.functions",
                        "private_endpoint_subnet_ref": "spokes.westeurope.workload.endpoints",
                    },
                },
            },
            "compute_gallery": {"images": {"runner": {
                "definition_id": f"/subscriptions/{PLATFORM}/resourceGroups/images/providers/Microsoft.Compute/galleries/ci/images/runner",
            }}},
        }

    def resolve(self, config):
        config = copy.deepcopy(config)
        runners = config["platform_ops"]["github_vmss_runners"]
        if "enabled" in runners:
            config["platform_ops"]["github_vmss_runners"] = {"we/runner-01": runners}
        return subprocess.run(
            ["jq", "-se", "-f", str(ROOT / "scripts/runner-topology.jq")],
            input=json.dumps(config), capture_output=True, text=True, check=False,
        )

    def test_two_enabled_pools_are_validated_independently(self):
        runner = self.config["platform_ops"]["github_vmss_runners"]
        self.config["platform_ops"]["github_vmss_runners"] = {
            "we/runner-01": copy.deepcopy(runner), "ne/runner-02": copy.deepcopy(runner),
        }
        result = self.resolve(self.config)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual({pool["instance"] for pool in report["pools"]}, {"we/runner-01", "ne/runner-02"})
        self.config["platform_ops"]["github_vmss_runners"]["ne/runner-02"]["monitoring"]["vm_sku_hourly_eur"] = 0
        self.assertNotEqual(self.resolve(self.config).returncode, 0)

    def test_same_and_cross_subscription_references(self):
        for subscription_ref, expected in (("platform", PLATFORM), ("connectivity", CONNECTIVITY)):
            with self.subTest(subscription_ref=subscription_ref):
                self.config["network"]["private_dns_zones"]["runner"]["subscription_ref"] = subscription_ref
                self.config["compute_gallery"]["images"]["runner"]["definition_id"] = (
                    f"/subscriptions/{expected}/resourceGroups/images/providers/Microsoft.Compute/galleries/ci/images/runner"
                )
                result = self.resolve(self.config)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)["pools"][0]
                self.assertEqual(report["platform_subscription"], PLATFORM)
                self.assertEqual(report["dns_subscription"], expected)
                self.assertEqual(report["gallery_subscription"], expected)
                self.assertEqual(
                    [requirement["role"] for requirement in report["rbac_requirements"]],
                    [] if subscription_ref == "platform" else ["Private DNS Zone Contributor", "Reader"],
                )

    def test_missing_budget_invalid_mailbox_tags_and_subscription_block_activation(self):
        for field in ("budget", "disabled", "mailbox", "tag", "subscription"):
            with self.subTest(field=field):
                config = copy.deepcopy(self.config)
                budget = config["platform_ops"]["subscription_budget"]
                if field == "budget":
                    del config["platform_ops"]["subscription_budget"]
                elif field == "disabled":
                    budget["enabled"] = False
                elif field == "mailbox":
                    config["global"]["contacts"]["budget_alert_emails"] = ["not-an-address"]
                elif field == "tag":
                    config["global"]["tags"]["owner"] = "__TEST_OWNER_EMAIL__"
                else:
                    config["global"]["subscription_id"] = ""
                self.assertNotEqual(self.resolve(config).returncode, 0)
