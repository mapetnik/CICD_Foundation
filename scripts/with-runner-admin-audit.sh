#!/usr/bin/env bash
set -euo pipefail
umask 077
directory=$(mktemp -d)
export RUNNER_AUDIT_PLAN_FILE="$directory/plan-sha256"
trap 'rm -f -- "$RUNNER_AUDIT_PLAN_FILE"; rmdir -- "$directory"' EXIT
python -m pip install -r modules/github-vmss-runners/runtime/requirements.txt >/dev/null
if [[ "$RUNNER_ACTION" == initialize ]]; then
  export RUNNER_AUDIT_TARGET
  suspend=$(yq -r '.platform_ops.github_vmss_runners.suspend_compute' "environments/$RUNNER_SCOPE/02-platform-ops/runners/we/runner-01/00-runner.yaml")
  RUNNER_AUDIT_TARGET=active
  if [[ $suspend == true ]]; then RUNNER_AUDIT_TARGET=suspended; fi
fi
python scripts/runner-admin-audit.py begin pending
status=0
"$@" || status=$?
python scripts/runner-admin-audit.py end "$status"
exit "$status"
