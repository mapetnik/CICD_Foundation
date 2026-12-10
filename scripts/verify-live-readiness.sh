#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
errors=0

if [[ $# -gt 1 || ( $# -eq 1 && ! "$1" =~ ^(tenant|test|prod|all)$ ) ]]; then
  echo "Usage: bash scripts/verify-live-readiness.sh [tenant|test|prod|all]" >&2
  exit 2
fi

for command in az terraform python jq; do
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
  check_version jq 1.6 "$(jq --version | sed 's/^jq-//')"
  if command -v az >/dev/null; then
    check_version "Azure CLI" 2.30.0 "$(az version --output json | jq -r '."azure-cli" // ""')"
  fi
  if command -v terraform >/dev/null; then
    check_version Terraform 1.9.5 "$(terraform version -json | jq -r '.terraform_version // ""')"
  fi
fi
if ! command -v python >/dev/null || ! command -v jq >/dev/null; then
  exit 1
fi

scopes=(tenant test prod)
if [[ "${1:-all}" != all ]]; then scopes=("$1"); fi
REQUESTED_SCOPE="${1:-all}"
tenant_needed=false
prod_backend_needed=false
load_document() {
  local scope="$1" variable="CONFIG_VALUES_${1^^}_FILE"
  local preparation=()
  if [[ "$scope" == tenant && "$REQUESTED_SCOPE" == test ]]; then preparation=(--test-preparation); fi
  if [[ -n "${!variable:-}" || -f "values/$scope.yaml" ]]; then
    python scripts/environment_config.py --scope "$scope" --all-domains --require-values "${preparation[@]}"
  else
    python scripts/environment_config.py --scope "$scope" --all-domains "${preparation[@]}"
  fi
}

scan() {
  local file="$1" context="$2" document="$3" matches
  matches=$(jq -r --arg context "$context" '
    . as $doc |
    paths(strings) as $p |
    [range(1; $p | length) as $n |
      ($doc | getpath($p[:$n]) | objects | .enabled?)] as $flags |
    select(if $p[:2] == ["platform_ops", "github_vmss_runners"] then
      ($doc.platform_ops.github_vmss_runners[$p[2]].enabled == true)
    else ($flags | index(false)) == null end) |
    select((($context == "global" or $context == "backend") and ($p[0] == "global" or $p[0] == "tenant") and
      ($context != "backend" or $p[1] == "state_backend")) or ($flags | index(true)) != null) |
    ($doc | getpath($p)) | scan("__[A-Z][A-Z0-9_]*__") as $placeholder |
    "\($p | map(tostring) | join(".")) = \($placeholder)"
  ' <<<"$document")
  if [[ -n "$matches" ]]; then
    while IFS= read -r line; do printf '%s: %s\n' "$file" "$line" >&2; done <<< "$matches"
    errors=1
  fi
}

for scope in "${scopes[@]}"; do
  directory="scopes/$scope"
  if ! document=$(load_document "$scope"); then
    errors=1
    continue
  fi
  if [[ ${RUNNER_READINESS_CONFIG_ONLY:-false} != true && -d "$directory/network" ]] &&
    ! python scripts/validate-network-egress.py - <<<"$document"; then
    errors=1
  fi
  active=false
  if jq -e '
    def enabled:
      if type == "object" then
        if .enabled? == false then false
        else .enabled? == true or any(.[]; enabled) end
      elif type == "array" then any(.[]; enabled)
      else false end;
    enabled
  ' <<<"$document" >/dev/null; then
    active=true
    scan "$directory" enabled "$document"
  fi
  if jq -e 'any((.platform_ops.github_vmss_runners // {})[]; .enabled == true)' <<<"$document" >/dev/null; then
    if [[ ${RUNNER_READINESS_CONFIG_ONLY:-false} != true && -d "$directory/network" &&
      -d "$directory/services/shared-images" ]] && ! python scripts/runner-operational-readiness.py "$scope"; then
      errors=1
    fi
    if [[ -d "$directory/network" && -d "$directory/services/shared-images" ]]; then
      if report=$(jq -se -f scripts/runner-topology.jq <<<"$document"); then
        jq -r '
          (.rbac_requirements[] | "Cross-subscription \(.resource): \(.target) requires \(.role)"),
          "Effective Cross-Subscription RBAC still requires the Phase 3B Azure authorization check."
        ' <<<"$report"
      else
        errors=1
      fi
    elif ! jq -e '
      .global as $global | all((.platform_ops.github_vmss_runners // {})[] | select(.enabled == true); .network as $network |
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
            (.roles | index("Private DNS Zone Contributor") != null and index("Reader") != null)))))
    ' <<<"$document" >/dev/null; then
      echo "$scope runner readiness requires an enabled subscription budget, alert mailboxes, cost_center/owner tags and exact private DNS zone IDs. Cross-subscription DNS requires declared Private DNS Zone Contributor and Reader roles." >&2
      errors=1
    fi
  fi
  if [[ "$active" == true ]]; then
    tenant_needed=true
    if [[ "$scope" == tenant ]]; then
      prod_backend_needed=true
    else
      scan "$directory/env.yaml" global "$document"
      if [[ "$scope" == prod ]]; then prod_backend_needed=false; fi
    fi
  fi
done

if [[ "$tenant_needed" == true && "$REQUESTED_SCOPE" != test ]]; then
  tenant_document=$(load_document tenant) || exit 1
  scan scopes/global.yaml global "$tenant_document"
fi
if [[ "$prod_backend_needed" == true && "$REQUESTED_SCOPE" != test ]]; then
  prod_document=$(load_document prod) || exit 1
  scan scopes/prod/env.yaml backend "$prod_document"
fi

if [[ "$errors" != 0 ]]; then
  echo "Readiness check failed. Populate the matching scope values file and fix any tool versions." >&2
  exit 1
fi
echo "Local tool versions and enabled-scope placeholders passed."
