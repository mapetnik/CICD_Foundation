output "firewall_policy_id" {
  description = "Resource ID of the Azure Firewall Policy. Null when firewall_policy.enabled is false."
  value       = var.firewall_policy.enabled ? azurerm_firewall_policy.this[0].id : null
}

output "bastion_id" {
  description = "Resource ID of the Azure Bastion host. Null when bastion.enabled is false."
  value       = var.bastion.enabled ? azurerm_bastion_host.this[0].id : null
}

output "bastion_subnet_id" {
  description = "Resource ID of the AzureBastionSubnet. Null when bastion.enabled is false."
  value       = var.bastion.enabled ? azurerm_subnet.bastion[0].id : null
}
