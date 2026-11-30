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
#   ./bootstrap/00-bootstrap-all.sh [--values-file path-to-tenant-values.yaml]
#
# Requires: az CLI (az login), GitHub CLI (gh auth login), Python with PyYAML, and jq, all
# already set up with sufficient privileges - see each script's own header
# comment for the exact roles/permissions required.
#
# Re-running is safe: every step below is idempotent (az/gh resource
# create-or-update), so 00-bootstrap-all.sh can also be used to reconcile
# drift in the bootstrap layer itself, not just for the very first run.

set -euo pipefail

echo "Bootstrap execution is blocked until role-specific identity and RBAC integration is complete." >&2
exit 1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
for tool in az gh python jq; do
  command -v "$tool" >/dev/null || { echo "Install $tool and add it to PATH before bootstrapping." >&2; exit 1; }
done
python "${REPO_ROOT}/scripts/scope_values.py" --security-gate
tenant_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope tenant --require-values "$@")
test_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope test --require-values)
prod_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope prod --require-values)

# Resolve Terraform-owned groups before any provisioning or role assignment.
# This is an inventory only; Terraform remains the resource group owner.
for workload_target in test prod; do
  if [[ "$workload_target" == test ]]; then workload_config="$test_config"; else workload_config="$prod_config"; fi
  workload_scopes=$(jq -cn --arg scope "$workload_target" --argjson config "$workload_config" --argjson tenant "$tenant_config" \
    '{scope:$scope,config:$config,tenant:$tenant}' | python "${REPO_ROOT}/scripts/resolve_workload_scopes.py")
  if [[ "$workload_target" == test ]]; then TEST_WORKLOAD_SCOPES="$workload_scopes"; else PROD_WORKLOAD_SCOPES="$workload_scopes"; fi
done

GITHUB_ORG=$(jq -e -r '.global.bootstrap.github.org' <<<"$tenant_config")
GITHUB_REPO=$(jq -e -r '.global.bootstrap.github.repo' <<<"$tenant_config")
DEFAULT_BRANCH=$(jq -e -r '.global.bootstrap.github.default_branch' <<<"$tenant_config")
# jq emits one reviewer per line for a sequence; drop any placeholder entries.
mapfile -t PROD_REVIEWERS < <(jq -r '.global.bootstrap.github.prod_reviewers[]' <<<"$tenant_config" | grep -v '^__.*__$' || true)

TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$tenant_config")
TEST_TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$test_config")
PROD_TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$prod_config")
TEST_SUBSCRIPTION_ID=$(jq -e -r '.global.subscription_id' <<<"$test_config")
PROD_SUBSCRIPTION_ID=$(jq -e -r '.global.subscription_id' <<<"$prod_config")

SHARED_STATE_RG=$(jq -e -r '.global.state_backend.resource_group_name' <<<"$prod_config")
SHARED_STATE_LOCATION=$(jq -e -r '.global.location' <<<"$prod_config")
SHARED_STATE_ACCOUNT=$(jq -e -r '.global.state_backend.storage_account_name' <<<"$prod_config")
SHARED_STATE_CONTAINER=$(jq -e -r '.global.state_backend.container_name' <<<"$prod_config")
SHARED_STATE_SKU=$(jq -e -r '.global.bootstrap.state_storage_sku // "Standard_ZRS"' <<<"$prod_config")

TEST_STATE_RG=$(jq -e -r '.global.state_backend.resource_group_name' <<<"$test_config")
TEST_STATE_LOCATION=$(jq -e -r '.global.location' <<<"$test_config")
TEST_STATE_ACCOUNT=$(jq -e -r '.global.state_backend.storage_account_name' <<<"$test_config")
TEST_STATE_CONTAINER=$(jq -e -r '.global.state_backend.container_name' <<<"$test_config")
TEST_STATE_SKU=$(jq -e -r '.global.bootstrap.state_storage_sku // "Standard_ZRS"' <<<"$test_config")

for required in GITHUB_ORG GITHUB_REPO DEFAULT_BRANCH \
                TENANT_ID TEST_TENANT_ID PROD_TENANT_ID \
                SHARED_STATE_RG SHARED_STATE_LOCATION SHARED_STATE_ACCOUNT SHARED_STATE_CONTAINER \
                TEST_STATE_RG TEST_STATE_LOCATION TEST_STATE_ACCOUNT TEST_STATE_CONTAINER \
                TEST_SUBSCRIPTION_ID PROD_SUBSCRIPTION_ID; do
  if [[ -z "${!required}" || "${!required}" == __*__ || "${!required}" == *'{{'* ]]; then
    echo "Error: ${required} is empty or still a placeholder in the environment YAML." >&2
    exit 1
  fi
