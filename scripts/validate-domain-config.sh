#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
python -X utf8 -c 'from yamllint.cli import run; run()' -d '{rules: {key-duplicates: enable, indentation: {spaces: 2, indent-sequences: true}}}' environments/{tenant,test,prod}/*.yaml

yq -o=json '.' environments/tenant/00-tenant-global.yaml | jq -e '
  keys == ["global", "tenant"] and (.global.environment == "tenant") and
  (.tenant | type == "object") and
  (.tenant.naming_standards.region_short_codes |
    type == "object" and all(.[]; type == "string" and test("^[a-z][a-z0-9]{1,5}$")) and
    ([.[]] | length == (unique | length))) and
  (.tenant.naming_standards.prefixes.resource_group | type == "string" and length > 0)
' >/dev/null
tenant_files=(environments/tenant/*.yaml)
[[ "${#tenant_files[@]}" == 3 ]] || { echo "ERROR: expected three tenant parameter files" >&2; exit 1; }
for entry in 01-identity-security:tenant_identity_sec 02-intune-endpoints:tenant_intune_mgmt; do
  config="environments/tenant/${entry%%:*}.yaml"
  yq -o=json 'explode(.)' "$config" | jq -e --arg key "${entry#*:}" '
    keys == ["stacks"] and (.stacks | keys == [$key] and
      (.[$key] | type == "object" and (.enabled | type == "boolean")))
  ' >/dev/null || { echo "ERROR: invalid tenant stack in $config" >&2; exit 1; }
done
for env in test prod; do
  files=("environments/$env/"*.yaml)
  if [[ "${#files[@]}" != 6 ]]; then
    echo "ERROR: expected six YAML parameter files in environments/$env" >&2
    exit 1
  fi
  for entry in 00-global:global 01-network:network 02-avd:avd 03-w365:w365 04-platform-ops:platform_ops 05-shared-images:compute_gallery; do
    config="environments/$env/${entry%%:*}.yaml"
    yq -o=json 'explode(.)' "$config" | jq -e --arg key "${entry#*:}" '
      type == "object" and keys == [$key] and (.[$key] | type == "object") and
      ($key == "global" or (.[$key] as $domain |
        all("state_backend", "location", "tags", "contacts", "subscription_id", "tenant_id", "company_code";
          . as $field | ($domain | has($field) | not))))
    ' >/dev/null || { echo "ERROR: expected a single ${entry#*:} mapping in $config" >&2; exit 1; }
  done
  yq -o=json 'explode(.)' "${files[@]}" | jq -se --arg env "$env" '
    add |
    def object_or_empty: if . == null then {} else . end;
    def valid_runner:
      if . == null then true
      elif type != "object" or (.enabled | type != "boolean")
        or (.suspend_compute | type != "boolean") then false
      elif (keys - ["enabled", "suspend_compute", "vm_size", "os_disk_placement", "image_key",
        "image_version", "network", "github", "max_instances", "drain_timeout_minutes",
        "monitoring", "runtime_app_settings"] | length) > 0 then false
      elif .enabled == false then true
      else
        .vm_size == "Standard_D4ds_v5" and .os_disk_placement == "ResourceDisk" and
        (all(.network.runner_subnet_ref, .network.functions_subnet_ref, .network.private_endpoint_subnet_ref;
          type == "string" and test("^spokes\\.[a-z0-9]+\\.[a-z0-9-]+\\.[a-z0-9_-]+$"))) and
        (.network.private_dns_zone_ref | type == "string" and length > 0) and
        (.github | all(.repository_id, .installation_id; type == "number" and . > 0 and floor == .)) and
        (.github.webhook_secret_uri | type == "string" and test("^https://[^/]+/secrets/[^/]+(/[^/]+)?$")) and
        (.image_key | type == "string" and length > 0) and
        (.image_version | type == "string" and test("^[0-9]+\\.[0-9]+\\.[0-9]+$")) and
        (.max_instances | type == "number" and . >= 1 and . <= 5 and floor == .)
        and (.drain_timeout_minutes | type == "number" and . > 0 and floor == .)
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
    .global.contacts.budget_alert_emails as $contacts |
    (.global | .environment == $env and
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
    (.compute_gallery | type == "object" and (.enabled | type == "boolean") and
        (.enabled == false or (.images | type == "object" and length > 0 and
          all(to_entries[];
            (.key == "github-runner-ubuntu" and .value.enabled == false) or
            (.value.definition_id | type == "string" and test("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft[.]Compute/galleries/[^/]+/images/[^/]+$"; "i")))))) and
    (.platform_ops | .enabled | type == "boolean") and
    (.platform_ops.github_vmss_runners | valid_runner) and
    (if .platform_ops.github_vmss_runners.enabled == true then
      .platform_ops.enabled == true and .platform_ops.logging.enabled == true and
      .compute_gallery.enabled == true and
      (.platform_ops.github_vmss_runners.image_key as $key | .compute_gallery.images[$key].enabled == true)
    else true end) and
    (.network | object_or_empty | type == "object" and (.hubs | regions) and (.spokes | regions)) and
    (.avd | object_or_empty | type == "object" and (.hostpools | regions) and (.appgroups | regions) and (.workspaces | regions)) and
    (.w365 | object_or_empty | type == "object" and (.provisioning_policies | regions)) and
    (.w365.provisioning_policies | object_or_empty | all(.[]; object_or_empty | all(.[];
      .enabled != true or (
        (.image_id | type == "string" and length > 0) and
        ([.. | strings | select(test("^__[A-Z_]+__$"))] | length == 0) and
        ((.assignment_group_ids // []) | type == "array" and all(.[]; type == "string" and test("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")))
      ))))
  ' >/dev/null || { echo "ERROR: invalid domain configuration in environments/$env" >&2; exit 1; }
  yq -o=json 'explode(.)' "${files[@]}" | jq -se -f scripts/runner-topology.jq >/dev/null
done
