import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BASH = os.environ.get("BASH", "bash")


class RunnerRoutingTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "scripts").mkdir()
        for name in ("environment_config.py", "scope_values.py", "deployment_contract.py", "resolve-domain-runners.sh", "verify-live-readiness.sh"):
            shutil.copy(ROOT / "scripts" / name, self.root / "scripts")
        shutil.copytree(ROOT / "scopes", self.root / "scopes")
        for scope in ("test", "prod"):
            (self.root / "scopes" / scope / "services/runners/we/runner-01").mkdir(parents=True, exist_ok=True)

    def config(self, scope, enabled, suspended):
        (self.root / "scopes" / scope / "services/runners/we/runner-01/runner.yaml").write_text(
            "platform_ops:\n  github_vmss_runners:\n"
            f"    enabled: {str(enabled).lower()}\n"
            f"    suspend_compute: {str(suspended).lower()}\n"
            f"    image_version: __{scope.upper()}_RUNNER_IMAGE_VERSION__\n",
            encoding="utf-8",
        )

    def test_resolver_uses_private_group_only_for_active_configuration(self):
        self.config("test", True, False)
        self.config("prod", True, True)
        result = subprocess.run(
            [BASH, "-c", 'yq() { python scripts/environment_config.py "$3"; }; export -f yq; bash "$1"',
             "runner-test", str(self.root / "scripts/resolve-domain-runners.sh")],
            cwd=self.root, text=True, capture_output=True, check=True,
        )
        self.assertEqual(json.loads(result.stdout), {
            "tenant": "ubuntu-latest",
            "prod": {"we/runner-01": "ubuntu-latest"},
            "test": {"we/runner-01": {"group": "cicd-foundation-test", "labels": ["self-hosted", "linux", "azure-private", "pool-we-runner-01"]}},
        })

    def test_resolver_discovers_multiple_regions_and_runners(self):
        self.config("test", True, False)
        self.config("prod", False, False)
        old = self.root / "scopes/test/services/runners/we/runner-01/runner.yaml"
        new = self.root / "scopes/test/services/runners/ne/runner-02/runner.yaml"
        new.parent.mkdir(parents=True)
        old.rename(new)
        old.parent.rmdir()
        old.parent.parent.rmdir()
        command = [BASH, "-c", 'yq() { python scripts/environment_config.py "$3"; }; export -f yq; bash "$1"',
                   "runner-test", str(self.root / "scripts/resolve-domain-runners.sh")]
        result = subprocess.run(command, cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["test"]["ne/runner-02"]["labels"][-1], "pool-ne-runner-02")
        old.parent.mkdir(parents=True)
        shutil.copyfile(new, old)
        result = subprocess.run(command, cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(json.loads(result.stdout)["test"]), {"ne/runner-02", "we/runner-01"})

    def test_target_region_selects_only_matching_private_pool(self):
        self.config("test", True, False)
        old = self.root / "scopes/test/services/runners/we/runner-01/runner.yaml"
        new = self.root / "scopes/test/services/runners/ne/runner-02/runner.yaml"
        new.parent.mkdir(parents=True)
        shutil.copyfile(old, new)
        command = [BASH, str(self.root / "scripts/resolve-domain-runners.sh"), "--target", "test", "avd"]
        result = subprocess.run(command + ["westeurope"], cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["labels"][-1], "pool-we-runner-01")
        result = subprocess.run(command + ["germanywestcentral"], cwd=self.root, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)

    def test_request_batch_resolves_each_domain_without_private_fallback(self):
        self.config("test", True, False)
        self.config("prod", True, True)
        command = [BASH, str(self.root / "scripts/resolve-domain-runners.sh"), "--requests", "westeurope"]
        rows = [{"env": "test", "domain": "network"}, {"environment": "test", "stack_name": "avd"}]
        result = subprocess.run(command, cwd=self.root, input=json.dumps(rows),
                                text=True, capture_output=True, check=True)
        targets = json.loads(result.stdout)
        self.assertEqual(targets["test/network"]["runner_target"], "ubuntu-latest")
        self.assertEqual(targets["test/avd"]["runner_target"]["labels"][-1], "pool-we-runner-01")
        for invalid in (rows + rows, [{"env": "prod", "domain": "avd"}],
                        [{"env": "test", "domain": "unknown"}]):
            result = subprocess.run(command, cwd=self.root, input=json.dumps(invalid),
                                    text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
    def test_readiness_checks_runner_placeholders_only_when_enabled(self):
        (self.root / "scopes/tenant").mkdir(exist_ok=True)
        shutil.rmtree(self.root / "scopes/test/network")
        shutil.rmtree(self.root / "scopes/test/services/shared-images")
        command = """
az() { echo '{"azure-cli":"2.30.0"}'; }
terraform() { echo '{"terraform_version":"1.9.5"}'; }
python() { printf '%s\\n' "$READINESS_DOCUMENT"; }
source ./scripts/verify-live-readiness.sh test
"""
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                self.config("test", enabled, False)
                document = {"platform_ops": {"github_vmss_runners": {"we/runner-01": {
                    "enabled": enabled, "image_version": "__TEST_RUNNER_IMAGE_VERSION__"}}}}
                result = subprocess.run([BASH, "-c", command], cwd=self.root, text=True, capture_output=True,
                                        env={**os.environ, "READINESS_DOCUMENT": json.dumps(document)})
                self.assertEqual(result.returncode, int(enabled), result.stderr)
                self.assertEqual("__TEST_RUNNER_IMAGE_VERSION__" in result.stderr, enabled)

    def test_enabled_runner_requires_budget_cost_tags_and_cross_subscription_dns_roles(self):
        shutil.rmtree(self.root / "scopes/test/network")
        shutil.rmtree(self.root / "scopes/test/services/shared-images")
        (self.root / "scopes/tenant").mkdir(exist_ok=True)
        (self.root / "scopes/tenant/env.yaml").write_text("tenant: {}\n", encoding="ascii")
        (self.root / "scopes/global.yaml").write_text("global: {}\n")
        subscription = "11111111-1111-1111-1111-111111111111"
        dns_subscription = "22222222-2222-2222-2222-222222222222"
        global_path = self.root / "scopes/test/env.yaml"
        settings_path = self.root / "scopes/test/services/runners/we/runner-01/runner.yaml"
        global_config = {"global": {
            "environment": "test",
            "subscription_id": subscription,
            "tags": {"cost_center": "ci", "owner": "platform"},
            "platform_management": {"budgets": {"enabled": True}},
            "contacts": {"budget_alert_emails": ["costs@example.org"]},
        }}
        zones = {service: f"/subscriptions/{dns_subscription}/resourceGroups/dns/providers/Microsoft.Network/privateDnsZones/{zone}"
                 for service, zone in {
                     "blob": "privatelink.blob.core.windows.net", "queue": "privatelink.queue.core.windows.net",
                     "table": "privatelink.table.core.windows.net", "sites": "privatelink.azurewebsites.net",
                 }.items()}
        config = {"platform_ops": {"enabled": True, "github_vmss_runners": {
            "enabled": True, "suspend_compute": False,
            "network": {"storage_dns_zone_ids": zones},
        }}}
        command = """
az() { echo '{"azure-cli":"2.30.0"}'; }
terraform() { echo '{"terraform_version":"1.9.5"}'; }
python() { printf '%s\\n' "$READINESS_DOCUMENT"; }
source ./scripts/verify-live-readiness.sh test
"""
        global_path.write_text(json.dumps(global_config), encoding="utf-8")
        for authorized in (False, True):
            config["platform_ops"]["github_vmss_runners"]["network"]["cross_subscription_dns_roles"] = [
                {"subscription_id": dns_subscription, "roles": ["Private DNS Zone Contributor", "Reader"]}
            ] if authorized else []
            settings_path.write_text(json.dumps(config), encoding="utf-8")
            document = {**global_config, "platform_ops": {"github_vmss_runners": {
                "we/runner-01": config["platform_ops"]["github_vmss_runners"]}}}
            result = subprocess.run([BASH, "-c", command], cwd=self.root, text=True, capture_output=True,
                                    env={**os.environ, "READINESS_DOCUMENT": json.dumps(document)})
            self.assertEqual(result.returncode, int(not authorized), result.stderr)
