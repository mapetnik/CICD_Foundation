output "virtual_network_id" {
  description = "Resource ID of the virtual network."
  value       = azurerm_virtual_network.this.id
}

output "virtual_network_name" {
  description = "Name of the virtual network."
  value       = azurerm_virtual_network.this.name
}

output "subnet_ids" {
  description = "Map of subnet name to subnet resource ID."
  value       = { for k, v in azurerm_subnet.this : k => v.id }
}

output "nsg_ids" {
  description = "Map of subnet name to the resource ID of its associated NSG."
  value       = { for k, v in azurerm_network_security_group.this : k => v.id }
}

output "firewall_private_ip" {
  description = "Private IP address of the Azure Firewall, used as the next hop for spoke VNet forced tunneling. Null when enable_firewall is false."
  value       = var.enable_firewall ? azurerm_firewall.this[0].ip_configuration[0].private_ip_address : null
}

output "firewall_id" {
  description = "Resource ID of the Azure Firewall. Null when enable_firewall is false."
  value       = var.enable_firewall ? azurerm_firewall.this[0].id : null
}
