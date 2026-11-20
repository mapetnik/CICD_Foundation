#!/usr/bin/env bash
#
# validate-w365-anc-status.sh
#
# Post-deploy validation for the 04-lz-modern-workplace-infra stack: confirms the
# Windows 365 Azure Network Connection (ANC) created by
# modules/mw-w365 (Microsoft Graph beta resource
# `cloudPcOnPremisesConnection`) actually reports a healthy status, not
# just that the create call returned 2xx. Complements
# validate-w365-graph.sh (which only proves provisioning-policy read
# access) and closes the "did the ANC actually come up" gap called out in
# the masterplan's Phase 6 continuous-testing step.
#
# The ANC's most recent health check result is exposed via the
# `healthCheckStatus` property, one of: pending, running, passed, failed,
# warning, informational, unknownFutureValue. See:
# https://learn.microsoft.com/graph/api/resources/cloudpconpremisesconnection?view=graph-rest-beta
#
# Usage:
#   ./scripts/validate-w365-anc-status.sh [anc-display-name]
#
# [anc-display-name] defaults to "w365-prod-weu-anc", matching the
# `name_prefix` in stacks/04-lz-modern-workplace-infra/terraform.tfvars
# ("w365-${environment}-${location_short}") plus the "-anc" suffix that
# modules/mw-w365 appends. Override it (or export
# ANC_DISPLAY_NAME) if you deploy with a different name_prefix/environment.
#
# Requires: az CLI already logged in (e.g. via azure/login in CI, or
# `az login` locally) with the CloudPC.ReadWrite.All Graph application
# permission consented for the signed-in identity, and `jq` installed.

set -euo pipefail

ANC_DISPLAY_NAME="${1:-${ANC_DISPLAY_NAME:-w365-prod-weu-anc}}"
GRAPH_URL="https://graph.microsoft.com/beta/deviceManagement/virtualEndpoint/onPremisesConnections"

echo "==> Looking up Azure Network Connection '${ANC_DISPLAY_NAME}'..."
RESPONSE=$(az rest --method GET --url "${GRAPH_URL}" --headers "Content-Type=application/json")

ANC=$(echo "${RESPONSE}" | jq --arg name "${ANC_DISPLAY_NAME}" '.value[] | select(.displayName == $name)')

if [[ -z "${ANC}" ]]; then
  echo "Error: no Azure Network Connection named '${ANC_DISPLAY_NAME}' was found." >&2
  echo "Known connections: $(echo "${RESPONSE}" | jq -c '[.value[].displayName]')" >&2
  exit 1
fi

ANC_ID=$(echo "${ANC}" | jq -r '.id')
STATUS=$(echo "${ANC}" | jq -r '.healthCheckStatus')

echo "==> ANC '${ANC_DISPLAY_NAME}' (${ANC_ID}) healthCheckStatus: ${STATUS}"

case "${STATUS}" in
  passed)
    echo "==> Azure Network Connection health check passed."
    ;;
  pending|running)
    echo "Warning: health check for '${ANC_DISPLAY_NAME}' is still '${STATUS}'." >&2
    echo "Re-run this script in a few minutes once Microsoft finishes validating the connection." >&2
    exit 1
    ;;
  *)
    echo "Error: Azure Network Connection '${ANC_DISPLAY_NAME}' is unhealthy (healthCheckStatus=${STATUS})." >&2
    echo "${ANC}" | jq '.healthCheckStatusDetail // "no healthCheckStatusDetail reported"' >&2
    exit 1
    ;;
esac
