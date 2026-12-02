import runpy
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

resolve = runpy.run_path(str(Path(__file__).resolve().parents[1] / "resolve-matrices.py"))["resolve"]
GLOBAL = "environments/tenant/00-global.yaml"
IDENTITY = "environments/tenant/00-tenant/01-rbac-groups.yaml"
INTUNE = "environments/tenant/01-intune/01-security-baselines-26h2.yaml"


class ResolveMatricesTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.write("stacks/00-tenant/main.tf", 'module "wrapper" { source = "../../modules/core/wrapper" }')
        self.write("stacks/01-intune/main.tf", '# module "network" { source = "../../modules/02-network/network" }')
        self.write("modules/core/wrapper/network.tf.json", '{"module":{"network":{"source":"../../02-network/network"}}}')
        self.write("modules/02-network/network/main.tf", "")
        self.write("modules/core/unused/main.tf", "")
        self.write(GLOBAL, "global: {environment: tenant}\n")
        self.stack(IDENTITY, "tenant_identity_sec", "00-tenant", True)
        self.stack(INTUNE, "tenant_intune_mgmt", "01-intune", True)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def stack(self, path, key, name, enabled):
        self.write(path, yaml.safe_dump({"stacks": {key: {"stack": name, "enabled": enabled}}}))

    def select(self, files):
        return resolve(self.root, files, ["tenant"])

    def test_intune_fragment_is_isolated(self):
        self.assertEqual(self.select({INTUNE})["stacks"], ["stacks/01-intune"])

    def test_identity_fragment_is_isolated(self):
        self.assertEqual(len(self.select({IDENTITY})["plans"]), 1)
        self.assertEqual(self.select({IDENTITY})["stacks"], ["stacks/00-tenant"])

    def test_tenant_global_selects_both_enabled_stacks(self):
        self.assertEqual(len(self.select({GLOBAL})["plans"]), 2)

    def test_enabled_enumeration_skips_disabled_stacks(self):
        self.stack(INTUNE, "tenant_intune_mgmt", "01-intune", False)
        self.assertEqual([p["stack"] for p in self.select(None)["plans"]], ["stacks/00-tenant"])

    def test_transitive_module_changes(self):
        result = self.select({"modules/02-network/network/main.tf"})
        self.assertEqual(result["stacks"], ["stacks/00-tenant"])
        self.assertEqual(result["modules"], ["modules/02-network/network"])

    def test_unused_module_changes(self):
        self.assertEqual(self.select({"modules/core/unused/main.tf"})["plans"], [])

    def test_rejects_missing_root(self):
        self.stack(INTUNE, "tenant_intune_mgmt", "08-missing", True)
        with self.assertRaisesRegex(ValueError, "must name an existing stack"):
            self.select({INTUNE})

    def test_rejects_yaml_11_boolean(self):
        self.write(INTUNE, "stacks: {tenant_intune_mgmt: {stack: 01-intune, enabled: yes}}")
        with self.assertRaisesRegex(ValueError, "must be a boolean"):
            self.select({INTUNE})

    def test_subscription_domains_are_owned_by_domain_matrix(self):
        self.write("environments/prod/00-global.yaml", "global: {environment: prod}\n")
        self.assertEqual(resolve(self.root, None, ["prod"])["plans"], [])
