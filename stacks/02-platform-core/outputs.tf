output "resource_group_name" {
  description = "Name of the platform-core resource group."
  value       = azurerm_resource_group.platform_core.name
}

output "log_analytics_workspace_id" {
  description = "Resource ID of the central Log Analytics workspace, consumed by other stacks' diagnostic settings."
  value       = module.logging_kv.log_analytics_workspace_id
}

output "key_vault_id" {
  description = "Resource ID of the shared platform Key Vault."
  value       = module.logging_kv.key_vault_id
}

output "key_vault_uri" {
  description = "Vault URI of the shared platform Key Vault."
  value       = module.logging_kv.key_vault_uri
}

output "policy_definition_ids" {
  description = "Map of policy name to policy definition resource ID. Empty map when stacks.governance.enabled is false."
  value       = local.governance_enabled ? module.guardrails[0].policy_definition_ids : {}
}

output "policy_assignment_ids" {
  description = "Map of policy name to policy assignment resource ID. Empty map when stacks.governance.enabled is false."
  value       = local.governance_enabled ? module.guardrails[0].policy_assignment_ids : {}
}
