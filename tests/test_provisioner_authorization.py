import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import state_security_evidence as evidence

SUB = "11111111-1111-1111-1111-111111111111"
PRINCIPAL = "22222222-2222-2222-2222-222222222222"
GROUP = "33333333-3333-3333-3333-333333333333"
ROLE = "44444444-4444-4444-4444-444444444444"


class ProvisionerAuthorizationTest(unittest.TestCase):
    def test_aib_delegation_creates_and_reconciles_idempotently(self):
        script = (ROOT / "bootstrap/00-bootstrap-all.sh").read_text(encoding="utf-8")
        block = script[script.index("# Initial AIB delegation."):script.index("# State initialization is performed separately")]
        shell = r'''
set -euo pipefail
workload_targets=(test)
TEST_SUBSCRIPTION_ID="11111111-1111-1111-1111-111111111111"
REPO_ROOT="$PWD"
declare -A PRINCIPAL_IDS AIB_ROLE_IDS
PRINCIPAL_IDS[test/APPLY]="22222222-2222-2222-2222-222222222222"
AIB_ROLE_IDS[test/gallery]="44444444-4444-4444-4444-444444444441"
AIB_ROLE_IDS[test/network]="44444444-4444-4444-4444-444444444442"
AIB_ROLE_IDS[test/gallery-reader]="44444444-4444-4444-4444-444444444443"
workload_config=${MOCK_CONFIG:-'{"global":{"company_code":"fixture","location":"westeurope"},"compute_gallery":{"enabled":true,"name":"gallery","resource_group":"rg-images"},"image_definitions":{"golden":{"enabled":true,"image_builder":{"enabled":true,"source":{"type":"Marketplace"}}}}}'}
python() {
  if [[ "$1" == *state_fingerprint.py ]]; then
    local ignored; ignored=$(</dev/stdin)
    printf '{"golden":{"virtual_network_id":"/subscriptions/11111111-1111-1111-1111-111111111111/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/build"}}\n'
  else command python "$@"; fi
}
az() {
  case "$1 $2" in
    'group exists') printf '%s\n' "${MOCK_GROUP_EXISTS:-true}" ;;
    'identity list') if [[ "${MOCK_IDENTITY_MISSING:-false}" == true ]]; then printf '[]\n'; else printf '[{"id":"/subscriptions/11111111-1111-1111-1111-111111111111/resourceGroups/rg-images/providers/Microsoft.ManagedIdentity/userAssignedIdentities/fixture-test-golden-image-builder","location":"westeurope","principalId":"%s"}]\n' "${MOCK_PRINCIPAL:-33333333-3333-3333-3333-333333333333}"; fi ;;
    'role assignment')
      case "$3" in
        list) printf '%s\n' "${MOCK_ASSIGNMENTS:-[]}" ;;
        create)
          shift 3; local id='' scope='' condition='' description='' principal=''
          while [[ $# -gt 0 ]]; do case "$1" in
            --name) id="$2"; shift 2 ;; --scope) scope="$2"; shift 2 ;; --condition) condition="$2"; shift 2 ;;
            --description) description="$2"; shift 2 ;; --assignee-object-id) principal="$2"; shift 2 ;; *) shift ;; esac; done
          jq -cn --arg id "$id" --arg scope "$scope" --arg condition "$condition" --arg description "$description" --arg principal "$principal" \
            '{name:$id,scope:$scope,condition:$condition,conditionVersion:"2.0",description:$description,principalId:$principal,roleDefinitionId:"/providers/Microsoft.Authorization/roleDefinitions/f58310d9-a9f6-439a-9e8d-f62e7b41a168"}' ;;
        delete)
          shift 3; local delete_id=''
          while [[ $# -gt 0 ]]; do case "$1" in
            --ids) delete_id="$2"; shift 2 ;; --subscription|--output) shift 2 ;;
            --only-show-errors) shift ;; *) return 2 ;; esac; done
          [[ "$delete_id" == "/subscriptions/$TEST_SUBSCRIPTION_ID/"*"/providers/Microsoft.Authorization/roleAssignments/"* ]] || return 2
          printf 'DELETE %s\n' "$delete_id" >&2 ;;
        *) return 1 ;; esac ;;
    *) return 1 ;;
  esac
}
''' + block
        bash = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")
        result = subprocess.run([bash], input=shell, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        assignments = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(assignments), 3)
        for item in assignments:
            self.assertIn("@Request[Microsoft.Authorization/roleAssignments:PrincipalId]", item["condition"])
            self.assertIn("@Resource[Microsoft.Authorization/roleAssignments:PrincipalId]", item["condition"])
            self.assertIn("33333333-3333-3333-3333-333333333333", item["condition"])
        env = dict(os.environ, MOCK_ASSIGNMENTS=json.dumps(assignments))
        deferred = subprocess.run([bash], input=shell, cwd=ROOT,
                                  env=dict(env, MOCK_IDENTITY_MISSING="true"), capture_output=True, text=True)
        self.assertEqual(deferred.returncode, 0, deferred.stderr)
        self.assertIn("delegation pending", deferred.stderr)
        self.assertEqual(deferred.stdout, "")
        self.assertNotIn("DELETE ", deferred.stderr)
        repeated = subprocess.run([bash], input=shell, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(repeated.returncode, 0, repeated.stderr)
        self.assertEqual(repeated.stdout, "")
        assignments[0]["condition"] = "changed"
        env["MOCK_ASSIGNMENTS"] = json.dumps(assignments)
        drift = subprocess.run([bash], input=shell, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(drift.returncode, 0, drift.stderr)
        self.assertEqual(len([json.loads(line) for line in drift.stdout.splitlines()]), 1)
        self.assertEqual(drift.stderr.count("DELETE "), 1)
        self.assertIn(f"DELETE {assignments[0]['scope']}/providers/Microsoft.Authorization/roleAssignments/{assignments[0]['name']}\n",
                      drift.stderr)
        env["MOCK_PRINCIPAL"] = "55555555-5555-5555-5555-555555555555"
        replacement = subprocess.run([bash], input=shell, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(replacement.returncode, 0, replacement.stderr)
        self.assertEqual(len([json.loads(line) for line in replacement.stdout.splitlines()]), 3)
        self.assertEqual(replacement.stderr.count("DELETE "), 3)
        env.pop("MOCK_PRINCIPAL")
        env["MOCK_CONFIG"] = '{"global":{"company_code":"fixture","location":"westeurope"},"compute_gallery":{"enabled":true,"name":"gallery-new","resource_group":"rg-images"},"image_definitions":{"golden":{"enabled":true,"image_builder":{"enabled":true,"source":{"type":"Marketplace"}}}}}'
        moved = subprocess.run([bash], input=shell, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(moved.returncode, 0, moved.stderr)
        self.assertEqual(len([json.loads(line) for line in moved.stdout.splitlines()]), 2)
        self.assertEqual(moved.stderr.count("DELETE "), 2)
        env["MOCK_CONFIG"] = '{"global":{"company_code":"fixture","location":"westeurope"}}'
        assignments.append({"name": "77777777-7777-7777-7777-777777777777",
                            "scope": f"/subscriptions/{SUB}", "principalId": GROUP,
                            "roleDefinitionId": f"/providers/Microsoft.Authorization/roleDefinitions/{ROLE}",
                            "description": "unrelated"})
        env["MOCK_ASSIGNMENTS"] = json.dumps(assignments)
        removed = subprocess.run([bash], input=shell, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(removed.stdout, "")
        self.assertEqual(removed.stderr.count("DELETE "), 3)
        assignments.append(dict(assignments[0], name="66666666-6666-6666-6666-666666666666"))
        env["MOCK_ASSIGNMENTS"] = json.dumps(assignments)
        env.pop("MOCK_CONFIG")
        ambiguous = subprocess.run([bash], input=shell, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertNotEqual(ambiguous.returncode, 0)
        self.assertNotIn("DELETE ", ambiguous.stderr)

    def test_aib_creation_role_is_apply_only_and_group_scoped(self):
        script = (ROOT / "bootstrap/00-bootstrap-all.sh").read_text(encoding="utf-8")
        start = script.index("# Grant identity creation only to APPLY")
        end = script.index("# Initial AIB delegation.", start)
        shell = r'''
set -euo pipefail
workload_targets=(test)
TEST_SUBSCRIPTION_ID="11111111-1111-1111-1111-111111111111"
TEST_STATE_RG=rg-state
declare -A PRINCIPAL_IDS
PRINCIPAL_IDS[test/APPLY]="22222222-2222-2222-2222-222222222222"
workload_config='{"compute_gallery":{"enabled":true,"name":"gallery","resource_group":"rg-images"},"image_definitions":{"golden":{"enabled":true,"image_builder":{"enabled":true}}}}'
az() {
  case "$1 $2 $3" in
    'group exists --subscription') printf 'true\n' ;;
    'role definition list') printf '[]\n' ;;
    'role definition create') jq -e '.Actions == ["Microsoft.ManagedIdentity/userAssignedIdentities/read","Microsoft.ManagedIdentity/userAssignedIdentities/write"]' >/dev/null; printf '44444444-4444-4444-4444-444444444444\n' ;;
    'role assignment list') printf '[]\n' ;;
    'role assignment create') printf '%s\n' "$*" ;;
    *) return 1 ;;
  esac
}
''' + script[start:end]
        bash = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")
        result = subprocess.run([bash, "-c", shell], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--assignee-object-id 22222222-2222-2222-2222-222222222222", result.stdout)
        self.assertIn("/resourceGroups/rg-images", result.stdout)
        self.assertNotIn("rg-state", result.stdout)

    def test_bootstrap_assignment_runs_only_after_authorization(self):
        script = (ROOT / "bootstrap/00-bootstrap-all.sh").read_text(encoding="utf-8")
        identity = script.index('PRINCIPAL_IDS["$target/RG_PROVISIONER"]')
        start = script.index('for target in "${workload_targets[@]}"; do', identity)
        end = script.index("# Configure State permissions", start)
        block = script[start:end]
        shell = r'''
set -euo pipefail
SCRIPT_DIR="$PWD/bootstrap"
REPO_ROOT="$PWD"
TEST_SUBSCRIPTION_ID="11111111-1111-1111-1111-111111111111"
PROD_SUBSCRIPTION_ID="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TEST_STATE_RG=rg-test-state
security_profile=production
SHARED_STATE_RG=rg-prod-state
TEST_BACKEND_POLICY_STATUS='{"status":"POLICY_CONFIGURATION_VERIFIED","subscription":"11111111-1111-1111-1111-111111111111","backend_resource_group":"rg-test-state"}'
SHARED_BACKEND_POLICY_STATUS='{}'
declare -A PRINCIPAL_IDS
PRINCIPAL_IDS[test/RG_PROVISIONER]="22222222-2222-2222-2222-222222222222"
PRINCIPAL_IDS[prod/RG_PROVISIONER]="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
workload_targets=(test)
python() {
  local request
  request=$(</dev/stdin)
  [[ "$MOCK_AUTH" == allow ]] || return 1
  jq -cn --argjson request "$request" '{status:"PROVISIONER_AUTHORIZATION_REVIEWED",principal:$request.principal,subscription:$request.subscription}'
}
az() {
  case "$1 $2 $3" in
    'role definition list') printf '[]\n' ;;
    'role definition create') printf '44444444-4444-4444-4444-444444444444\n' ;;
    'role assignment list') printf '[]\n' ;;
    'role assignment create') printf 'ASSIGNMENT\n' >&2 ;;
    *) return 1 ;;
  esac
}
''' + block
        bash = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")
        with tempfile.NamedTemporaryFile() as handle:
            path = Path(handle.name).resolve().as_posix()
            if len(path) > 2 and path[1] == ":":
                path = "/" + path[0].lower() + path[2:]
            env = dict(os.environ, RG_PROVISIONER_EVIDENCE_TEST=path, RG_PROVISIONER_EVIDENCE_PROD=path)
            env["MOCK_AUTH"] = "allow"
            result = subprocess.run([bash, "-c", shell], cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr.count("ASSIGNMENT"), 1)
            env["MOCK_AUTH"] = "deny"
            result = subprocess.run([bash, "-c", shell], cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("ASSIGNMENT", result.stderr)
            env["MOCK_AUTH"] = "allow"
            env["RG_PROVISIONER_EVIDENCE_TEST"] = path + "-missing"
            result = subprocess.run([bash, "-c", shell], cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("ASSIGNMENT", result.stderr)

    def test_projected_role_and_inherited_excess_permissions(self):
        now = datetime.now(timezone.utc)
        stamp = now.isoformat().replace("+00:00", "Z")
        export = evidence.empty_export()
        export.update(source_id="fixture", collected_at=stamp,
                      coverage=dict.fromkeys(export["coverage"], True))
        export["targets"]["test/network"] = {
            "backend": {"subscription_id": SUB, "resource_group_name": "rg-state", "storage_account_name": "statetest",
                        "container_name": "tfstate", "key": "greenfield/test/network.tfstate"},
            "management_groups": [], "indirect_principals": {}, "identities": {},
            "external_paths": dict.fromkeys(evidence.EXTERNAL_FIELDS, False)}
        assignment_id = f"/subscriptions/{SUB}/providers/Microsoft.Authorization/policyAssignments/cicd-state-backend-rg-deny"
        status = {"status": "POLICY_CONFIGURATION_VERIFIED", "subscription": SUB,
                  "backend_resource_group": "rg-state", "assignment_id": assignment_id}
        attestation = {"effective": True, "verified_at": stamp, "assignment_id": assignment_id}
        role = json.loads((ROOT / "bootstrap/resource-group-provisioner-role.json").read_text())
        kwargs = dict(scope="test", subscription=SUB, backend="rg-state", principal=PRINCIPAL, policy_status=status,
                      lock_verified=True, enforcement_attestation=attestation, role_template=role, now=now)
        self.assertEqual(evidence.authorize_provisioner(export, **kwargs)["status"], "PROVISIONER_AUTHORIZATION_REVIEWED")
        bad = copy.deepcopy(export)
        bad["groups"][GROUP] = {"complete": True, "members": {PRINCIPAL: "ServicePrincipal"}}
        bad["role_definitions"][ROLE] = {"name": "Excess role", "permissions": [{"actions": ["Microsoft.Authorization/locks/delete"],
            "notActions": [], "dataActions": [], "notDataActions": []}]}
        bad["assignments"].append({"principal_id": GROUP, "principal_type": "Group", "scope": f"/subscriptions/{SUB}",
                                   "role_id": ROLE, "conditional": False})
        with self.assertRaisesRegex(ValueError, "locks/delete"):
            evidence.authorize_provisioner(bad, **kwargs)
        with self.assertRaisesRegex(ValueError, "protection"):
            evidence.authorize_provisioner(export, **dict(kwargs, lock_verified=False))
        with self.assertRaisesRegex(ValueError, "protection"):
            evidence.authorize_provisioner(export, **dict(kwargs, enforcement_attestation={}))
        wrong_role = copy.deepcopy(role)
        wrong_role["Actions"].append("Microsoft.Authorization/roleAssignments/write")
        with self.assertRaisesRegex(ValueError, "role permissions"):
            evidence.authorize_provisioner(export, **dict(kwargs, role_template=wrong_role))
        incomplete = copy.deepcopy(export)
        incomplete["coverage"]["groups"] = False
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            evidence.authorize_provisioner(incomplete, **kwargs)


if __name__ == "__main__": unittest.main()
