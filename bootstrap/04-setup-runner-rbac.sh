#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} == --describe-topology ]]; then
  [[ $# -eq 2 && ( $2 == test || $2 == prod ) ]] || exit 2
  root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
  cd "$root"
  bash scripts/verify-live-readiness.sh "$2"
  exit
fi

definitions_only=false
if [[ ${1:-} == --definitions-only ]]; then
  [[ $# -eq 2 ]] || exit 2
  definitions_only=true
  shift
elif [[ $# -ne 3 ]]; then
  echo "Usage: $0 <runner-vmss-resource-id> <control-principal-object-id> <reaper-principal-object-id>" >&2
  echo "       $0 --definitions-only <planned-runner-vmss-resource-id>" >&2
  exit 2
fi

vmss_id=$1
control_principal=${2:-}
reaper_principal=${3:-}
uuid='[[:xdigit:]]{8}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{12}'
if [[ ! $vmss_id =~ ^(/subscriptions/($uuid)/resourceGroups/[^/]+)/providers/Microsoft[.]Compute/virtualMachineScaleSets/[^/]+$ ]]; then
  echo "Expected a complete runner VMSS resource ID." >&2
  exit 2
fi
resource_group_id=${BASH_REMATCH[1]}
subscription_id=${BASH_REMATCH[2]}
if [[ $definitions_only == false ]] &&
   [[ ! $control_principal =~ ^$uuid$ || ! $reaper_principal =~ ^$uuid$ || ${control_principal,,} == ${reaper_principal,,} ]]; then
  echo "Provide distinct Control and Reaper principal object IDs." >&2
  exit 2
fi

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# Role names have a bounded length, so hash the scope rather than truncate it.
scope_hash=$(printf '%s' "${vmss_id,,}" | sha256sum | cut -c1-16)
definition_scope=$resource_group_id
if [[ $definitions_only == true ]]; then
  definition_scope="/subscriptions/$subscription_id"
fi
control_role_id=""
reaper_role_id=""
for component in Runner-Control Reaper Runner-Destroy Runner-Pool-Destroy; do
  role_name="CICD Foundation $component ($scope_hash)"
  role_id=$(az role definition list --subscription "$subscription_id" --scope "$definition_scope" \
    --name "$role_name" --query '[0].name' -o tsv)
  definition=$(jq -e --arg component "$component" --arg role "$role_name" \
    --arg scope "$definition_scope" --arg id "$role_id" '
      {Name: $role, IsCustom: true, Description: "VMSS runner scope", Actions: .[$component],
       NotActions: [], DataActions: [], NotDataActions: [], AssignableScopes: [$scope]} +
      (if $id == "" then {} else {Id: $id} end)
    ' "$script_dir/runner-runtime-roles.json")
  if [[ -n $role_id ]]; then
    az role definition update --subscription "$subscription_id" --role-definition @- -o none <<<"$definition"
  else
    role_id=$(az role definition create --subscription "$subscription_id" --role-definition @- --query name -o tsv <<<"$definition")
  fi
  case "$component" in
    Runner-Control) principal=$control_principal; control_role_id=$role_id ;;
    Reaper) principal=$reaper_principal; reaper_role_id=$role_id ;;
    Runner-Destroy|Runner-Pool-Destroy) continue ;;
  esac
  [[ $definitions_only == false ]] || continue
  assignments=$(az role assignment list --subscription "$subscription_id" --scope "$vmss_id" \
    --assignee-object-id "$principal" --role "$role_id" --output json --only-show-errors)
  assignment_count=$(jq -e 'length' <<<"$assignments")
  if [[ "$assignment_count" == 0 ]]; then
    az role assignment create --subscription "$subscription_id" --scope "$vmss_id" \
      --assignee-object-id "$principal" --assignee-principal-type ServicePrincipal --role "$role_id" -o none
  elif [[ "$assignment_count" != 1 ]]; then
    echo "Runner RBAC assignment is ambiguous for $component." >&2
    exit 1
  fi
done
if [[ $definitions_only == true ]]; then
  jq -n --arg control "$control_role_id" --arg reaper "$reaper_role_id" '{control:$control,reaper:$reaper}'
fi
