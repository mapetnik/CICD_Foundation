#!/usr/bin/env bash
#
# bootstrap-all.sh
#
# Orchestrates the one-time bootstrap (see docs/deployment-guide.md) by
# running the scripts in this folder in sequence, reading shared parameters
# from environments/*.yaml (via `yq`) instead of repeating them on the command
# line:
#
#   1. setup-azure-backend.sh  — creates the TWO Terraform state backends
#                                 (shared: tenant+prod, and a separate one
#                                 for test — see global.state)
#   2. setup-github-oidc.sh    — creates THREE separate Entra ID App
#                                 Registrations (tenant / test / prod),
#                                 their OIDC federation, and (per-target)
#                                 either Microsoft Graph application
#                                 permissions (tenant) or a custom RBAC role
#                                 assignment (test, prod) — see
#                                 docs/security-and-permissions.md
#   3. setup-github-repo.sh    — configures GitHub repo variables for all
#                                 three identities, the tenant/test/prod
#                                 Environments, and branch protection
#
# Usage:
#   ./bootstrap/bootstrap-all.sh [path-to-tenant.yaml]
#
# Requires: az CLI (az login), GitHub CLI (gh auth login), and yq, all
# already set up with sufficient privileges — see each script's own header
# comment for the exact roles/permissions required.
#
# Re-running is safe: every step below is idempotent (az/gh resource
# create-or-update), so bootstrap-all.sh can also be used to reconcile
# drift in the bootstrap layer itself, not just for the very first run.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CONFIG_FILE="${1:-${REPO_ROOT}/environments/tenant.yaml}"
TEST_CONFIG="${REPO_ROOT}/environments/test.yaml"
PROD_CONFIG="${REPO_ROOT}/environments/prod.yaml"

if ! command -v yq &>/dev/null; then
  echo "Error: 'yq' is required but not found on PATH." >&2
  exit 1
fi

echo "==> Reading bootstrap configuration from ${CONFIG_FILE}"
GITHUB_ORG=$(yq -e -r '.global.bootstrap.github.org' "${CONFIG_FILE}")
GITHUB_REPO=$(yq -e -r '.global.bootstrap.github.repo' "${CONFIG_FILE}")
DEFAULT_BRANCH=$(yq -e -r '.global.bootstrap.github.default_branch' "${CONFIG_FILE}")
# yq emits one reviewer per line for a sequence; drop any placeholder entries.
mapfile -t PROD_REVIEWERS < <(yq -r '.global.bootstrap.github.prod_reviewers[]' "${CONFIG_FILE}" | grep -v '^__.*__$' || true)

TENANT_APP_NAME=$(yq -e -r '.global.bootstrap.oidc_app_display_name' "${CONFIG_FILE}")
TEST_APP_NAME=$(yq -e -r '.global.bootstrap.oidc_app_display_name' "${TEST_CONFIG}")
PROD_APP_NAME=$(yq -e -r '.global.bootstrap.oidc_app_display_name' "${PROD_CONFIG}")
TENANT_ID=$(yq -e -r '.global.tenant_id' "${CONFIG_FILE}")
TEST_TENANT_ID=$(yq -e -r '.global.tenant_id' "${TEST_CONFIG}")
PROD_TENANT_ID=$(yq -e -r '.global.tenant_id' "${PROD_CONFIG}")
TEST_SUBSCRIPTION_ID=$(yq -e -r '.global.subscription_id' "${TEST_CONFIG}")
PROD_SUBSCRIPTION_ID=$(yq -e -r '.global.subscription_id' "${PROD_CONFIG}")

SHARED_STATE_RG=$(yq -e -r '.global.state.resource_group_name' "${PROD_CONFIG}")
SHARED_STATE_LOCATION=$(yq -e -r '.global.state.location' "${PROD_CONFIG}")
SHARED_STATE_ACCOUNT=$(yq -e -r '.global.state.storage_account_name' "${PROD_CONFIG}")
SHARED_STATE_CONTAINER=$(yq -e -r '.global.state.container_name' "${PROD_CONFIG}")

