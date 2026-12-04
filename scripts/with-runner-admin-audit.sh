#!/usr/bin/env bash
set -euo pipefail
umask 077
case "${1:-}/${2:-}/${3:-}/${RUNNER_ACTION:-}/$#" in
  bash/scripts/runner-admin.sh/drain/drain/3|bash/scripts/runner-admin.sh/suspend/suspend/3|\
  bash/scripts/runner-admin.sh/observe/observe/3|bash/scripts/runner-admin.sh/resume/resume/3|\
  bash/scripts/runner-initialize.sh//initialize/2|bash/scripts/runner-destroy.sh//destroy/2) ;;
  *) echo "Unsupported runner administration entry point." >&2; exit 2 ;;
esac
directory=$(mktemp -d)
export RUNNER_AUDIT_PLAN_FILE="$directory/plan-sha256"
trap 'rm -f -- "$RUNNER_AUDIT_PLAN_FILE"; rmdir -- "$directory"' EXIT
python -m pip install -r modules/services/github-runners/runtime/requirements.txt >/dev/null
if [[ "$RUNNER_ACTION" == initialize ]]; then
  export RUNNER_AUDIT_TARGET
  runner_config=$(python scripts/deployment_contract.py runner-config "$RUNNER_SCOPE" "${RUNNER_INSTANCE:?Select a runner instance}")
  suspend=$(yq -r '.platform_ops.github_vmss_runners.suspend_compute' "$runner_config")
  RUNNER_AUDIT_TARGET=active
  if [[ $suspend == true ]]; then RUNNER_AUDIT_TARGET=suspended; fi
fi
python scripts/runner-admin-audit.py begin pending
status=0
"$@" || status=$?
python scripts/runner-admin-audit.py end "$status"
exit "$status"
