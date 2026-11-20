import runpy
import tempfile
import unittest
from pathlib import Path

import yaml


resolve = runpy.run_path(str(Path(__file__).resolve().parents[1] / "resolve-matrices.py"))["resolve"]


class ResolveMatricesTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.write("stacks/06-service/main.tf", "")
        self.write("stacks/06-service/network.tf", 'module "wrapper" { source = "../../modules/wrapper" }')
        self.write("modules/wrapper/network.tf.json", '{"module":{"network":{"source":"../network"}}}')
        self.write("modules/network/main.tf", "")
        self.write("modules/unused/main.tf", "")
        self.write("stacks/07-worker/main.tf", '# module "network" { source = "../../modules/network" }')
        for environment, enabled in (("test", True), ("prod", False)):
            self.write(f"environments/{environment}.yaml", yaml.safe_dump({
                "global": {"environment": environment},
                "stacks": {
                    "service": {"stack": "06-service", "enabled": enabled},
                    "service_addon": {"stack": "06-service", "enabled": enabled},
                    "worker": {"stack": "07-worker", "enabled": True},
                },
            }))

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def select(self, files):
        return resolve(self.root, files, ["test", "prod"])

    def pairs(self, result):
        return [(p["stack"], p["environment"]) for p in result["plans"]]

    def test_module_change_selects_only_real_transitive_consumers(self):
        result = self.select({"modules/network/README.md"})
        self.assertEqual(result["modules"], ["modules/network"])
        self.assertEqual(result["stacks"], ["stacks/06-service"])
        self.assertEqual(self.pairs(result), [("stacks/06-service", "test")])
        self.assertEqual(result["prod"], [])

    def test_unused_module_does_not_trigger_deployments(self):
        result = self.select({"modules/unused/main.tf"})
        self.assertEqual(result["modules"], ["modules/unused"])
        self.assertEqual(result["stacks"], [])
        self.assertEqual(result["plans"], [])

    def test_yaml_change_is_scoped_and_deduplicates_stack_entries(self):
        self.assertEqual(self.pairs(self.select({"environments/test.yaml"})), [
            ("stacks/06-service", "test"), ("stacks/07-worker", "test"),
        ])
        self.assertEqual(self.pairs(self.select({"environments/prod.yaml"})), [
            ("stacks/07-worker", "prod"),
        ])

    def test_all_enabled_and_direct_stack_changes(self):
        self.assertEqual(self.pairs(self.select(None)), [
            ("stacks/06-service", "test"), ("stacks/07-worker", "test"), ("stacks/07-worker", "prod"),
        ])
        self.assertEqual(self.pairs(self.select({"stacks/07-worker/main.tf"})), [
            ("stacks/07-worker", "test"), ("stacks/07-worker", "prod"),
        ])

    def test_invalid_registration_fails_instead_of_skipping(self):
        self.write("environments/prod.yaml", """
global: {environment: prod}
stacks:
  missing: {stack: 08-missing, enabled: true}
""")
        with self.assertRaisesRegex(ValueError, "must name an existing stack"):
            self.select({"environments/prod.yaml"})

    def test_only_yaml_booleans_are_accepted(self):
        self.write("environments/prod.yaml", """
global: {environment: prod}
stacks:
  worker: {stack: 07-worker, enabled: yes}
""")
        with self.assertRaisesRegex(ValueError, "must be a boolean"):
            self.select({"environments/prod.yaml"})
