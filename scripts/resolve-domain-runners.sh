#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
registered=$(python "$root/scripts/deployment_contract.py" scopes)
mapfile -t scopes < <(jq -er '.[]' <<<"$registered")
for scope in "${scopes[@]}"; do
  scope="${scope%$'\r'}"
  document=$(python "$root/scripts/environment_config.py" --scope "$scope" --domain services)
  jq -c --arg scope "$scope" '
    (.platform_ops.github_vmss_runners // {} | to_entries |
      map(. as $entry |
        if ($entry.value.enabled | type) != "boolean" or ($entry.value.suspend_compute | type) != "boolean" then
          error("Invalid runner switches for " + $scope + "/" + $entry.key)
        else {key: $entry.key, value:
          (if $entry.value.enabled and ($entry.value.suspend_compute | not) then
            {group: ("cicd-foundation-" + $scope), labels: ["self-hosted", "linux", "azure-private", ("pool-" + ($entry.key | gsub("/"; "-")))]}
           else "ubuntu-latest" end)} end) | from_entries) as $pools |
    {key: $scope, value: $pools}
  ' <<<"$document"
done | jq -sc 'from_entries + {tenant: "ubuntu-latest"}'
