#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
python_bin="${PYTHON:-python}"
for tool in git jq; do
  command -v "$tool" >/dev/null || { echo "ERROR: $tool is required." >&2; exit 1; }
done
command -v "$python_bin" >/dev/null || { echo "ERROR: $python_bin is required." >&2; exit 1; }
registry=$("$python_bin" scripts/deployment_contract.py registry)
registered=$(jq -c '.scopes | to_entries | map(select(.value.enabled) | .key)' <<<"$registry")
mapfile -t scopes < <(jq -er '.[]' <<<"$registered")
for index in "${!scopes[@]}"; do scopes[$index]="${scopes[$index]%$'\r'}"; done
[[ ${#scopes[@]} -gt 0 ]] || { echo 'ERROR: no enabled scopes.' >&2; exit 1; }

declare -A selected
select_domain() {
  selected["$1/$2"]=true
}
head_config() {
  local configuration_scope
  configuration_scope=$(jq -er --arg scope "$1" '.scopes[$scope].configuration_scope' <<<"$registry")
  "$python_bin" scripts/environment_config.py --git-ref HEAD \
    "scopes/global.yaml" "scopes/$configuration_scope/env.yaml" "scopes/$configuration_scope"
}
select_runner_network() {
  local env="$1" config="${2:-}"
  [[ -n "$config" ]] || config=$(head_config "$env")
  if jq -e '
    any((.platform_ops.github_vmss_runners // {})[]; .enabled? == true) or
    (.platform_ops.enabled? == true and .platform_ops.ai.enabled? == true and .platform_ops.ai.private_endpoint_subnet_ref? != null) or
    any(.compute_vms[]?[]?; .enabled? == true)
  ' <<<"$config" >/dev/null; then
    select_domain "$env" network
  fi
}
select_all() {
  local env domain
  for env in "${scopes[@]}"; do
    while IFS= read -r domain; do select_domain "$env" "$domain"; done \
      < <(jq -r --arg env "$env" '.bindings[$env] | keys[]' <<<"$registry")
  done
}

select_enabled() {
  local env="$1" entry config
  config=$(head_config "$env")
  select_runner_network "$env" "$config"
  for entry in network:network avd:avd w365:w365 platform_ops:platform; do
    if jq -e --arg key "${entry%%:*}" '
      .[$key] |
      if $key == "platform_ops" then .enabled == true
      else any(.. | objects; .enabled? == true) end
    ' <<<"$config" >/dev/null; then
      select_domain "$env" "${entry#*:}"
    fi
  done
  if jq -e '.global.platform_management.budgets.enabled == true or .compute_gallery.enabled == true' <<<"$config" >/dev/null; then
    select_domain "$env" platform
  fi
  if jq -e 'any((.platform_ops.github_vmss_runners // {})[]; .enabled? == true) or (.platform_ops.ai.enabled? == true) or any(.compute_vms[]?[]?; .enabled? == true)' <<<"$config" >/dev/null; then
    select_domain "$env" services
  fi
}

configuration_scopes() {
  local scope="$1"
  jq -r --arg scope "$scope" '
    .scopes
    | to_entries[]
    | select(.value.enabled == true and .value.configuration_scope == $scope)
    | .key
  ' <<<"$registry" | sed 's/\r$//'
}

domain_enabled() {
  local env="$1" domain="$2" config="${3:-}"
  [[ -n "$config" ]] || config=$(head_config "$env")
  jq -e --arg domain "$domain" '
    .[$domain] // {} |
    any(.. | objects; .enabled? == true)
  ' <<<"$config" >/dev/null
}

base_fragment_domain_enabled() {
  local revision="$1" path="$2" domain="$3"
  git cat-file -e "$revision:$path" 2>/dev/null || return 1
  git show "$revision:$path" |
    "$python_bin" -c 'import json,sys,yaml; print(json.dumps(yaml.safe_load(sys.stdin) or {}))' |
      jq -e --arg domain "$domain" '
        .[$domain] // {} |
        any(.. | objects; .enabled? == true)
      ' >/dev/null
}

case "${1:-}" in
  --enabled)
    [[ $# -eq 1 || ( $# -eq 3 && "$2" == --environment ) ]] || exit 1
    requested_env="${3:-all}"
    [[ "$requested_env" == all ]] || jq -e --arg env "$requested_env" 'index($env) != null' <<<"$registered" >/dev/null
    for env in "${scopes[@]}"; do
      [[ "$requested_env" == all || "$requested_env" == "$env" ]] || continue
      select_enabled "$env"
    done
    ;;
  --domain)
    [[ $# -eq 4 && "$3" == --environment ]] || { echo "Usage: $0 --domain <network|platform|services|avd|w365|all> --environment <registered-environment|all>" >&2; exit 1; }
    [[ "$2" == network || "$2" == platform || "$2" == services || "$2" == avd || "$2" == w365 || "$2" == all ]] || { echo "ERROR: unknown domain: $2" >&2; exit 1; }
    if [[ "$4" != all ]] && ! jq -e --arg env "$4" 'index($env) != null' <<<"$registered" >/dev/null; then
      echo "ERROR: unknown or disabled environment: $4" >&2; exit 1
    fi
    for env in "${scopes[@]}"; do
      [[ "$4" == all || "$4" == "$env" ]] || continue
      while IFS= read -r domain; do
        [[ "$2" == all || "$2" == "$domain" ]] && select_domain "$env" "$domain"
      done < <(jq -r --arg env "$env" '.bindings[$env] | keys[]' <<<"$registry")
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
          scopes/*/env.yaml)
            config_scope=${path#scopes/}
            config_scope=${config_scope%%/*}
            if [[ "$config_scope" == tenant ]]; then
              for env in "${scopes[@]}"; do select_enabled "$env"; done
              continue
            fi
            mapfile -t aliases < <(configuration_scopes "$config_scope")
            for env in "${aliases[@]}"; do
              select_enabled "$env"
              if git cat-file -e "$base:$path" 2>/dev/null &&
                git show "$base:$path" | python -c 'import sys, yaml; document = yaml.safe_load(sys.stdin); raise SystemExit(document["global"]["platform_management"]["budgets"]["enabled"] is not True)' 2>/dev/null; then
                select_domain "$env" platform
              fi
            done
            continue
            ;;
          scopes/*/platform/*|scopes/*/platform.yaml)
            config_scope=${path#scopes/}; config_scope=${config_scope%%/*}
            domain=platform
            ;;
          scopes/*/services/shared-images/*)
            config_scope=${path#scopes/}; config_scope=${config_scope%%/*}
            mapfile -t aliases < <(configuration_scopes "$config_scope")
            for env in "${aliases[@]}"; do select_domain "$env" platform; select_domain "$env" avd; select_domain "$env" services; done
            continue
            ;;
          scopes/*/services/*|scopes/*/services.yaml)
            config_scope=${path#scopes/}; config_scope=${config_scope%%/*}
            domain=services
            ;;
          scopes/*/network*)
            config_scope=${path#scopes/}; config_scope=${config_scope%%/*}
            domain=network
            ;;
          scopes/*/avd/*|scopes/*/avd.yaml)
            config_scope=${path#scopes/}; config_scope=${config_scope%%/*}
            domain=avd
            ;;
          scopes/*/w365/*|scopes/*/w365.yaml)
            config_scope=${path#scopes/}; config_scope=${config_scope%%/*}
            domain=w365
            ;;
          stacks/network/*|modules/network/*) domain=network ;;
          modules/services/virtual-machine/*)
            for env in "${scopes[@]}"; do select_domain "$env" network; select_domain "$env" services; done
            continue ;;
          stacks/avd/*|modules/avd/*) domain=avd ;;
          stacks/w365/*|modules/w365/*) domain=w365 ;;
          stacks/platform/*|modules/platform/*) domain=platform ;;
          stacks/services/*|modules/services/*) domain=services ;;
          scopes/global.yaml|scopes/tenant/env.yaml|scopes/tenant/identity/*) for env in "${scopes[@]}"; do select_enabled "$env"; done; continue ;;
          scopes/registry.yml) select_all; continue ;;
          scripts/environment_config.py|scripts/scope_values.py|scripts/resolve_deploy_targets.py|scripts/with-scope-values.sh|values/*|.github/actions/inject-scope-values/action.yml|scripts/domain-matrix.sh|scripts/resolve-domain-runners.sh|scripts/runner-topology.jq|scripts/domain-state-moves.py|scripts/validate-domain-config.sh|scripts/validate-network-egress.py|scripts/ci-requirements.txt|.github/workflows/deploy.yml) select_all; continue ;;
          *) continue ;;
        esac
        if [[ "$path" == scopes/* ]]; then
          mapfile -t aliases < <(configuration_scopes "$config_scope")
          for env in "${aliases[@]}"; do
            if [[ "$domain" == avd || "$domain" == w365 ]] &&
              ! domain_enabled "$env" "$domain" &&
              ! base_fragment_domain_enabled "$base" "$path" "$domain"; then
              continue
            fi
            if [[ "$domain" == platform ]]; then select_runner_network "$env"; fi
            if [[ "$domain" == network ]]; then
              config=$(head_config "$env")
              if jq -e 'any((.platform_ops.github_vmss_runners // {})[]; .enabled? == true) or
                (.platform_ops.enabled? == true and .platform_ops.ai.enabled? == true) or
                any(.compute_vms[]?[]?; .enabled? == true)' <<<"$config" >/dev/null; then
                select_domain "$env" services
              fi
            fi
            select_domain "$env" "$domain"
          done
        else
          for env in "${scopes[@]}"; do select_domain "$env" "$domain"; done
        fi
      done < <(git diff --name-only --no-renames -z "$base" HEAD --)
    fi
    ;;
  *) echo "Usage: $0 --enabled | --base <commit> | --domain <domain> --environment <environment>" >&2; exit 1 ;;
esac

# Explicit full workload dispatches retain the network prerequisite.
if [[ "$1" == --domain ]]; then
  for env in "${scopes[@]}"; do
    if [[ "${selected[$env/services]:-}" == true ]]; then
      select_runner_network "$env"
      select_domain "$env" platform
    fi
    if [[ "${selected[$env/avd]:-}" == true || "${selected[$env/w365]:-}" == true ]]; then
      select_domain "$env" network
    fi
  done
fi

entries=()
for env in "${scopes[@]}"; do
  scope_config=$(jq -ce --arg env "$env" '.scopes[$env]' <<<"$registry")
  plan_environment=$(jq -er '.github_plan_environment' <<<"$scope_config")
  apply_environment=$(jq -er '.github_apply_environment' <<<"$scope_config")
  queue=$(jq -er '.state_writer_queue' <<<"$scope_config")
  while IFS= read -r domain; do
    if [[ "${selected[$env/$domain]:-}" == true ]]; then
      stack=$domain
      entries+=("$(jq -cn --arg env "$env" --arg domain "$domain" --arg stack "$stack" --arg github_plan_environment "$plan_environment" --arg github_apply_environment "$apply_environment" --arg queue "$queue" '
        {env:$env,domain:$domain,path:("stacks/"+$stack),stack:$stack,stack_name:$stack,github_plan_environment:$github_plan_environment,github_apply_environment:$github_apply_environment,state_writer_queue:$queue}
      ')")
    fi
  done < <(jq -r --arg env "$env" '.bindings[$env] | keys[]' <<<"$registry")
done
tiers=$("$python_bin" scripts/deployment_contract.py deployment-tiers)
if [[ ${#entries[@]} -eq 0 ]]; then
  jq -cn --argjson tiers "$tiers" 'reduce range(0; $tiers|length) as $i ({}; .["tier" + (($i + 1)|tostring)] = [])'
else
  printf '%s\n' "${entries[@]}" | jq -sc --argjson tiers "$tiers" '
    . as $entries | reduce range(0; $tiers|length) as $i ({};
      .["tier" + (($i + 1)|tostring)] = [
        $entries[] | select(.domain as $domain | $tiers[$i] | index($domain) != null)
      ])'
fi

