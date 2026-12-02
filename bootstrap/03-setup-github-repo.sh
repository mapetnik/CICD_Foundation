#!/usr/bin/env bash
#
# 03-setup-github-repo.sh
#
# Configures GitHub repository settings that cannot be expressed as files in
# this repo, for all THREE OIDC identities (tenant, test, prod - see
# docs/security-and-permissions.md):
#   - Repository Variables (not Secrets) for each of the three Service
#     Principal / Entra ID App identities
#   - 'tenant', 'test', and 'prod' Environments, with Required Reviewers
#     enforced on 'prod' only
#   - Branch protection on the default branch, requiring the CI pipeline's
#     aggregate status check ('ci-success') and a pull request before merge
#
# Usage:
#   ./bootstrap/03-setup-github-repo.sh -o <github-org> -r <github-repo> \
#       --tenant-client-id <id> --tenant-tenant-id <id> \
#       --test-client-id <id> --test-tenant-id <id> --test-subscription-id <id> \
#       --prod-client-id <id> --prod-tenant-id <id> --prod-subscription-id <id> \
#       [-b <default-branch>] [-u <prod-reviewer-username>]...
#
# Requires: GitHub CLI (`gh`) authenticated via `gh auth login`, with admin
# permissions on the target repository.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

GITHUB_ORG=""
GITHUB_REPO=""
DEFAULT_BRANCH="main"
PROD_REVIEWERS=()
ROLE_IDENTITIES_ONLY=false
TEST_ONLY=false
WORKLOAD_SCOPE=""
WORKLOAD_CLIENT_ID=""
WORKLOAD_TENANT_ID=""
WORKLOAD_SUBSCRIPTION_ID=""

TENANT_CLIENT_ID=""
TENANT_TENANT_ID=""
TEST_CLIENT_ID=""
TEST_TENANT_ID=""
TEST_SUBSCRIPTION_ID=""
PROD_CLIENT_ID=""
PROD_TENANT_ID=""
PROD_SUBSCRIPTION_ID=""

usage() {
  cat <<EOF
Usage: $0 -o <github-org> -r <github-repo> \\
    --tenant-client-id <id> --tenant-tenant-id <id> \\
    --test-client-id <id> --test-tenant-id <id> --test-subscription-id <id> \\
    --prod-client-id <id> --prod-tenant-id <id> --prod-subscription-id <id> \\
    [-b <default-branch>] [-u <reviewer-username>]...
EOF
  exit "${1:-0}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -o) GITHUB_ORG="$2"; shift 2 ;;
    -r) GITHUB_REPO="$2"; shift 2 ;;
    -b) DEFAULT_BRANCH="$2"; shift 2 ;;
    -u) PROD_REVIEWERS+=("$2"); shift 2 ;;
    --role-identities-only) ROLE_IDENTITIES_ONLY=true; shift ;;
    --test-only) TEST_ONLY=true; shift ;;
    --scope) WORKLOAD_SCOPE="$2"; shift 2 ;;
    --client-id) WORKLOAD_CLIENT_ID="$2"; shift 2 ;;
    --tenant-id) WORKLOAD_TENANT_ID="$2"; shift 2 ;;
    --subscription-id) WORKLOAD_SUBSCRIPTION_ID="$2"; shift 2 ;;
    --tenant-client-id) TENANT_CLIENT_ID="$2"; shift 2 ;;
    --tenant-tenant-id) TENANT_TENANT_ID="$2"; shift 2 ;;
    --test-client-id) TEST_CLIENT_ID="$2"; shift 2 ;;
    --test-tenant-id) TEST_TENANT_ID="$2"; shift 2 ;;
    --test-subscription-id) TEST_SUBSCRIPTION_ID="$2"; shift 2 ;;
    --prod-client-id) PROD_CLIENT_ID="$2"; shift 2 ;;
    --prod-tenant-id) PROD_TENANT_ID="$2"; shift 2 ;;
    --prod-subscription-id) PROD_SUBSCRIPTION_ID="$2"; shift 2 ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown option: $1" >&2; usage 1 ;;
  esac
