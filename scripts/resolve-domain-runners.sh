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

target_for_domain() {
  local scope="$1" stack="$2" region="${3:-all}"
  jq -e --arg scope "$scope" --arg stack "$stack" '.bindings[$scope] | has($stack)' <<<"$registry" >/dev/null || return 1
  if jq -e --arg stack "$stack" '(.private_runner_domains // ["avd", "w365"]) | index($stack) != null' <<<"$registry" >/dev/null; then
    pools_for_scope "$scope" "$region" |
      jq -ce 'to_entries | sort_by(.key) | map(select(.value != "ubuntu-latest")) | .[0].value // error("No active private runner pool")'
  else
    printf '%s\n' '"ubuntu-latest"'
  fi
}

if [[ "${1:-}" == --target ]]; then
  [[ $# -eq 3 || $# -eq 4 ]] || { echo "Usage: $0 --target <scope> <stack> [region]" >&2; exit 2; }
  target_for_domain "$2" "$3" "${4:-all}"
elif [[ "${1:-}" == --requests ]]; then
  [[ $# -eq 1 || $# -eq 2 ]] || exit 2
  region="${2:-all}"
  # Input: selected request array; output: a map keyed by scope/domain.
  requests=$(jq -ce 'if type != "array" then error("Expected request array")
    else map(. + {env: (.env // .environment), domain: (.domain // .stack_name)}) end |
    if all(.[]; (.env | type == "string") and (.domain | type == "string")) and
      (length == (map([.env, .domain]) | unique | length)) then . else error("Invalid or duplicate runner requests") end')
  result='{}'
  while IFS= read -r request; do
    scope=$(jq -er '.env' <<<"$request")
    stack=$(jq -er '.domain' <<<"$request")
    target=$(target_for_domain "$scope" "$stack" "$region")
    result=$(jq -c --arg key "$scope/$stack" --argjson row "$request" --argjson target "$target" \
      '. + {($key): ($row + {runner_target: $target})}' <<<"$result")
  done < <(jq -c '.[]' <<<"$requests")
  printf '%s\n' "$result"
elif [[ $# -eq 0 ]]; then
  mapfile -t scopes < <(jq -r '.scopes | to_entries[] | select(.value.enabled) | .key' <<<"$registry")
  for scope in "${scopes[@]}"; do
    pools_for_scope "$scope" | jq -c --arg scope "$scope" '{key: $scope, value: .}'
  done | jq -sc 'from_entries + {tenant: "ubuntu-latest"}'
else
  exit 2
fi
