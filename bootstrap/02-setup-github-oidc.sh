#!/usr/bin/env bash
#
# 02-setup-github-oidc.sh
#
# One-time bootstrap script for ONE of this repository's three separate
# Terraform CI/CD identities - see docs/security-and-permissions.md for
# why 'tenant', 'test', and 'prod' each get their own App Registration
# rather than sharing one. Run this once per --target.
#
# For every target, this:
#   - Creates an Entra ID (Azure AD) App Registration + Service Principal
#   - Creates a federated credential for the matching GitHub environment.
#   - Adds branch and PR subjects for tenant, and environment-scoped plan
#     and production apply subjects for the subscription deployment apps.
#
# For --target test|prod only, additionally:
#   - Creates (or updates) a least-privilege custom RBAC role from
#     azure-custom-role.json and assigns it at the target subscription
#     scope - NOT subscription-wide Contributor.
#
# For --target tenant only, additionally grants the following Microsoft
# Graph application permissions (with admin consent) - no Azure RBAC role
# is assigned, since this identity never touches Azure Resource Manager:
#   - Policy.ReadWrite.ConditionalAccess          - stacks/00-tenant-identity-sec
#   - DeviceManagementConfiguration.ReadWrite.All - stacks/01-tenant-intune-mgmt
#   - Group.Read.All                              - reads the break-glass group in stacks/00-tenant-identity-sec
# For test and prod, grants the CloudPC.ReadWrite.All Graph application role.
#
# Usage:
#   ./bootstrap/02-setup-github-oidc.sh --target {tenant|test|prod} -o <github-org> -r <github-repo> \
#       [-a <app-display-name>] [-b <default-branch>] [-s <subscription-id>]
#
# Requires: az CLI logged in (az login) with:
#   - Application Administrator (or similar) - to create the App Registration
#     and (for --target tenant) grant Graph API permissions
#   - Owner or User Access Administrator on the subscription - to create and
#     assign the custom RBAC role (--target test|prod only)
#   - Privileged Role Administrator / Global Administrator in Entra ID - to
#     grant admin consent for the Graph permissions (--target tenant only)

set -euo pipefail

TARGET=""
APP_NAME=""
DEFAULT_BRANCH="main"
GITHUB_ORG=""
GITHUB_REPO=""
SUBSCRIPTION_ID=""
ROLE_NAME_PREFIX="CICD Foundation Terraform Operator"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROLE_TEMPLATE="${SCRIPT_DIR}/azure-custom-role.json"
ROLE_ONLY=false

# Microsoft Graph application (client) ID is a well-known constant.
GRAPH_RESOURCE_ID="00000003-0000-0000-c000-000000000000"
# App role (application permission) IDs, from Microsoft's Graph permissions
# reference - verify against `az ad sp show --id ${GRAPH_RESOURCE_ID}
# --query "appRoles[?value=='<permission>']"` if Microsoft ever rotates them,
# and cross-check the CloudPC.* vs DeviceManagementConfiguration.* resource
# family against Microsoft Learn/Entra docs (see the header comment above).
POLICY_READWRITE_CONDITIONAL_ACCESS_ID="01c0a623-fc9b-48e9-b794-0756f8e8f067"
DEVICE_MANAGEMENT_CONFIGURATION_READWRITE_ALL_ID="9241abd9-d0e6-425a-bd4f-47ba86e767a4"
GROUP_READ_ALL_ID="5b567255-7703-4780-807c-7be8301ae99b"

usage() {
  echo "Usage: $0 --target {tenant|test|prod} -o <github-org> -r <github-repo> [-a <app-display-name>] [-b <default-branch>] [-s <subscription-id>]"
  echo "       $0 --target {test|prod} -s <subscription-id> --harden-role-only"
  exit "${1:-0}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET="$2"; shift 2 ;;
    -o) GITHUB_ORG="$2"; shift 2 ;;
    -r) GITHUB_REPO="$2"; shift 2 ;;
    -a) APP_NAME="$2"; shift 2 ;;
    -b) DEFAULT_BRANCH="$2"; shift 2 ;;
    -s) SUBSCRIPTION_ID="$2"; shift 2 ;;
    --harden-role-only) ROLE_ONLY=true; shift ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown option: $1" >&2; usage 1 ;;
  esac
done

