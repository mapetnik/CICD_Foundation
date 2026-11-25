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
