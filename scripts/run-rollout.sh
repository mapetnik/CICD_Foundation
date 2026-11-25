#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
mode="${1:?Select plan or apply}"
case "$mode" in plan|apply) ;; *) exit 2 ;; esac
scope="${DEPLOY_SCOPE:?Select a scope}"
stack="${DEPLOY_STACK:?Select a stack}"
region="${DEPLOY_REGION:-all}"
component="${DEPLOY_COMPONENT:-all}"

selection=$(bash scripts/resolve-deploy-targets.sh --scope "$scope" --stack "$stack" --region "$region" --component "$component")
targets=()
if [[ -n "$selection" ]]; then mapfile -t targets <<< "$selection"; fi
bash scripts/check-go-live-readiness.sh --scope "$scope" --stage "${stack:0:2}"
bash scripts/generate-backend-config.sh "$scope"

dir="$root/stacks/$stack"
plan="$dir/tfplan"
manifest="$plan.selection"
if [[ "$mode" == apply ]]; then
  cmp -s "$manifest" <(printf '%s\n' "$scope" "$stack" "$region" "$component" "$selection") || {
    echo "The apply selection must match the saved plan." >&2
    exit 1
  }
fi
backend=(-backend-config="$root/environments/$scope.backend.hcl")
if [[ "$scope" == test ]]; then
  backend+=("-backend-config=key=greenfield/test/${stack:3}.tfstate")
fi
terraform -chdir="$dir" init -input=false "${backend[@]}"

case "$stack" in
  02-network|04-avd|05-w365)
    terraform -chdir="$dir" state pull | (cd "$dir" && python "$root/scripts/domain-state-moves.py" "${stack:3}")
    ;;
esac

if [[ "$mode" == plan ]]; then
  if [[ "$stack" == 03-platform-ops ]] && yq -e '.platform_ops.github_vmss_runners.enabled == true' \
      "environments/$scope/02-platform-ops/runners/we/runner-01/00-runner.yaml" >/dev/null; then
    bash scripts/verify-live-readiness.sh "$scope"
  fi
  terraform -chdir="$dir" plan -input=false -lock-timeout=5m -var="environment=$scope" "${targets[@]}" -out="$plan"
  printf '%s\n' "$scope" "$stack" "$region" "$component" "$selection" > "$manifest"
else
  if [[ "$stack" == 05-w365 ]]; then
    python scripts/validate-cloud-pc-steering.py --live-scope "$scope"
  fi
  terraform -chdir="$dir" show -json "$plan" | python scripts/guard-runner-plan.py
  terraform -chdir="$dir" apply -input=false -lock-timeout=5m "$plan"
fi
