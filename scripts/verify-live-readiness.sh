#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
errors=0

if [[ $# -gt 1 || ( $# -eq 1 && ! "$1" =~ ^(tenant|test|prod|all)$ ) ]]; then
  echo "Usage: bash scripts/verify-live-readiness.sh [tenant|test|prod|all]" >&2
  exit 2
fi

for command in az terraform yq jq; do
  if ! command -v "$command" >/dev/null; then
    echo "Install $command and add it to PATH." >&2
    errors=1
  fi
done

check_version() {
  local name="$1" minimum="$2" version="$3"
  if ! jq -en --arg actual "$version" --arg minimum "$minimum" '
    def components: split("-")[0] | split(".") | map(tonumber);
    ($actual | components) >= ($minimum | components)
  ' >/dev/null 2>&1; then
    echo "$name requires $minimum or later. Detected: ${version:-unknown}." >&2
    errors=1
  fi
}
if command -v jq >/dev/null; then
  if command -v az >/dev/null; then
    check_version "Azure CLI" 2.30.0 "$(az version --output json | jq -r '."azure-cli" // ""')"
  fi
  if command -v terraform >/dev/null; then
    check_version Terraform 1.9.5 "$(terraform version -json | jq -r '.terraform_version // ""')"
  fi
fi
if ! command -v yq >/dev/null || ! command -v jq >/dev/null; then
  exit 1
fi

scopes=(tenant test prod)
if [[ "${1:-all}" != all ]]; then scopes=("$1"); fi
tenant_needed=false
prod_backend_needed=false
if [[ -f environments/tenant/02-intune-endpoints.yaml &&
  -f environments/test/05-w365.yaml && -f environments/prod/05-w365.yaml ]]; then
  python scripts/validate-cloud-pc-steering.py || errors=1
  python -X utf8 scripts/validate-environment-templates.py || errors=1
fi

scan() {
  local file="$1" context="$2" matches
  matches=$(yq -o=json 'explode(.)' "$file" | jq -r --arg context "$context" '
    . as $doc |
    paths(strings) as $p |
    [range(1; $p | length) as $n |
      ($doc | getpath($p[:$n]) | objects | .enabled?)] as $flags |
    select(if $p[:2] == ["platform_ops", "github_vmss_runners"] then
      $doc.platform_ops.github_vmss_runners.enabled == true
    else ($flags | index(false)) == null end) |
    select((($context == "global" or $context == "backend") and ($p[0] == "global" or $p[0] == "tenant") and
      ($context != "backend" or $p[1] == "state_backend")) or ($flags | index(true)) != null) |
    ($doc | getpath($p)) | scan("__[A-Z][A-Z0-9_]*__") as $placeholder |
    "\($p | map(tostring) | join(".")) = \($placeholder)"
  ')
  if [[ -n "$matches" ]]; then
    while IFS= read -r line; do printf '%s: %s\n' "$file" "$line" >&2; done <<< "$matches"
    errors=1
  fi
}

for scope in "${scopes[@]}"; do
  if [[ ${RUNNER_READINESS_CONFIG_ONLY:-false} != true && -f "environments/$scope/01-network.yaml" ]] &&
    ! python scripts/validate-network-egress.py "environments/$scope/01-network.yaml"; then
    errors=1
  fi
  active=false
  for file in "environments/$scope/"*.yaml; do
    document=$(yq -o=json 'explode(.)' "$file")
    if jq -e '
      def enabled:
        if type == "object" then
          if .enabled? == false then false
          else .enabled? == true or any(.[]; enabled) end
        elif type == "array" then any(.[]; enabled)
        else false end;
      .platform_ops.github_vmss_runners.enabled == true or enabled
    ' <<< "$document" >/dev/null; then
      active=true
      scan "$file" enabled
    fi
  done
  if [[ "$scope" != tenant && -f "environments/$scope/02-platform-ops.yaml" ]] &&
    yq -e '.platform_ops.github_vmss_runners.enabled == true' "environments/$scope/02-platform-ops.yaml" >/dev/null; then
    if [[ ${RUNNER_READINESS_CONFIG_ONLY:-false} != true &&
      -f "environments/$scope/01-network.yaml" && -f "environments/$scope/03-shared-images.yaml" ]] &&
      ! python scripts/runner-operational-readiness.py "$scope"; then
      errors=1
    fi
    if [[ -f "environments/$scope/01-network.yaml" && -f "environments/$scope/03-shared-images.yaml" ]]; then
      if report=$(yq -o=json 'explode(.)' "environments/$scope/"{00-global,01-network,02-platform-ops,03-shared-images}.yaml | jq -se -f scripts/runner-topology.jq); then
        jq -r '
          (.rbac_requirements[] | "Cross-subscription \(.resource): \(.target) requires \(.role)"),
          "Effective Cross-Subscription RBAC still requires the Phase 3B Azure authorization check."
        ' <<<"$report"
      else
        errors=1
      fi
    elif ! jq -se '
      add | .global as $global | .platform_ops.github_vmss_runners.network as $network |
      ($global.platform_management.budgets.enabled == true) and
      ($global.contacts.budget_alert_emails | type == "array" and length > 0 and all(.[]; test("^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$"))) and
      ($global.tags | all(.cost_center, .owner; type == "string" and length > 0 and (test("^__") | not))) and
      ($global.subscription_id | type == "string" and test("^[0-9a-fA-F-]{36}$") and (gsub("[0-]"; "") | length > 0)) and
      all({blob:"privatelink.blob.core.windows.net",queue:"privatelink.queue.core.windows.net",
           table:"privatelink.table.core.windows.net",sites:"privatelink.azurewebsites.net"} | to_entries[];
        . as $zone |
        ((try ($network.storage_dns_zone_ids[$zone.key] |
          capture("^/subscriptions/(?<subscription>[0-9a-fA-F-]{36})/resourceGroups/[^/]+/providers/Microsoft[.]Network/privateDnsZones/(?<name>[^/]+)$";"i")) catch null) // null) as $id |
        $id != null and $id.name == $zone.value and
        ($id.subscription | gsub("[0-]"; "") | length > 0) and
        (($id.subscription | ascii_downcase) == ($global.subscription_id | ascii_downcase) or
          any($network.cross_subscription_dns_roles[]?;
            (.subscription_id | ascii_downcase) == ($id.subscription | ascii_downcase) and
            (.roles | index("Private DNS Zone Contributor") != null and index("Reader") != null))))
    ' < <(yq -o=json 'explode(.)' "environments/$scope/00-global.yaml" "environments/$scope/02-platform-ops.yaml") >/dev/null; then
      echo "$scope runner readiness requires an enabled subscription budget, alert mailboxes, cost_center/owner tags and exact private DNS zone IDs. Cross-subscription DNS requires declared Private DNS Zone Contributor and Reader roles." >&2
      errors=1
    fi
  fi
  if [[ "$active" == true ]]; then
    tenant_needed=true
    if [[ "$scope" == tenant ]]; then
      prod_backend_needed=true
    else
      scan "environments/$scope/00-global.yaml" global
      if [[ "$scope" == prod ]]; then prod_backend_needed=false; fi
    fi
  fi
done

if [[ "$tenant_needed" == true ]]; then
  scan environments/tenant/00-tenant-global.yaml global
fi
if [[ "$prod_backend_needed" == true ]]; then
  scan environments/prod/00-global.yaml backend
fi

if [[ "$errors" != 0 ]]; then
  echo "Readiness check failed. Replace the listed placeholders in the named files and fix any tool versions." >&2
  exit 1
fi
echo "Local tool versions and enabled-scope placeholders passed."
