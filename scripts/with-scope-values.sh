#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
scope="${1:?Select a scope}"
shift

if [[ "$#" -lt 2 || "$2" != "$scope" ]]; then
  echo "Use the coordinated GitHub Terraform workflow with a matching scope." >&2
  exit 2
fi

if [[ "$#" -lt 3 ]]; then
  echo "A target stack is required." >&2
  exit 2
fi
stack="$3"

case "$1" in
  claims|verify|plan|drift|apply) ;;
  *) echo "Only the coordinated Terraform runtime is supported." >&2; exit 2 ;;
esac

bash "$root/scripts/validate-domain-config.sh" --scope "$scope" --domain "$stack" >&2
TF_VAR_resolved_scope_json=$(python "$root/scripts/environment_config.py" --scope "$scope" --domain "$stack" --require-values)
export TF_VAR_resolved_scope_json
if [[ "$scope" != tenant ]]; then
  TF_VAR_resolved_tenant_json=$(python "$root/scripts/environment_config.py" --scope tenant --domain identity --require-values --test-preparation |
    jq -c '{tenant, stacks: {identity: {identity: .stacks.identity.identity}}}')
  export TF_VAR_resolved_tenant_json
fi
exec python "$root/scripts/secure_rollout.py" "$@"