done
if [[ ${#PROD_REVIEWERS[@]} -eq 0 ]]; then
  echo "Error: configure at least one production reviewer before bootstrap." >&2
  exit 1
fi
if [[ "${TENANT_ID}" != "${TEST_TENANT_ID}" || "${TENANT_ID}" != "${PROD_TENANT_ID}" ]]; then
  echo "Error: tenant, test and prod must use the same tenant ID for this bootstrap." >&2
  exit 1
fi

ENTRA_TENANT_ID=$(az account show --query tenantId -o tsv)
if [[ "${ENTRA_TENANT_ID,,}" != "${TENANT_ID,,}" ]]; then
  echo "Error: the active Azure tenant does not match the environment YAML." >&2
  exit 1
fi

echo
echo "==> Step 1/3: 01-setup-azure-backend.sh (shared: tenant + prod)"
az account set --subscription "${PROD_SUBSCRIPTION_ID}"
"${SCRIPT_DIR}/01-setup-azure-backend.sh" \
  -g "${SHARED_STATE_RG}" \
  -l "${SHARED_STATE_LOCATION}" \
  -s "${SHARED_STATE_ACCOUNT}" \
  -c "${SHARED_STATE_CONTAINER}" \
  -k "${SHARED_STATE_SKU}"

echo
echo "==> Step 1/3: 01-setup-azure-backend.sh (test)"
az account set --subscription "${TEST_SUBSCRIPTION_ID}"
"${SCRIPT_DIR}/01-setup-azure-backend.sh" \
  -g "${TEST_STATE_RG}" \
  -l "${TEST_STATE_LOCATION}" \
  -s "${TEST_STATE_ACCOUNT}" \
  -c "${TEST_STATE_CONTAINER}" \
  -k "${TEST_STATE_SKU}"
az account set --subscription "${PROD_SUBSCRIPTION_ID}"

# The backend resource group remains independently protected against deletion.
# Verify an existing lock rather than silently replacing a different lock.
ensure_backend_lock() {
  local subscription="$1" resource_group="$2" locks count expected_id
  expected_id="/subscriptions/${subscription}/resourceGroups/${resource_group}/providers/Microsoft.Authorization/locks/cicd-state-backend-protection"
  locks=$(az lock list --subscription "$subscription" --resource-group "$resource_group" --output json --only-show-errors)
  count=$(jq --arg id "$expected_id" '[.[] | select((.id | ascii_downcase) == ($id | ascii_downcase) and .level == "CanNotDelete")] | length' <<<"$locks")
  if [[ "$count" == 0 ]]; then
    if jq -e --arg id "$expected_id" 'any(.[]; (.id | ascii_downcase) == ($id | ascii_downcase))' <<<"$locks" >/dev/null; then
      echo "Backend lock exists with an unexpected level." >&2; return 1
    fi
    az lock create --subscription "$subscription" --resource-group "$resource_group" \
      --name "cicd-state-backend-protection" --lock-type CanNotDelete --only-show-errors --output none
  elif [[ "$count" != 1 ]]; then
    echo "Backend lock resolution is ambiguous." >&2; return 1
  fi
  locks=$(az lock list --subscription "$subscription" --resource-group "$resource_group" --output json --only-show-errors)
  count=$(jq --arg id "$expected_id" '[.[] | select((.id | ascii_downcase) == ($id | ascii_downcase) and .level == "CanNotDelete")] | length' <<<"$locks")
  if [[ "$count" != 1 ]]; then
    echo "Backend deletion lock could not be verified." >&2; return 1
  fi
}
ensure_backend_lock "$PROD_SUBSCRIPTION_ID" "$SHARED_STATE_RG"
ensure_backend_lock "$TEST_SUBSCRIPTION_ID" "$TEST_STATE_RG"

# Configuration verification is not proof of effective enforcement; live
# authorization remains blocked until independent Azure validation completes.
shared_policy_request=$(jq -cn --arg subscription "$PROD_SUBSCRIPTION_ID" --arg backend "$SHARED_STATE_RG" '{subscription:$subscription,backend:$backend}')
test_policy_request=$(jq -cn --arg subscription "$TEST_SUBSCRIPTION_ID" --arg backend "$TEST_STATE_RG" '{subscription:$subscription,backend:$backend}')
SHARED_BACKEND_POLICY_STATUS=$(python "${REPO_ROOT}/scripts/backend_policy_assignment.py" "${SCRIPT_DIR}/backend-resource-group-policy.json" <<<"$shared_policy_request")
TEST_BACKEND_POLICY_STATUS=$(python "${REPO_ROOT}/scripts/backend_policy_assignment.py" "${SCRIPT_DIR}/backend-resource-group-policy.json" <<<"$test_policy_request")

echo "==> Initializing missing State bindings with the bootstrap identity"
python "${REPO_ROOT}/scripts/bootstrap_state_init.py"

# Each target has an independent PLAN and APPLY principal.
declare -A CLIENT_IDS PRINCIPAL_IDS
for target in tenant test prod; do
  case "$target" in
    tenant) config="$tenant_config"; subscription="$PROD_SUBSCRIPTION_ID"; state_rg="$SHARED_STATE_RG"; state_account="$SHARED_STATE_ACCOUNT"; state_container="$SHARED_STATE_CONTAINER" ;;
    test) config="$test_config"; subscription="$TEST_SUBSCRIPTION_ID"; state_rg="$TEST_STATE_RG"; state_account="$TEST_STATE_ACCOUNT"; state_container="$TEST_STATE_CONTAINER" ;;
    prod) config="$prod_config"; subscription="$PROD_SUBSCRIPTION_ID"; state_rg="$SHARED_STATE_RG"; state_account="$SHARED_STATE_ACCOUNT"; state_container="$SHARED_STATE_CONTAINER" ;;
  esac
  container_scope="/subscriptions/${subscription}/resourceGroups/${state_rg}/providers/Microsoft.Storage/storageAccounts/${state_account}/blobServices/default/containers/${state_container}"
  for identity_role in PLAN APPLY; do
    role_lower="${identity_role,,}"
    app_name=$(jq -er --arg key "oidc_${role_lower}_app_display_name" '.global.bootstrap[$key] | select(type == "string" and length > 0)' <<<"$config")
    environment="$target"
    if [[ "$target" == prod ]]; then environment="prod-${role_lower}"; fi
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
    provisioner_name=$(jq -er '.global.bootstrap.oidc_rg_provisioner_app_display_name | select(type == "string" and length > 0)' <<<"$config")
    image_name=$(jq -er '.global.bootstrap.oidc_image_build_app_display_name | select(type == "string" and length > 0)' <<<"$config")
    for other in PLAN APPLY; do
      other_name=$(jq -er --arg key "oidc_${other,,}_app_display_name" '.global.bootstrap[$key]' <<<"$config")
      [[ "${provisioner_name,,}" != "${other_name,,}" ]] || { echo "Provisioner app name must be distinct." >&2; exit 1; }
    done
    [[ "${provisioner_name,,}" != "${image_name,,}" ]] || { echo "Provisioner app name must be distinct." >&2; exit 1; }
    subject="repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${target}-rg-provisioner:job_workflow_ref:${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/terraform-rg-provision.yml@refs/heads/${DEFAULT_BRANCH}"
    identity=$("${SCRIPT_DIR}/02-setup-github-oidc.sh" --target "$target" -o "$GITHUB_ORG" -r "$GITHUB_REPO" -a "$provisioner_name" -b "$DEFAULT_BRANCH" -s "$subscription" --identity-role RG_PROVISIONER --federated-subject "$subject")
    CLIENT_IDS["$target/RG_PROVISIONER"]=$(jq -er '.client_id' <<<"$identity")
    PRINCIPAL_IDS["$target/RG_PROVISIONER"]=$(jq -er '.principal_object_id' <<<"$identity")
    for other in PLAN APPLY; do
      [[ "${CLIENT_IDS[$target/RG_PROVISIONER],,}" != "${CLIENT_IDS[$target/$other],,}" && "${PRINCIPAL_IDS[$target/RG_PROVISIONER],,}" != "${PRINCIPAL_IDS[$target/$other],,}" ]] || { echo "Provisioner identity must be distinct." >&2; exit 1; }
    done
  fi

  writer_definition=$(sed "s|__BOOTSTRAP_SUBSCRIPTION_ID__|${subscription}|g" "${SCRIPT_DIR}/state-writer-role.json")
  writer_id=$(az role definition list --subscription "$subscription" --name "CICD Foundation State Writer" --query '[0].name' -o tsv)
  if [[ -n "$writer_id" ]]; then
    jq --arg id "$writer_id" '. + {Id: $id}' <<<"$writer_definition" | az role definition update --subscription "$subscription" --role-definition @- --output none
  else
    az role definition create --subscription "$subscription" --role-definition @- --output none <<<"$writer_definition"
  fi
  for identity_role in PLAN APPLY; do
    state_role="Storage Blob Data Reader"
    if [[ "$identity_role" == APPLY ]]; then state_role="CICD Foundation State Writer"; fi
    az role assignment create --assignee-object-id "${PRINCIPAL_IDS[$target/$identity_role]}" --assignee-principal-type ServicePrincipal --role "$state_role" --scope "$container_scope" --only-show-errors --output none
  done
  if [[ "$target" != tenant ]]; then
    az role assignment create --assignee-object-id "${PRINCIPAL_IDS[$target/RG_PROVISIONER]}" --assignee-principal-type ServicePrincipal --role "CICD Foundation State Writer" --scope "$container_scope" --only-show-errors --output none
  fi
