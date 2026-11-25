#!/usr/bin/env bash
set -euo pipefail

for scope in test prod; do
  yq -o=json 'explode(.)' "environments/$scope/02-platform-ops/runners/we/runner-01/00-runner.yaml" |
    jq -c --arg scope "$scope" '
      .platform_ops.github_vmss_runners as $runner |
      {key: $scope, value:
        (if $runner == null then "ubuntu-latest"
         elif ($runner.enabled | type) != "boolean" or
              ($runner.suspend_compute | type) != "boolean" then
           error("Invalid runner switches for " + $scope)
         elif $runner.enabled and ($runner.suspend_compute | not) then
           {group: ("cicd-foundation-" + $scope), labels: ["self-hosted", "linux", "azure-private"]}
         else "ubuntu-latest" end)}
    '
done | jq -sc 'from_entries + {tenant: "ubuntu-latest"}'
