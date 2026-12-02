terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm" }
  }
}

variable "name" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "subnet_ids" { type = map(string) }
variable "tags" { type = map(string) }
variable "route_tables" {
  type = map(object({
    enabled                       = bool
    disable_bgp_route_propagation = optional(bool, false)
    subnet_keys                   = list(string)
    routes = list(object({
      name                   = string
      address_prefix         = string
      next_hop_type          = string
      next_hop_in_ip_address = optional(string)
    }))
  }))
  validation {
    condition = alltrue([for name, table in var.route_tables :
      can(regex("^(udr|route)-[a-z0-9]+(-[a-z0-9]+)*$", name)) && (!table.enabled || (
        length(distinct(table.subnet_keys)) == length(table.subnet_keys) &&
        length(distinct([for route in table.routes : route.name])) == length(table.routes) &&
        alltrue([for route in table.routes :
          contains(["VirtualAppliance", "VnetLocal", "VirtualNetworkGateway", "Internet", "None"], route.next_hop_type) &&
          (route.next_hop_type == "VirtualAppliance" ?
            try(can(cidrhost("${route.next_hop_in_ip_address}/${strcontains(route.next_hop_in_ip_address, ":") ? 128 : 32}", 0)), false) :
          route.next_hop_in_ip_address == null)
        ])
      ))
    ])
    error_message = "Route tables require a udr-* or route-* key, unique route names and an IP only for VirtualAppliance."
  }
}

module "implementation" {
  source              = "../../domain-network-udr"
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group_name
  subnet_ids          = var.subnet_ids
  tags                = var.tags
  route_tables        = var.route_tables
}

moved {
  from = terraform_data.validate
  to   = module.implementation.terraform_data.validate
}

moved {
  from = azurerm_route_table.this
  to   = module.implementation.azurerm_route_table.this
}

moved {
  from = azurerm_subnet_route_table_association.this
  to   = module.implementation.azurerm_subnet_route_table_association.this
}