done

# Existing environment protection setup is retained without shared client variables.
REVIEWER_ARGS=()
for reviewer in "${PROD_REVIEWERS[@]}"; do REVIEWER_ARGS+=(-u "$reviewer"); done
"${SCRIPT_DIR}/03-setup-github-repo.sh" --role-identities-only -o "$GITHUB_ORG" -r "$GITHUB_REPO" -b "$DEFAULT_BRANCH" \
  --tenant-client-id "${CLIENT_IDS[tenant/APPLY]}" --tenant-tenant-id "$ENTRA_TENANT_ID" \
  --test-client-id "${CLIENT_IDS[test/APPLY]}" --test-tenant-id "$ENTRA_TENANT_ID" --test-subscription-id "$TEST_SUBSCRIPTION_ID" \
  --prod-client-id "${CLIENT_IDS[prod/APPLY]}" --prod-tenant-id "$ENTRA_TENANT_ID" --prod-subscription-id "$PROD_SUBSCRIPTION_ID" "${REVIEWER_ARGS[@]}"

for target in tenant test prod; do
  for identity_role in PLAN APPLY; do
    environment="$target"
    if [[ "$target" == prod ]]; then environment="prod-${identity_role,,}"; fi
    gh variable set "ARM_CLIENT_ID_${identity_role}" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "${CLIENT_IDS[$target/$identity_role]}"
    if [[ "$identity_role" == PLAN ]]; then other_role=APPLY; else other_role=PLAN; fi
    if [[ "$target" == prod ]]; then
      gh variable set DEPLOYMENT_OTHER_ROLE_CLIENT_ID --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "${CLIENT_IDS[$target/$other_role]}"
    fi
    subject="repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${environment}:job_workflow_ref:${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/terraform-${identity_role,,}.yml@refs/heads/${DEFAULT_BRANCH}"
    gh variable set "DEPLOYMENT_OIDC_SUBJECT_${identity_role}" --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "$environment" --body "$subject"
  done
done

for target in test prod; do
  gh variable set ARM_CLIENT_ID_RG_PROVISIONER --repo "${GITHUB_ORG}/${GITHUB_REPO}" --env "${target}-rg-provisioner" --body "${CLIENT_IDS[$target/RG_PROVISIONER]}"
done

pending_workload_rbac=false
for target in test prod; do
  if [[ "$target" == test ]]; then
    workload_groups="$TEST_WORKLOAD_SCOPES"; subscription="$TEST_SUBSCRIPTION_ID"; backend="$TEST_STATE_RG"
  else
    workload_groups="$PROD_WORKLOAD_SCOPES"; subscription="$PROD_SUBSCRIPTION_ID"; backend="$SHARED_STATE_RG"
  fi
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
  echo "Bootstrap incomplete: provision pending groups through their Terraform ownership path and rerun." >&2
  exit 2
fi

cat <<EOF

==> Bootstrap complete. Next steps:
    1. Verify the generated GitHub variables and environment protections.
    2. Open a pull request enabling instances in the environment domain files or stacks in environments/tenant/ - see docs/architecture-guide.md.
    3. Run 04-setup-runner-rbac.sh separately when the runner role setup is authorized.
EOF
