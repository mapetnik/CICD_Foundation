terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm" }
  }
}

variable "name" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "virtual_network_name" { type = string }
variable "subnet_ids" { type = map(string) }
variable "tags" { type = map(string) }
variable "egress" { type = any }

module "implementation" {
  source               = "../../domain-network-egress"
  name                 = var.name
  location             = var.location
  resource_group_name  = var.resource_group_name
  virtual_network_name = var.virtual_network_name
  subnet_ids           = var.subnet_ids
  tags                 = var.tags
  egress               = var.egress
}

output "egress_next_hop_ip" { value = module.implementation.egress_next_hop_ip }

output "firewall_id" { value = module.implementation.firewall_id }

output "nva_id" { value = module.implementation.nva_id }

moved {
  from = azurerm_public_ip_prefix.nat
  to   = module.implementation.azurerm_public_ip_prefix.nat
}

moved {
  from = azurerm_nat_gateway.egress
  to   = module.implementation.azurerm_nat_gateway.egress
}

moved {
  from = azurerm_nat_gateway_public_ip_prefix_association.egress
  to   = module.implementation.azurerm_nat_gateway_public_ip_prefix_association.egress
}

moved {
  from = azurerm_public_ip.nat
  to   = module.implementation.azurerm_public_ip.nat
}

moved {
  from = azurerm_nat_gateway_public_ip_association.egress
  to   = module.implementation.azurerm_nat_gateway_public_ip_association.egress
}

moved {
  from = azurerm_subnet_nat_gateway_association.workload
  to   = module.implementation.azurerm_subnet_nat_gateway_association.workload
}

moved {
  from = azurerm_subnet_nat_gateway_association.nva
  to   = module.implementation.azurerm_subnet_nat_gateway_association.nva
}

moved {
  from = azurerm_subnet.firewall
  to   = module.implementation.azurerm_subnet.firewall
}

moved {
  from = azurerm_public_ip.firewall
  to   = module.implementation.azurerm_public_ip.firewall
}

moved {
  from = azurerm_subnet.firewall_management
  to   = module.implementation.azurerm_subnet.firewall_management
}

moved {
  from = azurerm_public_ip.firewall_management
  to   = module.implementation.azurerm_public_ip.firewall_management
}

moved {
  from = azurerm_firewall_policy.egress
  to   = module.implementation.azurerm_firewall_policy.egress
}

moved {
  from = azurerm_firewall_policy_rule_collection_group.egress
  to   = module.implementation.azurerm_firewall_policy_rule_collection_group.egress
}

moved {
  from = azurerm_firewall.egress
  to   = module.implementation.azurerm_firewall.egress
}

moved {
  from = azurerm_subnet.nva
  to   = module.implementation.azurerm_subnet.nva
}

moved {
  from = azurerm_network_security_group.nva
  to   = module.implementation.azurerm_network_security_group.nva
}

moved {
  from = azurerm_subnet_network_security_group_association.nva
  to   = module.implementation.azurerm_subnet_network_security_group_association.nva
}

moved {
  from = azurerm_network_interface.nva
  to   = module.implementation.azurerm_network_interface.nva
}

moved {
  from = azurerm_linux_virtual_machine.nva
  to   = module.implementation.azurerm_linux_virtual_machine.nva
}

moved {
  from = azurerm_lb.nva
  to   = module.implementation.azurerm_lb.nva
}

moved {
  from = azurerm_lb_backend_address_pool.nva
  to   = module.implementation.azurerm_lb_backend_address_pool.nva
}

moved {
  from = azurerm_network_interface_backend_address_pool_association.nva
  to   = module.implementation.azurerm_network_interface_backend_address_pool_association.nva
}

moved {
  from = azurerm_lb_probe.nva
  to   = module.implementation.azurerm_lb_probe.nva
}

moved {
  from = azurerm_lb_rule.nva
  to   = module.implementation.azurerm_lb_rule.nva
}

moved {
  from = azurerm_route_table.egress
  to   = module.implementation.azurerm_route_table.egress
}

moved {
  from = azurerm_subnet_route_table_association.egress
  to   = module.implementation.azurerm_subnet_route_table_association.egress
}
