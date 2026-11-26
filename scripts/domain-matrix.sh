#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
for tool in git python yq jq; do
  command -v "$tool" >/dev/null || { echo "ERROR: $tool is required." >&2; exit 1; }
done

declare -A selected
select_domain() {
  selected["$1/$2"]=true
}
head_config() {
  python scripts/environment_config.py --git-ref HEAD "environments/$1"
}
select_runner_network() {
  local env="$1" config
  config=$(head_config "$env")
  if jq -e '
    (.platform_ops.github_vmss_runners | .enabled == true and .network.private_dns_zone_ref != null) or
    (.platform_ops | .enabled == true and .ai.enabled == true and .ai.private_endpoint_subnet_ref != null) or
    any(.compute_vms[]?[]?; .enabled == true)
  ' <<<"$config" >/dev/null; then
    select_domain "$env" network
  fi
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
  config=$(head_config "$env")
  select_runner_network "$env"
  for entry in network:network avd:avd w365:w365 platform_ops:platform-ops; do
    if jq -e --arg key "${entry%%:*}" '
      .[$key] |
      if $key == "platform_ops" then .enabled == true
      else any(.. | objects; .enabled? == true) end
    ' <<<"$config" >/dev/null; then
      select_domain "$env" "${entry#*:}"
    fi
  done
  if jq -e '
    .global.platform_management.budgets.enabled == true or .compute_gallery.enabled == true or
    any(.compute_vms[]?[]?; .enabled == true)
  ' <<<"$config" >/dev/null; then
    select_domain "$env" platform-ops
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
      for domain in network platform-ops avd w365; do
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
          environments/test/02-platform-ops/*|environments/prod/02-platform-ops/*|\
          environments/test/04-compute-vms/*|environments/prod/04-compute-vms/*|\
          environments/test/05-ai-services/*|environments/prod/05-ai-services/*|\
          environments/test/02-platform-ops.yaml|environments/prod/02-platform-ops.yaml)
            env=${path#environments/}
            select_runner_network "${env%%/*}"
            domain=platform-ops ;;
          environments/test/01-network*|environments/prod/01-network*)
            env=${path#environments/}
            env=${env%%/*}
            config=$(head_config "$env")
            if jq -e '.platform_ops.github_vmss_runners.enabled == true or
              (.platform_ops.enabled == true and .platform_ops.ai.enabled == true) or
              any(.compute_vms[]?[]?; .enabled == true)' <<<"$config" >/dev/null; then
              select_domain "$env" platform-ops
            fi
            domain=network ;;
          environments/test/03-shared-images*|environments/prod/03-shared-images*)
            env=${path#environments/}
            env=${env%%/*}
            domain=platform-ops ;;
          environments/test/06-avd/*|environments/prod/06-avd/*|environments/test/04-avd.yaml|environments/prod/04-avd.yaml) domain=avd ;;
          environments/test/07-w365/*|environments/prod/07-w365/*|environments/test/05-w365.yaml|environments/prod/05-w365.yaml) domain=w365 ;;
          stacks/02-network/*|modules/network/*|modules/isolated-hub/*|modules/net-hub-boundary/*|modules/domain-network-*/*) domain=network ;;
          modules/virtual-machine/*)
            for env in test prod; do select_domain "$env" network; select_domain "$env" platform-ops; done
            continue ;;
          stacks/04-avd/*|modules/domain-avd-hostpool/*|modules/domain-avd-appgroup/*|modules/domain-avd-workspace/*|modules/mw-fslogix/*) domain=avd ;;
          stacks/05-w365/*|modules/domain-w365-policy/*|modules/mw-w365/*) domain=w365 ;;
          stacks/03-platform-ops/*|modules/core-logging-kv/*|modules/core-governance/*|modules/core-operations/*|modules/ai-foundry-secure/*|modules/github-vmss-runners/*) domain=platform-ops ;;
          environments/tenant/00-tenant-global.yaml|environments/tenant/00-identity-security/03-hybrid-identity.yaml) select_enabled test; select_enabled prod; continue ;;
          scripts/environment_config.py|scripts/scope_values.py|scripts/with-scope-values.sh|config-values/*|.github/actions/inject-scope-values/action.yml|scripts/domain-matrix.sh|scripts/resolve-domain-runners.sh|scripts/runner-topology.jq|scripts/domain-state-moves.py|scripts/validate-domain-config.sh|scripts/validate-network-egress.py|scripts/ci-requirements.txt|.github/workflows/deploy-domains.yml|.github/workflows/domain-execute.yml) select_all; continue ;;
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
    if [[ "${selected[$env/platform-ops]:-}" == true ]]; then select_runner_network "$env"; fi
    if [[ "${selected[$env/avd]:-}" == true || "${selected[$env/w365]:-}" == true ]]; then
      select_domain "$env" network
    fi
  done
fi

entries=()
for env in test prod; do
  for domain in network platform-ops avd w365; do
    if [[ "${selected[$env/$domain]:-}" == true ]]; then
      case "$domain" in
        network) stack=02-network ;;
        platform-ops) stack=03-platform-ops ;;
        avd) stack=04-avd ;;
        w365) stack=05-w365 ;;
      esac
      entries+=("$(jq -cn --arg env "$env" --arg domain "$domain" --arg stack "$stack" '
        {env:$env,domain:$domain,path:("stacks/"+$stack)}
      ')")
    fi
  done
done
if [[ ${#entries[@]} -eq 0 ]]; then
  echo '{"tier1":[],"tier2":[]}'
else
  printf '%s\n' "${entries[@]}" | jq -sc '{tier1: [ .[] | select(.domain == "network") ], tier2: [ .[] | select(.domain != "network") ]}'
fi
