{
  "@odata.type": "#microsoft.graph.windowsUpdateForBusinessConfiguration",
  "displayName": "Update Ring - Windows 365 Cloud PCs",
  "description": "Windows Update for Business ring for Windows 365 Cloud PCs. Deferral periods are sourced from environments/<environment>.yaml's intune.w365_update_ring_deferral_days (Single Source of Truth), so prod/test can run different cadences without editing this template.",
  "microsoftUpdateServiceAllowed": true,
  "qualityUpdatesDeferralPeriodInDays": 7,
  "featureUpdatesDeferralPeriodInDays": ${feature_updates_deferral_days},
  "automaticUpdateMode": "autoInstallAtMaintenanceTime",
  "businessReadyUpdatesOnly": "businessReadyOnly",
  "deliveryOptimizationMode": "httpWithPeeringNat",
  "installationSchedule": {
    "@odata.type": "microsoft.graph.windowsUpdateActiveHoursInstall",
    "activeHoursStart": "08:00:00",
    "activeHoursEnd": "18:00:00"
  },
  "userPauseAccess": "disabled",
  "userWindowsUpdateScanAccess": "disabled",
  "updateNotificationLevel": "defaultNotifications"
}
