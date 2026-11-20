#!/usr/bin/env bash
#
# bootstrap-all.sh
#
# Orchestrates the one-time bootstrap (see docs/deployment-guide.md) by
# running the scripts in this folder in sequence, reading shared parameters
# from bootstrap.yaml (via `yq`) instead of repeating them on the command
# line:
#
#   1. setup-azure-backend.sh  — creates the TWO Terraform state backends
#                                 (shared: tenant+prod, and a separate one
#                                 for test — see bootstrap.yaml's state:
#                                 section)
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
#   ./bootstrap/bootstrap-all.sh [path-to-bootstrap.yaml]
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
CONFIG_FILE="${1:-${SCRIPT_DIR}/bootstrap.yaml}"

if ! command -v yq &>/dev/null; then
  echo "Error: 'yq' is required but not found on PATH." >&2
  exit 1
fi

echo "==> Reading bootstrap configuration from ${CONFIG_FILE}"
GITHUB_ORG=$(yq -r '.github.org' "${CONFIG_FILE}")
GITHUB_REPO=$(yq -r '.github.repo' "${CONFIG_FILE}")
DEFAULT_BRANCH=$(yq -r '.github.default_branch' "${CONFIG_FILE}")
# yq emits one reviewer per line for a sequence; drop any placeholder entries.
mapfile -t PROD_REVIEWERS < <(yq -r '.github.prod_reviewers[]' "${CONFIG_FILE}" | grep -v '^__.*__$' || true)

TENANT_APP_NAME=$(yq -r '.oidc.tenant.app_display_name' "${CONFIG_FILE}")
TEST_APP_NAME=$(yq -r '.oidc.test.app_display_name' "${CONFIG_FILE}")
TEST_SUBSCRIPTION_ID=$(yq -r '.oidc.test.subscription_id' "${CONFIG_FILE}")
PROD_APP_NAME=$(yq -r '.oidc.prod.app_display_name' "${CONFIG_FILE}")
PROD_SUBSCRIPTION_ID=$(yq -r '.oidc.prod.subscription_id' "${CONFIG_FILE}")

SHARED_STATE_RG=$(yq -r '.state.shared.resource_group_name' "${CONFIG_FILE}")
SHARED_STATE_LOCATION=$(yq -r '.state.shared.location' "${CONFIG_FILE}")
SHARED_STATE_ACCOUNT=$(yq -r '.state.shared.storage_account_name' "${CONFIG_FILE}")
SHARED_STATE_CONTAINER=$(yq -r '.state.shared.container_name' "${CONFIG_FILE}")

TEST_STATE_RG=$(yq -r '.state.test.resource_group_name' "${CONFIG_FILE}")
TEST_STATE_LOCATION=$(yq -r '.state.test.location' "${CONFIG_FILE}")
TEST_STATE_ACCOUNT=$(yq -r '.state.test.storage_account_name' "${CONFIG_FILE}")
TEST_STATE_CONTAINER=$(yq -r '.state.test.container_name' "${CONFIG_FILE}")

for required in GITHUB_ORG GITHUB_REPO SHARED_STATE_ACCOUNT TEST_STATE_ACCOUNT \
                TEST_SUBSCRIPTION_ID PROD_SUBSCRIPTION_ID; do
  if [[ "${!required}" == __*__ ]]; then
    echo "Error: ${required} in ${CONFIG_FILE} is still a placeholder. Edit it before running this script." >&2
    exit 1
  fi
done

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
ENTRA_TENANT_ID=$(az account show --query tenantId -o tsv)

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
  "${REVIEWER_ARGS[@]:-}"

cat <<EOF

==> Bootstrap complete. Next steps:
    1. Set 'core.tenant_id' in environments/tenant.yaml, and
       'core.tenant_id' / 'core.subscription_id' in environments/test.yaml
       and environments/prod.yaml, to the IDs above.
    2. Confirm each environments/*.yaml's 'state:' section matches the
       corresponding section of bootstrap.yaml's 'state:' block (resource
       group / storage account / container name).
    3. Open a pull request enabling stacks in environments/*.yaml's
       'stacks:' section — see docs/architecture-guide.md.
EOF
