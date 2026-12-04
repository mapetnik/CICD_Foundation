#!/usr/bin/env bash
set -euo pipefail
umask 077

RUNNER_SCOPE="${RUNNER_SCOPE:-}"
[[ -n "$RUNNER_SCOPE" ]] || exit 2
: "${RUNNER_INSTANCE:?Select a runner instance as region/instance}"
binding=$(python scripts/deployment_contract.py binding "$RUNNER_SCOPE" services)
state_key=$(jq -er '.key' <<<"$binding")
config=$(python scripts/deployment_contract.py runner-config "$RUNNER_SCOPE" ${RUNNER_INSTANCE:+"$RUNNER_INSTANCE"})
yq -e '.platform_ops.github_vmss_runners.enabled == false' "$config" >/dev/null
tmp=$(mktemp -d)
trap 'rm -f -- "$tmp/runner.plan"; rmdir -- "$tmp"' EXIT
python -m pip install -r modules/services/github-runners/runtime/requirements.txt
python scripts/runner-destroy.py --check
printf "%s\n" "Runner state writes are blocked pending coordinated privileged migration." >&2
exit 2
bash scripts/generate-backend-config.sh "$RUNNER_SCOPE"
terraform -chdir=stacks/services init -input=false -reconfigure \
  -backend-config="$PWD/scopes/$RUNNER_SCOPE.backend.hcl" -backend-config="key=$state_key"
bash scripts/with-scope-values.sh "$RUNNER_SCOPE" terraform -chdir=stacks/services plan -input=false -lock-timeout=120s \
  -var="environment=$RUNNER_SCOPE" -out="$tmp/runner.plan" >/dev/null
python scripts/runner-destroy.py "$tmp/runner.plan"
