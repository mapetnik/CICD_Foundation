#!/usr/bin/env bash
set -euo pipefail
umask 077

RUNNER_SCOPE="${RUNNER_SCOPE:-}"
[[ -n "$RUNNER_SCOPE" ]] || exit 2
: "${RUNNER_INSTANCE:?Select a runner instance as region/instance}"
binding=$(python scripts/deployment_contract.py binding "$RUNNER_SCOPE" services)
state_key=$(jq -er '.key' <<<"$binding")
for tool in gh jq yq az terraform python; do command -v "$tool" >/dev/null; done
bash scripts/require-runner-approval.sh "$RUNNER_SCOPE-runner-initialize"
bash scripts/validate-domain-config.sh --scope "$RUNNER_SCOPE"
bash scripts/verify-live-readiness.sh "$RUNNER_SCOPE"
runner_config=$(python scripts/deployment_contract.py runner-config "$RUNNER_SCOPE" ${RUNNER_INSTANCE:+"$RUNNER_INSTANCE"})
yq -e '.platform_ops.github_vmss_runners.enabled == true' "$runner_config" >/dev/null
tmp=$(mktemp -d)
trap 'rm -f -- "$tmp/runtime.zip" "$tmp/runner.plan"; rmdir -- "$tmp"' EXIT
python -m pip install -r modules/services/github-runners/runtime/requirements.txt >/dev/null
printf "%s\n" "Runner state writes are blocked pending coordinated privileged migration." >&2
exit 2
bash scripts/generate-backend-config.sh "$RUNNER_SCOPE"
terraform -chdir=stacks/services init -input=false -reconfigure \
  -backend-config="$PWD/scopes/$RUNNER_SCOPE.backend.hcl" -backend-config="key=$state_key"
export TF_VAR_resolved_scope_json
TF_VAR_resolved_scope_json=$(python scripts/environment_config.py --scope "$RUNNER_SCOPE" --domain services --require-values)
python scripts/runner-initialize.py "$tmp/runner.plan" "$tmp/runtime.zip"
