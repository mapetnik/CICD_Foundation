#!/usr/bin/env bash
set -euo pipefail

target=${1:?Expected protected GitHub Environment}
[[ "${GITHUB_EVENT_NAME:-}" == workflow_dispatch && "${GITHUB_REF:-}" == refs/heads/main &&
   "${GITHUB_REF_PROTECTED:-}" == true ]] || exit 1
gh api "repos/$GITHUB_REPOSITORY/environments/$target" |
  jq -e 'any(.protection_rules[]; .type == "required_reviewers" and .prevent_self_review == true and (.reviewers | length > 0))' >/dev/null
gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID/approvals" |
  jq -e --arg target "$target" --arg actor "$GITHUB_ACTOR" '
    any(.[]; .state == "approved" and (.user.login | ascii_downcase) != ($actor | ascii_downcase)
      and any(.environments[]; .name == $target))
  ' >/dev/null
