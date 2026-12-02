from pathlib import Path
import runpy
import sys
import unittest

import yaml

from scripts.environment_config import load_config


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
CHECKS = runpy.run_path(str(ROOT / "scripts/validate-environment-templates.py"))


class EnvironmentTemplatesTest(unittest.TestCase):
    def test_environment_placeholders_and_caf_codes(self):
        for path in (ROOT / "environments").rglob("*.yaml"):
            CHECKS["audit_placeholders"](yaml.safe_load(path.read_text(encoding="utf-8")))
        for doc in ({"vm_size": "__TEST_VM_SIZE__"}, {"subnet_region_short_codes": {"westeurope": "__TEST_WE__"}},
                    {"tenant_id": "__bad__"}, {"tenant_id": "__TENANT_ID"}):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                CHECKS["audit_placeholders"](doc)

    def test_avd_and_gallery_templates_are_complete_and_dormant(self):
        for scope in ("test", "prod"):
            env = ROOT / "environments" / scope
            avd = load_config(env / "04-avd")["avd"]
            for pools in avd["hostpools"].values():
                pool = pools["pool-finance"]
                self.assertIsInstance(pool["custom_rdp_properties"], str)
                self.assertEqual(pool["session_hosts"]["vm_size"], "Standard_B2s")
                self.assertEqual(pool["fslogix"]["quota_gb"], 100)
                for key in ("session_hosts", "fslogix", "scaling_plan"):
                    self.assertIs(pool[key]["enabled"], False)
                self.assertEqual(pool["scaling_plan"]["schedules"][0]["name"], "workdays-standard")
            document = load_config(env / "03-platform/shared-images")
            gallery = document["compute_gallery"]
            self.assertEqual(gallery.get("replication_storage_sku", "Standard_LRS"), "Standard_LRS")
            self.assertIs(gallery["enabled"], False)
            self.assertTrue(all(not version["enabled"] for image in (document.get("image_definitions") or gallery["images"]).values()
                                for version in image["versions"].values()))

    def test_enterprise_ai_caf_subnet_and_zero_trust_defaults(self):
        for scope in ("test", "prod"):
            env = ROOT / "environments" / scope
            platform = load_config(env)["platform_ops"]
            network = load_config(env / "02-network")["network"]
            ai = platform["ai"]
            CHECKS["validate_enterprise_ai"](platform, network, "westeurope")
            self.assertFalse(ai["enabled"])
            self.assertFalse(ai["search_enabled"])
            self.assertEqual(ai["private_endpoint_subnet_ref"], f"spoke-1.we-{scope}-snet-endpoints")
            self.assertEqual(set(ai["deployments"]), {"gpt-4o-mini", "text-embedding-3-large"})
            self.assertTrue(all(not model["enabled"] for model in ai["deployments"].values()))
            for setting in ("public_network_access_enabled", "local_auth_enabled",
                            "search_public_network_access_enabled", "search_local_auth_enabled"):
                with self.subTest(scope=scope, setting=setting), self.assertRaisesRegex(ValueError, "private access"):
                    CHECKS["validate_enterprise_ai"](platform | {"ai": ai | {setting: True}}, network, "westeurope")

    def test_test_runner_refs_resolve_to_caf_subnets(self):
        env = ROOT / "environments/test"
        platform = load_config(env)["platform_ops"]
        network = load_config(env / "02-network")["network"]
        runners = platform["github_vmss_runners"]["network"]
        for name in ("runner_subnet_ref", "functions_subnet_ref", "private_endpoint_subnet_ref"):
            kind, region, spoke, subnet = runners[name].split(".")
            self.assertEqual((kind, region, spoke), ("spokes", "westeurope", "spoke-1"))
            self.assertTrue(subnet.startswith("we-test-snet-"))
            self.assertIn(subnet, network[kind][region][spoke]["subnets"])

    def test_cloud_join_needs_no_ad_and_hybrid_requires_matching_vault_and_anc(self):
        CHECKS["validate_join"]({"join_type": "entra_id"}, {}, active=True)
        with self.assertRaisesRegex(ValueError, "enabled tenant"):
            CHECKS["validate_join"]({"join_type": "hybrid_ad"}, {}, active=True)
        guid = "00000000-0000-0000-0000-000000000001"
        identity = {
            "enabled": True, "mode": "entra_connect_sync", "kerberos_cloud_trust_enabled": True,
            "ad_domain_name": "fixture.test", "default_ou_path": "OU=Hosts,DC=fixture,DC=test",
            "domain_join_user": "join@fixture.test",
            "domain_join_vault_id": f"/subscriptions/{guid}/resourceGroups/fixture/providers/Microsoft.KeyVault/vaults/fixture-vault",
            "domain_join_secret_uri": "https://fixture-vault.vault.azure.net/secrets/join/" + "a" * 32,
        }
        CHECKS["validate_join"]({"join_type": "hybrid_ad"}, identity, active=True)
        CHECKS["validate_join"]({"join_type": "hybrid_ad", "external_network_connection_id": guid},
                                identity, active=True, w365=True)
        with self.assertRaisesRegex(ValueError, "Azure Network Connection"):
            CHECKS["validate_join"]({"join_type": "hybrid_ad"}, identity, active=True, w365=True)
        with self.assertRaisesRegex(ValueError, "matching versioned"):
            CHECKS["validate_identity"](identity | {"domain_join_secret_uri": identity["domain_join_secret_uri"].replace("fixture-vault", "other-vault")})
