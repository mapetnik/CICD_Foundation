#!/usr/bin/env bash
set -euo pipefail

target=${1:?Expected protected GitHub Environment}
[[ ( "${GITHUB_EVENT_NAME:-}" == workflow_dispatch || "${GITHUB_EVENT_NAME:-}" == push ) && "${GITHUB_REF:-}" == refs/heads/main &&
   "${GITHUB_REF_PROTECTED:-}" == true ]] || exit 1
allow_self=false
scope=${SCOPE:-${RUNNER_SCOPE:-}}
if [[ -n "$scope" ]]; then
  registry=$(python scripts/deployment_contract.py environment "$scope")
  if jq -e --arg target "$target" '.github_rg_provisioner_environment == $target or .github_apply_environment == $target' <<<"$registry" >/dev/null; then
    allow_self=$(jq -r '.allow_self_review' <<<"$registry")
  fi
fi
gh api "repos/$GITHUB_REPOSITORY/environments/$target" |
  jq -e --argjson allow_self "$allow_self" 'any(.protection_rules[]; .type == "required_reviewers" and (.prevent_self_review == true or $allow_self) and (.reviewers | length > 0))' >/dev/null
gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID/approvals" |
  jq -e --arg target "$target" --arg actor "$GITHUB_ACTOR" --argjson allow_self "$allow_self" '
    any(.[]; .state == "approved" and ($allow_self or (.user.login | ascii_downcase) != ($actor | ascii_downcase))
      and any(.environments[]; .name == $target))
  ' >/dev/null
