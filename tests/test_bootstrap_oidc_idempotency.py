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
    def invoke(self, apps, credentials):
        shell = r'''
az() {
  case "$1 $2 $3 $4" in
    "account show --query tenantId") printf '%s\n' 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb' ;;
    "ad app list --display-name") printf '%s\n' "$TEST_APPS" ;;
    "ad sp list --filter") printf '[{"id":"principal"}]\n' ;;
    "ad app federated-credential list") printf '%s\n' "$TEST_CREDENTIALS" ;;
    "ad sp show --id") printf 'role-id\n' ;;
    *) printf 'MUTATION: %s\n' "$*" >&2 ;;
  esac
}
sleep() { :; }
export -f az sleep
bash bootstrap/02-setup-github-oidc.sh --target tenant -o org -r repo -a fixture -b main
'''
        env = dict(os.environ, TEST_APPS=json.dumps(apps), TEST_CREDENTIALS=json.dumps(credentials))
        links = str(Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links")
        env["PATH"] = links + os.pathsep + env["PATH"]
        return subprocess.run([BASH, "-c", shell], cwd=ROOT, env=env, capture_output=True, text=True)

    def invoke_role(self, role, apps, principals, credentials, immutable=False):
        role_suffix = role.lower().replace("_", "-")
        environment = f"prod-{role_suffix}"
        workflow = ("terraform-provision.yml" if role == "RG_PROVISIONER" else
                    "image-build.yml" if role == "IMAGE_BUILD" else f"terraform-{role.lower()}.yml")
        prefix = "repo:org@42/repo@24" if immutable else ""
        subject = (
            f"{prefix}:environment:{environment}" if immutable else
            f"repo:org/repo:environment:{environment}:job_workflow_ref:"
            f"org/repo/.github/workflows/{workflow}@refs/heads/main"
        )
        shell = f'''\
az() {{
  case "$1 $2 $3 $4" in
    "account show --query tenantId") printf '%s\\n' 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb' ;;
    "ad app list --display-name") printf '%s\\n' "$TEST_APPS" ;;
    "ad sp list --filter") printf '%s\\n' "$TEST_PRINCIPALS" ;;
    "ad app federated-credential list") printf '%s\\n' "$TEST_CREDENTIALS" ;;
    "ad app show --id") printf '%s\\n' 'dddddddd-dddd-dddd-dddd-dddddddddddd' ;;
    "rest --method get --url") printf '{{"value":[]}}\\n' ;;
    "ad app create --display-name") printf '%s\\n' '{CLIENT}' ;;
    "ad sp create --id") printf '%s\\n' '{PRINCIPAL}' ;;
    *) printf 'MUTATION: %s\\n' "$*" >&2 ;;
  esac
}}
export -f az
bash bootstrap/02-setup-github-oidc.sh --target prod -o org -r repo -a fixture-{role_suffix} --identity-role {role} --federated-subject '{subject}' -b main -s 11111111-1111-1111-1111-111111111111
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
        self.assertNotIn("MUTATION", result.stderr)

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

    def test_existing_app_and_matching_trust_are_reused(self):
        subjects = {"gh-repo-tenant-main": "repo:org/repo:ref:refs/heads/main",
                    "gh-repo-tenant-pull-request": "repo:org/repo:pull_request",
                    "gh-repo-env-tenant": "repo:org/repo:environment:tenant"}
        credentials = [{"name": name, "issuer": "https://token.actions.githubusercontent.com", "subject": subject,
                        "audiences": ["api://AzureADTokenExchange"]} for name, subject in subjects.items()]
        result = self.invoke([{"displayName": "fixture", "appId": CLIENT}], credentials)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("MUTATION: ad app create", result.stderr)
        self.assertNotIn("MUTATION: ad sp create", result.stderr)
        self.assertNotIn("MUTATION: ad app federated-credential create", result.stderr)

    def test_ambiguous_application_and_mismatched_trust_fail_closed(self):
        app = {"displayName": "fixture", "appId": CLIENT}
        result = self.invoke([app, app], [])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ambiguous", result.stderr)
        result = self.invoke([app], [{"name": "gh-repo-tenant-main", "issuer": "https://other.invalid", "subject": "wrong", "audiences": []}])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing to replace", result.stderr)
        self.assertNotIn("MUTATION: ad app federated-credential create", result.stderr)


if __name__ == "__main__":
    unittest.main()
