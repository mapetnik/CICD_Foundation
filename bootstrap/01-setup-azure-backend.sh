#!/usr/bin/env bash
#
# 01-setup-azure-backend.sh
#
# One-time bootstrap script that creates the shared Azure Storage Account
# used as the Terraform remote backend (state storage) for every stack
# under stacks/. Run this once per subscription/environment before any
# stack's `terraform init` is executed.
#
# Usage:
#   ./bootstrap/01-setup-azure-backend.sh -g <resource-group> -l <location> -s <storage-account-name> -c <container-name>
#
# Requires: az CLI logged in (az login) with resource provisioning rights and Storage Blob Data Contributor.

set -euo pipefail

RESOURCE_GROUP=""
LOCATION=""
STORAGE_ACCOUNT=""
CONTAINER_NAME=""
STORAGE_SKU="Standard_ZRS"

while getopts "g:l:s:c:k:h" opt; do
  case "$opt" in
    g) RESOURCE_GROUP="$OPTARG" ;;
    l) LOCATION="$OPTARG" ;;
    s) STORAGE_ACCOUNT="$OPTARG" ;;
    c) CONTAINER_NAME="$OPTARG" ;;
    k) STORAGE_SKU="$OPTARG" ;;
    h)
      echo "Usage: $0 -g resource-group -l location -s storage-account-name -c container-name [-k storage-sku]"
      exit 0
      ;;
    *)
      echo "Unknown option" >&2
      exit 1
      ;;
  esac
done

case "$STORAGE_SKU" in
  Standard_LRS|Standard_ZRS|Standard_GRS|Standard_GZRS|Standard_RAGRS|Standard_RAGZRS) ;;
  *) echo "Unsupported Azure Storage redundancy SKU: $STORAGE_SKU" >&2; exit 2 ;;
esac
if [[ ! "$STORAGE_ACCOUNT" =~ ^[a-z0-9]{3,24}$ ||
      ! "$CONTAINER_NAME" =~ ^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$ || "$CONTAINER_NAME" == *--* ]]; then
  echo "Invalid Azure Storage account or container name." >&2
  exit 2
fi

for value in "$RESOURCE_GROUP" "$LOCATION" "$STORAGE_ACCOUNT" "$CONTAINER_NAME"; do
  if [[ -z "$value" || "$value" == *__* ]]; then
    echo "Supply all four values from the environment's central YAML before bootstrapping." >&2
    exit 2
  fi
done

available=$(az storage account check-name --name "$STORAGE_ACCOUNT" --query nameAvailable --output tsv --only-show-errors)
case "${available,,}" in
  true) create_account=true ;;
  false)
    marker=$(az storage account show --name "$STORAGE_ACCOUNT" --resource-group "$RESOURCE_GROUP" --query 'tags.cicd_foundation_backend' --output tsv --only-show-errors)
    if [[ "$marker" != greenfield-v1 ]]; then
      echo "Storage account name is unavailable or is not a dedicated foundation backend." >&2
      exit 1
    fi
    create_account=false
    ;;
  *) echo "Storage account name availability could not be verified." >&2; exit 1 ;;
esac

group_exists=$(az group exists --name "${RESOURCE_GROUP}" --output tsv --only-show-errors)
case "${group_exists,,}" in
  true)
    actual_location=$(az group show --name "${RESOURCE_GROUP}" --query location --output tsv --only-show-errors)
    [[ "${actual_location,,}" == "${LOCATION,,}" ]] || { echo "Existing backend resource group has an unexpected location." >&2; exit 1; }
    ;;
  false)
    echo "==> Creating resource group: ${RESOURCE_GROUP} (${LOCATION})"
    az group create --name "${RESOURCE_GROUP}" --location "${LOCATION}" --only-show-errors --output none
    ;;
  *) echo "Backend resource group existence could not be verified." >&2; exit 1 ;;
esac

if [[ "$create_account" == true ]]; then
  echo "==> Creating storage account: ${STORAGE_ACCOUNT}"
  az storage account create \
  --name "${STORAGE_ACCOUNT}" \
  --resource-group "${RESOURCE_GROUP}" \
  --location "${LOCATION}" \
  --sku "$STORAGE_SKU" \
  --kind StorageV2 \
  --min-tls-version TLS1_2 \
  --https-only true \
  --allow-blob-public-access false \
  --allow-shared-key-access false \
  --tags cicd_foundation_backend=greenfield-v1 \
  --only-show-errors \
  --output none
fi

echo "==> Enabling blob versioning and soft delete"
az storage account blob-service-properties update \
  --account-name "${STORAGE_ACCOUNT}" \
  --resource-group "${RESOURCE_GROUP}" \
  --enable-versioning true \
  --enable-delete-retention true \
  --delete-retention-days 30 \
  --enable-container-delete-retention true \
  --container-delete-retention-days 30 \
  --only-show-errors \
  --output none

echo "==> Creating blob container: ${CONTAINER_NAME}"
az storage container create \
  --name "${CONTAINER_NAME}" \
  --account-name "${STORAGE_ACCOUNT}" \
  --auth-mode login \
  --only-show-errors \
  --output none

echo "==> Backend provisioned. Generate Terraform backend arguments from the environment YAML with scripts/generate-backend-config.sh."
