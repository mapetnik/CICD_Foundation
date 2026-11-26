#!/usr/bin/env bash
set -euo pipefail
umask 077

case "${RUNNER_SCOPE:-}" in
  test) state_key=greenfield/test/platform-ops.tfstate ;;
  prod) state_key=greenfield/platform-ops.tfstate ;;
  *) exit 2 ;;
esac
for tool in gh jq yq az terraform python; do command -v "$tool" >/dev/null; done
bash scripts/require-runner-approval.sh "$RUNNER_SCOPE-runner-initialize"
bash scripts/validate-domain-config.sh --scope "$RUNNER_SCOPE"
bash scripts/verify-live-readiness.sh "$RUNNER_SCOPE"
yq -e '.platform_ops.github_vmss_runners.enabled == true' "environments/$RUNNER_SCOPE/02-platform-ops/runners/we/runner-01/00-runner.yaml" >/dev/null
tmp=$(mktemp -d)
trap 'rm -f -- "$tmp/runtime.zip" "$tmp/runner.plan"; rmdir -- "$tmp"' EXIT
python -m pip install -r modules/github-vmss-runners/runtime/requirements.txt >/dev/null
printf "%s\n" "Runner state writes are blocked pending coordinated privileged migration." >&2
exit 2
bash scripts/generate-backend-config.sh "$RUNNER_SCOPE"
terraform -chdir=stacks/03-platform-ops init -input=false -reconfigure \
  -backend-config="$PWD/environments/$RUNNER_SCOPE.backend.hcl" -backend-config="key=$state_key"
bash scripts/with-scope-values.sh "$RUNNER_SCOPE" python scripts/runner-initialize.py "$tmp/runner.plan" "$tmp/runtime.zip"