if [[ "${TARGET}" != "tenant" && "${TARGET}" != "test" && "${TARGET}" != "prod" ]]; then
  echo "Error: --target must be one of: tenant, test, prod." >&2
  usage 1
fi

if [[ "${ROLE_ONLY}" == false && ( -z "${GITHUB_ORG}" || -z "${GITHUB_REPO}" ) ]]; then
  echo "Error: -o <github-org> and -r <github-repo> are required." >&2
  usage 1
fi

if [[ "${TARGET}" != "tenant" && -z "${SUBSCRIPTION_ID}" ]]; then
  echo "Error: -s <subscription-id> is required for --target ${TARGET}." >&2
  usage 1
fi

APP_NAME="${APP_NAME:-gh-oidc-cicd-foundation-${TARGET}}"
ROLE_NAME="${ROLE_NAME_PREFIX} (${TARGET})"

update_operator_role() {
  local definition role_id
  command -v jq >/dev/null || { echo "jq is required to update the operator role." >&2; return 1; }
  definition=$(sed -e "s|__BOOTSTRAP_SUBSCRIPTION_ID__|${SUBSCRIPTION_ID}|g" -e "s|${ROLE_NAME_PREFIX}|${ROLE_NAME}|g" "${ROLE_TEMPLATE}")
  role_id=$(az role definition list --subscription "${SUBSCRIPTION_ID}" --name "${ROLE_NAME}" --query "[0].name" -o tsv)
  if [[ -n "$role_id" ]]; then
    jq --arg id "$role_id" '. + {Id: $id}' <<<"$definition" |
      az role definition update --subscription "${SUBSCRIPTION_ID}" --role-definition @- --only-show-errors --output none
  elif [[ "${ROLE_ONLY}" == true ]]; then
    echo "No existing operator role found in ${SUBSCRIPTION_ID}." >&2
    return 1
  else
    az role definition create --subscription "${SUBSCRIPTION_ID}" --role-definition @- --only-show-errors --output none <<<"$definition"
  fi
}

if [[ "${ROLE_ONLY}" == true ]]; then
  [[ "${TARGET}" != tenant ]] || usage 1
  update_operator_role
  exit
fi

TENANT_ID=$(az account show --query tenantId -o tsv)

echo "==> [${TARGET}] Creating App Registration: ${APP_NAME}"
APP_ID=$(az ad app create --display-name "${APP_NAME}" --query appId -o tsv)

echo "==> [${TARGET}] Creating Service Principal for App: ${APP_ID}"
az ad sp create --id "${APP_ID}" --only-show-errors --output none || true

create_federated_credential() {
  local cred_name="$1"
  local subject="$2"

  echo "==> [${TARGET}] Creating federated credential: ${cred_name} (subject: ${subject})"
  az ad app federated-credential create \
    --id "${APP_ID}" \
    --parameters "{
      \"name\": \"${cred_name}\",
      \"issuer\": \"https://token.actions.githubusercontent.com\",
      \"subject\": \"${subject}\",
      \"audiences\": [\"api://AzureADTokenExchange\"]
    }" \
    --only-show-errors \
    --output none
}

if [[ "${TARGET}" == "tenant" ]]; then
  create_federated_credential "gh-${GITHUB_REPO}-tenant-main" \
    "repo:${GITHUB_ORG}/${GITHUB_REPO}:ref:refs/heads/${DEFAULT_BRANCH}"
  create_federated_credential "gh-${GITHUB_REPO}-tenant-pull-request" \
    "repo:${GITHUB_ORG}/${GITHUB_REPO}:pull_request"
fi

# Environment-scoped credential: used by deploy-stack.yml's 'apply' job,
# gated by this GitHub Environment's protection rules (required reviewers
# on 'prod').
create_federated_credential \
  "gh-${GITHUB_REPO}-env-${TARGET}" \
  "repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${TARGET}"

if [[ "${TARGET}" == "prod" ]]; then
  create_federated_credential \
    "gh-${GITHUB_REPO}-env-prod-apply" \
    "repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:prod-apply"
fi
if [[ "${TARGET}" == "test" || "${TARGET}" == "prod" ]]; then
  create_federated_credential \
    "gh-${GITHUB_REPO}-env-${TARGET}-plan" \
    "repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${TARGET}-plan"
fi

