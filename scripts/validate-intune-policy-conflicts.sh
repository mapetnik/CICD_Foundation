#!/usr/bin/env bash
#
# validate-intune-policy-conflicts.sh
#
# Post-deploy validation for stacks/01-tenant-intune-mgmt: checks whether any
# of the pushed device configuration policies (compliance-w11,
# update-ring-w365, security-baseline - the deviceConfigurations/
# groupPolicyConfigurations/deviceCompliancePolicies objects) are reported
# by Intune as being in conflict with another assigned policy, and reports
# assignment failures on test devices. Closes the "Policy-Tests
# (Tenant-Tests)" item in the masterplan's Phase 6.
#
# Two independent checks are performed:
#   1. deviceConfigurationConflictSummary - Intune's own list of settings
#      that multiple assigned configurations disagree on (e.g. two update
#      rings targeting the same device with different deferral periods).
#   2. Per-device compliance/configuration state for an optional list of
#      test device IDs, flagging any "error" or "conflict" status.
#
# Usage:
#   ./scripts/validate-intune-policy-conflicts.sh [test-device-id ...]
#
# With no arguments, only the tenant-wide conflict summary (check 1) is
# run. Pass one or more Intune managed device IDs (as shown in
# deviceManagement/managedDevices) to also check per-device policy state.
#
# Requires: az CLI already logged in with the
# DeviceManagementConfiguration.ReadWrite.All Graph application permission
# consented for the signed-in identity, and `jq` installed.

set -euo pipefail

GRAPH_BASE="https://graph.microsoft.com/beta/deviceManagement"
EXIT_CODE=0

echo "==> Checking tenant-wide device configuration conflicts..."
CONFLICTS=$(az rest --method GET --url "${GRAPH_BASE}/deviceConfigurationConflictSummary" --headers "Content-Type=application/json")
CONFLICT_COUNT=$(echo "${CONFLICTS}" | jq '.value | length')

if [[ "${CONFLICT_COUNT}" -gt 0 ]]; then
  echo "Error: ${CONFLICT_COUNT} device configuration conflict(s) detected:" >&2
  echo "${CONFLICTS}" | jq -r '.value[] | "   - conflicting policies: " + ((.conflictingDeviceConfigurations | map(.displayName)) | join(", ")) + " - \(.deviceCheckinsImpacted) device check-in(s) impacted"' >&2
  EXIT_CODE=1
else
  echo "==> No device configuration conflicts reported."
fi

if [[ "$#" -gt 0 ]]; then
  echo "==> Checking per-device configuration/compliance state for $# test device(s)..."
  for DEVICE_ID in "$@"; do
    echo "    Device ${DEVICE_ID}:"

    COMPLIANCE_STATE=$(az rest --method GET \
      --url "${GRAPH_BASE}/managedDevices/${DEVICE_ID}?\$select=complianceState,deviceName" \
      --headers "Content-Type=application/json")
    DEVICE_NAME=$(echo "${COMPLIANCE_STATE}" | jq -r '.deviceName')
    STATE=$(echo "${COMPLIANCE_STATE}" | jq -r '.complianceState')
    echo "       complianceState: ${STATE} (${DEVICE_NAME})"

    if [[ "${STATE}" == "error" || "${STATE}" == "conflict" ]]; then
      echo "Error: device ${DEVICE_ID} (${DEVICE_NAME}) reports complianceState=${STATE}." >&2
      EXIT_CODE=1
    fi

    CONFIG_STATES=$(az rest --method GET \
      --url "${GRAPH_BASE}/managedDevices/${DEVICE_ID}/deviceConfigurationStates" \
      --headers "Content-Type=application/json")
    FAILED=$(echo "${CONFIG_STATES}" | jq '[.value[] | select(.state == "error" or .state == "conflict")]')
    FAILED_COUNT=$(echo "${FAILED}" | jq 'length')

    if [[ "${FAILED_COUNT}" -gt 0 ]]; then
      echo "Error: device ${DEVICE_ID} (${DEVICE_NAME}) has ${FAILED_COUNT} configuration(s) in error/conflict:" >&2
      echo "${FAILED}" | jq -r '.[] | "       - \(.displayName): \(.state)"' >&2
      EXIT_CODE=1
    fi
  done
fi

if [[ "${EXIT_CODE}" -eq 0 ]]; then
  echo "==> Intune policy conflict/assignment validation succeeded."
else
  echo "==> Intune policy conflict/assignment validation FAILED - see errors above." >&2
fi

exit "${EXIT_CODE}"
