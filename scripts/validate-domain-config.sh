#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
python scripts/deployment_contract.py check-versions
registry=$(python scripts/deployment_contract.py scopes)
mapfile -t workload_scopes < <(jq -er '.[]' <<<"$registry")
for index in "${!workload_scopes[@]}"; do workload_scopes[$index]="${workload_scopes[$index]%$'\r'}"; done
scopes=(tenant "${workload_scopes[@]}")
scope_args=()
values_args=()
domain=""
if [[ $# -gt 0 ]]; then
  if [[ ${1:-} != --scope || -z ${2:-} ]]; then
    echo "Usage: $0 [--scope environment [--values-file path]]" >&2
    exit 2
  fi
  if [[ "$2" != tenant ]]; then python scripts/deployment_contract.py environment "$2" >/dev/null; fi
  scopes=("$2")
  shift 2
  if [[ ${1:-} == --domain ]]; then
    [[ $# -ge 2 && "$2" =~ ^(identity|security|endpoint|network|platform|services|avd|w365)$ ]] || exit 2
    domain="$2"
    shift 2
  fi
  if [[ $# -gt 0 && ( $# -ne 2 || $1 != --values-file ) ]]; then exit 2; fi
  values_args=("$@")
  scope_args=(--require-values "${values_args[@]}")
  if [[ "${scopes[0]}" == tenant && ( "$domain" == identity || "$domain" == endpoint ) ]]; then
    scope_args+=(--test-preparation)
  fi
fi
python scripts/scope_values.py --security-gate
lint_dirs=(scopes/tenant)
for env in "${workload_scopes[@]}"; do
  config_scope=$(python scripts/deployment_contract.py environment "$env" | jq -er '.configuration_scope')
  lint_dirs+=("scopes/$config_scope")
done
python -X utf8 -c 'from yamllint.cli import run; run()' -d '{rules: {key-duplicates: enable, indentation: {spaces: 2, indent-sequences: true}}}' "${lint_dirs[@]}"

python scripts/environment_config.py scopes/global.yaml scopes/tenant/env.yaml | jq -e '
  keys == ["global", "tenant"] and (.global.environment == "tenant") and
  (.tenant | type == "object") and
  (.tenant.naming_standards.region_short_codes |
    type == "object" and all(.[]; type == "string" and test("^[a-z][a-z0-9]{1,5}$")) and
    ([.[]] | length == (unique | length))) and
  (.tenant.naming_standards.prefixes.resource_group | type == "string" and length > 0)
' >/dev/null
for env in "${scopes[@]}"; do
  python scripts/validate-cloud-pc-steering.py --scope "$env" "${values_args[@]}"
  document=$(python scripts/environment_config.py --scope "$env" --all-domains "${scope_args[@]}")
  if [[ -n "$domain" ]]; then
    python scripts/environment_config.py --scope "$env" --domain "$domain" --require-values "${values_args[@]}" >/dev/null
  fi
  python -X utf8 scripts/validate-environment-templates.py --resolved-stdin <<<"$document"
  if [[ "$env" == tenant ]]; then
    jq -e '
      .stacks | keys == ["endpoint", "identity", "security"] and
        all(.[]; type == "object" and (.enabled | type == "boolean"))
    ' <<<"$document" >/dev/null
    continue
  fi
  python scripts/validate-network-egress.py - <<<"$document"
  profile=$(python scripts/deployment_contract.py environment "$env" | jq -er '.security_profile')
  jq -e --arg env "$env" --arg profile "$profile" '
    def object_or_empty: if . == null then {} else . end;
    def kv_secret: type == "string" and test("^https://[a-z0-9-]+[.]vault[.]azure[.]net/secrets/[A-Za-z0-9-]+(/[A-Za-z0-9]+)?$");
    def positive_integer($min; $max): type == "number" and floor == . and . >= $min and . <= $max;
    def valid_operations:
      (.max_instances | positive_integer(1; (if $profile == "production" then 15 else 5 end))) and
      (.job_queue_timeout_minutes | positive_integer(1; 1440)) and
      (.registration_timeout_minutes | positive_integer(1; 120)) and
      (.max_image_age_days | positive_integer(1; 365)) and
      (.log_retention_days | positive_integer(30; 730));
    def valid_runner($defaults; $profiles):
      if . == null then true
      elif type != "object" or (.enabled | type != "boolean")
        or (.suspend_compute | type != "boolean") then false
      elif (keys - ["enabled", "suspend_compute", "vm_size", "os_disk_placement", "image_key",
        "image_version", "network", "github", "max_instances", "drain_timeout_minutes",
        "monitoring", "runtime_app_settings", "job_queue_timeout_minutes", "registration_timeout_minutes", "max_image_age_days", "log_retention_days"] | length) > 0 then false
      elif (($defaults + .) | valid_operations | not) then false
      elif (all(.github.secondary_signing_key_secret_uri, .github.webhook_secondary_secret_uri; . == null or kv_secret) | not) then false
      elif .enabled == false then true
      else
        .vm_size == "Standard_D4ds_v5" and .os_disk_placement == "ResourceDisk" and
        (all(.network.runner_subnet_ref, .network.functions_subnet_ref, .network.private_endpoint_subnet_ref;
          type == "string" and test("^spokes\\.[a-z0-9]+\\.[a-z0-9-]+\\.[a-z0-9_-]+$"))) and
        (.network.private_dns_zone_ref | type == "string" and length > 0) and
        (.network.egress_profile_ref as $name | ($name | type == "string") and ($profiles[$name] | type == "object")) and
        (.github | all(.repository_id, .installation_id; type == "number" and . > 0 and floor == .)) and
        (.github.webhook_secret_uri | type == "string" and test("^https://[^/]+/secrets/[^/]+(/[^/]+)?$")) and
        (.image_key | type == "string" and length > 0) and
        (.image_version | type == "string" and test("^[0-9]+\\.[0-9]+\\.[0-9]+$")) and
        (.drain_timeout_minutes | type == "number" and . > 0 and floor == .)
        and (.runtime_app_settings |
          all(.RUNNER_ADMIN_STATE_TABLE_URL, .RUNNER_POOL_LEASE_URL, .RUNNER_GITHUB_ORG, .RUNNER_GITHUB_REPOSITORY,
              .RUNNER_GROUP_ID, .RUNNER_GITHUB_APP_ID, .RUNNER_TENANT_ID, .RUNNER_CONTROL_AUDIENCE,
              .RUNNER_IMDS_SIGNER_BUNDLE, .RUNNER_ADMIN_PRINCIPAL_ID, .RUNNER_LOGS_INGESTION_URL;
              type == "string" and length > 0)
          and (.RUNNER_GITHUB_APP_KEY | type == "string" and startswith("@Microsoft.KeyVault(SecretUri=https://")))
      end;
    def regions:
      object_or_empty | type == "object" and
      all(to_entries[]; (.key | test("^[a-z][a-z0-9]*$")) and
        (.value | object_or_empty | type == "object" and all(to_entries[];
          (.key | test("^[a-z][a-z0-9]*(-[a-z0-9]+)*$")) and
          (.value | type == "object" and (.enabled | type == "boolean")))));
    def valid_budget($contacts):
      if . == null then true
      elif type != "object" or (.enabled | type != "boolean") then false
      elif .enabled == false then true
      else
        (.amount == null or (.amount | type == "number" and . > 0)) and
        ((if .thresholds == null then [80, 100] else .thresholds end) | type == "array" and length >= 1 and length <= 5 and
          all(.[]; type == "number" and . > 0 and . <= 1000) and length == (unique | length)) and
        ($contacts | type == "array" and length > 0 and
          all(.[]; type == "string" and test("^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$")))
      end;
    (.tenant.runner_defaults + (.global.runner_defaults // {})) as $defaults |
    .global.contacts.budget_alert_emails as $contacts |
    (.global | .environment == $env and
      ($defaults | valid_operations) and
      (.location | type == "string" and test("^([a-z][a-z0-9]*|__[A-Z][A-Z0-9_]*__)$")) and
      (.contacts.budget_alert_emails | type == "array" and length > 0 and all(.[]; type == "string" and length > 0)) and
      (.state_backend | type == "object" and
        (has("location") | not) and
        all(.resource_group_name, .storage_account_name, .container_name; type == "string" and length > 0))) and
    (.global.platform_management.budgets | valid_budget($contacts)) and
    (.platform_ops.subscription_budget | valid_budget($contacts)) and
    (all(.global.platform_management.budgets, .platform_ops.subscription_budget;
      . == null or (has("contact_emails") | not))) and
    ((del(.avd) | [.. | objects | has("registration_token_expiration")] | any) | not) and
    ((del(.compute_gallery) | [.. | objects | has("compute_gallery")] | any) | not) and
    (.image_definitions != null or (.compute_gallery | type == "object" and (.enabled | type == "boolean") and
        (.enabled == false or (.images | type == "object" and length > 0 and
          all(to_entries[];
            (.key == "github-runner-ubuntu" and .value.enabled == false) or
            (.value.definition_id | type == "string" and test("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft[.]Compute/galleries/[^/]+/images/[^/]+$"; "i"))))))) and
    (.platform_ops | .enabled | type == "boolean") and
    (.network.runner_egress_profiles as $profiles |
      .platform_ops.github_vmss_runners | object_or_empty | type == "object" and all(to_entries[];
        (.key | test("^[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*$")) and (.value | valid_runner($defaults; $profiles)))) and
    (. as $document | all((.platform_ops.github_vmss_runners // {})[];
      .enabled != true or ($document.platform_ops.enabled == true and $document.platform_ops.logging.enabled == true and
      $document.compute_gallery.enabled == true and
      (.image_key as $key | (($document.image_definitions[$key] // $document.compute_gallery.images[$key]).enabled == true))))) and
    (.network | object_or_empty | type == "object" and (.hubs | regions) and (.spokes | regions)) and
    (.avd | object_or_empty | type == "object" and (.hostpools | regions) and (.appgroups | regions) and (.workspaces | regions)) and
    (.w365 | object_or_empty | type == "object" and (.provisioning_policies | regions)) and
    (.w365.provisioning_policies | object_or_empty | all(.[]; object_or_empty | all(.[];
      .enabled != true or (
        (.image_id | type == "string" and length > 0) and
        ([.. | strings | select(test("^__[A-Z_]+__$"))] | length == 0) and
        ((.assignment_group_ids // []) | type == "array" and all(.[]; type == "string" and test("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")))
      ))))
  ' <<<"$document" >/dev/null || { echo "ERROR: invalid domain configuration in scopes/$env" >&2; exit 1; }
  jq -se -f scripts/runner-topology.jq <<<"$document" >/dev/null
done
