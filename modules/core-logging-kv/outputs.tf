output "log_analytics_workspace_id" {
  description = "Resource ID of the central Log Analytics workspace, consumed by other stacks' diagnostic settings."
  value       = azurerm_log_analytics_workspace.central.id
}

output "log_analytics_workspace_name" {
  description = "Name of the central Log Analytics workspace."
  value       = azurerm_log_analytics_workspace.central.name
}

output "key_vault_id" {
  description = "Resource ID of the shared Key Vault."
  value       = azurerm_key_vault.shared.id
}

output "key_vault_uri" {
  description = "Vault URI of the shared Key Vault, for other stacks' key_vault_reference()-style lookups."
  value       = azurerm_key_vault.shared.vault_uri
}
