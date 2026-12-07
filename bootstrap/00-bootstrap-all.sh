#!/usr/bin/env bash
#
# 00-bootstrap-all.sh
#
# Orchestrates the one-time bootstrap (see docs/deployment-guide.md) by
# running the scripts in this folder in sequence, reading shared parameters
# from the environment parameter files (via the scope values loader) instead of repeating them on the command
# line:
#
#   1. 01-setup-azure-backend.sh  - creates the TWO Terraform state backends
#                                 (shared: tenant+prod, and a separate one
#                                 for test - see global.state_backend)
#   2. 02-setup-github-oidc.sh    - creates THREE separate Entra ID App
#                                 Registrations (tenant / test / prod),
#                                 their OIDC federation, and (per-target)
#                                 either Microsoft Graph application
#                                 permissions (tenant) or a custom RBAC role
#                                 assignment (test, prod) - see
#                                 docs/security-and-permissions.md
#   3. 03-setup-github-repo.sh    - configures GitHub repo variables for all
#                                 three identities, the tenant/test/prod
#                                 Environments, and branch protection
#
# Usage:
#   ./bootstrap/00-bootstrap-all.sh --scope test --prepare-authorization \
#     --authorization-file /absolute/path/test-preparation.json [--values-file path-to-tenant-values.yaml]
#
# Requires: az CLI (az login), GitHub CLI (gh auth login), Python with PyYAML, and jq, all
# already set up with sufficient privileges - see each script's own header
# comment for the exact roles/permissions required.
#
# Re-running is safe: every step below is idempotent (az/gh resource
# create-or-update), so 00-bootstrap-all.sh can also be used to reconcile
# drift in the bootstrap layer itself, not just for the very first run.

set -euo pipefail

