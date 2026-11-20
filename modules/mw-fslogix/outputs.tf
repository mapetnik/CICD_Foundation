output "storage_account_id" {
  description = "Resource ID of the AVD FSLogix storage account, or null when storage is disabled."
  value       = try(azurerm_storage_account.this[0].id, null)
}

output "storage_account_name" {
  description = "Name of the AVD FSLogix storage account, or null when storage is disabled."
  value       = try(azurerm_storage_account.this[0].name, null)
}

output "share_name" {
  description = "Name of the AVD FSLogix profile share, or null when storage is disabled."
  value       = try(azurerm_storage_share.this[0].name, null)
}

output "share_url" {
  description = "UNC path to the AVD FSLogix profile share, or null when storage is disabled."
  value       = try("\\\\${azurerm_storage_account.this[0].name}.file.core.windows.net\\${azurerm_storage_share.this[0].name}", null)
}

output "recovery_services_vault_id" {
  description = "Resource ID of the Recovery Services vault, or null when backup is disabled."
  value       = try(azurerm_recovery_services_vault.this["configured"].id, null)
}
