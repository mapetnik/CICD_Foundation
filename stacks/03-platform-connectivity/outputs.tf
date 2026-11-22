output "resource_group_name" {
  description = "Name of the hub resource group. Null when stacks.platform_connectivity.enabled is false."
  value       = local.is_enabled ? azurerm_resource_group.hub[0].name : null
}

output "virtual_network_id" {
  description = "Resource ID of the hub virtual network. Null when stacks.platform_connectivity.enabled is false."
  value       = local.is_enabled ? module.hub_network[0].virtual_network_id : null
}

output "virtual_network_name" {
  description = "Name of the hub virtual network, used by spoke stacks to set up VNet peering. Null when stacks.platform_connectivity.enabled is false."
  value       = local.is_enabled ? module.hub_network[0].virtual_network_name : null
}

output "subnet_ids" {
  description = "Map of hub subnet name to subnet resource ID, for consumption by other stacks. Null when stacks.platform_connectivity.enabled is false."
  value       = local.is_enabled ? module.hub_network[0].subnet_ids : null
}

output "firewall_private_ip" {
  description = "Private IP of the hub Azure Firewall, used by spoke stacks as the next hop for their own forced-tunneling route tables. Null when stacks.platform_connectivity.enabled is false."
  value       = local.is_enabled ? module.hub_network[0].firewall_private_ip : null
}

output "bastion_id" {
  description = "Resource ID of the Azure Bastion host. Null when stacks.security.bastion.enabled is false."
  value       = local.security_enabled ? module.security[0].bastion_id : null
}

output "firewall_policy_id" {
  description = "Resource ID of the Azure Firewall Policy. Null when stacks.security.firewall_policy.enabled is false."
  value       = local.security_enabled ? module.security[0].firewall_policy_id : null
}
