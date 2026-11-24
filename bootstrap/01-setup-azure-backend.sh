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

while getopts "g:l:s:c:h" opt; do
  case "$opt" in
    g) RESOURCE_GROUP="$OPTARG" ;;
    l) LOCATION="$OPTARG" ;;
    s) STORAGE_ACCOUNT="$OPTARG" ;;
    c) CONTAINER_NAME="$OPTARG" ;;
    h)
      echo "Usage: $0 -g resource-group -l location -s storage-account-name -c container-name"
      exit 0
      ;;
    *)
      echo "Unknown option" >&2
      exit 1
      ;;
  esac
done

for value in "$RESOURCE_GROUP" "$LOCATION" "$STORAGE_ACCOUNT" "$CONTAINER_NAME"; do
  if [[ -z "$value" || "$value" == *__* ]]; then
    echo "Supply all four values from the environment's central YAML before bootstrapping." >&2
    exit 2
  fi
done

echo "==> Creating resource group: ${RESOURCE_GROUP} (${LOCATION})"
az group create \
  --name "${RESOURCE_GROUP}" \
  --location "${LOCATION}" \
  --only-show-errors \
  --output none

echo "==> Creating storage account: ${STORAGE_ACCOUNT}"
az storage account create \
  --name "${STORAGE_ACCOUNT}" \
  --resource-group "${RESOURCE_GROUP}" \
  --location "${LOCATION}" \
  --sku Standard_ZRS \
  --kind StorageV2 \
  --min-tls-version TLS1_2 \
  --https-only true \
  --allow-blob-public-access false \
  --allow-shared-key-access false \
  --only-show-errors \
  --output none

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