done

if [[ -n "$WORKLOAD_SCOPE" ]]; then
  required_values=(GITHUB_ORG GITHUB_REPO WORKLOAD_CLIENT_ID WORKLOAD_TENANT_ID WORKLOAD_SUBSCRIPTION_ID)
else
  required_values=(GITHUB_ORG GITHUB_REPO TEST_CLIENT_ID TEST_TENANT_ID TEST_SUBSCRIPTION_ID)
  if [[ "$TEST_ONLY" == false ]]; then required_values+=(TENANT_CLIENT_ID TENANT_TENANT_ID PROD_CLIENT_ID PROD_TENANT_ID PROD_SUBSCRIPTION_ID); fi
fi
for var_name in "${required_values[@]}"; do
  if [[ -z "${!var_name}" ]]; then
    echo "Error: missing required value for ${var_name}." >&2
    usage 1
  fi
done

if [[ -z "$WORKLOAD_SCOPE" && ${#PROD_REVIEWERS[@]} -eq 0 ]]; then
  echo "Error: at least one production reviewer is required." >&2
  exit 1
fi
if [[ -n "$WORKLOAD_SCOPE" ]]; then
  registry=$(python "${SCRIPT_DIR}/../scripts/deployment_contract.py" environment "$WORKLOAD_SCOPE")
  if [[ ${#PROD_REVIEWERS[@]} -eq 0 ]]; then
    echo "Error: at least one reviewer is required for the provisioner environment." >&2
    exit 1
  fi
fi

REPO="${GITHUB_ORG}/${GITHUB_REPO}"

echo "==> Setting repository variables on ${REPO} (not secrets - OIDC needs no client secret)"
if [[ -z "$WORKLOAD_SCOPE" && "$ROLE_IDENTITIES_ONLY" == false ]]; then
  gh variable set AZURE_TEST_CLIENT_ID --repo "${REPO}" --body "${TEST_CLIENT_ID}"
  if [[ "$TEST_ONLY" == false ]]; then
    gh variable set AZURE_TENANT_CLIENT_ID --repo "${REPO}" --body "${TENANT_CLIENT_ID}"
    gh variable set AZURE_PROD_CLIENT_ID --repo "${REPO}" --body "${PROD_CLIENT_ID}"
  fi
fi
if [[ -z "$WORKLOAD_SCOPE" && "$TEST_ONLY" == false ]]; then gh variable set AZURE_TENANT_TENANT_ID --repo "${REPO}" --body "${TENANT_TENANT_ID}"; fi

if [[ -n "$WORKLOAD_SCOPE" ]]; then
  scope_key="${WORKLOAD_SCOPE^^}"
  scope_key="${scope_key//-/_}"
  gh variable set "AZURE_${scope_key}_TENANT_ID" --repo "${REPO}" --body "${WORKLOAD_TENANT_ID}"
  gh variable set "AZURE_${scope_key}_SUBSCRIPTION_ID" --repo "${REPO}" --body "${WORKLOAD_SUBSCRIPTION_ID}"
else
  gh variable set AZURE_TEST_TENANT_ID --repo "${REPO}" --body "${TEST_TENANT_ID}"
  gh variable set AZURE_TEST_SUBSCRIPTION_ID --repo "${REPO}" --body "${TEST_SUBSCRIPTION_ID}"
fi

if [[ -z "$WORKLOAD_SCOPE" && "$TEST_ONLY" == false ]]; then
  gh variable set AZURE_PROD_TENANT_ID --repo "${REPO}" --body "${PROD_TENANT_ID}"
  gh variable set AZURE_PROD_SUBSCRIPTION_ID --repo "${REPO}" --body "${PROD_SUBSCRIPTION_ID}"
fi

create_environment() {
  local env_name="$1"
  local require_reviewers="$2"
  local prevent_self_review="${3:-$require_reviewers}"
  local reviewers_json="[]"
  local branch_policy='{"protected_branches": true, "custom_branch_policies": false}'

  echo "==> Creating/updating environment: ${env_name}"

  if [[ "${require_reviewers}" == "true" && ${#PROD_REVIEWERS[@]} -gt 0 ]]; then
    reviewers_json="[]"
    for login in "${PROD_REVIEWERS[@]}"; do
      local user_id
      user_id=$(gh api "users/${login}" --jq '.id')
      reviewers_json=$(echo "${reviewers_json}" | jq --argjson id "${user_id}" '. + [{"type": "User", "id": $id}]')
    done
  fi
  if [[ "${env_name}" == *-plan ]]; then
    branch_policy="null"
  fi

  gh api --method PUT "repos/${REPO}/environments/${env_name}" --input - <<EOF
{
  "wait_timer": 0,
  "prevent_self_review": ${prevent_self_review},
  "reviewers": ${reviewers_json},
  "deployment_branch_policy": ${branch_policy}
}
EOF
}

# 'tenant' and 'test' have no required reviewers (fast-follow deploys);
# 'prod' is gated by PROD_REVIEWERS - see docs/security-and-permissions.md.
if [[ -n "$WORKLOAD_SCOPE" ]]; then
  primary=$(jq -r '.github_apply_environment' <<<"$registry")
  plan=$(jq -r '.github_plan_environment' <<<"$registry")
  provisioner=$(jq -r '.github_rg_provisioner_environment' <<<"$registry")
  prevent_self_review=$(jq -r '.allow_self_review | not' <<<"$registry")
  create_environment "$primary" "true" "$prevent_self_review"
  [[ "$plan" == "$primary" ]] || create_environment "$plan" "true" "$prevent_self_review"
  create_environment "$provisioner" "true" "$prevent_self_review"
else
create_environment "test" "false"
if [[ "$TEST_ONLY" == false ]]; then
create_environment "tenant" "false"
create_environment "prod" "true"
create_environment "prod-apply" "true"
create_environment "prod-plan" "true"
create_environment "prod-rg-provisioner" "true"
create_environment "prod-runner-admin" "true"
create_environment "prod-runner-destroy" "true"
fi
create_environment "test-plan" "true"
create_environment "test-rg-provisioner" "true"
create_environment "test-runner-admin" "true"
create_environment "test-runner-destroy" "true"
fi

if [[ -z "$WORKLOAD_SCOPE" && "$TEST_ONLY" == false ]]; then
echo "==> Applying branch protection to '${DEFAULT_BRANCH}'"
# Targets the 'ci-success' aggregate job in ci.yml rather than the
# individual lint/security-scan/validate matrix jobs, since matrix job
# status-check names vary per changed project and can't be pinned reliably.
gh api --method PUT "repos/${REPO}/branches/${DEFAULT_BRANCH}/protection" --input - <<EOF
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["ci-success"]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": true
  },
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false
}
EOF
fi

echo "==> Configuring repository-wide GitHub Actions OIDC subject isolation"
existing_oidc_configuration=$(gh api "repos/${REPO}/actions/oidc/customization/sub")
jq -e '
  .use_default == true or
  (.use_default == false and .include_claim_keys == ["repo", "environment", "job_workflow_ref"])
' <<<"$existing_oidc_configuration" >/dev/null || {
  echo "Refusing to replace an unexpected repository OIDC subject customization." >&2
  exit 1
}
gh api --method PUT "repos/${REPO}/actions/oidc/customization/sub" --input - <<EOF
{
  "use_default": false,
  "include_claim_keys": ["repo", "environment", "job_workflow_ref"]
}
EOF
oidc_configuration=$(gh api "repos/${REPO}/actions/oidc/customization/sub")
jq -e '
  .use_default == false and
  (.include_claim_keys == ["repo", "environment", "job_workflow_ref"])
' <<<"$oidc_configuration" >/dev/null || {
  echo "GitHub OIDC subject customization could not be verified." >&2
  exit 1
}


cat <<EOF

==> Done. Review in GitHub:
    - Settings > Secrets and variables > Actions > Variables
    - Settings > Environments (tenant, test, prod)
    - Settings > Branches (protection on ${DEFAULT_BRANCH})
EOF
