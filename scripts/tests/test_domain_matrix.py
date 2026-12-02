import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


class DomainMatrixTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "scripts").mkdir()
        (self.root / "environments").mkdir()
        shutil.copy(ROOT / "scripts/environment_config.py", self.root / "scripts")
        shutil.copy(ROOT / "scripts/deployment_contract.py", self.root / "scripts")
        shutil.copy(ROOT / "scripts" / "domain-matrix.sh", self.root / "scripts")
        shutil.copy(ROOT / "environments/registry.yml", self.root / "environments")
        self.config = {
            "global": {"environment": "prod"},
            "network": {"hubs": {}},
            "avd": {"hostpools": {"westeurope": {"pool": {"enabled": True}}}},
            "w365": {},
        }
        self.write_config()
        self.write_config("test", {"global": {"environment": "test"}, "avd": {}, "network": {}, "w365": {}})
        self.git("init", "-q")
        self.commit("base")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.root, text=True,
        ).strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", f"{message}\n\nCo-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>")

    def write_config(self, environment="prod", config=None):
        folder = self.root / "environments" / environment
        folder.mkdir(exist_ok=True)
        config = self.config if config is None else config
        for section, location in {
            "global": "00-global.yaml",
            "network": "02-network/hubs/we/00-vnet.yaml",
            "platform-ops": "03-platform/02-governance-guardrails.yaml",
            "avd": "04-avd/01-hostpools.yaml",
            "w365": "05-w365/00-provisioning-policies.yaml",
            "compute_gallery": "03-platform/shared-images/00-compute-gallery.yaml",
        }.items():
            target = folder / location
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                yaml.safe_dump({section.replace("-", "_"): config.get(section, {"enabled": False})}), encoding="utf-8"
            )

    def matrix(self, *args):
        output = subprocess.check_output(
            [os.environ.get("BASH", "bash"), str(self.root / "scripts" / "domain-matrix.sh"), *args],
            cwd=self.root, text=True,
        )
        result = json.loads(output)
        return {
            tier: [(item["env"], item["domain"]) for item in entries]
            for tier, entries in result.items()
        }

    def test_disabling_last_instance_still_selects_its_domain(self):
        self.config["avd"]["hostpools"]["westeurope"]["pool"]["enabled"] = False
        self.write_config()
        self.commit("disable")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "avd")]
        })

    def test_changed_module_and_global_changes(self):
        module = self.root / "modules" / "02-network" / "network" / "net-hub-boundary"
        module.mkdir(parents=True)
        (module / "main.tf").write_text("", encoding="utf-8")
        self.commit("network module")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [("test", "network"), ("prod", "network")], "tier2": []
        })
        self.config["global"]["location"] = "eastus"
        self.write_config()
        self.commit("global")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [("test", "network"), ("prod", "network")],
            "tier2": [("prod", "avd")],
        })

    def test_manual_domain_selection(self):
        self.assertEqual(self.matrix("--domain", "w365", "--environment", "test"), {
            "tier1": [("test", "network")], "tier2": [("test", "w365")]
        })
        self.assertEqual(self.matrix("--domain", "all", "--environment", "prod"), {
            "tier1": [("prod", "network")], "tier2": [("prod", "platform-ops"), ("prod", "avd"), ("prod", "w365")]
        })

    def test_removed_instance_and_w365_change_select_only_their_domains(self):
        del self.config["avd"]["hostpools"]["westeurope"]["pool"]
        self.write_config()
        self.commit("remove last pool")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "avd")]
        })
        self.config["w365"] = {"westeurope": {"policy-standard": {"enabled": True}}}
        self.write_config()
        self.commit("enable policy")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "avd"), ("prod", "w365")]
        })

    def test_test_environment_change_is_isolated(self):
        test_config = self.root / "environments" / "test" / "05-w365/00-provisioning-policies.yaml"
        data = yaml.safe_load(test_config.read_text(encoding="utf-8"))
        data["w365"] = {"eastus": {"policy": {"enabled": True}}}
        test_config.write_text(yaml.safe_dump(data), encoding="utf-8")
        self.commit("enable test policy")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("test", "w365")]
        })

    def test_configuration_only_alias_selects_its_registered_environment(self):
        registry_path = self.root / "environments/registry.yml"
        registry = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
        qa = dict(registry["environments"]["test"])
        qa.update(
            state_prefix="greenfield/qa",
            configuration_scope="test",
            values_scope="test",
            identity_prefix="gh-oidc-cicd-foundation-qa",
            github_plan_environment="qa",
            github_apply_environment="qa",
            github_rg_provisioner_environment="qa-rg-provisioner",
        )
        registry["environments"]["qa"] = qa
        registry_path.write_text(yaml.safe_dump(registry), encoding="utf-8")
        self.commit("register configuration-only qa")
        base = self.git("rev-parse", "HEAD")
        target = self.root / "environments/test/05-w365/00-provisioning-policies.yaml"
        document = yaml.safe_load(target.read_text(encoding="utf-8"))
        document["w365"] = {"policies": {"enabled": True}}
        target.write_text(yaml.safe_dump(document), encoding="utf-8")
        self.commit("enable qa-visible policy")
        self.assertEqual(self.matrix("--base", base), {
            "tier1": [], "tier2": [("qa", "w365"), ("test", "w365")]
        })

    def test_network_file_selects_only_network(self):
        self.config["network"]["hubs"]["westeurope"] = {"hub": {"enabled": True}}
        self.write_config()
        self.commit("enable a hub")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [("prod", "network")], "tier2": []
        })

    def test_platform_file_is_isolated(self):
        self.config["platform-ops"] = {"enabled": True}
        self.write_config()
        self.commit("enable platform operations")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "platform-ops")]
        })


    def test_tenant_naming_change_routes_only_enabled_subscription_domains(self):
        folder = self.root / "environments" / "tenant"
        folder.mkdir()
        (folder / "00-global.yaml").write_text("tenant: {}\n", encoding="utf-8")
        self.commit("tenant global configuration")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "avd")]
        })

    def test_enabled_matrix_includes_shared_images_without_a_host_pool(self):
        test = self.root / "environments" / "test" / "03-platform/shared-images/00-compute-gallery.yaml"
        test.write_text("compute_gallery: {enabled: true}\n", encoding="utf-8")
        self.commit("enable shared gallery")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("test", "platform-ops")]
        })
        self.assertEqual(self.matrix("--enabled"), {
            "tier1": [], "tier2": [("test", "platform-ops"), ("prod", "avd")]
        })

    def test_budget_changes_route_platform_ops_through_enable_and_disable(self):
        budgets = {"enabled": True}
        self.config["global"]["platform_management"] = {"budgets": budgets}
        self.write_config()
        self.commit("enable subscription budget")
        self.assertIn(("prod", "platform-ops"), self.matrix("--enabled")["tier2"])
        enabled_revision = self.git("rev-parse", "HEAD")
        budgets["enabled"] = False
        self.write_config()
        self.commit("disable subscription budget")
        self.assertIn(("prod", "platform-ops"), self.matrix("--base", enabled_revision)["tier2"])
