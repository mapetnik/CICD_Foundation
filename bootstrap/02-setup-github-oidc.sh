#!/usr/bin/env bash
#
# 02-setup-github-oidc.sh
#
# One-time bootstrap script for either a legacy target identity or one of the
# PLAN, APPLY, and IMAGE_BUILD identities for a target. Role mode creates a
# distinct App Registration and Service Principal per role. Run once per
# --target/--identity-role pair while the higher-level bootstrap is blocked.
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
# Tenant PLAN receives read-only Graph permissions. Tenant APPLY receives the
# reviewed read and write permissions required by Security and Endpoint.
# Workload PLAN receives only the Graph reads needed to resolve AVD/W365
# configuration; workload APPLY additionally receives CloudPC write access.
#
# Usage:
#   ./bootstrap/02-setup-github-oidc.sh --target tenant -o <github-org> -r <github-repo> \
#       --identity-role {PLAN|APPLY} --federated-subject <exact-subject> -a <app-name> \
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
IDENTITY_ROLE=""
FEDERATED_SUBJECT=""

# Microsoft Graph application (client) ID is a well-known constant.
GRAPH_RESOURCE_ID="00000003-0000-0000-c000-000000000000"
usage() {
  echo "Usage: $0 --target {tenant|test|prod} -o <github-org> -r <github-repo> [-a <app-display-name>] [-b <default-branch>] [-s <subscription-id>]"
  echo "       $0 --target {test|prod} -s <subscription-id> --harden-role-only"
  echo "       $0 --target {tenant|test|prod} -o <github-org> -r <github-repo> --identity-role {PLAN|APPLY|IMAGE_BUILD|RG_PROVISIONER} --federated-subject <exact-subject> [-a <role-specific-app-display-name>] [-s <subscription-id>]"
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
    --identity-role) IDENTITY_ROLE="$2"; shift 2 ;;
    --federated-subject) FEDERATED_SUBJECT="$2"; shift 2 ;;
    --harden-role-only) ROLE_ONLY=true; shift ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown option: $1" >&2; usage 1 ;;
  esac
done

if [[ "${TARGET}" != "tenant" ]]; then
  python "${SCRIPT_DIR}/../scripts/deployment_contract.py" environment "$TARGET" >/dev/null || { echo "Invalid or disabled target." >&2; exit 2; }
fi

if [[ "${ROLE_ONLY}" == false && ( -z "${GITHUB_ORG}" || -z "${GITHUB_REPO}" ) ]]; then
  echo "Error: -o <github-org> and -r <github-repo> are required." >&2
  usage 1
fi

if [[ "${TARGET}" != "tenant" && -z "${SUBSCRIPTION_ID}" ]]; then
  echo "Error: -s <subscription-id> is required for --target ${TARGET}." >&2
  usage 1
fi
if [[ "$TARGET" != tenant && "$ROLE_ONLY" != true && -z "$IDENTITY_ROLE" ]]; then
  echo "A role-specific identity is required for workload targets." >&2
  exit 2
fi
if [[ "$TARGET" == tenant && "$ROLE_ONLY" != true && -z "$IDENTITY_ROLE" ]]; then
  echo "Tenant bootstrap requires separate PLAN and APPLY identities." >&2
  exit 2
fi

