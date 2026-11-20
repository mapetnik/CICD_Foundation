#!/usr/bin/env bash
#
# validate-w365-graph.sh
#
# Post-deploy validation for the 04-lz-modern-workplace-infra stack: confirms the
# Terraform CI/CD service principal's Microsoft Graph CloudPC.ReadWrite.All
# permission (granted by bootstrap/setup-github-oidc.sh) actually works, by listing Windows
# 365 Cloud PC provisioning policies. This script itself only reads (GET);
# the broader ReadWrite.All grant is required elsewhere, for the Azure
# Network Connection and W365 provisioning policy writes performed by
# modules/mw-w365 and stacks/01-tenant-intune-mgmt. Run after
# `terraform apply` for 04-lz-modern-workplace-infra — it does not touch Terraform
# state or Azure resources directly.
#
# Usage:
#   ./scripts/validate-w365-graph.sh
#
# Requires: az CLI already logged in (e.g. via azure/login in CI, or
# `az login` locally) with the CloudPC.ReadWrite.All Graph application
# permission consented for the signed-in identity.

set -euo pipefail

GRAPH_URL="https://graph.microsoft.com/v1.0/deviceManagement/virtualEndpoint/provisioningPolicies"

echo "==> Validating Microsoft Graph CloudPC.ReadWrite.All access..."
RESPONSE=$(az rest --method GET --url "${GRAPH_URL}" --headers "Content-Type=application/json")

POLICY_COUNT=$(echo "${RESPONSE}" | jq '.value | length')
echo "==> Found ${POLICY_COUNT} Cloud PC provisioning polic(y/ies):"
echo "${RESPONSE}" | jq -r '.value[] | "   - \(.displayName) (\(.id))"'

echo "==> Microsoft Graph CloudPC.ReadWrite.All validation succeeded."
