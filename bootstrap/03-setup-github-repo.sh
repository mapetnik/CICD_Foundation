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
CONFIGURE_GOVERNANCE=false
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
    --configure-governance) CONFIGURE_GOVERNANCE=true; shift ;;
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
  required_values=(GITHUB_ORG GITHUB_REPO WORKLOAD_CLIENT_ID WORKLOAD_TENANT_ID)
  if [[ "$WORKLOAD_SCOPE" != tenant ]]; then required_values+=(WORKLOAD_SUBSCRIPTION_ID); fi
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
  if [[ "$WORKLOAD_SCOPE" == tenant ]]; then
    security_profile="nonproduction"
  else
    registry=$(python "${SCRIPT_DIR}/../scripts/deployment_contract.py" environment "$WORKLOAD_SCOPE")
    security_profile=$(jq -er '.security_profile' <<<"$registry")
  fi
  if [[ "$security_profile" == production && ${#PROD_REVIEWERS[@]} -eq 0 ]]; then
    echo "Error: at least one independent reviewer is required for the production provisioner environment." >&2
    exit 1
  fi
fi

REPO="${GITHUB_ORG}/${GITHUB_REPO}"

echo "==> Setting repository variables on ${REPO} (not secrets - OIDC needs no client secret)"
# Read the repository inventory once. A failed or incomplete read must not
# be interpreted as a missing variable.
variable_endpoint="repos/${REPO}/actions/variables"
repository_variables=$(gh api --paginate --slurp "${variable_endpoint}?per_page=100" |
  jq -ce '
    if type == "array" and length > 0 and
      all(.[]; (.variables | type == "array") and
        (.total_count | type == "number")) then
      [.[].variables[]] as $vars |
      if all(.[]; .total_count == ($vars | length)) and
        all($vars[]; (.name | type == "string") and (.value | type == "string")) and
        ([$vars[].name | ascii_upcase] | unique | length) == ($vars | length)
      then [$vars[] | .name |= ascii_upcase] else error("Incomplete repository variable inventory") end
    else error("Invalid repository variable inventory") end')

set_repository_variable() {
  local name="$1" value="$2"
  if jq -e --arg name "$name" --arg value "$value" \
      'any(.[]; .name == $name and .value == $value)' <<<"$repository_variables" >/dev/null; then
    echo "==> Reusing repository variable: $name"
  elif jq -e --arg name "$name" 'any(.[]; .name == $name)' <<<"$repository_variables" >/dev/null; then
    gh api --method PATCH "${variable_endpoint}/${name}" -f value="$value" >/dev/null
  else
    gh api --method POST "$variable_endpoint" -f name="$name" -f value="$value" >/dev/null
  fi
}
if [[ -z "$WORKLOAD_SCOPE" && "$ROLE_IDENTITIES_ONLY" == false ]]; then
  set_repository_variable AZURE_TEST_CLIENT_ID "${TEST_CLIENT_ID}"
  if [[ "$TEST_ONLY" == false ]]; then
    set_repository_variable AZURE_TENANT_CLIENT_ID "${TENANT_CLIENT_ID}"
    set_repository_variable AZURE_PROD_CLIENT_ID "${PROD_CLIENT_ID}"
  fi
fi
if [[ -z "$WORKLOAD_SCOPE" && "$TEST_ONLY" == false ]]; then set_repository_variable AZURE_TENANT_TENANT_ID "${TENANT_TENANT_ID}"; fi

if [[ -n "$WORKLOAD_SCOPE" ]]; then
  scope_key="${WORKLOAD_SCOPE^^}"
  scope_key="${scope_key//-/_}"
  set_repository_variable "AZURE_${scope_key}_TENANT_ID" "${WORKLOAD_TENANT_ID}"
  if [[ "$WORKLOAD_SCOPE" != tenant ]]; then
    set_repository_variable "AZURE_${scope_key}_SUBSCRIPTION_ID" "${WORKLOAD_SUBSCRIPTION_ID}"
  fi
else
  set_repository_variable AZURE_TEST_TENANT_ID "${TEST_TENANT_ID}"
  set_repository_variable AZURE_TEST_SUBSCRIPTION_ID "${TEST_SUBSCRIPTION_ID}"
fi

if [[ -z "$WORKLOAD_SCOPE" && "$TEST_ONLY" == false ]]; then
  set_repository_variable AZURE_PROD_TENANT_ID "${PROD_TENANT_ID}"
  set_repository_variable AZURE_PROD_SUBSCRIPTION_ID "${PROD_SUBSCRIPTION_ID}"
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

  body=$(jq -cn --argjson branch "$branch_policy" '{deployment_branch_policy:$branch}')
  if [[ "$require_reviewers" == true ]]; then
    body=$(jq -cn --argjson body "$body" --argjson prevent "$prevent_self_review" \
      --argjson reviewers "$reviewers_json" '$body + {wait_timer:0,prevent_self_review:$prevent,reviewers:$reviewers}')
  fi
  gh api --method PUT "repos/${REPO}/environments/${env_name}" --input - <<<"$body"
}

# 'tenant' and 'test' have no required reviewers (fast-follow deploys);
# 'prod' is gated by PROD_REVIEWERS - see docs/security-and-permissions.md.
if [[ -n "$WORKLOAD_SCOPE" ]]; then
  if [[ "$WORKLOAD_SCOPE" == tenant ]]; then
    primary="tenant"; plan="tenant"; provisioner=""
  else
    primary=$(jq -r '.github_apply_environment' <<<"$registry")
    plan=$(jq -r '.github_plan_environment' <<<"$registry")
    provisioner=$(jq -r '.github_rg_provisioner_environment' <<<"$registry")
  fi
  prevent_self_review=true
  if [[ "$WORKLOAD_SCOPE" != tenant ]]; then
    prevent_self_review=$(jq -r '.allow_self_review | not' <<<"$registry")
  fi
  require_reviewers=false
  if [[ "$security_profile" == production ]]; then require_reviewers=true; fi
  create_environment "$primary" "$require_reviewers" "$prevent_self_review"
  [[ "$plan" == "$primary" ]] || create_environment "$plan" "$require_reviewers" "$prevent_self_review"
  if [[ -n "$provisioner" ]]; then create_environment "$provisioner" "$require_reviewers" "$prevent_self_review"; fi
  if [[ "$WORKLOAD_SCOPE" != tenant ]]; then create_environment "${WORKLOAD_SCOPE}-image-build" "$require_reviewers" "true"; fi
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

if [[ ( -z "$WORKLOAD_SCOPE" && "$TEST_ONLY" == false ) || "$CONFIGURE_GOVERNANCE" == true ]]; then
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

if [[ "$CONFIGURE_GOVERNANCE" == true ]]; then
  ruleset_name="CICD Foundation protected branch"
  rulesets=$(gh api --paginate --slurp "repos/${REPO}/rulesets?includes_parents=false")
  matching=$(jq -ce --arg name "$ruleset_name" '[.[][] | select(.name == $name)]' <<<"$rulesets")
  count=$(jq -er 'length' <<<"$matching")
  if [[ "$count" == 0 ]]; then
    jq -cn --arg name "$ruleset_name" --arg branch "refs/heads/${DEFAULT_BRANCH}" '
      {name:$name,target:"branch",enforcement:"active",bypass_actors:[],
       conditions:{ref_name:{include:[$branch],exclude:[]}},rules:[
         {type:"deletion"},{type:"non_fast_forward"},{type:"required_linear_history"},
         {type:"pull_request",parameters:{dismiss_stale_reviews_on_push:true,require_code_owner_review:true,
           require_last_push_approval:true,required_approving_review_count:1,required_review_thread_resolution:true}},
         {type:"required_status_checks",parameters:{strict_required_status_checks_policy:true,
           required_status_checks:[{context:"ci-success"}]}}]}' |
      gh api --method POST "repos/${REPO}/rulesets" --input - >/dev/null
  elif [[ "$count" == 1 ]]; then
    ruleset_id=$(jq -er '.[0].id | select(type == "number" and . > 0)' <<<"$matching")
    ruleset=$(gh api "repos/${REPO}/rulesets/${ruleset_id}")
    jq -e --arg branch "refs/heads/${DEFAULT_BRANCH}" '
      .target == "branch" and .enforcement == "active" and (.bypass_actors | length == 0) and
      .conditions.ref_name.include == [$branch] and .conditions.ref_name.exclude == [] and
      ([.rules[].type] | sort) == (["deletion","non_fast_forward","pull_request","required_linear_history","required_status_checks"] | sort) and
      any(.rules[]; .type == "pull_request" and .parameters.dismiss_stale_reviews_on_push == true and
        .parameters.require_code_owner_review == true and .parameters.require_last_push_approval == true and
        .parameters.required_approving_review_count >= 1 and .parameters.required_review_thread_resolution == true) and
      any(.rules[]; .type == "required_status_checks" and .parameters.strict_required_status_checks_policy == true and
        any(.parameters.required_status_checks[]; .context == "ci-success"))
    ' <<<"$ruleset" >/dev/null || { echo "Existing branch ruleset differs from the required protection." >&2; exit 1; }
  else
    echo "Ambiguous branch ruleset." >&2; exit 1
  fi
fi

if [[ -z "${CICD_IMMUTABLE_SUBJECT_PREFIX:-}" ]]; then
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
else
  oidc_configuration=$(gh api "repos/${REPO}/actions/oidc/customization/sub")
  jq -e --arg prefix "$CICD_IMMUTABLE_SUBJECT_PREFIX" '
    .use_default == true and .use_immutable_subject == true and .sub_claim_prefix == $prefix
  ' <<<"$oidc_configuration" >/dev/null || { echo "Immutable GitHub OIDC configuration changed." >&2; exit 1; }
fi


cat <<EOF

==> Done. Review in GitHub:
    - Settings > Secrets and variables > Actions > Variables
    - Settings > Environments (tenant, test, prod)
    - Settings > Branches (protection on ${DEFAULT_BRANCH})
EOF
