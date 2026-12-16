#!/usr/bin/env bash
set -euo pipefail

target=${1:?Expected protected GitHub Environment}
protected_ref="${GITHUB_REF_PROTECTED:-}"
test_provision_exception=false
test_state_initialization_exception=false
if [[ "${SCOPE:-}" == test && "$target" == test-rg-provisioner &&
      "${GITHUB_EVENT_NAME:-}" == workflow_dispatch && "${GITHUB_RUN_ATTEMPT:-}" == 1 &&
      "${GITHUB_REF:-}" == refs/heads/main &&
      "${OPERATION:-}" == provision-resource-groups &&
      "${SINGLE_MAINTAINER_TEST_PROVISION_APPROVAL:-}" == true ]]; then
  test_provision_exception=true
fi
if [[ "${SCOPE:-}" == test && "$target" == test-rg-provisioner &&
      "${GITHUB_EVENT_NAME:-}" == workflow_dispatch && "${GITHUB_RUN_ATTEMPT:-}" == 1 &&
      "${GITHUB_REF:-}" == refs/heads/main && "${OPERATION:-}" == initialize-state &&
      "${SINGLE_MAINTAINER_TEST_STATE_INITIALIZATION_APPROVAL:-}" == true ]]; then
  test_state_initialization_exception=true
fi
[[ ( "${GITHUB_EVENT_NAME:-}" == workflow_dispatch || "${GITHUB_EVENT_NAME:-}" == push ) &&
   "${GITHUB_REF:-}" == refs/heads/main &&
   ( "$protected_ref" == true || "$test_provision_exception" == true || "$test_state_initialization_exception" == true ) ]] || exit 1
security_profile=production
scope=${SCOPE:-${RUNNER_SCOPE:-}}
if [[ -n "$scope" ]]; then
  registry=$(python scripts/deployment_contract.py environment "$scope")
  if jq -e --arg target "$target" '.github_rg_provisioner_environment == $target or .github_apply_environment == $target' <<<"$registry" >/dev/null; then
    security_profile=$(jq -r '.security_profile' <<<"$registry")
  fi
fi
environment=$(gh api "repos/$GITHUB_REPOSITORY/environments/$target")
if [[ "$security_profile" == production ]]; then
  jq -e 'any(.protection_rules[]; .type == "required_reviewers" and .prevent_self_review == true and (.reviewers | length > 0))' <<<"$environment" >/dev/null
  gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID/approvals" |
    jq -e --arg target "$target" --arg actor "$GITHUB_ACTOR" '
      any(.[]; .state == "approved"
        and (.user.login | ascii_downcase) != ($actor | ascii_downcase)
        and any(.environments[]; .name == $target))
    ' >/dev/null
else
  jq -e '.deployment_branch_policy.protected_branches == true and
         .deployment_branch_policy.custom_branch_policies == false and
         any(.protection_rules[]; .type == "branch_policy")' <<<"$environment" >/dev/null
fi
