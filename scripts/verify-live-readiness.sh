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

scan() {
  local file="$1" context="$2" matches
  matches=$(yq -o=json 'explode(.)' "$file" | jq -r --arg context "$context" '
    . as $doc |
    paths(strings) as $p |
    [range(1; $p | length) as $n |
      ($doc | getpath($p[:$n]) | objects | .enabled?)] as $flags |
    select(($flags | index(false)) == null) |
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
      enabled
    ' <<< "$document" >/dev/null; then
      active=true
      scan "$file" enabled
    fi
  done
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
