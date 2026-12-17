import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
BASH = os.environ.get("BASH")
if not BASH or not Path(BASH).exists():
    BASH = shutil.which("bash")
if BASH and Path(BASH).name.lower() == "bash.exe" and "system32" in BASH.lower():
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if git_bash.exists():
        BASH = str(git_bash)


class DomainMatrixTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "scripts").mkdir()
        (self.root / "scopes").mkdir()
        shutil.copy(ROOT / "scripts/environment_config.py", self.root / "scripts")
        shutil.copy(ROOT / "scripts/deployment_contract.py", self.root / "scripts")
        shutil.copy(ROOT / "scripts/scope_values.py", self.root / "scripts")
        shutil.copy(ROOT / "scripts/resolve_deploy_targets.py", self.root / "scripts")
        shutil.copy(ROOT / "scripts" / "domain-matrix.sh", self.root / "scripts")
        shutil.copy(ROOT / "scripts" / "resolve-matrices.py", self.root / "scripts")
        shutil.copy(ROOT / "scopes/registry.yml", self.root / "scopes")
        (self.root / "scopes/global.yaml").write_text(
            "tenant: {naming_standards: {region_short_codes: {westeurope: we, northeurope: ne, uksouth: uks}}}\n",
            encoding="utf-8",
        )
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
        folder = self.root / "scopes" / environment
        folder.mkdir(exist_ok=True)
        config = self.config if config is None else config
        (folder / "env.yaml").write_text(yaml.safe_dump({"global": config.get("global", {"environment": environment})}), encoding="utf-8")
        for section, location in {
            "network": "network/hubs/we/hub-01/vnet.yaml",
            "platform-ops": "platform/governance-guardrails.yaml",
            "avd": "avd/we/hp-01/hostpools.yaml",
            "w365": "w365/provisioning/we/policy-01.yaml",
            "compute_gallery": "services/shared-images/definitions/compute-gallery.yaml",
        }.items():
            target = folder / location
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                yaml.safe_dump({section.replace("-", "_"): config.get(section, {"enabled": False})}), encoding="utf-8"
            )

    def matrix(self, *args):
        output = subprocess.check_output(
            [BASH or "bash", str(self.root / "scripts" / "domain-matrix.sh"), *args],
            cwd=self.root, env=dict(os.environ, PYTHON=sys.executable), text=True,
        )
        result = json.loads(output)
        return {
            tier: [(item["env"], item["domain"]) for item in entries]
            for tier, entries in result.items()
        }

    def test_profile_inheritance_and_explicit_selection(self):
        path = self.root / "scopes/registry.yml"
        registry = yaml.safe_load(path.read_text(encoding="ascii"))
        registry["default_deployment_profile"] = "standard"
        registry["tenant_deployment_profile"] = "enterprise"
        registry["scopes"]["test"]["deployment_profile"] = "free"
        path.write_text(yaml.safe_dump(registry), encoding="ascii")
        command = [sys.executable, str(self.root / "scripts/deployment_contract.py"), "deployment-selection"]
        selected = json.loads(subprocess.check_output(command + ["all", "auto"], cwd=self.root, text=True))
        self.assertEqual(selected["test"], {"profile": "free", "domains": ["network", "platform", "services"]})
        self.assertEqual(set(selected["tenant"]["domains"]), {"identity", "security", "endpoint"})
        self.assertEqual(selected["prod"]["profile"], "standard")
        explicit = json.loads(subprocess.check_output(command + ["test", "enterprise", "avd"], cwd=self.root, text=True))
        self.assertEqual(explicit["test"]["domains"], ["avd"])
        rejected = subprocess.run(command + ["test", "auto", "avd"], cwd=self.root, capture_output=True)
        self.assertNotEqual(rejected.returncode, 0)
        registry["scopes"]["test"]["deployment_profile"] = "invalid"
        path.write_text(yaml.safe_dump(registry), encoding="ascii")
        rejected = subprocess.run(command + ["test", "auto"], cwd=self.root, capture_output=True)
        self.assertNotEqual(rejected.returncode, 0)

    def test_manual_profile_does_not_hide_changed_state_roots(self):
        path = self.root / "scopes/registry.yml"
        registry = yaml.safe_load(path.read_text(encoding="ascii"))
        registry["scopes"]["prod"]["deployment_profile"] = "free"
        path.write_text(yaml.safe_dump(registry), encoding="ascii")
        self.commit("manual selection profile")
        base = self.git("rev-parse", "HEAD")
        self.config["avd"]["hostpools"]["westeurope"]["pool"]["enabled"] = False
        self.write_config()
        self.commit("disable AVD")
        self.assertEqual(self.matrix("--base", base), {"tier1": [], "tier2": [("prod", "avd")]})

    def test_disabling_last_instance_still_selects_its_domain(self):
        self.config["avd"]["hostpools"]["westeurope"]["pool"]["enabled"] = False
        self.write_config()
        self.commit("disable")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "avd")]
        })

    def test_changed_disabled_desktop_domain_is_not_selected(self):
        path = self.root / "scopes/prod/avd/we/hp-01/hostpools.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["avd"]["hostpools"]["westeurope"]["pool"]["enabled"] = False
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        self.commit("already disabled")
        disabled_base = self.git("rev-parse", "HEAD")
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["avd"]["hostpools"]["westeurope"]["pool"]["friendly_name"] = "Disabled fixture"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        self.commit("metadata only")
        self.assertEqual(self.matrix("--base", disabled_base), {
            "tier1": [], "tier2": []
        })

    def test_changed_module_and_global_changes(self):
        module = self.root / "modules" / "network" / "network" / "net-hub-boundary"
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

    def test_shared_module_routes_to_consuming_root(self):
        stack = self.root / "stacks/platform"
        stack.mkdir(parents=True)
        (stack / "main.tf.json").write_text(
            '{"module":{"shared":{"source":"../../modules/common/shared"}}}', encoding="utf-8")
        module = self.root / "modules/common/shared"
        module.mkdir(parents=True)
        (module / "main.tf.json").write_text("{}", encoding="utf-8")
        self.commit("add shared module")
        base = self.git("rev-parse", "HEAD")
        (module / "main.tf.json").write_text('{"locals":{"test":true}}', encoding="utf-8")
        self.commit("change shared module")
        self.assertEqual(self.matrix("--base", base), {
            "tier1": [("test", "platform"), ("prod", "platform")], "tier2": []
        })

    def test_manual_domain_selection(self):
        self.assertEqual(self.matrix("--domain", "w365", "--environment", "test"), {
            "tier1": [("test", "network")], "tier2": [("test", "w365")]
        })
        self.assertEqual(self.matrix("--domain", "all", "--environment", "prod"), {
            "tier1": [("prod", "network"), ("prod", "platform")],
            "tier2": [("prod", "services"), ("prod", "avd"), ("prod", "w365")]
        })

    def test_removed_instance_and_w365_change_select_only_their_domains(self):
        del self.config["avd"]["hostpools"]["westeurope"]["pool"]
        self.write_config()
        self.commit("remove last pool")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "avd")]
        })
        self.config["w365"] = {"provisioning_policies": {"westeurope": {"policy-standard": {"enabled": True}}}}
        self.write_config()
        self.commit("enable policy")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("prod", "avd"), ("prod", "w365")]
        })

    def test_test_environment_change_is_isolated(self):
        test_config = self.root / "scopes" / "test" / "w365/provisioning/we/policy-01.yaml"
        data = yaml.safe_load(test_config.read_text(encoding="utf-8"))
        data["w365"] = {"provisioning_policies": {"eastus": {"policy": {"enabled": True}}}}
        test_config.write_text(yaml.safe_dump(data), encoding="utf-8")
        self.commit("enable test policy")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": [("test", "w365")]
        })

    def test_network_file_selects_only_network(self):
        self.config["network"]["hubs"]["westeurope"] = {"hub": {"enabled": True}}
        self.write_config()
        self.commit("enable a hub")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [("prod", "network")], "tier2": []
        })

    def test_new_region_hub_and_spoke_are_discovered(self):
        for kind, name, value in (
            ("hubs", "hub-extra", {"enabled": True, "address_space": ["10.80.0.0/23"], "subnets": {}}),
            ("spokes", "spoke-extra", {"enabled": True, "hub_ref": "hub-extra", "address_space": ["10.81.0.0/24"], "subnets": {}}),
        ):
            path = self.root / "scopes" / "prod" / "network" / kind / "uks" / name / "vnet.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump({"network": {kind: {"uksouth": {name: value}}}}), encoding="utf-8")
        self.commit("add region")
        output = subprocess.check_output(
            [sys.executable, str(self.root / "scripts/environment_config.py"), "--git-ref", "HEAD", "scopes/prod/network"],
            cwd=self.root, text=True,
        )
        network = json.loads(output)["network"]
        self.assertTrue(network["hubs"]["uksouth"]["hub-extra"]["enabled"])
        self.assertEqual(network["spokes"]["uksouth"]["spoke-extra"]["hub_ref"], "hub-extra")
        self.assertEqual(self.matrix("--base", self.base), {"tier1": [("prod", "network")], "tier2": []})
        terraform = os.environ.get("NETWORK_INTEGRATION_TERRAFORM")
        if not terraform:
            return
        document = yaml.safe_load((ROOT / "tests/fixtures/domains.yaml").read_text(encoding="utf-8"))
        document["network"] = network
        stack = ROOT / "stacks/network"
        with tempfile.TemporaryDirectory(dir=stack, prefix="network-test-") as temporary:
            test_dir = Path(temporary)
            (test_dir / "discovery.tftest.hcl").write_text(
                'mock_provider "azurerm" {}\n'
                'mock_provider "azurerm" { alias = "central_dns" }\n'
                'run "discovery" {\n  command = plan\n  variables {\n    environment = "prod"\n'
                f'    resolved_scope_json = {json.dumps(json.dumps(document))}\n'
                '  }\n  assert {\n'
                '    condition = contains(keys(module.hubs), "uksouth.hub-extra") && '
                'contains(keys(module.spokes), "uksouth.spoke-extra") && '
                'contains(keys(azurerm_virtual_network_peering.spoke_to_hub), "uksouth.spoke-extra")\n'
                '    error_message = "Resolved YAML must create the hub, spoke and peering."\n'
                '  }\n}\n', encoding="utf-8",
            )
            result = subprocess.run(
                [terraform, "test", f"-test-directory={test_dir.name}"],
                cwd=stack, text=True, capture_output=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_multiple_runner_files_select_network_and_services(self):
        for region, name in (("we", "runner-01"), ("ne", "runner-02")):
            path = self.root / "scopes" / "test" / "services" / "runners" / region / name / "runner.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("platform_ops:\n  github_vmss_runners:\n    enabled: true\n", encoding="utf-8")
        self.commit("enable runners")
        matrix = self.matrix("--enabled")
        self.assertIn(("test", "network"), matrix["tier1"])
        self.assertIn(("test", "services"), matrix["tier2"])

    def test_compute_instances_route_by_region_from_yaml(self):
        scope = self.root / "scopes/prod"
        (scope / "env.yaml").write_text("global: {environment: prod, location: westeurope}\n", encoding="utf-8")
        (scope / "platform/platform.yaml").write_text("platform_ops: {}\n", encoding="utf-8")
        (scope / "platform/budgets.yaml").write_text("platform_ops: {subscription_budget: {enabled: false}}\n", encoding="utf-8")
        for region, directory, name in (("westeurope", "we", "dc-01"), ("uksouth", "uks", "dc-02")):
            path = scope / "services/compute" / directory / f"{name}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump({"compute_vms": {"domain_controllers": {
                name: {"enabled": True, "spoke_ref": f"{region}.spoke-1"}}}}), encoding="utf-8")
        self.commit("add regional compute")
        self.assertIn(("prod", "services"), self.matrix("--base", self.base)["tier2"])
        for region, name in (("westeurope", "dc-01"), ("uksouth", "dc-02")):
            output = subprocess.check_output(
                [sys.executable, str(self.root / "scripts/resolve_deploy_targets.py"), "--scope", "prod",
                 "--stack", "services", "--region", region, "--component", name],
                cwd=self.root, text=True,
            )
            self.assertEqual(output.strip(), f'-target=module.virtual_machines["{name}"]')

    def test_ai_instances_resolve_independently(self):
        scope = self.root / "scopes/prod"
        (scope / "env.yaml").write_text(
            "global: {environment: prod, location: westeurope}\n", encoding="utf-8")
        (scope / "platform/platform.yaml").write_text(
            "platform_ops: {enabled: true}\n", encoding="utf-8")
        (scope / "platform/budgets.yaml").write_text(
            "platform_ops: {subscription_budget: {enabled: false}}\n", encoding="utf-8")
        ai = scope / "services/ai-services/ai.yaml"
        ai.parent.mkdir(parents=True, exist_ok=True)
        ai.write_text(yaml.safe_dump({"platform_ops": {"ai": {"enabled": True}}}), encoding="utf-8")
        for kind in ("openai", "search"):
            instance = ai.parent / "we" / f"{kind}-01" / f"{kind}.yaml"
            instance.parent.mkdir(parents=True, exist_ok=True)
            instance.write_text(yaml.safe_dump({"platform_ops": {"ai": {"instances": {
                f"we/{kind}-01": {"kind": kind}
            }}}}), encoding="utf-8")
        for kind in ("openai", "search"):
            output = subprocess.check_output(
                [sys.executable, str(self.root / "scripts/resolve_deploy_targets.py"), "--scope", "prod",
                 "--stack", "services", "--region", "westeurope", "--component", f"{kind}-01"],
                cwd=self.root, text=True,
            )
            self.assertEqual(output.strip(), f'-target=module.ai["we/{kind}-01"]')

    def test_intune_template_instances_resolve_independently(self):
        tenant = self.root / "scopes/tenant"
        tenant.mkdir()
        (tenant / "env.yaml").write_text("global: {environment: tenant}\n", encoding="utf-8")
        path = self.root / "scopes/tenant/endpoint/security.yaml"
        path.parent.mkdir(parents=True)
        path.write_text(yaml.safe_dump({"stacks": {"endpoint": {
            "enabled": True,
            "enabled_templates": [],
            "template_instances": {
                "compliance-primary": {"template": "compliance-w11"},
                "compliance-secondary": {"template": "compliance-w11"},
            },
        }}}), encoding="utf-8")
        output = subprocess.check_output(
            [sys.executable, str(self.root / "scripts/resolve_deploy_targets.py"), "--scope", "tenant",
             "--stack", "endpoint", "--component", "compliance-secondary"],
            cwd=self.root, text=True,
        )
        self.assertIn('module.intune[0].msgraph_resource.intune_config["compliance-secondary"]', output)
        self.assertNotIn("compliance-primary", output)

    def test_platform_file_is_isolated(self):
        self.config["platform-ops"] = {"enabled": True}
        self.write_config()
        self.commit("enable platform operations")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [("prod", "platform")], "tier2": []
        })

    def test_target_resolver_change_reselects_all_domains(self):
        target = self.root / "scripts/resolve_deploy_targets.py"
        target.write_text(target.read_text(encoding="utf-8") + "\n# resolver contract change\n",
                          encoding="utf-8")
        self.commit("resolver contract")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [("test", "network"), ("test", "platform"),
                      ("prod", "network"), ("prod", "platform")],
            "tier2": [("test", "services"), ("test", "avd"), ("test", "w365"),
                      ("prod", "services"), ("prod", "avd"), ("prod", "w365")],
        })


    def test_tenant_naming_change_routes_only_enabled_subscription_domains(self):
        folder = self.root / "scopes" / "tenant"
        folder.mkdir()
        (folder / "00-global.yaml").write_text("tenant: {}\n", encoding="utf-8")
        self.commit("tenant global configuration")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [], "tier2": []
        })

    def test_enabled_matrix_includes_shared_images_without_a_host_pool(self):
        test = self.root / "scopes" / "test" / "services/shared-images/definitions/compute-gallery.yaml"
        test.write_text("compute_gallery: {enabled: true}\n", encoding="utf-8")
        self.commit("enable shared gallery")
        self.assertEqual(self.matrix("--base", self.base), {
            "tier1": [("test", "platform")], "tier2": [("test", "services"), ("test", "avd")]
        })
        self.assertEqual(self.matrix("--enabled"), {
            "tier1": [("test", "platform")], "tier2": [("prod", "avd")]
        })

    def test_budget_changes_route_platform_ops_through_enable_and_disable(self):
        budgets = {"enabled": True}
        self.config["global"]["platform_management"] = {"budgets": budgets}
        self.write_config()
        self.commit("enable subscription budget")
        self.assertIn(("prod", "platform"), self.matrix("--enabled")["tier1"])
        enabled_revision = self.git("rev-parse", "HEAD")
        budgets["enabled"] = False
        self.write_config()
        self.commit("disable subscription budget")
        self.assertEqual(self.matrix("--base", enabled_revision), {
            "tier1": [("prod", "platform")], "tier2": [("prod", "avd")]
        })
