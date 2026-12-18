import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
BASH = os.environ.get("BASH", "bash")


class LiveReadinessTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        shutil.copy(ROOT / "scripts/environment_config.py", self.root / "scripts")
        shutil.copy(ROOT / "scripts/verify-live-readiness.sh", self.root / "scripts")
        self.write("tenant/00-global.yaml", "global: {tenant_id: configured}")
        self.write("test/00-global.yaml", "global: {subscription_id: configured}")

    def write(self, name, content):
        path = self.root / "scopes" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def run_check(self, version="1.9.5"):
        shell = """
az() { printf '%s' '{"azure-cli":"2.30.0"}'; }
terraform() { printf '{"terraform_version":"%s"}' "$MOCK_VERSION"; }
python() {
  if [[ "$1" == scripts/environment_config.py && "$2" == --scope ]]; then
    command python "$1" "scopes/$3"
  else
    command python "$@"
  fi
}
source "./scripts/verify-live-readiness.sh" test
"""
        return subprocess.run(
            [BASH, "-c", shell], cwd=self.root,
            env=dict(os.environ, MOCK_VERSION=version), text=True, capture_output=True,
        )

    def test_disabled_placeholders_are_ignored(self):
        self.write("test/w365/00-provisioning-policies.yaml", "w365: {enabled: false, image_id: __TEST_UNUSED__}")
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_active_placeholder_reports_source_and_field(self):
        self.write("test/00-global.yaml", "global: {subscription_id: __TEST_SUBSCRIPTION_ID__}")
        self.write("test/w365/00-provisioning-policies.yaml", "w365: {policy: {enabled: true, image_id: __TEST_IMAGE_ID__}}")
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("scopes/test: w365.policy.image_id = __TEST_IMAGE_ID__", result.stderr)
        self.assertIn("scopes/test/env.yaml: global.subscription_id = __TEST_SUBSCRIPTION_ID__", result.stderr)

    def test_rejects_unsupported_terraform_version(self):
        result = self.run_check("1.9.4")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Terraform requires 1.9.5", result.stderr)