if [[ -n "$IDENTITY_ROLE" ]]; then
  case "$IDENTITY_ROLE" in PLAN|APPLY|IMAGE_BUILD|RG_PROVISIONER|RBAC_ADMIN) ;; *) echo "Invalid identity role." >&2; exit 1 ;; esac
  if [[ ( "$IDENTITY_ROLE" == RG_PROVISIONER || "$IDENTITY_ROLE" == RBAC_ADMIN ) && "$TARGET" == tenant ]]; then
    echo "$IDENTITY_ROLE requires a subscription target." >&2; exit 1
  fi
  if [[ "$TARGET" == tenant && "$IDENTITY_ROLE" != PLAN && "$IDENTITY_ROLE" != APPLY ]]; then
    echo "Tenant bootstrap supports only PLAN and APPLY identities." >&2; exit 1
  fi
  if [[ ! "$GITHUB_ORG" =~ ^[A-Za-z0-9_.-]+$ || ! "$GITHUB_REPO" =~ ^[A-Za-z0-9_.-]+$ || ! "$DEFAULT_BRANCH" =~ ^[A-Za-z0-9_./-]+$ ]]; then
    echo "Invalid repository or branch identifier." >&2; exit 1
  fi
  role_environment="$TARGET"
  if [[ "$IDENTITY_ROLE" == PLAN || "$IDENTITY_ROLE" == APPLY ]]; then
    role_environment=$(python "${SCRIPT_DIR}/../scripts/deployment_contract.py" workflow-environment "$TARGET" "${IDENTITY_ROLE,,}")
  fi
  if [[ "$IDENTITY_ROLE" == IMAGE_BUILD ]]; then role_environment="${TARGET}-image-build"; fi
  if [[ "$IDENTITY_ROLE" == RG_PROVISIONER ]]; then
    role_environment=$(python "${SCRIPT_DIR}/../scripts/deployment_contract.py" rg-provisioner-environment "$TARGET")
  fi
  if [[ "$IDENTITY_ROLE" == RBAC_ADMIN ]]; then
    role_environment=$(python "${SCRIPT_DIR}/../scripts/deployment_contract.py" rg-provisioner-environment "$TARGET")
  fi
  case "$IDENTITY_ROLE" in
    RG_PROVISIONER) subject_workflow="terraform-provision.yml" ;;
    RBAC_ADMIN) subject_workflow="terraform-provision.yml" ;;
    IMAGE_BUILD) subject_workflow="image-build.yml" ;;
    *) subject_workflow="terraform-${IDENTITY_ROLE,,}.yml" ;;
  esac
  if [[ "$ROLE_ONLY" == true || -z "$FEDERATED_SUBJECT" || ${#FEDERATED_SUBJECT} -gt 600 ||
        "$FEDERATED_SUBJECT" == *[$'\r\n\t']* ]]; then
    echo "An exact repository-scoped OIDC subject is required." >&2; exit 1
  fi
  if [[ -n "${CICD_IMMUTABLE_SUBJECT_PREFIX:-}" ]]; then
    expected_subject="${CICD_IMMUTABLE_SUBJECT_PREFIX}:environment:${role_environment}"
    if [[ "$FEDERATED_SUBJECT" != "$expected_subject" ]]; then
      echo "Federated subject does not match the immutable role environment." >&2; exit 1
    fi
  else
    expected_subject="repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:${role_environment}:job_workflow_ref:${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/${subject_workflow}@refs/heads/${DEFAULT_BRANCH}"
    if [[ "$FEDERATED_SUBJECT" != "$expected_subject" ]]; then
      echo "Federated subject does not match the role environment and workflow." >&2; exit 1
    fi
  fi
elif [[ -n "$FEDERATED_SUBJECT" ]]; then
  echo "--federated-subject requires --identity-role." >&2; exit 1
fi

if [[ -n "$IDENTITY_ROLE" ]]; then
  ROLE_NAME_SUFFIX="${IDENTITY_ROLE,,}"
  ROLE_NAME_SUFFIX="${ROLE_NAME_SUFFIX//_/-}"
  # A supplied display name is role-specific already; otherwise derive one
  # from the legacy target base name without ever sharing an application.
  APP_NAME="${APP_NAME:-gh-oidc-cicd-foundation-${TARGET}-${ROLE_NAME_SUFFIX}}"
else
  APP_NAME="${APP_NAME:-gh-oidc-cicd-foundation-${TARGET}}"
fi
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

echo "==> [${TARGET}] Resolving App Registration: ${APP_NAME}" >&2
matches=$(az ad app list --display-name "${APP_NAME}" --output json --only-show-errors |
  jq -c --arg name "${APP_NAME}" '[.[] | select(.displayName == $name) | .appId]')
count=$(jq -r 'length' <<<"$matches")
case "$count" in
  0) APP_ID=$(az ad app create --display-name "${APP_NAME}" --query appId -o tsv --only-show-errors) ;;
  1) APP_ID=$(jq -er '.[0]' <<<"$matches") ;;
  *) echo "Multiple app registrations have the requested display name; refusing ambiguous reuse." >&2; exit 1 ;;
esac
if [[ ! "$APP_ID" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]]; then
  echo "Application ID is invalid." >&2; exit 1
fi

principals=$(az ad sp list --filter "appId eq '${APP_ID}'" --output json --only-show-errors)
principal_count=$(jq -r 'length' <<<"$principals")
case "$principal_count" in
  0) if [[ -n "$IDENTITY_ROLE" ]]; then
       PRINCIPAL_ID=$(az ad sp create --id "${APP_ID}" --query id --output tsv --only-show-errors)
     else
       az ad sp create --id "${APP_ID}" --only-show-errors --output none
     fi ;;
  1) if [[ -n "$IDENTITY_ROLE" ]]; then PRINCIPAL_ID=$(jq -er '.[0].id' <<<"$principals"); fi ;;
  *) echo "Multiple service principals match the application; refusing ambiguous reuse." >&2; exit 1 ;;
esac

