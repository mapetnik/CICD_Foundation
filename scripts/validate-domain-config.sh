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
      type == "object" and keys == [$key] and (.[$key] | type == "object")
    ' >/dev/null || { echo "ERROR: expected a single ${entry#*:} mapping in $config" >&2; exit 1; }
  done
  yq -o=json 'explode(.)' "${files[@]}" | jq -se --arg env "$env" '
    add |
    def object_or_empty: if . == null then {} else . end;
    def regions:
      object_or_empty | type == "object" and
      all(to_entries[]; (.key | test("^[a-z][a-z0-9]*$")) and
        (.value | object_or_empty | type == "object" and all(to_entries[];
          (.key | test("^[a-z][a-z0-9]*(-[a-z0-9]+)*$")) and
          (.value | type == "object" and (.enabled | type == "boolean")))));
    def valid_budget:
      if . == null then true
      elif type != "object" or (.enabled | type != "boolean") then false
      elif .enabled == false then true
      else
        (.amount == null or (.amount | type == "number" and . > 0)) and
        ((if .thresholds == null then [80, 100] else .thresholds end) | type == "array" and length >= 1 and length <= 5 and
          all(.[]; type == "number" and . > 0 and . <= 1000) and length == (unique | length)) and
        (.contact_emails | type == "array" and length > 0 and
          all(.[]; type == "string" and test("^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$")))
      end;
    (.global | .environment == $env and
      (.state_backend | type == "object" and
        all(.location, .resource_group_name, .storage_account_name, .container_name; type == "string" and length > 0))) and
    (.global.platform_management.budgets | valid_budget) and
    ((del(.avd) | [.. | objects | has("registration_token_expiration")] | any) | not) and
    ((del(.compute_gallery) | [.. | objects | has("compute_gallery")] | any) | not) and
    (.compute_gallery | type == "object" and (.enabled | type == "boolean") and
        (.enabled == false or (.images | type == "object" and length > 0 and
          all(.[]; .definition_id | type == "string" and test("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft[.]Compute/galleries/[^/]+/images/[^/]+$"; "i"))))) and
    (.platform_ops | .enabled | type == "boolean") and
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
done
