from pathlib import Path
import runpy
import sys
import unittest

from scripts.environment_config import load_config


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
VALID = runpy.run_path(str(ROOT / "scripts/validate-cloud-pc-steering.py"))
ONE = "00000000-0000-0000-0000-000000000001"
TWO = "00000000-0000-0000-0000-000000000002"


class CloudPcSteeringTest(unittest.TestCase):
    def test_templates_have_both_personas_and_are_dormant(self):
        for scope in ("test", "prod"):
            config = load_config(ROOT / f"environments/{scope}/07-w365")["w365"]
            VALID["validate"](config, {})
            for kind in VALID["KINDS"]:
                self.assertEqual(set(config[kind]), {"westeurope", "northeurope"})
                for policies in config[kind].values():
                    self.assertEqual({policy["persona"] for policy in policies.values()}, VALID["PERSONAS"])
                    self.assertTrue(all(policy["enabled"] is False for policy in policies.values()))

    def test_distinct_groups_with_same_transitive_member_are_rejected(self):
        def policy(persona, group):
            return {"enabled": True, "persona": persona, "assignment_group_ids": [group]}
        entries = [
            ("test", "provisioning_policies", "westeurope", "policy-standard", policy("standard", ONE)),
            ("test", "provisioning_policies", "westeurope", "policy-privileged", policy("privileged", TWO)),
        ]
        VALID["check_assignments"](entries, lambda group: {group})
        with self.assertRaisesRegex(ValueError, "Overlapping Cloud PC assignments"):
            VALID["check_assignments"](entries, lambda _: {"same-user"})

    def test_same_persona_can_receive_both_policy_kinds(self):
        policy = {"enabled": True, "persona": "standard", "assignment_group_ids": [ONE]}
        entries = [("test", kind, "westeurope", kind, policy) for kind in VALID["KINDS"]]
        VALID["check_assignments"](entries, lambda group: {group})
        excluded = policy | {"exclusion_group_ids": [TWO]}
        with self.assertRaisesRegex(ValueError, "Excluded members"):
            VALID["check_assignments"]([("test", "provisioning_policies", "westeurope", "policy", excluded)],
                                       lambda _: {"same-user"})

    def test_host_flags_and_restore_frequencies_are_enforced(self):
        config = load_config(ROOT / "environments/test/07-w365")["w365"]
        for flag in VALID["HARDENING"]:
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "Host configuration requires"):
                VALID["validate_host"](config["host_configuration"] | {flag: False})
        config["user_settings_policies"]["westeurope"]["usersetting-standard"]["restore_point_frequency_hours"] = 7
        with self.assertRaisesRegex(ValueError, "Invalid restore interval"):
            VALID["validate"](config, {})
