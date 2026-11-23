#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
for tool in git yq jq; do
  command -v "$tool" >/dev/null || { echo "ERROR: $tool is required." >&2; exit 1; }
done

declare -A selected
select_domain() {
  selected["$1/$2"]=true
}
select_all() {
  local env
  for env in test prod; do
    select_domain "$env" network
    select_domain "$env" avd
    select_domain "$env" w365
    select_domain "$env" platform-ops
  done
}

select_enabled() {
  local env="$1" entry config
  for entry in 01-network:network 02-avd:avd 03-w365:w365 04-platform-ops:platform-ops; do
    config="environments/$env/${entry%%:*}.yaml"
    if git show "HEAD:$config" | yq -o=json 'explode(.)' | jq -e '
      if has("platform_ops") then .platform_ops.enabled == true
      else any(.. | objects; .enabled? == true) end' >/dev/null; then
      select_domain "$env" "${entry#*:}"
    fi
  done
  config="environments/$env/00-global.yaml"
  if git show "HEAD:$config" | yq -o=json '.' | jq -e '.global.platform_management.budgets.enabled == true' >/dev/null; then
    select_domain "$env" platform-ops
  fi
  config="environments/$env/05-shared-images.yaml"
  if git show "HEAD:$config" | yq -o=json '.' | jq -e '.compute_gallery.enabled == true' >/dev/null; then
    select_domain "$env" avd
  fi
}


case "${1:-}" in
  --enabled)
    [[ $# -eq 1 ]] || exit 1
    select_enabled test
    select_enabled prod
    ;;
  --domain)
    [[ $# -eq 4 && "$3" == --environment ]] || { echo "Usage: $0 --domain <network|avd|w365|platform-ops|all> --environment <test|prod|all>" >&2; exit 1; }
    [[ "$2" == network || "$2" == avd || "$2" == w365 || "$2" == platform-ops || "$2" == all ]] || { echo "ERROR: unknown domain: $2" >&2; exit 1; }
    [[ "$4" == test || "$4" == prod || "$4" == all ]] || { echo "ERROR: unknown environment: $4" >&2; exit 1; }
    for env in test prod; do
      [[ "$4" == all || "$4" == "$env" ]] || continue
      for domain in network avd w365 platform-ops; do
        [[ "$2" == all || "$2" == "$domain" ]] && select_domain "$env" "$domain"
      done
    done
    ;;
  --base)
    [[ $# -eq 2 ]] || { echo "ERROR: --base requires a commit." >&2; exit 1; }
    if [[ "$2" =~ ^0+$ ]]; then
      select_all
    else
      base="$(git rev-parse --verify --end-of-options "$2^{commit}")"
      while IFS= read -r -d '' path; do
        case "$path" in
          environments/test/00-global.yaml|environments/prod/00-global.yaml)
            env=${path#environments/}
            env=${env%%/*}
            select_enabled "$env"
            if git cat-file -e "$base:$path" 2>/dev/null &&
              git show "$base:$path" | yq -o=json '.' | jq -e '.global.platform_management.budgets.enabled == true' >/dev/null; then
              select_domain "$env" platform-ops
            fi
            continue
            ;;
          environments/test/04-platform-ops.yaml|environments/prod/04-platform-ops.yaml) domain=platform-ops ;;
          environments/test/01-network.yaml|environments/prod/01-network.yaml) domain=network ;;
          environments/test/02-avd.yaml|environments/prod/02-avd.yaml|environments/test/05-shared-images.yaml|environments/prod/05-shared-images.yaml) domain=avd ;;
          environments/test/03-w365.yaml|environments/prod/03-w365.yaml) domain=w365 ;;
          stacks/network/*|modules/isolated-hub/*|modules/net-hub-boundary/*) domain=network ;;
          stacks/avd/*|modules/domain-avd-hostpool/*|modules/domain-avd-appgroup/*|modules/domain-avd-workspace/*|modules/mw-fslogix/*) domain=avd ;;
          stacks/w365/*|modules/domain-w365-policy/*|modules/mw-w365/*) domain=w365 ;;
          stacks/platform-ops/*|modules/core-logging-kv/*|modules/core-governance/*|modules/core-operations/*|modules/ai-foundry-secure/*) domain=platform-ops ;;
          environments/tenant/00-tenant-global.yaml) select_enabled test; select_enabled prod; continue ;;
          scripts/domain-matrix.sh|scripts/domain-state-moves.py|scripts/validate-domain-config.sh|scripts/ci-requirements.txt|.github/workflows/deploy-domains.yml|.github/workflows/domain-execute.yml) select_all; continue ;;
          *) continue ;;
        esac
        if [[ "$path" == environments/* ]]; then
          env=${path#environments/}
          select_domain "${env%%/*}" "$domain"
        else
          for env in test prod; do select_domain "$env" "$domain"; done
        fi
      done < <(git diff --name-only --no-renames -z "$base" HEAD --)
    fi
    ;;
  *) echo "Usage: $0 --enabled | --base <commit> | --domain <domain> --environment <environment>" >&2; exit 1 ;;
esac

# Explicit full workload dispatches retain the network prerequisite.
if [[ "$1" == --domain ]]; then
  for env in test prod; do
    if [[ "${selected[$env/avd]:-}" == true || "${selected[$env/w365]:-}" == true ]]; then
      select_domain "$env" network
    fi
  done
fi

entries=()
for env in test prod; do
  for domain in network avd w365 platform-ops; do
    if [[ "${selected[$env/$domain]:-}" == true ]]; then
      entries+=("$(jq -cn --arg env "$env" --arg domain "$domain" '{env:$env,domain:$domain,path:("stacks/"+$domain)}')")
    fi
  done
done
if [[ ${#entries[@]} -eq 0 ]]; then
  echo '{"tier1":[],"tier2":[]}'
else
  printf '%s\n' "${entries[@]}" | jq -sc '{tier1: [ .[] | select(.domain == "network") ], tier2: [ .[] | select(.domain != "network") ]}'
fi
