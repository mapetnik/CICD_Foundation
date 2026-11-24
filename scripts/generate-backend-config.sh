#!/usr/bin/env bash
#
# generate-backend-config.sh
#
# Generates a Terraform `-backend-config` file from the `global.state_backend` section of
# <environment>/00-global.yaml (prod for tenant), so that per-project backend.tf files can
# use PARTIAL backend configuration (only the literal, project-specific
# `key` + `use_oidc`) while the shared resource_group_name/
# storage_account_name/container_name live in the environment parameter files
# source of truth instead of being duplicated across every project's
# backend.tf.
#
# This indirection exists because a Terraform `backend` block only accepts
# literal values - it cannot read variables, locals, or call yamldecode()
# directly. Generating a small, gitignored *.backend.hcl file is the
# supported workaround ("partial configuration", see Terraform docs:
# https://developer.hashicorp.com/terraform/language/backend#partial-configuration).
#
# Usage:
#   ./scripts/generate-backend-config.sh <environment>
#   terraform init -backend-config=../../environments/<environment>.backend.hcl
#
# Requires: yq (https://github.com/mikefarah/yq) - preinstalled on
# GitHub-hosted ubuntu-latest runners; install locally via
# `brew install yq` / `snap install yq` / `go install github.com/mikefarah/yq/v4@latest`.

set -euo pipefail

ENVIRONMENT="${1:-}"

if [[ -z "${ENVIRONMENT}" ]]; then
  echo "Usage: $0 <environment>" >&2
  echo "Example: $0 prod" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
case "$ENVIRONMENT" in
  tenant) CONFIG_FILE="${REPO_ROOT}/environments/prod/00-global.yaml" ;;
  test|prod) CONFIG_FILE="${REPO_ROOT}/environments/$ENVIRONMENT/00-global.yaml" ;;
  *) echo "Unknown environment: $ENVIRONMENT" >&2; exit 1 ;;
esac
OUTPUT_FILE="${REPO_ROOT}/environments/${ENVIRONMENT}.backend.hcl"

if [[ ! -f "${CONFIG_FILE}" ]]; then
  echo "ERROR: ${CONFIG_FILE} not found." >&2
  exit 1
fi

if ! command -v yq &> /dev/null; then
  echo "ERROR: yq is required but not installed. See https://github.com/mikefarah/yq#install" >&2
  exit 1
fi

echo "==> Reading state backend config from ${CONFIG_FILE}..."

RESOURCE_GROUP_NAME=$(yq -e -r '.global.state_backend.resource_group_name' "${CONFIG_FILE}")
STORAGE_ACCOUNT_NAME=$(yq -e -r '.global.state_backend.storage_account_name' "${CONFIG_FILE}")
CONTAINER_NAME=$(yq -e -r '.global.state_backend.container_name' "${CONFIG_FILE}")

for value in "$RESOURCE_GROUP_NAME" "$STORAGE_ACCOUNT_NAME" "$CONTAINER_NAME"; do
  if [[ -z "$value" || "$value" == *__* ]]; then
    echo "Resolve the central state_backend placeholders in ${CONFIG_FILE#"$REPO_ROOT/"} before Terraform initialization." >&2
    exit 1
  fi
done

cat > "${OUTPUT_FILE}" <<EOF
# GENERATED FILE - do not edit by hand.
# Produced by scripts/generate-backend-config.sh from ${CONFIG_FILE#"$REPO_ROOT/"}
resource_group_name  = "${RESOURCE_GROUP_NAME}"
storage_account_name = "${STORAGE_ACCOUNT_NAME}"
container_name        = "${CONTAINER_NAME}"
use_azuread_auth      = true
EOF

echo "==> Wrote ${OUTPUT_FILE}"
echo "==> Use it with: terraform init -backend-config=\"\$(pwd)/../../environments/${ENVIRONMENT}.backend.hcl\""