create_federated_credential() {
  local cred_name="$1"
  local subject="$2"
  local existing count

  existing=$(az ad app federated-credential list --id "${APP_ID}" --output json --only-show-errors |
    jq -c --arg name "$cred_name" '[.[] | select(.name == $name)]')
  count=$(jq -r 'length' <<<"$existing")
  if [[ "$count" == 1 ]]; then
    if ! jq -e --arg subject "$subject" '.[0] | .issuer == "https://token.actions.githubusercontent.com" and .subject == $subject and .audiences == ["api://AzureADTokenExchange"]' <<<"$existing" >/dev/null; then
      echo "Existing federated credential differs from the expected trust; refusing to replace it." >&2
      return 1
    fi
    return 0
  elif [[ "$count" != 0 ]]; then
    echo "Multiple federated credentials share the requested name." >&2
    return 1
  fi

  echo "==> [${TARGET}] Creating federated credential: ${cred_name} (subject: ${subject})" >&2
  az ad app federated-credential create \
    --id "${APP_ID}" \
    --parameters "$(jq -cn --arg name "$cred_name" --arg subject "$subject" '{name:$name,issuer:"https://token.actions.githubusercontent.com",subject:$subject,audiences:["api://AzureADTokenExchange"]}')" \
    --only-show-errors \
    --output none
}

