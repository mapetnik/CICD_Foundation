import json
from pathlib import Path
import subprocess
import shutil
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import os
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bootstrap_state_init as bootstrap


def scope(subscription, account):
    return {"global": {"subscription_id": subscription, "state_backend": {
        "resource_group_name": "fixture-rg", "storage_account_name": account, "container_name": "tfstate"}}}


class BootstrapStateTests(unittest.TestCase):
    def test_runner_approval_gate_follows_security_profile(self):
        root = Path(__file__).resolve().parents[1]
        shell = r'''
python() {
  printf '%s\n' "{\"security_profile\":\"$MOCK_PROFILE\",\"github_rg_provisioner_environment\":\"scope-rg\",\"github_apply_environment\":\"scope-apply\"}"
}
gh() {
  if [[ "$*" == *"/approvals" ]]; then
    printf '%s\n' '[{"state":"approved","user":{"login":"reviewer"},"environments":[{"name":"scope-rg"}]}]'
  elif [[ "$*" == *"/environments/scope-rg" ]]; then
    if [[ "$MOCK_PROFILE" == production ]]; then
      printf '%s\n' '{"protection_rules":[{"type":"required_reviewers","prevent_self_review":true,"reviewers":[{"id":1}]}]}'
    else
      printf '%s\n' '{"deployment_branch_policy":{"protected_branches":true,"custom_branch_policies":false},"protection_rules":[{"type":"branch_policy"}]}'
    fi
  else return 91; fi
}
export -f python gh
export GITHUB_EVENT_NAME=workflow_dispatch GITHUB_REF=refs/heads/main GITHUB_REF_PROTECTED=true
export GITHUB_REPOSITORY=org/repo GITHUB_RUN_ID=1 GITHUB_ACTOR=operator SCOPE=scope
bash scripts/require-runner-approval.sh scope-rg
'''
        bash = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")
        for profile in ("nonproduction", "production"):
            with self.subTest(profile=profile):
                result = subprocess.run([bash, "-c", shell], cwd=root,
                                        env=dict(os.environ, MOCK_PROFILE=profile),
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_nonproduction_preparation_uses_native_authority_without_role_assignments(self):
        root = Path(__file__).resolve().parents[1]
        bash = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")
        tenant = "11111111-1111-1111-1111-111111111111"
        subscription = "22222222-2222-2222-2222-222222222222"
        tenant_config = {"global": {"tenant_id": tenant, "bootstrap": {"github": {
            "org": "org", "repo": "repo", "default_branch": "main", "test_reviewers": []}}}}
        test_config = {"global": {"tenant_id": tenant, "subscription_id": subscription, "location": "westeurope",
            "state_backend": {"resource_group_name": "rg-test-state", "storage_account_name": "statetest",
                              "container_name": "tfstate"}, "bootstrap": {
            "oidc_plan_app_display_name": "test-plan", "oidc_apply_app_display_name": "test-apply",
            "oidc_rg_provisioner_app_display_name": "test-rg-provisioner", "oidc_image_build_app_display_name": "test-image"}}}
        shell = r'''
export MSYSTEM=MINGW64
python() {
  case "$1" in
    */scope_values.py) ;;
    */deployment_contract.py) if [[ "$2" == rg-provisioner-environment ]]; then printf '%s-rg-provisioner\n' "$3"; else printf '{"security_profile":"nonproduction","identity_prefix":"fixture-%s","github_plan_environment":"%s","github_apply_environment":"%s"}\n' "$3" "$3" "$3"; fi ;;
    */environment_config.py)
      case "$*" in *'--scope tenant'*) printf '%s\n' "$MOCK_TENANT" ;;
        *'--scope test'*|*'--scope qa'*) printf '%s\n' "$MOCK_TEST" ;;
        *) echo 'UNEXPECTED_CONFIG' >&2; return 91 ;; esac ;;
    */resolve_workload_scopes.py) local ignored; ignored=$(</dev/stdin); printf '[]\n' ;;
    */state_fingerprint.py) local ignored; ignored=$(</dev/stdin); printf '{}\n' ;;
    */backend_policy_assignment.py) printf '{"status":"POLICY_CONFIGURATION_VERIFIED"}\n' ;;
    *) echo "UNEXPECTED_PYTHON $*" >&2; return 92 ;;
  esac
}
az() {
  printf 'AZ_CALL %s\n' "$*" >&2
  case "$1 $2" in
    'account show') printf '%s\n' "$MOCK_TENANT_ID" ;;
    'account set') [[ "$*" == *"$MOCK_TEST_SUBSCRIPTION"* ]] ;;
    'group exists') printf '%s\n' "${MOCK_GROUP_EXISTS:-true}" ;;
    'identity list') printf '%s\n' "${MOCK_IDENTITIES:-[]}" ;;
    'lock list') printf '[{"id":"/subscriptions/%s/resourceGroups/rg-test-state/providers/Microsoft.Authorization/locks/cicd-state-backend-protection","level":"CanNotDelete"}]\n' "$MOCK_TEST_SUBSCRIPTION" ;;
    *) echo 'UNEXPECTED_AZ' >&2; return 93 ;;
  esac
}
gh() { echo 'UNEXPECTED_GH' >&2; return 94; }
export -f python az gh
bash "$MOCK_MAIN" --scope "$MOCK_SCOPE" ${MOCK_PREPARE---prepare-authorization}
'''
        with TemporaryDirectory() as directory:
            folder = Path(directory) / "bootstrap"
            folder.mkdir()
            shutil.copyfile(root / "bootstrap/00-bootstrap-all.sh", folder / "00-bootstrap-all.sh")
            backend = folder / "01-setup-azure-backend.sh"
            backend.write_text("#!/usr/bin/env bash\necho BACKEND_PREPARED >&2\n", encoding="utf-8")
            oidc = folder / "02-setup-github-oidc.sh"
            oidc.write_text("#!/usr/bin/env bash\nrole=''; name=''\nwhile [[ $# -gt 0 ]]; do case $1 in -a) name=$2; shift 2 ;; --identity-role) role=$2; shift 2 ;; *) shift ;; esac; done\nprintf 'OIDC_NAME %s\\n' \"$name\" >&2\nprintf '{\"client_id\":\"%s-client\",\"principal_object_id\":\"%s-object\"}\\n' \"$role\" \"$role\"\n", encoding="utf-8")
            os.chmod(backend, 0o755)
            os.chmod(oidc, 0o755)
            now = datetime.now(timezone.utc).replace(microsecond=0)
            stamp = lambda value: value.strftime("%Y-%m-%dT%H:%M:%SZ")
            authorization = {"approval_id": "CHANGE-123", "scope": "test", "phase": "prepare-authorization",
                "tenant_id": tenant, "subscription_id": subscription, "backend_resource_group": "rg-test-state",
                "backend_storage_account": "statetest", "backend_container": "tfstate", "repository": "org/repo",
                "reviewed_at": stamp(now - timedelta(minutes=1)), "expires_at": stamp(now + timedelta(minutes=30))}
            auth_file = Path(directory) / "authorization.json"
            def bash_path(path):
                value = Path(path).resolve().as_posix()
                return "/" + value[0].lower() + value[2:] if len(value) > 2 and value[1] == ":" else value
            env = dict(os.environ, MOCK_MAIN=bash_path(folder / "00-bootstrap-all.sh"), MOCK_AUTH_FILE=bash_path(auth_file),
                       MOCK_SCOPE="test", MOCK_TENANT=json.dumps(tenant_config), MOCK_TEST=json.dumps(test_config),
                       MOCK_TENANT_ID=tenant, MOCK_TEST_SUBSCRIPTION=subscription)
            def run():
                auth_file.write_text(json.dumps(authorization), encoding="utf-8")
                return subprocess.run([bash, "-c", shell], cwd=root, env=env, capture_output=True, text=True)
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("BACKEND_PREPARED", result.stderr)
            self.assertNotIn("OIDC_NAME", result.stderr)
            self.assertNotIn("AZ_CALL account set", result.stderr)
            self.assertEqual(json.loads(result.stdout.splitlines()[-1])["scope"], "test")
            self.assertNotIn("UNEXPECTED_", result.stderr)
            authorization["expires_at"] = stamp(now - timedelta(seconds=1))
            (folder / "unused").write_text("", encoding="utf-8")
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            test_config["global"]["company_code"] = "fixture"
            test_config["compute_gallery"] = {"enabled": True, "name": "gallery", "resource_group": "rg-images", "location": "westeurope"}
            test_config["image_definitions"] = {"golden": {"enabled": True, "image_builder": {"enabled": True}}}
            env["MOCK_TEST"] = json.dumps(test_config)
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            identity = json.loads(result.stdout.splitlines()[-1])["aib_identities"][0]
            self.assertEqual(identity["status"], "missing")
            self.assertEqual(identity["name"], "fixture-test-golden-image-builder")
            self.assertEqual(identity["delegation"], "not_configured")
            env["MOCK_IDENTITIES"] = json.dumps([{ "name": identity["name"], "id": identity["resource_id"],
                "location": "westeurope", "principalId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa" }])
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            identity = json.loads(result.stdout.splitlines()[-1])["aib_identities"][0]
            self.assertEqual(identity["status"], "existing")
            self.assertEqual(identity["principal_id"], "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
            test_config.pop("compute_gallery")
            test_config.pop("image_definitions")
            env["MOCK_TEST"] = json.dumps(test_config)
            env["MOCK_PREPARE"] = ""
            result = run()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("AZ_CALL", result.stderr)
            del env["MOCK_PREPARE"]
            env["MOCK_SCOPE"] = "qa"
            authorization["scope"] = "qa"
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("OIDC_NAME", result.stderr)
            self.assertEqual(json.loads(result.stdout.splitlines()[-1])["scope"], "qa")
            authorization["scope"] = "test"
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("OIDC_NAME", result.stderr)
            env["MOCK_SCOPE"] = "test"
            authorization["subscription_id"] = "33333333-3333-3333-3333-333333333333"
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("OIDC_NAME", result.stderr)
            env["MOCK_SCOPE"] = "all"
            result = run()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("AZ_CALL", result.stderr)

    def setUp(self):
        self.test = scope("00000000-0000-0000-0000-000000000001", "fixturetest")
        self.prod = scope("00000000-0000-0000-0000-000000000002", "fixtureprod")

    def test_all_thirteen_bindings_and_create_only(self):
        targets = bootstrap.bindings(self.test, self.prod)
        self.assertEqual(len(targets), 13)
        calls, states = [], []
        def invoke(args, **kwargs):
            calls.append(args)
            if args[3] == "exists":
                return SimpleNamespace(stdout=b'{"exists":false}')
            self.assertEqual(args[3], "upload")
            self.assertEqual(args[args.index("--if-none-match") + 1], "*")
            self.assertEqual(args[args.index("--overwrite") + 1], "false")
            self.assertEqual(args[args.index("--auth-mode") + 1], "login")
            states.append(json.loads(Path(args[args.index("--file") + 1]).read_text()))
            return SimpleNamespace(stdout=b"")
        self.assertEqual(len(bootstrap.initialize(targets, invoke=invoke)), 13)
        self.assertEqual(len(calls), 26)
        self.assertEqual(len({state["lineage"] for state in states}), 13)
        self.assertTrue(all(state["version"] == 4 and state["resources"] == [] for state in states))
        self.assertEqual(targets[0][2]["key"], "00-tenant-identity-sec.tfstate")
        self.assertEqual(targets[-1][2]["key"], "greenfield/w365.tfstate")

    def test_invalid_or_duplicate_binding_stops_before_blob_access(self):
        targets = bootstrap.test_bindings(self.test)
        with self.assertRaisesRegex(ValueError, "Duplicate State binding"):
            bootstrap.initialize([targets[0], targets[0]], invoke=lambda *args, **kwargs: self.fail("Blob access"))
        scope, stack, backend = targets[0]
        with self.assertRaises(ValueError):
            bootstrap.initialize([(scope, stack, dict(backend, key="wrong.tfstate"))],
                                 invoke=lambda *args, **kwargs: self.fail("Blob access"))

    def test_existing_blob_is_never_uploaded_and_failure_stops(self):
        targets = bootstrap.bindings(self.test, self.prod)
        calls = []
        def exists(args, **kwargs):
            calls.append(args)
            return SimpleNamespace(stdout=b'{"exists":true}')
        self.assertTrue(all(status == "EXISTS" for _, _, status in bootstrap.initialize(targets, invoke=exists)))
        self.assertEqual(len(calls), 13)
        def fails(args, **kwargs):
            raise subprocess.CalledProcessError(1, args)
        with self.assertRaises(subprocess.CalledProcessError):
            bootstrap.initialize(targets, invoke=fails)
        with self.assertRaises(ValueError):
            bootstrap.initialize(targets, invoke=lambda *args, **kwargs: SimpleNamespace(stdout=b'{"exists":"false"}'))

    def test_cross_scope_collisions_are_rejected(self):
        self.prod["global"]["subscription_id"] = self.test["global"]["subscription_id"]
        with self.assertRaises(ValueError):
            bootstrap.bindings(self.test, self.prod)

    def test_test_only_initialization_never_loads_prod(self):
        calls = []
        tenant = "22222222-2222-2222-2222-222222222222"
        self.test["global"]["tenant_id"] = tenant
        client = "provisioner-client"
        environment = {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch",
                       "GITHUB_REF": "refs/heads/main", "GITHUB_REF_PROTECTED": "true", "GITHUB_RUN_ATTEMPT": "1",
                       "GITHUB_ENVIRONMENT": "test-rg-provisioner", "ARM_CLIENT_ID": client,
                       "ARM_CLIENT_ID_RG_PROVISIONER": client, "ARM_TENANT_ID": tenant,
                       "ARM_SUBSCRIPTION_ID": self.test["global"]["subscription_id"]}
        account = {"environmentName": "AzureCloud", "user": {"type": "servicePrincipal", "name": client},
                   "tenantId": tenant, "id": self.test["global"]["subscription_id"]}
        def load(root, name, require_values, *, domain):
            self.assertEqual(domain, "network")
            calls.append(name)
            if name != "test":
                raise AssertionError("PROD values must not be loaded")
            return self.test
        def initialize(targets):
            self.assertEqual(len(targets), 5)
            self.assertEqual({row[2]["key"] for row in targets}, {
                "greenfield/test/network.tfstate", "greenfield/test/platform-ops.tfstate",
                "greenfield/test/services.tfstate", "greenfield/test/avd.tfstate", "greenfield/test/w365.tfstate"})
            return []
        with patch.dict(os.environ, environment), patch.object(bootstrap.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps(account).encode())), patch.object(bootstrap, "load_scope", side_effect=load), patch.object(bootstrap, "initialize", side_effect=initialize), patch.object(sys, "argv", ["bootstrap_state_init.py", "--scope", "test"]):
            self.assertEqual(bootstrap.main(), 0)
        self.assertEqual(calls, ["test"])

    def test_test_only_environment_setup_never_writes_prod(self):
        root = Path(__file__).resolve().parents[1]
        shell = r'''
gh() {
  printf 'GH_CALL %s\n' "$*" >&2
  if [[ "$*" == *'actions/variables?per_page=100'* ]]; then
    [[ "${MOCK_VARIABLE_READ_FAIL:-false}" == false ]] || return 91
    printf '%s\n' "${MOCK_VARIABLES}"
    return
  fi
  if [[ "$1" == api && "$*" == *"--input -"* ]]; then
    request=$(</dev/stdin)
    if [[ "$*" == *"/environments/qa"* ]]; then
      jq -e '(has("reviewers") | not) and (has("wait_timer") | not) and (has("prevent_self_review") | not)' <<<"$request" >/dev/null || return 95
    fi
  fi
  if [[ "$1" == api && "$2" == users/* ]]; then printf '1\n'; fi
  if [[ "$1" == api && "$2" == repos/org/repo/actions/oidc/customization/sub ]]; then
    printf '%s\n' '{"use_default":false,"include_claim_keys":["repo","environment","job_workflow_ref"]}'
  fi
}
export -f gh
bash bootstrap/03-setup-github-repo.sh --test-only --role-identities-only -o org -r repo \
  --test-client-id 11111111-1111-1111-1111-111111111111 \
  --test-tenant-id 22222222-2222-2222-2222-222222222222 \
  --test-subscription-id 33333333-3333-3333-3333-333333333333 -u reviewer
'''
        env = dict(os.environ, MOCK_VARIABLES=json.dumps([{"total_count": 2, "variables": [
            {"name": "AZURE_TEST_TENANT_ID", "value": "22222222-2222-2222-2222-222222222222"},
            {"name": "AZURE_TEST_SUBSCRIPTION_ID", "value": "old-value"}]}]))
        result = subprocess.run([os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash"), "-c", shell],
                                cwd=root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("environments/test-rg-provisioner", result.stderr)
        self.assertNotIn("environments/prod", result.stderr)
        self.assertNotIn("AZURE_PROD", result.stderr)
        self.assertNotIn("branches/main/protection", result.stderr)
        self.assertIn("Reusing repository variable: AZURE_TEST_TENANT_ID", result.stdout)
        self.assertIn("--method PATCH repos/org/repo/actions/variables/AZURE_TEST_SUBSCRIPTION_ID", result.stderr)
        self.assertNotIn("--method POST", result.stderr)
        self.assertNotIn("--method PATCH repos/org/repo/actions/variables/AZURE_TEST_TENANT_ID", result.stderr)
        env["MOCK_VARIABLE_READ_FAIL"] = "true"
        failed = subprocess.run([os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash"), "-c", shell],
                                cwd=root, env=env, capture_output=True, text=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn("--method POST", failed.stderr)
        self.assertNotIn("--method PATCH", failed.stderr)
        self.assertNotIn("/environments/", failed.stderr)

    def test_nonproduction_workload_does_not_require_custom_reviewer_input(self):
        root = Path(__file__).resolve().parents[1]
        shell = r'''
python() { printf '%s\n' '{"security_profile":"nonproduction","github_apply_environment":"qa","github_plan_environment":"qa","github_rg_provisioner_environment":"qa-rg-provisioner"}'; }
gh() {
  printf 'GH_CALL %s\n' "$*" >&2
  if [[ "$*" == *'actions/variables?per_page=100'* ]]; then
    [[ "${MOCK_VARIABLE_READ_FAIL:-false}" == false ]] || return 91
    printf '%s\n' "${MOCK_VARIABLES}"
    return
  fi
  if [[ "$1" == api && "$*" == *"--input -"* ]]; then
    request=$(</dev/stdin)
    if [[ "$*" == *"/environments/qa"* ]]; then
      jq -e '(has("reviewers") | not) and (has("wait_timer") | not) and (has("prevent_self_review") | not)' <<<"$request" >/dev/null || return 95
    fi
  fi
  if [[ "$1" == api && "$2" == users/* ]]; then printf '1\n'; fi
  if [[ "$1" == api && "$2" == repos/org/repo/actions/oidc/customization/sub ]]; then
    printf '%s\n' '{"use_default":false,"include_claim_keys":["repo","environment","job_workflow_ref"]}'
  fi
}
export -f python gh
bash bootstrap/03-setup-github-repo.sh --scope qa --role-identities-only -o org -r repo \
  --client-id 11111111-1111-1111-1111-111111111111 \
  --tenant-id 22222222-2222-2222-2222-222222222222 \
  --subscription-id 33333333-3333-3333-3333-333333333333 ${REVIEWER_ARGS:-}
'''
        env = dict(os.environ, MOCK_VARIABLES='[{"total_count":0,"variables":[]}]')
        bash = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")
        result = subprocess.run([bash, "-c", shell], cwd=root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--method POST repos/org/repo/actions/variables -f name=AZURE_QA_TENANT_ID", result.stderr)
        self.assertIn("--method POST repos/org/repo/actions/variables -f name=AZURE_QA_SUBSCRIPTION_ID", result.stderr)
        self.assertNotIn("--method PATCH", result.stderr)
        self.assertIn("environments/qa-rg-provisioner", result.stderr)
        env["REVIEWER_ARGS"] = "-u reviewer"
        result = subprocess.run([bash, "-c", shell], cwd=root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("environments/qa-rg-provisioner", result.stderr)
        self.assertNotIn("environments/prod", result.stderr)

    def test_terraform_195_reads_all_generated_states(self):
        executable = os.environ.get("TERRAFORM_195", "terraform")
        if not shutil.which(executable):
            self.skipTest("Terraform 1.9.5 is not available")
        version = json.loads(subprocess.check_output([executable, "version", "-json"]))
        self.assertEqual(version["terraform_version"], "1.9.5")
        states = []
        targets = bootstrap.bindings(self.test, self.prod)
        by_key = {backend["key"]: stack for _, stack, backend in targets}
        def invoke(args, **kwargs):
            if args[3] == "exists":
                return SimpleNamespace(stdout=b'{"exists":false}')
            path = Path(args[args.index("--file") + 1])
            self.assertIn(args[args.index("--name") + 1], by_key)
            parsed = json.loads(subprocess.check_output([executable, "show", "-json", str(path)], cwd=path.parent))
            states.append(parsed)
            return SimpleNamespace(stdout=b"")
        bootstrap.initialize(targets, invoke=invoke)
        self.assertEqual(len(states), 13)
        self.assertTrue(all(state.get("format_version", "").startswith("1.") for state in states))
        self.assertTrue(all(not state.get("values", {}).get("root_module", {}).get("resources") for state in states))


if __name__ == "__main__":
    unittest.main()
