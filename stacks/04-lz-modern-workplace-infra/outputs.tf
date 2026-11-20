output "fslogix_storage_account_name" {
  description = "Name of the FSLogix profile storage account. Null when stacks.w365.enabled is false."
  value       = local.is_w365_enabled ? module.w365[0].fslogix_storage_account_name : null
}

output "fslogix_share_url" {
  description = "UNC path to the FSLogix profile container share. Null when stacks.w365.enabled is false."
  value       = local.is_w365_enabled ? module.w365[0].fslogix_share_url : null
}

output "avd_host_pool_id" {
  description = "Resource ID of the AVD host pool. Null when stacks.avd.enabled is false."
  value       = local.is_avd_enabled ? module.avd[0].host_pool_id : null
}

output "avd_workspace_id" {
  description = "Resource ID of the AVD workspace. Null when stacks.avd.enabled is false."
  value       = local.is_avd_enabled ? module.avd[0].workspace_id : null
}
