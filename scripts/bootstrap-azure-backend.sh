#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: bash scripts/bootstrap-azure-backend.sh <registered-environment> [--region REGION] [--prefix PREFIX] [--tenant TENANT_ID]"
}

if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then usage; exit 0; fi
if [[ ! "${1:-}" =~ ^[a-z][a-z0-9-]{0,31}$ || "$1" == tenant ]]; then usage >&2; exit 2; fi
environment="$1"
shift
region=""
prefix=""
tenant=""
while [[ $# -gt 0 ]]; do
  if [[ $# -lt 2 || -z "$2" || "$2" == --* ]]; then usage >&2; exit 2; fi
  case "$1" in
    --region) region="$2" ;;
    --prefix) prefix="$2" ;;
    --tenant) tenant="$2" ;;
    *) usage >&2; exit 2 ;;
  esac
  shift 2
done

for tool in az python jq; do
  command -v "$tool" >/dev/null || { echo "Install $tool before bootstrapping the backend." >&2; exit 1; }
done

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
environment_config=$(python "$root/scripts/deployment_contract.py" environment "$environment")
config="values/$(jq -er '.values_scope' <<<"$environment_config").yaml"
python "$root/scripts/scope_values.py" --security-gate
document=$(python "$root/scripts/environment_config.py" --scope "$environment" --bootstrap-context --require-values)
configured_tenant=$(jq -er '.global.tenant_id' <<<"$document")
subscription=$(jq -er '.global.subscription_id' <<<"$document")
location=$(jq -er '.global.location' <<<"$document")
group=$(jq -er '.global.state_backend.resource_group_name' <<<"$document")
account=$(jq -er '.global.state_backend.storage_account_name' <<<"$document")
container=$(jq -er '.global.state_backend.container_name' <<<"$document")
storage_sku=$(jq -er '.global.bootstrap.state_storage_sku // "Standard_ZRS"' <<<"$document")

guid='^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$'
if [[ ! "$configured_tenant" =~ $guid || ! "$subscription" =~ $guid ]]; then
  echo "Set global.tenant_id and global.subscription_id to Azure IDs in $config." >&2
  exit 1
fi
if [[ -n "$tenant" && "${tenant,,}" != "${configured_tenant,,}" ]]; then
  echo "--tenant must match global.tenant_id in $config." >&2
  exit 1
fi
if [[ -n "$region" && "$region" != "$location" ]]; then
  echo "--region must match global.location in $config." >&2
  exit 1
fi
if [[ -n "$prefix" ]]; then
  if [[ ! "$prefix" =~ ^[a-z0-9]{1,11}$ ]]; then
    echo "--prefix must be 1-11 lowercase letters or digits." >&2
    exit 1
  fi
  expected_group="rg-${prefix}-tfstate-${environment}"
  expected_account="st${prefix}tfstate${environment}"
  if [[ "$group" != "$expected_group" || "$account" != "$expected_account" ]]; then
    echo "For --prefix $prefix, set resource_group_name=$expected_group and storage_account_name=$expected_account in $config." >&2
    exit 1
  fi
fi
if [[ ! "$account" =~ ^[a-z0-9]{3,24}$ || ! "$container" =~ ^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$ ||
      "$container" == *--* || ! "$group" =~ ^[[:alnum:]_.()-]+$ || ! "$location" =~ ^[a-z0-9]+$ ]]; then
  echo "Correct the resource group, region, storage account or container name in $config." >&2
  exit 1
fi

az login --tenant "$configured_tenant" --output none
az account set --subscription "$subscription"
active_tenant=$(az account show --query tenantId --output tsv)
if [[ "${active_tenant,,}" != "${configured_tenant,,}" ]]; then
  echo "The selected Azure subscription does not belong to the configured tenant." >&2
  exit 1
fi

bash "$root/bootstrap/01-setup-azure-backend.sh" -g "$group" -l "$location" -s "$account" -c "$container" -k "$storage_sku" -i "$subscription"