class DriftWorkflowTest(unittest.TestCase):
    def test_drift_warns_and_plan_error_fails(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/terraform-plan.yml").read_text(encoding="utf-8"))
        check = next(step["run"] for step in workflow["jobs"]["execute"]["steps"] if step.get("name") == "Execute Terraform plan")
        for code, expected in ((0, ""), (2, "::warning::"), (1, "::error::")):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as temp:
                summary = (Path(temp) / "summary").as_posix()
                result = subprocess.run(
                    [BASH, "-c", 'bash() { return "$MOCK_EXIT"; }\n' + check],
                    env=dict(os.environ, MOCK_EXIT=str(code), MODE="drift", STACK="network", SCOPE="test", GITHUB_STEP_SUMMARY=summary),
                    text=True, capture_output=True,
                )
                self.assertEqual(result.returncode, 1 if code == 1 else 0)
                self.assertIn(expected, result.stdout)
                self.assertIn("test / network", Path(summary).read_text(encoding="utf-8"))

class BackendBootstrapTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        for name in ("scripts/bootstrap-azure-backend.sh", "bootstrap/01-setup-azure-backend.sh",
                     "scripts/environment_config.py", "scripts/scope_values.py",
                     "scripts/deployment_contract.py", "scopes/registry.yml"):
            target = self.root / name
            target.parent.mkdir(exist_ok=True)
            shutil.copy(ROOT / name, target)
        config = self.root / "scopes/test/env.yaml"
        config.parent.mkdir(parents=True)
        (self.root / "scopes/global.yaml").write_text("tenant: {}\n", encoding="utf-8")
        (config.parent / "network").mkdir()
        (config.parent / "network/network.yaml").write_text("network: {enabled: true, invalid: __TEST_NETWORK_UNRELATED__}\n", encoding="utf-8")
        self.tenant = "00000000-0000-0000-0000-000000000001"
        config.write_text(yaml.safe_dump({"global": {
            "environment": "test",
            "tenant_id": "__TENANT_ID__",
            "company_code": "__COMPANY_CODE__",
            "subscription_id": "__TEST_SUBSCRIPTION_ID__",
            "location": "westeurope",
            "state_backend": {
                "resource_group_name": "__TEST_STATE_RG_NAME__",
                "storage_account_name": "__TEST_STATE_STORAGE_ACCOUNT__",
                "container_name": "__TEST_STATE_CONTAINER_NAME__",
            },
        }}), encoding="utf-8")
        values = self.root / "values" / "test.yaml"
        values.parent.mkdir()
        values.write_text(yaml.safe_dump({"schema_version": 1, "scope": "test", "values": {
            "__TENANT_ID__": self.tenant,
            "__COMPANY_CODE__": "example",
            "__TEST_SUBSCRIPTION_ID__": "00000000-0000-0000-0000-000000000002",
            "__TEST_STATE_RG_NAME__": "rg-example-tfstate-test",
            "__TEST_STATE_STORAGE_ACCOUNT__": "stexampletfstatetest",
            "__TEST_STATE_CONTAINER_NAME__": "tfstate",
        }}), encoding="ascii")

    def invoke(self, prefix):
        shell = """
az() {
  case "$1 $2" in
    "account show") printf '%s\\n' "$MOCK_TENANT" ;;
    "storage account") if [[ "$3" == check-name ]]; then printf 'true\\n'; elif [[ "$3" == show && "$*" == *allowBlobPublicAccess* ]]; then printf 'true\\n'; else printf 'AZ: %s\\n' "$*"; fi ;;
    "group exists") printf 'false\\n' ;;
    "group create") printf 'AZ: %s\\n' "$*" ;;
    "storage container-rm") case "$3" in list) printf '0\\n' ;; show) printf 'None\\n' ;; *) printf 'AZ: %s\\n' "$*" ;; esac ;;
    *) printf 'AZ: %s\\n' "$*" ;;
  esac
}
export -f az
bash scripts/bootstrap-azure-backend.sh test --region westeurope --prefix "$MOCK_PREFIX" --tenant "$MOCK_TENANT"
"""
        env = dict(os.environ, MOCK_TENANT=self.tenant, MOCK_PREFIX=prefix)
        return subprocess.run([BASH, "-c", shell], cwd=self.root, env=env, text=True, capture_output=True)

    def test_bootstrap_routes_to_yaml_subscription_and_backend(self):
        result = self.invoke("example")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"AZ: login --tenant {self.tenant}", result.stdout)
        self.assertIn("AZ: group create --subscription 00000000-0000-0000-0000-000000000002 --name rg-example-tfstate-test", result.stdout)
        self.assertIn("AZ: storage account create --subscription 00000000-0000-0000-0000-000000000002 --name stexampletfstatetest", result.stdout)
        self.assertIn("AZ: storage container-rm create --subscription 00000000-0000-0000-0000-000000000002", result.stdout)

    def test_mismatched_prefix_stops_before_azure_login(self):
        result = self.invoke("different")
        self.assertEqual(result.returncode, 1)
        self.assertIn("set resource_group_name=rg-different-tfstate-test", result.stderr)
        self.assertNotIn("AZ:", result.stdout)


class DeploymentGateTest(unittest.TestCase):
    def test_readiness_gates_matrix_and_terraform_jobs(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8"))
        jobs = workflow["jobs"]
        steps = jobs["preflight"]["steps"]
        check = next(index for index, step in enumerate(steps) if step.get("run") == "bash scripts/validate-domain-config.sh")
        matrix = next(index for index, step in enumerate(steps) if step.get("id") == "request")
        self.assertLess(check, matrix)
        self.assertFalse(steps[check].get("continue-on-error", False))
        login = (ROOT / ".github/actions/login-environment/action.yml").read_text(encoding="ascii")
        self.assertLess(login.index("validate-domain-config.sh --scope"), login.index("uses: azure/login@"))
        self.assertIn("foundation-apply", jobs["tenant-plan-2"]["needs"])
        self.assertIn("foundation-apply", jobs["azure-plan-2"]["needs"])
        self.assertIn("tenant-apply-2", jobs["azure-plan-2"]["needs"])
        self.assertIn("foundation-plan", jobs["foundation-apply"]["needs"])
        self.assertIn("tenant-plan-2", jobs["tenant-apply-2"]["needs"])
        self.assertIn("azure-plan-2", jobs["azure-apply-2"]["needs"])
