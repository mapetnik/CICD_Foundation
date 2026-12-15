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
    def test_pim_requires_authorization_and_rejects_conflicts(self):
        base = {
            "enabled": True,
            "license_verified": True,
            "authorization_verified": True,
            "controlled_principal_ids": [],
            "controlled_group_ids": [],
        }
        guid = "00000000-0000-0000-0000-000000000001"
        group = base | {
            "assignments": {
                "eligible": {
                    "assignment_kind": "eligible",
                    "assignment_type": "member",
                    "group_id": guid,
                    "principal_id": guid,
                }
            },
            "policies": {},
        }
        CHECKS["validate_pim_block"](group, "identity.pim_for_groups", group=True)
        with self.assertRaisesRegex(ValueError, "verified licensing"):
            CHECKS["validate_pim_block"](group | {"license_verified": False}, "identity.pim_for_groups", group=True)
        duplicate = group | {"assignments": {**group["assignments"], "duplicate": dict(group["assignments"]["eligible"])}}
        with self.assertRaisesRegex(ValueError, "duplicate assignment"):
            CHECKS["validate_pim_block"](duplicate, "identity.pim_for_groups", group=True)
        conflicting = base | {
            "assignments": {},
            "policies": {
                "one": {"group_id": guid, "role_id": "member"},
                "two": {"group_id": guid.upper(), "role_id": "member"},
            },
        }
        with self.assertRaisesRegex(ValueError, "conflicting role management"):
            CHECKS["validate_pim_block"](conflicting, "identity.pim_for_groups", group=True)
        controlled_approver = base | {
            "controlled_group_ids": [guid],
            "assignments": {},
            "policies": {
                "one": {
                    "group_id": "00000000-0000-0000-0000-000000000002",
                    "role_id": "member",
                    "activation": {
                        "require_approval": True,
                        "approvers": [{"object_id": guid}],
                    },
                }
            },
        }
        with self.assertRaisesRegex(ValueError, "controlled principal or group"):
            CHECKS["validate_pim_block"](controlled_approver, "identity.pim_for_groups", group=True)
        valid_directory = base | {
            "active_assignments": {
                "admin": {
                    "role_definition_id": guid,
                    "principal_id": guid,
                    "duration": "PT8H",
                }
            },
            "policies": {},
            "eligible_assignments": {},
        }
        CHECKS["validate_pim_block"](valid_directory, "security.pim", directory=True)
        with self.assertRaisesRegex(ValueError, "exactly one duration"):
            CHECKS["validate_pim_block"](
                valid_directory | {
                    "active_assignments": {
                        "admin": {
                            "role_definition_id": guid,
                            "principal_id": guid,
                        }
                    }
                },
                "security.pim",
                directory=True,
            )

    def test_environment_placeholders_and_caf_codes(self):
        for path in (ROOT / "scopes").rglob("*.yaml"):
            CHECKS["audit_placeholders"](yaml.safe_load(path.read_text(encoding="utf-8")))
        for doc in ({"vm_size": "__TEST_VM_SIZE__"}, {"subnet_region_short_codes": {"westeurope": "__TEST_WE__"}},
                    {"tenant_id": "__bad__"}, {"tenant_id": "__TENANT_ID"}):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                CHECKS["audit_placeholders"](doc)

    def test_avd_and_gallery_templates_are_complete_and_dormant(self):
        for scope in ("test", "prod"):
            env = ROOT / "scopes" / scope
            avd = load_config(env / "avd")["avd"]
            for pools in avd["hostpools"].values():
                pool = pools["pool-finance"]
                self.assertIsInstance(pool["custom_rdp_properties"], str)
                self.assertEqual(pool["session_hosts"]["vm_size"], "Standard_B2s")
                self.assertEqual(pool["fslogix"]["quota_gb"], 100)
                for key in ("session_hosts", "fslogix", "scaling_plan"):
                    self.assertIs(pool[key]["enabled"], False)
                self.assertEqual(pool["scaling_plan"]["schedules"][0]["name"], "workdays-standard")
            document = load_config(env / "services/shared-images")
            gallery = document["compute_gallery"]
            self.assertIs(gallery["enabled"], False)
            self.assertEqual(gallery["sharing"], "private")
            self.assertTrue(all(not version["enabled"] for image in document["image_definitions"].values()
                                for version in image["versions"].values()))

    def test_enterprise_ai_caf_subnet_and_zero_trust_defaults(self):
        for scope in ("test", "prod"):
            env = ROOT / "scopes" / scope
            platform = load_config(env)["platform_ops"]
            network = load_config(env / "network")["network"]
            ai = platform["ai"]
            CHECKS["validate_enterprise_ai"](platform, network, "westeurope")
            self.assertFalse(ai["enabled"])
            self.assertEqual(ai["private_endpoint_subnet_ref"], f"spoke-1.we-{scope}-snet-endpoints")
            openai = ai["instances"][f"we/openai-01"]
            search = ai["instances"][f"we/search-01"]
            self.assertEqual(openai["kind"], "openai")
            self.assertTrue(search["search_enabled"])
            self.assertEqual(set(openai["deployments"]), {"gpt-4o-mini", "text-embedding-3-large"})
            self.assertTrue(all(not model["enabled"] for model in openai["deployments"].values()))
            for setting in ("public_network_access_enabled", "local_auth_enabled",
                            "search_public_network_access_enabled", "search_local_auth_enabled"):
                with self.subTest(scope=scope, setting=setting), self.assertRaisesRegex(ValueError, "private access"):
                    CHECKS["validate_enterprise_ai"](platform | {"ai": ai | {setting: True}}, network, "westeurope")

    def test_enterprise_ai_instance_region_uses_configured_subnet_code(self):
        platform = {
            "enabled": True,
            "logging": {"enabled": False},
            "ai": {
                "enabled": True,
                "public_network_access_enabled": False,
                "local_auth_enabled": False,
                "instances": {"ne/openai-02": {
                    "kind": "openai",
                    "openai_private_endpoint_subnet_ref": "spoke-2.ne-test-snet-endpoints",
                    "rbac_assignments": {"role": "Cognitive Services OpenAI User", "principal_ids": []},
                }},
            },
        }
        network = {"spokes": {"northeurope": {"spoke-2": {
            "enabled": True, "subnets": {"ne-test-snet-endpoints": {}}
        }}}}
        CHECKS["validate_enterprise_ai"](
            platform, network, "westeurope", {"westeurope": "we", "northeurope": "ne"}
        )

    def test_test_runner_refs_resolve_to_caf_subnets(self):
        env = ROOT / "scopes/test"
        platform = load_config(env)["platform_ops"]
        network = load_config(env / "network")["network"]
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
