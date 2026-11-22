output "data_collection_rule_ids" {
  description = "Map of data collection rule key -> azurerm_monitor_data_collection_rule resource ID, for consuming stacks to associate with specific VMs."
  value       = { for key, dcr in azurerm_monitor_data_collection_rule.this : key => dcr.id }
}

output "sentinel_onboarded" {
  description = "Whether Microsoft Sentinel has been onboarded onto the central Log Analytics workspace."
  value       = var.sentinel.enabled
}
