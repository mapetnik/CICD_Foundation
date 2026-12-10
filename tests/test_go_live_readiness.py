import contextlib
from io import StringIO
import json
import shutil
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_go_live_readiness as readiness


class GoLiveReadinessTest(unittest.TestCase):
    def test_tenant_domains_are_validated_independently(self):
        root = Path(self.root)
        for domain in ("identity", "security", "endpoint"):
            directory = root / "scopes/tenant" / domain
            directory.mkdir(parents=True)
            enabled = domain != "security"
            value = {"stacks": {domain: {"enabled": enabled, "stack": domain}}}
            if domain == "security":
                value["stacks"][domain]["break_glass_accounts"] = ["__TENANT_BREAK_GLASS_PRIMARY_UPN__"]
            (directory / f"{domain}.yaml").write_text(json.dumps(value), encoding="ascii")
        (root / "values").mkdir(exist_ok=True)
        (root / "values/tenant.yaml").write_text(
            "schema_version: 1\nscope: tenant\nvalues:\n  __TENANT_ID__: '00000000-0000-0000-0000-000000000001'\n",
            encoding="ascii")
        output = StringIO()
        with contextlib.redirect_stdout(output):
            result = readiness.main(["--scope", "tenant", "--stage", "00"], root=root)
        report = output.getvalue()
        self.assertEqual(result, 1)
        self.assertIn("Stage 00 identity", report)
        self.assertIn("Stage 00 security", report)

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.config = {
            "global": {"environment": "test", "location": "westeurope",
                       "subscription_id": "00000000-0000-0000-0000-000000000001"},
            "network": {"hubs": {"hub": {"enabled": True, "vnet_id": "__TEST_NETWORK_ID__"}}},
            "platform_ops": {"enabled": False, "ai": {"deployments": {
                "gpt-4o-mini": {"enabled": False, "model_version": "2024-07-18",
                               "sku_name": "GlobalStandard", "capacity": 10},
            }}},
            "compute_gallery": {},
            "compute_vms": {},
        }
        self.calls = []

    def invoke(self, *args, scope="test"):
        path = self.root / "scopes" / scope
        path.mkdir(parents=True, exist_ok=True)
        (self.root / "scopes" / "global.yaml").write_text("{}\n", encoding="ascii")
        shutil.copyfile(Path(__file__).resolve().parents[1] / "scopes/registry.yml", self.root / "scopes/registry.yml")
        (path / "env.yaml").write_text(json.dumps({"global": self.config["global"]}), encoding="ascii")
        for domain, keys in {
            "network": ("network",), "platform": ("platform_ops",),
            "services": ("compute_gallery", "compute_vms"), "avd": (), "w365": (),
        }.items():
            directory = path / domain
            directory.mkdir(exist_ok=True)
            fragment = {key: self.config[key] for key in keys if key in self.config}
            (directory / f"{domain}.yaml").write_text(json.dumps(fragment), encoding="ascii")
        (path / "platform/budgets.yaml").write_text("{}\n", encoding="ascii")
        output = StringIO()
        with contextlib.redirect_stdout(output):
            result = readiness.main(["--scope", scope, *args], root=self.root)
        return result, output.getvalue()

    def fake_azure(self, *args):
        self.calls.append(args)
        if args[:2] == ("provider", "show"):
            return {"registrationState": "Registered"}
        if args[:2] == ("vm", "list-skus"):
            return [{
                "name": args[args.index("--size") + 1], "locations": ["westeurope"],
                "locationInfo": [{"location": "westeurope", "zones": ["1", "2"]}],
                "capabilities": [{"name": "HyperVGenerations", "value": "V1, V2"},
                                 {"name": "EncryptionAtHostSupported", "value": "True"}],
                "restrictions": [],
            }]
        if args[:3] == ("cognitiveservices", "account", "show"):
            return {"location": "westeurope", "kind": "OpenAI"}
        if args[:3] == ("cognitiveservices", "account", "list-models"):
            return [{"name": "gpt-4o-mini", "version": "2024-07-18",
                     "skus": [{"name": "GlobalStandard"}]}]
        if args[:3] == ("cognitiveservices", "usage", "list"):
            return [{"name": {"value": "OpenAI.GlobalStandard.gpt-4o-mini"},
                     "limit": 30, "currentValue": 20}]
        raise AssertionError(f"Unexpected command {args}")

    def live(self, azure):
        self.config["platform_ops"]["enabled"] = True
        self.config["platform_ops"]["ai"]["enabled"] = True
        self.config["platform_ops"]["ai"]["deployments"]["gpt-4o-mini"]["enabled"] = True
        self.config["compute_vms"] = {"default": {
            "small": {"enabled": True, "hub_ref": "westeurope.hub-1",
                      "vm_size": "Standard_B2s", "zone": "1"},
            "general": {"enabled": True, "hub_ref": "westeurope.hub-1",
                        "vm_size": "Standard_D2s_v5", "zone": "2"},
        }}
        with patch.object(readiness.shutil, "which", return_value="az"), \
             patch.object(readiness, "azure_cli", return_value=azure), \
             patch.dict(readiness.os.environ, {"AI_RESOURCE_GROUP": "rg-test", "AI_ACCOUNT": "openai-test"}):
            return self.invoke("--stage", "03", "--live-azure")

    def test_default_stage_scan_is_offline_and_filters_other_stages(self):
        with patch.object(readiness, "azure_cli") as azure:
            code, report = self.invoke("--stage", "03")
        azure.assert_not_called()
        self.assertEqual(code, 0)
        self.assertNotIn("__TEST_NETWORK_ID__", report)
        self.assertIn("[WARN] Azure checks were skipped", report)

    def test_active_controls_inherit_through_nested_lists_and_disabled_blocks(self):
        self.config["network"]["hubs"]["hub"].update({
            "rules": [{"target": "id/__TEST_TARGET__"}, {"enabled": False, "target": "__TEST_IGNORED__"}],
        })
        code, report = self.invoke("--stage", "02")
        self.assertEqual(code, 1)
        self.assertIn("network.hubs.hub.rules.0.target contains __TEST_TARGET__", report)
        self.assertIn("__TEST_NETWORK_ID__", report)
        self.assertNotIn("__TEST_IGNORED__", report)

    def test_wrong_stage_for_scope_exits_with_usage_status(self):
        with contextlib.redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            readiness.main(["--scope", "tenant", "--stage", "03"], root=self.root)
        self.assertEqual(error.exception.code, 2)

    def test_stage_three_live_reads_required_endpoints(self):
        code, report = self.live(self.fake_azure)
        self.assertEqual(code, 0, report)
        self.assertIn("[PASS] Provider Microsoft.Compute", report)
        self.assertIn("[PASS] VM Standard_B2s", report)
        self.assertIn("[PASS] VM Standard_D2s_v5", report)
        self.assertIn("[PASS] OpenAI catalog", report)
        self.assertIn("[PASS] OpenAI quota", report)
        self.assertTrue(any(args[:3] == ("cognitiveservices", "account", "list-models") for args in self.calls))

    def test_live_failure_reports_registration_restriction_and_quota(self):
        def azure(*args):
            response = self.fake_azure(*args)
            if args[:2] == ("provider", "show"):
                return {"registrationState": "Registering"}
            if args[:2] == ("vm", "list-skus"):
                response[0]["restrictions"] = [{"type": "Location"}]
            if args[:3] == ("cognitiveservices", "usage", "list"):
                response[0]["currentValue"] = 21
            return response

        code, report = self.live(azure)
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] Provider Microsoft.Compute", report)
        self.assertIn("[FAIL] VM Standard_B2s", report)
        self.assertIn("[FAIL] OpenAI quota gpt-4o-mini", report)

    def test_zone_restriction_blocks_domain_controller(self):
        row = self.fake_azure("vm", "list-skus", "--size", "Standard_B2s")[0]
        row["restrictions"] = [{"type": "Zone", "restrictionInfo": {"zones": ["1"]}}]
        self.assertFalse(readiness.supports_vm([row], "Standard_B2s", "westeurope", "1"))
        self.assertTrue(readiness.supports_vm([row], "Standard_B2s", "westeurope", "2"))

    def test_live_stage_skips_disabled_vm_and_openai_workloads(self):
        def azure(*args):
            if args[:2] == ("provider", "show"):
                return {"registrationState": "Registered"}
            raise AssertionError(f"Dormant workload queried Azure: {args}")

        with patch.object(readiness.shutil, "which", return_value="az"), \
             patch.object(readiness, "azure_cli", return_value=azure):
            code, report = self.invoke("--stage", "03", "--live-azure")
        self.assertEqual(code, 0, report)
        self.assertIn("No enabled VM workload", report)
        self.assertIn("no enabled model deployments", report)

    def test_provider_prerequisites_follow_enabled_domains(self):
        self.assertEqual(readiness.provider_names(self.config, ("03", "04", "05")), set())
        self.config["platform_ops"]["enabled"] = True
        self.config["avd"] = {"hostpools": {"westeurope": {
            "pool": {"enabled": True}}}}
        self.config["w365"] = {"provisioning_policies": {"westeurope": {
            "policy": {"enabled": True}}}}
        self.assertIn("Microsoft.Compute", readiness.provider_names(self.config, ("03", "04")))
        self.assertIn("Microsoft.DesktopVirtualization", readiness.provider_names(self.config, ("04",)))
        self.assertEqual(readiness.provider_names(self.config, ("05",)), set())