if [[ -n "$IDENTITY_ROLE" ]]; then
  if [[ ! "$PRINCIPAL_ID" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]]; then
    echo "Service principal object ID is invalid." >&2; exit 1
  fi
  credential_name="gh-${TARGET}-${ROLE_NAME_SUFFIX}"
  reported_subject="$FEDERATED_SUBJECT"
  # The consolidated provisioner workflow has a different exact OIDC subject.
  # Preserve the previously deployed credential when adding the new trust.
  if [[ "$IDENTITY_ROLE" == RG_PROVISIONER ]]; then credential_name+="-workflow-v2"; fi
  if [[ -n "${CICD_IMMUTABLE_SUBJECT_PREFIX:-}" ]]; then
    [[ "${CICD_REPOSITORY_ID:-}" =~ ^[0-9]+$ && "${CICD_REPOSITORY_OWNER_ID:-}" =~ ^[0-9]+$ &&
       "$CICD_IMMUTABLE_SUBJECT_PREFIX" == "repo:${GITHUB_ORG}@${CICD_REPOSITORY_OWNER_ID}/${GITHUB_REPO}@${CICD_REPOSITORY_ID}" ]] || {
      echo "Invalid immutable GitHub repository identity." >&2; exit 1;
    }
    object_id=$(az ad app show --id "$APP_ID" --query id -o tsv --only-show-errors)
    [[ "$object_id" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]] || { echo "Invalid application object ID." >&2; exit 1; }
    credential_name="gh-${TARGET}-${ROLE_NAME_SUFFIX}-immutable"
    exact_subject="${CICD_IMMUTABLE_SUBJECT_PREFIX}:environment:${role_environment}"
    reported_subject="$exact_subject"
    workflow_ref="${GITHUB_ORG}/${GITHUB_REPO}/.github/workflows/${subject_workflow}@refs/heads/${DEFAULT_BRANCH}"
    expression="claims['sub'] eq '${exact_subject}' and claims['repository_id'] eq '${CICD_REPOSITORY_ID}' and claims['repository_owner_id'] eq '${CICD_REPOSITORY_OWNER_ID}' and claims['job_workflow_ref'] eq '${workflow_ref}'"
    url="https://graph.microsoft.com/beta/applications/${object_id}/federatedIdentityCredentials"
    credentials=$(az rest --method get --url "$url" --output json --only-show-errors)
    jq -e '(.value | type == "array") and (has("@odata.nextLink") | not)' <<<"$credentials" >/dev/null
    existing=$(jq -c --arg name "$credential_name" '[.value[] | select(.name == $name)]' <<<"$credentials")
    count=$(jq -er 'length' <<<"$existing")
    if [[ "$count" == 0 ]]; then
      body=$(jq -cn --arg name "$credential_name" --arg expression "$expression" '{name:$name,issuer:"https://token.actions.githubusercontent.com",audiences:["api://AzureADTokenExchange"],claimsMatchingExpression:{value:$expression,languageVersion:1}}')
      az rest --method post --url "https://graph.microsoft.com/beta/applications/${object_id}/federatedIdentityCredentials" --body "$body" --output none --only-show-errors
    elif [[ "$count" == 1 ]]; then
      jq -e --arg expression "$expression" '.[0] | .issuer == "https://token.actions.githubusercontent.com" and .audiences == ["api://AzureADTokenExchange"] and .claimsMatchingExpression == {value:$expression,languageVersion:1}' <<<"$existing" >/dev/null || { echo "Existing immutable credential does not match the reviewed trust." >&2; exit 1; }
    else
      echo "Ambiguous immutable federated credential." >&2; exit 1
    fi
  else
    create_federated_credential "$credential_name" "$FEDERATED_SUBJECT"
  fi
  if [[ "$TARGET" == tenant ]]; then
    permissions=(
      Policy.Read.All Group.Read.All DeviceManagementConfiguration.Read.All
      CloudPC.Read.All
    )
    if [[ "$IDENTITY_ROLE" == APPLY ]]; then
      permissions+=(
        Group.ReadWrite.All Policy.ReadWrite.ConditionalAccess
        DeviceManagementConfiguration.ReadWrite.All CloudPC.ReadWrite.All
      )
    fi
  elif [[ "$IDENTITY_ROLE" == PLAN ]]; then
    permissions=(CloudPC.Read.All)
  elif [[ "$IDENTITY_ROLE" == APPLY ]]; then
    permissions=(CloudPC.ReadWrite.All)
  else
    permissions=()
  fi
  if [[ "$TARGET" != tenant && "$IDENTITY_ROLE" != RG_PROVISIONER && "$IDENTITY_ROLE" != RBAC_ADMIN && "$IDENTITY_ROLE" != IMAGE_BUILD ]]; then
    group_lookup=$(PYTHONPATH="${SCRIPT_DIR}/../scripts" python -c 'import sys
from scope_values import load_scope, ROOT
def uses_names(node):
  if isinstance(node, dict):
    if node.get("enabled") is False:
      return False
    names = {"assigned_group_names", "assignment_group_names", "exclusion_group_names",
             "cloud_pc_user_group_names", "group_name", "cloud_pc_user_group_name"}
    return any((key in names and bool(value)) or uses_names(value) for key, value in node.items())
  if isinstance(node, list):
    return any(uses_names(value) for value in node)
  return False
documents = [load_scope(ROOT, sys.argv[1], domain=domain) for domain in ("avd", "w365")]
print("true" if any(uses_names(document) for document in documents) else "false")' "$TARGET")
    if [[ "$group_lookup" == true ]]; then permissions+=(Group.Read.All); fi
  fi
  if [[ ${#permissions[@]} -gt 0 ]]; then
    resource_access=()
    for permission in "${permissions[@]}"; do
      role_id=$(az ad sp show --id "$GRAPH_RESOURCE_ID" \
        --query "appRoles[?value=='$permission' && contains(allowedMemberTypes, 'Application')].id | [0]" -o tsv)
      [[ -n "$role_id" && "$role_id" != null ]] || { echo "$permission application role was not found." >&2; exit 1; }
      resource_access+=("${role_id}")
    done
    permission_manifest=$(jq -cn --arg api "$GRAPH_RESOURCE_ID" \
      --argjson access "$(printf '%s\n' "${resource_access[@]}" | jq -Rsc 'split("\n") | map(select(length > 0)) | unique | map({id:.,type:"Role"})')" \
      '[{resourceAppId:$api,resourceAccess:$access}]')
    az ad app update --id "$APP_ID" --required-resource-accesses "$permission_manifest" \
      --only-show-errors --output none
    sleep 15
    az ad app permission admin-consent --id "$APP_ID" --only-show-errors --output none
  fi
  jq -cn --arg scope "$TARGET" --arg role "$IDENTITY_ROLE" --arg name "$APP_NAME" \
    --arg client_id "$APP_ID" --arg principal_object_id "$PRINCIPAL_ID" --arg tenant_id "$TENANT_ID" \
    --arg subject "$reported_subject" \
    '{scope:$scope,role:$role,app_name:$name,client_id:$client_id,principal_object_id:$principal_object_id,tenant_id:$tenant_id,federated_subject:$subject}'
  exit 0
fi

if [[ -n "${CICD_IMMUTABLE_SUBJECT_PREFIX:-}" ]]; then
  REPOSITORY_SUBJECT_PREFIX="$CICD_IMMUTABLE_SUBJECT_PREFIX"
else
  REPOSITORY_SUBJECT_PREFIX="repo:${GITHUB_ORG}/${GITHUB_REPO}"
fi

# Environment-scoped credential: used by deploy.yml's 'apply' job,
# gated by this GitHub Environment's protection rules (required reviewers
# on 'prod').
create_federated_credential \
  "gh-${GITHUB_REPO}-env-${TARGET}" \
  "${REPOSITORY_SUBJECT_PREFIX}:environment:${TARGET}"

if [[ "${TARGET}" == "prod" ]]; then
  create_federated_credential \
    "gh-${GITHUB_REPO}-env-prod-apply" \
    "${REPOSITORY_SUBJECT_PREFIX}:environment:prod-apply"
fi
if [[ "${TARGET}" == "test" || "${TARGET}" == "prod" ]]; then
  create_federated_credential \
    "gh-${GITHUB_REPO}-env-${TARGET}-plan" \
    "${REPOSITORY_SUBJECT_PREFIX}:environment:${TARGET}-plan"
fi

if [[ "${TARGET}" != "tenant" ]]; then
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
fi
