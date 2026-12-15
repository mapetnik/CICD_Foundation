import json
import os
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
BASH = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")
CLIENT = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PRINCIPAL = "cccccccc-cccc-cccc-cccc-cccccccccccc"


class OidcIdempotencyTests(unittest.TestCase):
    def invoke(self, apps, credentials, immutable=False):
        shell = r'''
az() {
  case "$1 $2 $3 $4" in
    "account show --query tenantId") printf '%s\n' 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb' ;;
    "ad app list --display-name") printf '%s\n' "$TEST_APPS" ;;
    "ad sp list --filter") printf '[{"id":"principal"}]\n' ;;
    "ad app federated-credential list") printf '%s\n' "$TEST_CREDENTIALS" ;;
    "ad sp show --id") printf 'MUTATION: %s\n' "$*" >&2; printf 'role-id\n' ;;
    *) printf 'MUTATION: %s\n' "$*" >&2 ;;
  esac
}
sleep() { :; }
export -f az sleep
bash bootstrap/02-setup-github-oidc.sh --target tenant -o org -r repo -a fixture -b main
'''
        env = dict(os.environ, TEST_APPS=json.dumps(apps), TEST_CREDENTIALS=json.dumps(credentials))
        if immutable:
            env["CICD_IMMUTABLE_SUBJECT_PREFIX"] = "repo:org@42/repo@24"
        links = str(Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links")
        env["PATH"] = links + os.pathsep + env["PATH"]
        return subprocess.run([BASH, "-c", shell], cwd=ROOT, env=env, capture_output=True, text=True)

    def invoke_role(self, role, apps, principals, credentials, immutable=False, target="prod"):
        role_suffix = role.lower().replace("_", "-")
        environment = "tenant" if target == "tenant" else f"{target}-{role_suffix}"
        workflow = ("terraform-provision.yml" if role == "RG_PROVISIONER" else
                    "image-build.yml" if role == "IMAGE_BUILD" else f"terraform-{role.lower()}.yml")
        prefix = "repo:org@42/repo@24" if immutable else ""
        subject = (
            f"{prefix}:environment:{environment}" if immutable else
            f"repo:org/repo:environment:{environment}:job_workflow_ref:"
            f"org/repo/.github/workflows/{workflow}@refs/heads/main"
        )
        subscription = "" if target == "tenant" else "-s 11111111-1111-1111-1111-111111111111"
        shell = f'''\
az() {{
  case "$1 $2 $3 $4" in
    "account show --query tenantId") printf '%s\\n' 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb' ;;
    "ad app list --display-name") printf '%s\\n' "$TEST_APPS" ;;
    "ad sp list --filter") printf '%s\\n' "$TEST_PRINCIPALS" ;;
    "ad app federated-credential list") printf '%s\\n' "$TEST_CREDENTIALS" ;;
    "ad app show --id") printf '%s\\n' 'dddddddd-dddd-dddd-dddd-dddddddddddd' ;;
    "ad sp show --id") printf 'PERMISSION-LOOKUP: %s\\n' "$*" >&2; printf 'role-id\\n' ;;
    "rest --method get --url") printf '{{"value":[]}}\\n' ;;
    "ad app create --display-name") printf '%s\\n' '{CLIENT}' ;;
    "ad sp create --id") printf '%s\\n' '{PRINCIPAL}' ;;
    *) printf 'MUTATION: %s\\n' "$*" >&2 ;;
  esac
}}
export -f az
bash bootstrap/02-setup-github-oidc.sh --target {target} -o org -r repo -a fixture-{role_suffix} --identity-role {role} --federated-subject '{subject}' -b main {subscription}
'''
        env = dict(os.environ, TEST_APPS=json.dumps(apps), TEST_PRINCIPALS=json.dumps(principals),
                   TEST_CREDENTIALS=json.dumps(credentials))
        if immutable:
            env.update(CICD_IMMUTABLE_SUBJECT_PREFIX=prefix, CICD_REPOSITORY_ID="24",
                       CICD_REPOSITORY_OWNER_ID="42")
        links = str(Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links")
        env["PATH"] = links + os.pathsep + env["PATH"]
        return subprocess.run([BASH, "-c", shell], cwd=ROOT, env=env, capture_output=True, text=True)

    def test_role_identity_reuses_its_application_principal_and_trust(self):
        subject = ("repo:org/repo:environment:prod-plan:job_workflow_ref:"
                   "org/repo/.github/workflows/terraform-plan.yml@refs/heads/main")
        credential = {"name": "gh-prod-plan", "issuer": "https://token.actions.githubusercontent.com",
                      "subject": subject, "audiences": ["api://AzureADTokenExchange"]}
        result = self.invoke_role("PLAN", [{"displayName": "fixture-plan", "appId": CLIENT}],
                                  [{"id": PRINCIPAL}], [credential])
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["role"], "PLAN")
        self.assertEqual(output["app_name"], "fixture-plan")
        self.assertEqual(output["client_id"], CLIENT)
        self.assertEqual(output["principal_object_id"], PRINCIPAL)
        self.assertIn("MUTATION: ad app update", result.stderr)
        self.assertNotIn("Group.Read.All", result.stderr)
        self.assertIn("CloudPC.Read.All", result.stderr)
        self.assertNotIn("CloudPC.ReadWrite.All", result.stderr)

    def test_role_identity_creates_a_separate_principal_and_credential(self):
        for role, name in (("APPLY", "fixture-apply"), ("IMAGE_BUILD", "fixture-image-build")):
            with self.subTest(role=role):
                result = self.invoke_role(role, [], [], [])
                self.assertEqual(result.returncode, 0, result.stderr)
                output = json.loads(result.stdout)
                self.assertEqual(output["role"], role)
                self.assertEqual(output["app_name"], name)
                self.assertEqual(output["client_id"], CLIENT)
                self.assertEqual(output["principal_object_id"], PRINCIPAL)
                self.assertIn("MUTATION: ad app federated-credential create", result.stderr)

    def test_rg_provisioner_uses_dedicated_workflow_and_identity(self):
        result = self.invoke_role("RG_PROVISIONER", [], [], [])
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["app_name"], "fixture-rg-provisioner")
        self.assertIn("environment:prod-rg-provisioner:job_workflow_ref:", output["federated_subject"])
        self.assertIn("/.github/workflows/terraform-provision.yml@", output["federated_subject"])

    def test_immutable_subject_keeps_workflow_as_a_claim_condition(self):
        result = self.invoke_role("IMAGE_BUILD", [], [], [], immutable=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["federated_subject"], "repo:org@42/repo@24:environment:prod-image-build")
        self.assertIn("MUTATION: rest --method post", result.stderr)
        self.assertNotIn("federated-credential create", result.stderr)

    def test_tenant_roleless_bootstrap_is_rejected(self):
        result = self.invoke([], [])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("separate PLAN and APPLY", result.stderr)
        self.assertNotIn("MUTATION: ad app create", result.stderr)

    def test_tenant_plan_has_read_only_graph_permissions(self):
        result = self.invoke_role("PLAN", [{"displayName": "fixture-plan", "appId": CLIENT}],
                                  [{"id": PRINCIPAL}], [], immutable=True, target="tenant")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("MUTATION: ad app update", result.stderr)
        self.assertNotIn("Policy.ReadWrite.ConditionalAccess", result.stderr)
        self.assertNotIn("DeviceManagementConfiguration.ReadWrite.All", result.stderr)
        self.assertNotIn("PrivilegedEligibilitySchedule.Read.AzureADGroup", result.stderr)
        self.assertNotIn("RoleManagementPolicy.Read.AzureADGroup", result.stderr)

    def test_tenant_apply_has_write_graph_permissions(self):
        result = self.invoke_role("APPLY", [{"displayName": "fixture-apply", "appId": CLIENT}],
                                  [{"id": PRINCIPAL}], [], immutable=True, target="tenant")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("MUTATION: ad app update", result.stderr)
        self.assertIn("Policy.ReadWrite.ConditionalAccess", result.stderr)
        self.assertIn("DeviceManagementConfiguration.ReadWrite.All", result.stderr)
        self.assertIn("CloudPC.ReadWrite.All", result.stderr)
        self.assertNotIn("PrivilegedEligibilitySchedule.ReadWrite.AzureADGroup", result.stderr)
        self.assertNotIn("RoleManagementPolicy.ReadWrite.AzureADGroup", result.stderr)

    def test_tenant_plan_does_not_receive_cloud_pc_write_permission(self):
        result = self.invoke_role("PLAN", [{"displayName": "fixture-plan", "appId": CLIENT}],
                                  [{"id": PRINCIPAL}], [], immutable=True, target="tenant")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("CloudPC.ReadWrite.All", result.stderr)

    def test_workload_graph_permissions_follow_plan_apply_boundary(self):
        plan = self.invoke_role("PLAN", [{"displayName": "fixture-plan", "appId": CLIENT}],
                                [{"id": PRINCIPAL}], [], immutable=True)
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertNotIn("Group.Read.All", plan.stderr)
        self.assertIn("CloudPC.Read.All", plan.stderr)
        self.assertNotIn("CloudPC.ReadWrite.All", plan.stderr)
        apply = self.invoke_role("APPLY", [{"displayName": "fixture-apply", "appId": CLIENT}],
                                 [{"id": PRINCIPAL}], [], immutable=True)
        self.assertEqual(apply.returncode, 0, apply.stderr)
        self.assertNotIn("Group.Read.All", apply.stderr)
        self.assertIn("CloudPC.ReadWrite.All", apply.stderr)

    def test_non_graph_roles_receive_no_graph_permissions(self):
        for role in ("RG_PROVISIONER", "IMAGE_BUILD"):
            with self.subTest(role=role):
                result = self.invoke_role(role, [{"displayName": f"fixture-{role.lower().replace('_', '-')}",
                                                  "appId": CLIENT}],
                                          [{"id": PRINCIPAL}], [], immutable=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("ad app update", result.stderr)
                self.assertNotIn("Group.Read.All", result.stderr)
                self.assertNotIn("CloudPC.Read", result.stderr)

    def test_ambiguous_application_and_mismatched_trust_fail_closed(self):
        app = {"displayName": "fixture-apply", "appId": CLIENT}
        result = self.invoke_role("APPLY", [app, app], [], [], target="tenant")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ambiguous", result.stderr)
        result = self.invoke_role("APPLY", [app], [{"id": PRINCIPAL}],
                                  [{"name": "gh-tenant-apply", "issuer": "https://other.invalid",
                                    "subject": "wrong", "audiences": []}], target="tenant")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing to replace", result.stderr)
        self.assertNotIn("MUTATION: ad app federated-credential create", result.stderr)


if __name__ == "__main__":
    unittest.main()
