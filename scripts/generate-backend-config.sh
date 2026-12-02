#!/usr/bin/env bash
#
# generate-backend-config.sh
#
# Generates a Terraform `-backend-config` file from the `global.state_backend` section of
# merged environment configuration (prod for tenant), so that per-project backend.tf files can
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
# Requires Python with PyYAML and jq.

set -euo pipefail

ENVIRONMENT="${1:-}"

if [[ -z "${ENVIRONMENT}" ]]; then
  echo "Usage: $0 <environment>" >&2
  echo "Example: $0 prod" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
if [[ "$ENVIRONMENT" == tenant ]]; then stack=00-tenant; else stack=02-network; fi
binding=$(python "${SCRIPT_DIR}/deployment_contract.py" binding "$ENVIRONMENT" "$stack")
backend_scope=$(jq -er '.storage_scope' <<<"$binding")
OUTPUT_FILE="${REPO_ROOT}/environments/${ENVIRONMENT}.backend.hcl"

python "${SCRIPT_DIR}/scope_values.py" --security-gate
backend=$(python "${SCRIPT_DIR}/environment_config.py" --scope "$backend_scope" --require-values)
RESOURCE_GROUP_NAME=$(jq -er '.global.state_backend.resource_group_name' <<<"$backend")
STORAGE_ACCOUNT_NAME=$(jq -er '.global.state_backend.storage_account_name' <<<"$backend")
CONTAINER_NAME=$(jq -er '.global.state_backend.container_name' <<<"$backend")

for value in "$RESOURCE_GROUP_NAME" "$STORAGE_ACCOUNT_NAME" "$CONTAINER_NAME"; do
  if [[ ! "$value" =~ ^[a-zA-Z0-9_.()-]+$ || "$value" == *__* ]]; then
    echo "Resolve the central state_backend placeholders in config-values/$backend_scope.yaml before Terraform initialization." >&2
    exit 1
  fi
done

umask 077
cat > "${OUTPUT_FILE}" <<EOF
# GENERATED FILE - do not edit by hand.
# Produced by scripts/generate-backend-config.sh from config-values/$backend_scope.yaml
resource_group_name  = "${RESOURCE_GROUP_NAME}"
storage_account_name = "${STORAGE_ACCOUNT_NAME}"
container_name        = "${CONTAINER_NAME}"
use_azuread_auth      = true
EOF

echo "==> Wrote ${OUTPUT_FILE}"
echo "==> Use it with: terraform init -backend-config=\"\$(pwd)/../../environments/${ENVIRONMENT}.backend.hcl\""
