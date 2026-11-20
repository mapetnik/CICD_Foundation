output "fslogix_storage_account_id" {
  description = "Resource ID of the FSLogix profile storage account."
  value       = azurerm_storage_account.fslogix.id
}

output "fslogix_storage_account_name" {
  description = "Name of the FSLogix profile storage account."
  value       = azurerm_storage_account.fslogix.name
}

output "fslogix_share_url" {
  description = "UNC-style URL of the FSLogix profile container share."
  value       = "\\\\${azurerm_storage_account.fslogix.name}.file.core.windows.net\\${azurerm_storage_share.fslogix_profiles.name}"
}

output "network_connection_payload_path" {
  description = "Path to the generated Windows 365 Azure Network Connection Graph API payload, for troubleshooting. Null when enable_network_connection is false."
  value       = var.enable_network_connection ? local_file.network_connection_payload[0].filename : null
}