TEST_STATE_RG=$(yq -e -r '.global.state.resource_group_name' "${TEST_CONFIG}")
TEST_STATE_LOCATION=$(yq -e -r '.global.state.location' "${TEST_CONFIG}")
TEST_STATE_ACCOUNT=$(yq -e -r '.global.state.storage_account_name' "${TEST_CONFIG}")
TEST_STATE_CONTAINER=$(yq -e -r '.global.state.container_name' "${TEST_CONFIG}")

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
if [[ "${TENANT_ID}" != "${TEST_TENANT_ID}" || "${TENANT_ID}" != "${PROD_TENANT_ID}" ]]; then
  echo "Error: tenant, test and prod must use the same tenant ID for this bootstrap." >&2
  exit 1
fi
for field in resource_group_name location storage_account_name container_name; do
  tenant_value=$(yq -e -r ".global.state.${field}" "${CONFIG_FILE}")
  prod_value=$(yq -e -r ".global.state.${field}" "${PROD_CONFIG}")
  if [[ "${tenant_value}" != "${prod_value}" ]]; then
    echo "Error: tenant and prod global.state.${field} must match for the shared backend." >&2
    exit 1
  fi
done
ENTRA_TENANT_ID=$(az account show --query tenantId -o tsv)
if [[ "${ENTRA_TENANT_ID,,}" != "${TENANT_ID,,}" ]]; then
  echo "Error: the active Azure tenant does not match the environment YAML." >&2
  exit 1
fi

echo
echo "==> Step 1/3: setup-azure-backend.sh (shared: tenant + prod)"
"${SCRIPT_DIR}/setup-azure-backend.sh" \
  -g "${SHARED_STATE_RG}" \
  -l "${SHARED_STATE_LOCATION}" \
  -s "${SHARED_STATE_ACCOUNT}" \
  -c "${SHARED_STATE_CONTAINER}"

echo
echo "==> Step 1/3: setup-azure-backend.sh (test)"
"${SCRIPT_DIR}/setup-azure-backend.sh" \
  -g "${TEST_STATE_RG}" \
  -l "${TEST_STATE_LOCATION}" \
  -s "${TEST_STATE_ACCOUNT}" \
  -c "${TEST_STATE_CONTAINER}"

echo
echo "==> Step 2/3: setup-github-oidc.sh --target tenant"
"${SCRIPT_DIR}/setup-github-oidc.sh" \
  --target tenant \
  -o "${GITHUB_ORG}" \
  -r "${GITHUB_REPO}" \
  -a "${TENANT_APP_NAME}" \
  -b "${DEFAULT_BRANCH}"

echo
echo "==> Step 2/3: setup-github-oidc.sh --target test"
"${SCRIPT_DIR}/setup-github-oidc.sh" \
  --target test \
  -o "${GITHUB_ORG}" \
  -r "${GITHUB_REPO}" \
  -a "${TEST_APP_NAME}" \
  -b "${DEFAULT_BRANCH}" \
  -s "${TEST_SUBSCRIPTION_ID}"

echo
echo "==> Step 2/3: setup-github-oidc.sh --target prod"
"${SCRIPT_DIR}/setup-github-oidc.sh" \
  --target prod \
  -o "${GITHUB_ORG}" \
  -r "${GITHUB_REPO}" \
  -a "${PROD_APP_NAME}" \
  -b "${DEFAULT_BRANCH}" \
  -s "${PROD_SUBSCRIPTION_ID}"

# setup-github-oidc.sh prints human-readable summaries rather than
# machine-readable ones, so re-derive the IDs it just created/used instead of
# scraping that output.
TENANT_CLIENT_ID=$(az ad app list --display-name "${TENANT_APP_NAME}" --query "[0].appId" -o tsv)
TEST_CLIENT_ID=$(az ad app list --display-name "${TEST_APP_NAME}" --query "[0].appId" -o tsv)
PROD_CLIENT_ID=$(az ad app list --display-name "${PROD_APP_NAME}" --query "[0].appId" -o tsv)

echo
echo "==> Step 3/3: setup-github-repo.sh"
REVIEWER_ARGS=()
for reviewer in "${PROD_REVIEWERS[@]:-}"; do
  [[ -z "${reviewer}" ]] && continue
  REVIEWER_ARGS+=(-u "${reviewer}")
done

"${SCRIPT_DIR}/setup-github-repo.sh" \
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
    2. Open a pull request enabling stacks in environments/*.yaml's
       'stacks:' section — see docs/architecture-guide.md.
EOF
