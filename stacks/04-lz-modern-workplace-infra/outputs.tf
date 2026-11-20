output "fslogix_storage_account_name" {
  description = "Name of the FSLogix profile storage account. Null when stacks.w365.enabled is false."
  value       = local.is_w365_enabled ? module.w365[0].fslogix_storage_account_name : null
}

output "fslogix_share_url" {
  description = "UNC path to the FSLogix profile container share. Null when stacks.w365.enabled is false."
  value       = local.is_w365_enabled ? module.w365[0].fslogix_share_url : null
}

output "avd_host_pool_id" {
  description = "Resource ID of the original pooled AVD host pool. Null when it is disabled."
  value       = try(module.avd["pooled"].host_pool_id, null)
}

output "avd_workspace_id" {
  description = "Resource ID of the original pooled AVD workspace. Null when it is disabled."
  value       = try(module.avd["pooled"].workspace_id, null)
}

output "avd_host_pool_ids" {
  description = "Map of enabled AVD host-pool keys to resource IDs."
  value       = { for name, pool in module.avd : name => pool.host_pool_id }
}

output "avd_workspace_ids" {
  description = "Map of enabled AVD host-pool keys to workspace IDs."
  value       = { for name, pool in module.avd : name => pool.workspace_id }
}

output "avd_fslogix_share_url" {
  description = "UNC path to the dedicated AVD FSLogix profile share, or null when storage is disabled."
  value       = try(module.avd_fslogix[0].share_url, null)
}

output "avd_fslogix_recovery_services_vault_id" {
  description = "Resource ID of the AVD FSLogix Recovery Services vault, or null when backup is disabled."
  value       = try(module.avd_fslogix[0].recovery_services_vault_id, null)
}
