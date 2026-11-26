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

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
python "${REPO_ROOT}/scripts/scope_values.py" --security-gate
tenant_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope tenant --require-values "$@")
test_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope test --require-values)
prod_config=$(python "${REPO_ROOT}/scripts/environment_config.py" --scope prod --require-values)

GITHUB_ORG=$(jq -e -r '.global.bootstrap.github.org' <<<"$tenant_config")
GITHUB_REPO=$(jq -e -r '.global.bootstrap.github.repo' <<<"$tenant_config")
DEFAULT_BRANCH=$(jq -e -r '.global.bootstrap.github.default_branch' <<<"$tenant_config")
# jq emits one reviewer per line for a sequence; drop any placeholder entries.
mapfile -t PROD_REVIEWERS < <(jq -r '.global.bootstrap.github.prod_reviewers[]' <<<"$tenant_config" | grep -v '^__.*__$' || true)

TENANT_APP_NAME=$(jq -e -r '.global.bootstrap.oidc_app_display_name' <<<"$tenant_config")
TEST_APP_NAME=$(jq -e -r '.global.bootstrap.oidc_app_display_name' <<<"$test_config")
PROD_APP_NAME=$(jq -e -r '.global.bootstrap.oidc_app_display_name' <<<"$prod_config")
TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$tenant_config")
TEST_TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$test_config")
PROD_TENANT_ID=$(jq -e -r '.global.tenant_id' <<<"$prod_config")
TEST_SUBSCRIPTION_ID=$(jq -e -r '.global.subscription_id' <<<"$test_config")
PROD_SUBSCRIPTION_ID=$(jq -e -r '.global.subscription_id' <<<"$prod_config")

SHARED_STATE_RG=$(jq -e -r '.global.state_backend.resource_group_name' <<<"$prod_config")
SHARED_STATE_LOCATION=$(jq -e -r '.global.location' <<<"$prod_config")
SHARED_STATE_ACCOUNT=$(jq -e -r '.global.state_backend.storage_account_name' <<<"$prod_config")
SHARED_STATE_CONTAINER=$(jq -e -r '.global.state_backend.container_name' <<<"$prod_config")

TEST_STATE_RG=$(jq -e -r '.global.state_backend.resource_group_name' <<<"$test_config")
TEST_STATE_LOCATION=$(jq -e -r '.global.location' <<<"$test_config")
TEST_STATE_ACCOUNT=$(jq -e -r '.global.state_backend.storage_account_name' <<<"$test_config")
TEST_STATE_CONTAINER=$(jq -e -r '.global.state_backend.container_name' <<<"$test_config")

for required in GITHUB_ORG GITHUB_REPO DEFAULT_BRANCH TENANT_APP_NAME TEST_APP_NAME PROD_APP_NAME \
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
  -c "${SHARED_STATE_CONTAINER}"

echo
echo "==> Step 1/3: 01-setup-azure-backend.sh (test)"
az account set --subscription "${TEST_SUBSCRIPTION_ID}"
"${SCRIPT_DIR}/01-setup-azure-backend.sh" \
  -g "${TEST_STATE_RG}" \
  -l "${TEST_STATE_LOCATION}" \
  -s "${TEST_STATE_ACCOUNT}" \
  -c "${TEST_STATE_CONTAINER}"
az account set --subscription "${PROD_SUBSCRIPTION_ID}"

echo
echo "==> Step 2/3: 02-setup-github-oidc.sh --target tenant"
"${SCRIPT_DIR}/02-setup-github-oidc.sh" \
  --target tenant \
  -o "${GITHUB_ORG}" \
  -r "${GITHUB_REPO}" \
  -a "${TENANT_APP_NAME}" \
  -b "${DEFAULT_BRANCH}"

echo
echo "==> Step 2/3: 02-setup-github-oidc.sh --target test"
"${SCRIPT_DIR}/02-setup-github-oidc.sh" \
  --target test \
  -o "${GITHUB_ORG}" \
  -r "${GITHUB_REPO}" \
  -a "${TEST_APP_NAME}" \
  -b "${DEFAULT_BRANCH}" \
  -s "${TEST_SUBSCRIPTION_ID}"

echo
echo "==> Step 2/3: 02-setup-github-oidc.sh --target prod"
"${SCRIPT_DIR}/02-setup-github-oidc.sh" \
  --target prod \
  -o "${GITHUB_ORG}" \
  -r "${GITHUB_REPO}" \
  -a "${PROD_APP_NAME}" \
  -b "${DEFAULT_BRANCH}" \
  -s "${PROD_SUBSCRIPTION_ID}"

# 02-setup-github-oidc.sh prints human-readable summaries rather than
# machine-readable ones, so re-derive the IDs it just created/used instead of
# scraping that output.
TENANT_CLIENT_ID=$(az ad app list --display-name "${TENANT_APP_NAME}" --query "[0].appId" -o tsv)
TEST_CLIENT_ID=$(az ad app list --display-name "${TEST_APP_NAME}" --query "[0].appId" -o tsv)
PROD_CLIENT_ID=$(az ad app list --display-name "${PROD_APP_NAME}" --query "[0].appId" -o tsv)

for target in test prod; do
  if [[ "${target}" == test ]]; then
    client_id="${TEST_CLIENT_ID}"
    state_scope="/subscriptions/${TEST_SUBSCRIPTION_ID}/resourceGroups/${TEST_STATE_RG}/providers/Microsoft.Storage/storageAccounts/${TEST_STATE_ACCOUNT}"
  else
    client_id="${PROD_CLIENT_ID}"
    state_scope="/subscriptions/${PROD_SUBSCRIPTION_ID}/resourceGroups/${SHARED_STATE_RG}/providers/Microsoft.Storage/storageAccounts/${SHARED_STATE_ACCOUNT}"
  fi
  principal_id=$(az ad sp show --id "${client_id}" --query id -o tsv)
  az role assignment create --assignee-object-id "${principal_id}" --assignee-principal-type ServicePrincipal \
    --role "Storage Blob Data Contributor" --scope "${state_scope}" --only-show-errors --output none
done

echo
echo "==> Step 3/3: 03-setup-github-repo.sh"
REVIEWER_ARGS=()
for reviewer in "${PROD_REVIEWERS[@]:-}"; do
  [[ -z "${reviewer}" ]] && continue
  REVIEWER_ARGS+=(-u "${reviewer}")
done

"${SCRIPT_DIR}/03-setup-github-repo.sh" \
  -o "${GITHUB_ORG}" \
  -r "${GITHUB_REPO}" \
  -b "${DEFAULT_BRANCH}" \
  --tenant-client-id "${TENANT_CLIENT_ID}" \
  --tenant-tenant-id "${ENTRA_TENANT_ID}" \
  --test-client-id "${TEST_CLIENT_ID}" \
  --test-tenant-id "${ENTRA_TENANT_ID}" \
  --test-subscription-id "${TEST_SUBSCRIPTION_ID}" \
  --prod-client-id "${PROD_CLIENT_ID}" \
  --prod-tenant-id "${ENTRA_TENANT_ID}" \
  --prod-subscription-id "${PROD_SUBSCRIPTION_ID}" \
  "${REVIEWER_ARGS[@]}"

cat <<EOF

==> Bootstrap complete. Next steps:
    1. Verify the generated GitHub variables and environment protections.
    2. Open a pull request enabling instances in the environment domain files or stacks in environments/tenant/ - see docs/architecture-guide.md.
    3. Run 04-setup-runner-rbac.sh separately when the runner role setup is authorized.
EOF