PREPARE_AUTHORIZATION=false
CONTINUE_AUTHORIZATION=false
BOOTSTRAP_SCOPE=all
AUTHORIZATION_FILE=""
bootstrap_args=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --prepare-authorization) PREPARE_AUTHORIZATION=true; shift ;;
    --continue-authorization) CONTINUE_AUTHORIZATION=true; shift ;;
    --scope) [[ $# -ge 2 && "$2" =~ ^[a-z][a-z0-9-]{0,31}$ ]] || { echo "Invalid bootstrap scope." >&2; exit 2; }; BOOTSTRAP_SCOPE="$2"; shift 2 ;;
    --authorization-file) [[ $# -ge 2 ]] || { echo "Missing authorization file." >&2; exit 2; }; AUTHORIZATION_FILE="$2"; shift 2 ;;
    *) bootstrap_args+=("$1"); shift ;;
  esac
done
set -- "${bootstrap_args[@]}"

if [[ "$BOOTSTRAP_SCOPE" == all ]]; then
  echo "Combined tenant/production bootstrap remains disabled; select one workload environment." >&2
  exit 2
fi
if [[ "$PREPARE_AUTHORIZATION" == "$CONTINUE_AUTHORIZATION" ]]; then
  echo "Select exactly one authorization phase." >&2
  exit 2
fi
if [[ "$AUTHORIZATION_FILE" != /* || ! -f "$AUTHORIZATION_FILE" ]]; then
  echo "An absolute environment authorization file is required." >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
for tool in az python jq; do
  command -v "$tool" >/dev/null || { echo "Install $tool and add it to PATH before bootstrapping." >&2; exit 1; }
done
if [[ "$CONTINUE_AUTHORIZATION" == true ]]; then
  command -v gh >/dev/null || { echo "Install gh before continuing bootstrap." >&2; exit 1; }
fi
environment_config=$(python "${REPO_ROOT}/scripts/deployment_contract.py" environment "$BOOTSTRAP_SCOPE")
security_profile=$(jq -er '.security_profile' <<<"$environment_config")
identity_prefix=$(jq -er '.identity_prefix' <<<"$environment_config")
if [[ "$security_profile" != nonproduction ]]; then
  echo "Production cutover remains disabled." >&2
  exit 2
fi
python "${REPO_ROOT}/scripts/scope_values.py" --security-gate
tenant_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope tenant --all-domains --require-values --test-preparation "$@")
workload_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope "$BOOTSTRAP_SCOPE" --all-domains --require-values)
workload_targets=("$BOOTSTRAP_SCOPE")
identity_targets=("$BOOTSTRAP_SCOPE")

# Resolve Terraform-owned groups before any provisioning or role assignment.
# This is an inventory only; Terraform remains the resource group owner.
for workload_target in "${workload_targets[@]}"; do
  workload_request=$(printf '%s\n%s\n' "$workload_config" "$tenant_config" | jq -ce -s --arg scope "$workload_target" \
    'if length == 2 and (.[0] | type == "object") and (.[1] | type == "object") then {scope:$scope,config:.[0],tenant:.[1]} else error("Invalid workload configuration") end')
  workload_scopes=$(python "${REPO_ROOT}/scripts/resolve_workload_scopes.py" <<<"$workload_request")
  TEST_WORKLOAD_SCOPES="$workload_scopes"
done

GITHUB_ORG=$(jq -e -r '.global.bootstrap.github.org' <<<"$tenant_config")
GITHUB_REPO=$(jq -e -r '.global.bootstrap.github.repo' <<<"$tenant_config")
DEFAULT_BRANCH=$(jq -e -r '.global.bootstrap.github.default_branch' <<<"$tenant_config")
# TEST can use its own reviewers without configuring production reviewers.
if [[ "$security_profile" == nonproduction ]]; then
  mapfile -t PROD_REVIEWERS < <(jq -r '.global.bootstrap.github.test_reviewers[]?' <<<"$tenant_config" | grep -v '^__.*__$' || true)
else
  mapfile -t PROD_REVIEWERS < <(jq -r '.global.bootstrap.github.prod_reviewers[]' <<<"$tenant_config" | grep -v '^__.*__$' || true)
fi

TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$tenant_config")
TEST_TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$workload_config")
TEST_SUBSCRIPTION_ID=$(jq -e -r '.global.subscription_id' <<<"$workload_config")

TEST_STATE_RG=$(jq -e -r '.global.state_backend.resource_group_name' <<<"$workload_config")
TEST_STATE_LOCATION=$(jq -e -r '.global.location' <<<"$workload_config")
TEST_STATE_ACCOUNT=$(jq -e -r '.global.state_backend.storage_account_name' <<<"$workload_config")
TEST_STATE_CONTAINER=$(jq -e -r '.global.state_backend.container_name' <<<"$workload_config")
TEST_STATE_SKU=$(jq -e -r '.global.bootstrap.state_storage_sku // "Standard_ZRS"' <<<"$workload_config")

required_values=(GITHUB_ORG GITHUB_REPO DEFAULT_BRANCH TENANT_ID TEST_TENANT_ID TEST_STATE_RG TEST_STATE_LOCATION TEST_STATE_ACCOUNT TEST_STATE_CONTAINER TEST_SUBSCRIPTION_ID)
for required in "${required_values[@]}"; do
  if [[ -z "${!required}" || "${!required}" == __*__ || "${!required}" == *'{{'* ]]; then
    echo "Error: ${required} is empty or still a placeholder in the environment YAML." >&2
    exit 1
  fi
done
if [[ "$PREPARE_AUTHORIZATION" != true && ${#PROD_REVIEWERS[@]} -eq 0 ]]; then
  echo "Error: configure at least one reviewer for the selected bootstrap scope." >&2
  exit 1
fi
if [[ "${TENANT_ID}" != "${TEST_TENANT_ID}" ]]; then
  echo "Error: tenant and workload must use the same tenant ID for this bootstrap." >&2
  exit 1
fi

# This operator authorization permits preparation only. It is not evidence of
# effective Azure policy enforcement and never authorizes privileged roles.
authorization_now=$(date -u +%s)
authorization_phase=prepare-authorization
if [[ "$CONTINUE_AUTHORIZATION" == true ]]; then authorization_phase=bootstrap-continuation; fi
if ! authorization_valid=$(jq -e --arg scope "$BOOTSTRAP_SCOPE" --arg tenant "$TENANT_ID" --arg subscription "$TEST_SUBSCRIPTION_ID" \
  --arg group "$TEST_STATE_RG" --arg account "$TEST_STATE_ACCOUNT" --arg container "$TEST_STATE_CONTAINER" \
  --arg repository "${GITHUB_ORG}/${GITHUB_REPO}" --arg phase "$authorization_phase" --argjson now "$authorization_now" '
  (keys | sort) == (["approval_id", "backend_container", "backend_resource_group", "backend_storage_account", "expires_at", "phase", "repository", "reviewed_at", "scope", "subscription_id", "tenant_id"] | sort) and
  .scope == $scope and .phase == $phase and
  (.approval_id | type == "string" and test("^[A-Z0-9][A-Z0-9-]{2,63}$")) and
  (.tenant_id | ascii_downcase) == ($tenant | ascii_downcase) and
  (.subscription_id | ascii_downcase) == ($subscription | ascii_downcase) and
  (.backend_resource_group | ascii_downcase) == ($group | ascii_downcase) and
  .backend_storage_account == $account and .backend_container == $container and
  (.repository | ascii_downcase) == ($repository | ascii_downcase) and
  (try ((.reviewed_at | fromdateiso8601) as $reviewed | (.expires_at | fromdateiso8601) as $expires |
       $reviewed <= $now and $now < $expires and $expires <= $reviewed + 3600) catch false)
' < "$AUTHORIZATION_FILE"); then
  echo "Bootstrap authorization is invalid, expired or does not match the resolved configuration." >&2
  exit 2
fi
[[ "$authorization_valid" == true ]] || { echo "Bootstrap authorization is invalid." >&2; exit 2; }

if [[ "$CONTINUE_AUTHORIZATION" == true ]]; then
  repository_info=$(gh api "repos/${GITHUB_ORG}/${GITHUB_REPO}")
  export CICD_REPOSITORY_ID CICD_REPOSITORY_OWNER_ID CICD_IMMUTABLE_SUBJECT_PREFIX
  CICD_REPOSITORY_ID=$(jq -er '.id | select(type == "number" and . > 0) | tostring' <<<"$repository_info")
  CICD_REPOSITORY_OWNER_ID=$(jq -er '.owner.id | select(type == "number" and . > 0) | tostring' <<<"$repository_info")
  oidc_settings=$(gh api "repos/${GITHUB_ORG}/${GITHUB_REPO}/actions/oidc/customization/sub")
  CICD_IMMUTABLE_SUBJECT_PREFIX=$(jq -er 'select(.use_default == true and .use_immutable_subject == true) | .sub_claim_prefix' <<<"$oidc_settings")
  [[ "$CICD_IMMUTABLE_SUBJECT_PREFIX" == "repo:${GITHUB_ORG}@${CICD_REPOSITORY_OWNER_ID}/${GITHUB_REPO}@${CICD_REPOSITORY_ID}" ]] || {
    echo "Repository OIDC configuration does not match the reviewed immutable subject." >&2; exit 1;
  }
fi

ENTRA_TENANT_ID=$(az account show --query tenantId -o tsv)
if [[ "${ENTRA_TENANT_ID,,}" != "${TENANT_ID,,}" ]]; then
  echo "Error: the active Azure tenant does not match the environment YAML." >&2
  exit 1
fi

oidc_template=""
if [[ "$PREPARE_AUTHORIZATION" != true ]]; then
  oidc_template=$(gh api "repos/${GITHUB_ORG}/${GITHUB_REPO}/actions/oidc/customization/sub")
fi
if [[ -n "$oidc_template" ]] && ! jq -e '
  .use_default == true or
  (.use_default == false and .include_claim_keys == ["repo", "environment", "job_workflow_ref"])
' <<<"$oidc_template" >/dev/null; then
  echo "Repository OIDC subject customization is neither default nor the approved workflow-isolated template." >&2
  exit 2
fi
if [[ -n "$oidc_template" && -z "${CICD_IMMUTABLE_SUBJECT_PREFIX:-}" ]] && jq -e '.use_default == true' <<<"$oidc_template" >/dev/null; then
  verify_existing_federated_trust() {
    local environment="$1" variable="$2" workflow="$3" client_id subject credentials
    client_id=$(gh variable get "$variable" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" 2>/dev/null || true)
    [[ "$client_id" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]] || {
      echo "Cannot safely change repository OIDC subjects: $environment/$variable is missing or invalid." >&2
      return 1
    }
    subject="repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${environment}:job_workflow_ref:${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/${workflow}@refs/heads/${DEFAULT_BRANCH}"
    credentials=$(az ad app federated-credential list --id "$client_id" --output json --only-show-errors)
    jq -e --arg subject "$subject" '
      any(.[]; .issuer == "https://token.actions.githubusercontent.com"
        and .subject == $subject
        and .audiences == ["api://AzureADTokenExchange"])
    ' <<<"$credentials" >/dev/null || {
      echo "Cannot safely change repository OIDC subjects: $environment lacks the exact $workflow trust." >&2
      return 1
    }
  }
  verify_optional_federated_trust() {
    local environment="$1" variable="$2" workflow="$3" client_id
    client_id=$(gh variable get "$variable" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" 2>/dev/null || true)
    [[ -z "$client_id" ]] || verify_existing_federated_trust "$environment" "$variable" "$workflow"
  }

  for role in PLAN APPLY; do
    role_lower="${role,,}"
    verify_existing_federated_trust "tenant" "ARM_CLIENT_ID_${role}" "terraform-${role_lower}.yml"
    verify_existing_federated_trust "prod-${role_lower}" "ARM_CLIENT_ID_${role}" "terraform-${role_lower}.yml"
  done
  verify_existing_federated_trust "prod-rg-provisioner" ARM_CLIENT_ID_RG_PROVISIONER terraform-provision.yml
  verify_optional_federated_trust "prod-runner-admin" RUNNER_ADMIN_CLIENT_ID runner-admin.yml
  verify_optional_federated_trust "prod-runner-initialize" RUNNER_INITIALIZE_CLIENT_ID runner-admin.yml
  verify_optional_federated_trust "prod-runner-destroy" RUNNER_DESTROY_CLIENT_ID runner-admin.yml
fi

echo
echo "==> Step 1/3: 01-setup-azure-backend.sh (${BOOTSTRAP_SCOPE})"
az account set --subscription "${TEST_SUBSCRIPTION_ID}"
"${SCRIPT_DIR}/01-setup-azure-backend.sh" \
  -g "${TEST_STATE_RG}" \
  -l "${TEST_STATE_LOCATION}" \
  -s "${TEST_STATE_ACCOUNT}" \
  -c "${TEST_STATE_CONTAINER}" \
  -k "${TEST_STATE_SKU}"

# The backend resource group remains independently protected against deletion.
# Verify an existing lock rather than silently replacing a different lock.
ensure_backend_lock() {
  local subscription="$1" resource_group="$2" locks count expected_id
  expected_id="/subscriptions/${subscription}/resourceGroups/${resource_group}/providers/Microsoft.Authorization/locks/cicd-state-backend-protection"
  locks=$(az lock list --subscription "$subscription" --resource-group "$resource_group" --output json --only-show-errors)
  count=$(MSYS_NO_PATHCONV=1 jq --arg id "$expected_id" '[.[] | select((.id | ascii_downcase) == ($id | ascii_downcase) and .level == "CanNotDelete")] | length' <<<"$locks")
  if [[ "$count" == 0 ]]; then
    if [[ "$(MSYS_NO_PATHCONV=1 jq -r --arg id "$expected_id" 'any(.[]; (.id | ascii_downcase) == ($id | ascii_downcase))' <<<"$locks")" == true ]]; then
      echo "Backend lock exists with an unexpected level." >&2; return 1
    fi
    az lock create --subscription "$subscription" --resource-group "$resource_group" \
      --name "cicd-state-backend-protection" --lock-type CanNotDelete --only-show-errors --output none
  elif [[ "$count" != 1 ]]; then
    echo "Backend lock resolution is ambiguous." >&2; return 1
  fi
  locks=$(az lock list --subscription "$subscription" --resource-group "$resource_group" --output json --only-show-errors)
  count=$(MSYS_NO_PATHCONV=1 jq --arg id "$expected_id" '[.[] | select((.id | ascii_downcase) == ($id | ascii_downcase) and .level == "CanNotDelete")] | length' <<<"$locks")
  if [[ "$count" != 1 ]]; then
    echo "Backend deletion lock could not be verified." >&2; return 1
  fi
}
ensure_backend_lock "$TEST_SUBSCRIPTION_ID" "$TEST_STATE_RG"

# Configuration verification is not proof of effective enforcement; live
# authorization remains blocked until independent Azure validation completes.
test_policy_request=$(jq -cn --arg subscription "$TEST_SUBSCRIPTION_ID" --arg backend "$TEST_STATE_RG" '{subscription:$subscription,backend:$backend}')
TEST_BACKEND_POLICY_STATUS=$(python "${REPO_ROOT}/scripts/backend_policy_assignment.py" "${SCRIPT_DIR}/backend-resource-group-policy.json" <<<"$test_policy_request")

# Each target has an independent PLAN and APPLY principal.
declare -A CLIENT_IDS PRINCIPAL_IDS
for target in "${identity_targets[@]}"; do
  config="$workload_config"; subscription="$TEST_SUBSCRIPTION_ID"; state_rg="$TEST_STATE_RG"; state_account="$TEST_STATE_ACCOUNT"; state_container="$TEST_STATE_CONTAINER"
  container_scope="/subscriptions/${subscription}/resourceGroups/${state_rg}/providers/Microsoft.Storage/storageAccounts/${state_account}/blobServices/default/containers/${state_container}"
  for identity_role in PLAN APPLY; do
    role_lower="${identity_role,,}"
    app_name="${identity_prefix}-${role_lower}"
    environment=$(jq -er --arg key "github_${role_lower}_environment" '.[$key]' <<<"$environment_config")
    subject="repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${environment}:job_workflow_ref:${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/terraform-${role_lower}.yml@refs/heads/${DEFAULT_BRANCH}"
    args=(--target "$target" -o "$GITHUB_ORG" -r "$GITHUB_REPO" -a "$app_name" -b "$DEFAULT_BRANCH" --identity-role "$identity_role" --federated-subject "$subject")
    if [[ "$target" != tenant ]]; then args+=(-s "$subscription"); fi
    identity=$("${SCRIPT_DIR}/02-setup-github-oidc.sh" "${args[@]}")
    CLIENT_IDS["$target/$identity_role"]=$(jq -er '.client_id' <<<"$identity")
    PRINCIPAL_IDS["$target/$identity_role"]=$(jq -er '.principal_object_id' <<<"$identity")
  done
  if [[ "${CLIENT_IDS[$target/PLAN],,}" == "${CLIENT_IDS[$target/APPLY],,}" || "${PRINCIPAL_IDS[$target/PLAN],,}" == "${PRINCIPAL_IDS[$target/APPLY],,}" ]]; then
    echo "PLAN and APPLY identities must be distinct for $target." >&2; exit 1
  fi
  if [[ "$target" != tenant ]]; then
    provisioner_name="${identity_prefix}-rg-provisioner"
    image_name="${identity_prefix}-image-build"
    for other in PLAN APPLY; do
      other_name="${identity_prefix}-${other,,}"
      [[ "${provisioner_name,,}" != "${other_name,,}" ]] || { echo "Provisioner app name must be distinct." >&2; exit 1; }
    done
    [[ "${provisioner_name,,}" != "${image_name,,}" ]] || { echo "Provisioner app name must be distinct." >&2; exit 1; }
    provisioner_environment=$(python "${REPO_ROOT}/scripts/deployment_contract.py" rg-provisioner-environment "$target")
    subject="repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${provisioner_environment}:job_workflow_ref:${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/terraform-provision.yml@refs/heads/${DEFAULT_BRANCH}"
    identity=$("${SCRIPT_DIR}/02-setup-github-oidc.sh" --target "$target" -o "$GITHUB_ORG" -r "$GITHUB_REPO" -a "$provisioner_name" -b "$DEFAULT_BRANCH" -s "$subscription" --identity-role RG_PROVISIONER --federated-subject "$subject")
    CLIENT_IDS["$target/RG_PROVISIONER"]=$(jq -er '.client_id' <<<"$identity")
    PRINCIPAL_IDS["$target/RG_PROVISIONER"]=$(jq -er '.principal_object_id' <<<"$identity")
    for other in PLAN APPLY; do
      [[ "${CLIENT_IDS[$target/RG_PROVISIONER],,}" != "${CLIENT_IDS[$target/$other],,}" && "${PRINCIPAL_IDS[$target/RG_PROVISIONER],,}" != "${PRINCIPAL_IDS[$target/$other],,}" ]] || { echo "Provisioner identity must be distinct." >&2; exit 1; }
    done
  fi

done

if [[ "$PREPARE_AUTHORIZATION" == true ]]; then
  for target in "${workload_targets[@]}"; do
    jq -cn --arg scope "$target" --arg plan_client_id "${CLIENT_IDS[$target/PLAN]}" --arg plan_object_id "${PRINCIPAL_IDS[$target/PLAN]}" \
      --arg apply_client_id "${CLIENT_IDS[$target/APPLY]}" --arg apply_object_id "${PRINCIPAL_IDS[$target/APPLY]}" \
      --arg client_id "${CLIENT_IDS[$target/RG_PROVISIONER]}" --arg principal_object_id "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}" \
      '{scope:$scope,plan:{client_id:$plan_client_id,principal_object_id:$plan_object_id},apply:{client_id:$apply_client_id,principal_object_id:$apply_object_id},rg_provisioner:{client_id:$client_id,principal_object_id:$principal_object_id}}'
  done
  echo "Authorization preparation complete. Review the backend protection before continuing." >&2
  exit 0
fi

# The evidence file must be independently collected and reviewed before any
# provisioner role is created or assigned.
for target in "${workload_targets[@]}"; do
  subscription="$TEST_SUBSCRIPTION_ID"; backend="$TEST_STATE_RG"; policy_status="$TEST_BACKEND_POLICY_STATUS"
  evidence_var="RG_PROVISIONER_EVIDENCE_${target^^}"
  evidence_file="${!evidence_var:-}"
  [[ "$evidence_file" == /* && -f "$evidence_file" ]] || { echo "An absolute provisioner evidence file is required for $target." >&2; exit 1; }
  request=$(jq -cn --arg scope "$target" --arg subscription "$subscription" --arg backend "$backend" \
    --arg principal "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}" --arg evidence_file "$evidence_file" \
    --argjson policy_status "$policy_status" '{scope:$scope,subscription:$subscription,backend:$backend,principal:$principal,evidence_file:$evidence_file,policy_status:$policy_status,lock_verified:true}')
  authorization=$(python "${REPO_ROOT}/scripts/state_security_evidence.py" --authorize-provisioner <<<"$request")
  jq -e --arg principal "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}" --arg subscription "$subscription" \
    '.status == "PROVISIONER_AUTHORIZATION_REVIEWED" and .principal == $principal and .subscription == $subscription' <<<"$authorization" >/dev/null
  jq -e --arg subscription "$subscription" --arg backend "$backend" \
    '.status == "POLICY_CONFIGURATION_VERIFIED" and (.subscription | ascii_downcase) == ($subscription | ascii_downcase) and (.backend_resource_group | ascii_downcase) == ($backend | ascii_downcase)' <<<"$policy_status" >/dev/null
  role_name="CICD Foundation Resource Group Provisioner"
  role_definition=$(sed "s|__BOOTSTRAP_SUBSCRIPTION_ID__|${subscription}|g" "${SCRIPT_DIR}/resource-group-provisioner-role.json")
  definitions=$(az role definition list --subscription "$subscription" --name "$role_name" --output json --only-show-errors)
  role_count=$(jq -er 'length' <<<"$definitions")
  if [[ "$role_count" == 0 ]]; then
    role_id=$(az role definition create --subscription "$subscription" --role-definition @- --query name -o tsv --only-show-errors <<<"$role_definition")
  elif [[ "$role_count" == 1 ]]; then
    jq -e --argjson expected "$role_definition" --arg subscription "/subscriptions/$subscription" '
      .[0] | (.permissions | length == 1) and
      ((.permissions[0].actions | sort) == ($expected.Actions | sort)) and
      ((.permissions[0].notActions // []) == []) and ((.permissions[0].dataActions // []) == []) and
      ((.permissions[0].notDataActions // []) == []) and
      any(.assignableScopes[]; ascii_downcase == ($subscription | ascii_downcase))' <<<"$definitions" >/dev/null || { echo "Provisioner role differs from the reviewed definition." >&2; exit 1; }
    role_id=$(jq -er '.[0].name' <<<"$definitions")
  else
    echo "Ambiguous provisioner role definition." >&2; exit 1
  fi
  [[ "$role_id" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]] || { echo "Invalid provisioner role ID." >&2; exit 1; }
  assignment_scope="/subscriptions/$subscription"
  existing=$(az role assignment list --subscription "$subscription" --assignee "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}" --role "$role_id" --scope "$assignment_scope" --output json --only-show-errors)
  if ! jq -e --arg scope "$assignment_scope" --arg principal "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}" --arg role "$role_id" '
    any(.[]; (.scope | ascii_downcase) == ($scope | ascii_downcase) and (.principalId | ascii_downcase) == ($principal | ascii_downcase)
      and ((.roleDefinitionId | ascii_downcase) | endswith("/" + ($role | ascii_downcase))) and (.condition == null or .condition == ""))' <<<"$existing" >/dev/null; then
    az role assignment create --subscription "$subscription" --assignee-object-id "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}" \
      --assignee-principal-type ServicePrincipal --role "$role_id" --scope "$assignment_scope" --only-show-errors --output none
  fi
done

# Existing environment protection setup is retained without shared client variables.
# State initialization is performed separately by the protected workflow.
for target in "${identity_targets[@]}"; do
  subscription="$TEST_SUBSCRIPTION_ID"
  container_scope="/subscriptions/${subscription}/resourceGroups/${TEST_STATE_RG}/providers/Microsoft.Storage/storageAccounts/${TEST_STATE_ACCOUNT}/blobServices/default/containers/${TEST_STATE_CONTAINER}"
  writer_definition=$(sed "s|__BOOTSTRAP_SUBSCRIPTION_ID__|${subscription}|g" "${SCRIPT_DIR}/state-writer-role.json")
  writers=$(az role definition list --subscription "$subscription" --name "CICD Foundation State Writer" --output json --only-show-errors)
  writer_count=$(jq -er 'length' <<<"$writers")
  if [[ "$writer_count" == 0 ]]; then
    az role definition create --subscription "$subscription" --role-definition @- --output none <<<"$writer_definition"
  elif [[ "$writer_count" == 1 ]]; then
    jq -e --argjson expected "$writer_definition" --arg subscription "/subscriptions/$subscription" '
      .[0] | (.permissions | length == 1) and
      ((.permissions[0].actions | sort) == ($expected.Actions | sort)) and
      ((.permissions[0].notActions // [] | sort) == ($expected.NotActions | sort)) and
      ((.permissions[0].dataActions | sort) == ($expected.DataActions | sort)) and
      ((.permissions[0].notDataActions // [] | sort) == ($expected.NotDataActions | sort)) and
      any(.assignableScopes[]; ascii_downcase == ($subscription | ascii_downcase))' <<<"$writers" >/dev/null || { echo "State writer role differs from the expected definition." >&2; exit 1; }
  else
    echo "Ambiguous State writer role definition." >&2; exit 1
  fi
  for identity_role in PLAN APPLY RG_PROVISIONER; do
    state_role="CICD Foundation State Writer"
    if [[ "$identity_role" == PLAN ]]; then state_role="Storage Blob Data Reader"; fi
    principal="${PRINCIPAL_IDS[$target/$identity_role]}"
    assignments=$(az role assignment list --subscription "$subscription" --assignee "$principal" --role "$state_role" --scope "$container_scope" --output json --only-show-errors)
    count=$(jq -er --arg scope "$container_scope" --arg principal "$principal" --arg role "$state_role" '
      [.[] | select((.scope | ascii_downcase) == ($scope | ascii_downcase) and (.principalId | ascii_downcase) == ($principal | ascii_downcase) and .roleDefinitionName == $role and (.condition == null or .condition == ""))] | length' <<<"$assignments")
    if [[ "$count" == 0 ]]; then
      az role assignment create --subscription "$subscription" --assignee-object-id "$principal" --assignee-principal-type ServicePrincipal --role "$state_role" --scope "$container_scope" --only-show-errors --output none
    elif [[ "$count" != 1 ]]; then
      echo "Ambiguous State role assignment." >&2; exit 1
    fi
  done
  admin_client=$(gh variable get RUNNER_ADMIN_CLIENT_ID --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "${target}-runner-admin" 2>/dev/null || true)
  if [[ -n "$admin_client" ]]; then
    [[ "$admin_client" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]] || { echo "Invalid runner administration client ID." >&2; exit 1; }
    admin_principal=$(az ad sp show --id "$admin_client" --query id -o tsv --only-show-errors)
    [[ "$admin_principal" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]] || { echo "Invalid runner administration principal ID." >&2; exit 1; }
    assignments=$(az role assignment list --subscription "$subscription" --assignee "$admin_principal" --role "Storage Blob Data Reader" --scope "$container_scope" --output json --only-show-errors)
    count=$(jq -er --arg scope "$container_scope" --arg principal "$admin_principal" '[.[] | select((.scope | ascii_downcase) == ($scope | ascii_downcase) and (.principalId | ascii_downcase) == ($principal | ascii_downcase) and .roleDefinitionName == "Storage Blob Data Reader" and (.condition == null or .condition == ""))] | length' <<<"$assignments")
    if [[ "$count" == 0 ]]; then
      az role assignment create --subscription "$subscription" --assignee-object-id "$admin_principal" --assignee-principal-type ServicePrincipal --role "Storage Blob Data Reader" --scope "$container_scope" --only-show-errors --output none
    elif [[ "$count" != 1 ]]; then
      echo "Ambiguous runner administration State reader assignment." >&2; exit 1
    fi
  fi
done

REVIEWER_ARGS=()
for reviewer in "${PROD_REVIEWERS[@]}"; do REVIEWER_ARGS+=(-u "$reviewer"); done
"${SCRIPT_DIR}/03-setup-github-repo.sh" --role-identities-only -o "$GITHUB_ORG" -r "$GITHUB_REPO" -b "$DEFAULT_BRANCH" \
  --scope "$BOOTSTRAP_SCOPE" --client-id "${CLIENT_IDS[$BOOTSTRAP_SCOPE/APPLY]}" --tenant-id "$ENTRA_TENANT_ID" \
  --subscription-id "$TEST_SUBSCRIPTION_ID" "${REVIEWER_ARGS[@]}"

repository_info=$(gh api "repos/${GITHUB_ORG}/${GITHUB_REPO}")
repository_id=$(jq -er '.id | select(type == "number" and . > 0) | tostring' <<<"$repository_info")
repository_owner_id=$(jq -er '.owner.id | select(type == "number" and . > 0) | tostring' <<<"$repository_info")
tenant_values_file="${CONFIG_VALUES_TENANT_FILE:-${REPO_ROOT}/values/tenant.yaml}"
for ((index=1; index<=$#; index++)); do
  if [[ "${!index}" == --values-file ]]; then
    index=$((index+1)); [[ $index -le $# ]] || exit 2
    tenant_values_file="${!index}"
  fi
done
values_scope=$(jq -er '.values_scope' <<<"$environment_config")
values_key="${values_scope^^}"; values_key="${values_key//-/_}"
values_variable="CONFIG_VALUES_${values_key}_FILE"
workload_values_file="${!values_variable:-${REPO_ROOT}/values/${values_scope}.yaml}"
[[ -f "$tenant_values_file" && -f "$workload_values_file" ]] || { echo "Missing local values file." >&2; exit 1; }
plan_environment=$(python "${REPO_ROOT}/scripts/deployment_contract.py" workflow-environment "$BOOTSTRAP_SCOPE" plan)
apply_environment=$(python "${REPO_ROOT}/scripts/deployment_contract.py" workflow-environment "$BOOTSTRAP_SCOPE" apply)
provision_environment=$(python "${REPO_ROOT}/scripts/deployment_contract.py" rg-provisioner-environment "$BOOTSTRAP_SCOPE")
mapfile -t bootstrap_scopes < <(printf '%s\n' "$plan_environment" "$apply_environment" "$provision_environment" | sort -u)
for environment in "${bootstrap_scopes[@]}"; do
  gh secret set CONFIG_VALUES_TENANT --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" < "$tenant_values_file"
  gh secret set "CONFIG_VALUES_${values_key}" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" < "$workload_values_file"
done
mapfile -t deployment_scopes < <(printf '%s\n' "$plan_environment" "$apply_environment" | sort -u)
missing_keys=0
for environment in "${deployment_scopes[@]}"; do
  names=$(gh secret list --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --json name)
  if ! jq -e 'any(.[]; .name == "TF_PLAN_ENCRYPTION_KEY")' <<<"$names" >/dev/null; then missing_keys=$((missing_keys+1)); fi
  gh variable set DEPLOYMENT_REPOSITORY_ID --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "$repository_id"
  gh variable set DEPLOYMENT_REPOSITORY_OWNER_ID --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "$repository_owner_id"
done
if [[ "$missing_keys" -gt 0 ]]; then
  [[ "$missing_keys" -eq "${#deployment_scopes[@]}" ]] || { echo "Plan encryption key must be shared between plan and apply scopes." >&2; exit 1; }
  plan_key=$(python -c 'import secrets; print(secrets.token_urlsafe(48))')
  for environment in "${deployment_scopes[@]}"; do
    printf '%s' "$plan_key" | gh secret set TF_PLAN_ENCRYPTION_KEY --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment"
  done
  unset plan_key
fi

for target in "${identity_targets[@]}"; do
  for identity_role in PLAN APPLY; do
    environment=$(python "${REPO_ROOT}/scripts/deployment_contract.py" workflow-environment "$target" "${identity_role,,}")
    gh variable set "ARM_CLIENT_ID_${identity_role}" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "${CLIENT_IDS[$target/$identity_role]}"
    if [[ "$identity_role" == PLAN ]]; then other_role=APPLY; else other_role=PLAN; fi
    gh variable set "DEPLOYMENT_OTHER_ROLE_CLIENT_ID_${identity_role}" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "${CLIENT_IDS[$target/$other_role]}"
    subject="repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${environment}:job_workflow_ref:${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/terraform-${identity_role,,}.yml@refs/heads/${DEFAULT_BRANCH}"
    if [[ -n "${CICD_IMMUTABLE_SUBJECT_PREFIX:-}" ]]; then subject="${CICD_IMMUTABLE_SUBJECT_PREFIX}:environment:${environment}"; fi
    gh variable set "DEPLOYMENT_OIDC_SUBJECT_${identity_role}" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "$subject"
  done
done

for target in "${workload_targets[@]}"; do
  provision_env=$(python "${REPO_ROOT}/scripts/deployment_contract.py" rg-provisioner-environment "$target")
  gh variable set ARM_CLIENT_ID_RG_PROVISIONER --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$provision_env" --body "${CLIENT_IDS[$target/RG_PROVISIONER]}"
  gh variable set RG_PROVISIONER_OBJECT_ID --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$provision_env" --body "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}"
  for identity_role in PLAN APPLY; do
    gh variable set "${identity_role}_CLIENT_ID" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$provision_env" --body "${CLIENT_IDS[$target/$identity_role]}"
    gh variable set "${identity_role}_OBJECT_ID" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$provision_env" --body "${PRINCIPAL_IDS[$target/$identity_role]}"
  done
done

pending_workload_rbac=false
for target in "${workload_targets[@]}"; do
  workload_groups="$TEST_WORKLOAD_SCOPES"; subscription="$TEST_SUBSCRIPTION_ID"; backend="$TEST_STATE_RG"
  request=$(jq -cn --arg scope "$target" --arg subscription "$subscription" --arg backend "$backend" --argjson groups "$workload_groups" \
    --arg plan "${PRINCIPAL_IDS[$target/PLAN]}" --arg apply "${PRINCIPAL_IDS[$target/APPLY]}" \
    '{scope:$scope,subscription:$subscription,backend:$backend,groups:$groups,plan:$plan,apply:$apply}')
  status=0
  report=$(python "${REPO_ROOT}/scripts/assign_workload_rbac.py" "${SCRIPT_DIR}/azure-custom-role.json" <<<"$request") || status=$?
  if [[ "$status" -ne 0 && "$status" -ne 2 ]]; then exit "$status"; fi
  echo "Workload RBAC [$target]: $report"
  if [[ "$status" -eq 2 ]]; then pending_workload_rbac=true; fi
done
if [[ "$pending_workload_rbac" == true ]]; then
  echo "Provision pending groups through the protected deployment workflow, then rerun this continuation to assign scoped workload roles." >&2
  exit 0
fi

cat <<EOF

==> Bootstrap complete. Next steps:
    1. Verify the generated GitHub variables and environment protections.
    2. Initialize State through the protected resource group provisioning workflow.
    3. Provision pending groups, then use the protected deployment workflows.
    4. Enable only the approved environment's cutover gate after Enterprise prerequisites are verified.
EOF