if [[ "${TARGET}" == "tenant" ]]; then
  echo "==> [tenant] Granting Microsoft Graph application permissions"
  POLICY_READ_ALL_ID=$(az ad sp show --id "${GRAPH_RESOURCE_ID}" \
    --query "appRoles[?value=='Policy.Read.All' && contains(allowedMemberTypes, 'Application')].id | [0]" -o tsv)
  : "${POLICY_READ_ALL_ID:?Policy.Read.All application role was not found}"
  az ad app permission add \
    --id "${APP_ID}" \
    --api "${GRAPH_RESOURCE_ID}" \
    --api-permissions \
      "${POLICY_READ_ALL_ID}=Role" \
      "${POLICY_READWRITE_CONDITIONAL_ACCESS_ID}=Role" \
      "${DEVICE_MANAGEMENT_CONFIGURATION_READWRITE_ALL_ID}=Role" \
      "${GROUP_READ_ALL_ID}=Role" \
    --only-show-errors \
    --output none

  echo "    Waiting for the permission grant to propagate before admin consent..."
  sleep 15

  echo "==> [tenant] Granting admin consent for ${APP_NAME}"
  az ad app permission admin-consent --id "${APP_ID}" --only-show-errors --output none
else
  CLOUDPC_READWRITE_ALL_ID=$(az ad sp show --id "${GRAPH_RESOURCE_ID}" \
    --query "appRoles[?value=='CloudPC.ReadWrite.All' && contains(allowedMemberTypes, 'Application')].id | [0]" -o tsv)
  : "${CLOUDPC_READWRITE_ALL_ID:?CloudPC.ReadWrite.All application role was not found}"
  echo "==> [${TARGET}] Granting CloudPC.ReadWrite.All application permission"
  az ad app permission add \
    --id "${APP_ID}" \
    --api "${GRAPH_RESOURCE_ID}" \
    --api-permissions "${CLOUDPC_READWRITE_ALL_ID}=Role" \
    --only-show-errors --output none
  sleep 15
  az ad app permission admin-consent --id "${APP_ID}" --only-show-errors --output none

  echo "==> [${TARGET}] Registering Azure resource providers"
  for provider in Microsoft.Network Microsoft.Storage Microsoft.Compute Microsoft.DesktopVirtualization Microsoft.Insights Microsoft.OperationalInsights Microsoft.KeyVault Microsoft.Web Microsoft.App Microsoft.ManagedIdentity; do
    az provider register --subscription "${SUBSCRIPTION_ID}" --namespace "$provider" --wait --only-show-errors
  done

  echo "==> [${TARGET}] Creating/updating custom RBAC role: ${ROLE_NAME}"
  update_operator_role

  echo "==> [${TARGET}] Assigning custom role on subscription ${SUBSCRIPTION_ID}"
  az role assignment create \
    --assignee "${APP_ID}" \
    --role "${ROLE_NAME}" \
    --scope "/subscriptions/${SUBSCRIPTION_ID}" \
    --only-show-errors \
    --output none
fi

VAR_PREFIX=$(echo "${TARGET}" | tr '[:lower:]' '[:upper:]')
cat <<EOF

==> [${TARGET}] Done. Add the following as GitHub Actions repository VARIABLES
    (Settings > Secrets and variables > Actions > Variables tab - these are
    not secrets, since OIDC needs no client secret):

AZURE_${VAR_PREFIX}_CLIENT_ID       = ${APP_ID}
AZURE_${VAR_PREFIX}_TENANT_ID       = ${TENANT_ID}
$( [[ "${TARGET}" != "tenant" ]] && echo "AZURE_${VAR_PREFIX}_SUBSCRIPTION_ID = ${SUBSCRIPTION_ID}" )

(bootstrap/03-setup-github-repo.sh can set these automatically via the gh CLI.)
EOF

if [[ "${TARGET}" != "tenant" ]]; then
  cat <<EOF
Custom role '${ROLE_NAME}' was assigned at subscription ${SUBSCRIPTION_ID}.
Use the separate administrator path for role assignments, management locks,
and resource-group deletion. This role update affects existing assignments of
this definition. Review inherited and additional assignments independently.
EOF
else
  cat <<EOF
Microsoft Graph Policy.Read.All, Policy.ReadWrite.ConditionalAccess,
DeviceManagementConfiguration.ReadWrite.All, and Group.Read.All (all
application permissions) were granted with admin consent - see
docs/security-and-permissions.md for what each one is used for.
EOF
fi
