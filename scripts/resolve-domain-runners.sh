#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
registry=$(python "$root/scripts/deployment_contract.py" registry)

pools_for_scope() {
  local scope="$1" region="${2:-all}" document
  document=$(python "$root/scripts/environment_config.py" --scope "$scope" --domain services)
  jq -c --arg scope "$scope" --arg region "$region" '
    (.tenant.naming_standards.subnet_region_short_codes[$region] // $region) as $region_code |
    (.platform_ops.github_vmss_runners // {} | to_entries |
      map(select($region == "all" or (.key | split("/")[0]) == $region_code)) |
      map(. as $entry |
        if ($entry.value.enabled | type) != "boolean" or ($entry.value.suspend_compute | type) != "boolean" then
          error("Invalid runner switches for " + $scope + "/" + $entry.key)
        else {key: $entry.key, value:
          (if $entry.value.enabled and ($entry.value.suspend_compute | not) then
            {group: ("cicd-foundation-" + $scope), labels: ["self-hosted", "linux", "azure-private", ("pool-" + ($entry.key | gsub("/"; "-")))]}
           else "ubuntu-latest" end)} end) | from_entries) as $pools |
    $pools
  ' <<<"$document"
}

if [[ "${1:-}" == --target ]]; then
  [[ $# -eq 3 || $# -eq 4 ]] || { echo "Usage: $0 --target <scope> <stack> [region]" >&2; exit 2; }
  scope="$2"; stack="$3"; region="${4:-all}"
  jq -e --arg scope "$scope" --arg stack "$stack" '.bindings[$scope] | has($stack)' <<<"$registry" >/dev/null
  if jq -e --arg stack "$stack" '(.private_runner_domains // ["avd", "w365"]) | index($stack) != null' <<<"$registry" >/dev/null; then
    pools_for_scope "$scope" "$region" |
      jq -ce 'to_entries | sort_by(.key) | map(select(.value != "ubuntu-latest")) | .[0].value // error("No active private runner pool")'
  else
    printf '%s\n' '"ubuntu-latest"'
  fi
elif [[ $# -eq 0 ]]; then
  mapfile -t scopes < <(jq -r '.scopes | to_entries[] | select(.value.enabled) | .key' <<<"$registry")
  for scope in "${scopes[@]}"; do
    pools_for_scope "$scope" | jq -c --arg scope "$scope" '{key: $scope, value: .}'
  done | jq -sc 'from_entries + {tenant: "ubuntu-latest"}'
else
  exit 2
fi
