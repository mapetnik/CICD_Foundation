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

locals {
  tables = { for name, table in var.route_tables : name => table if table.enabled }
  associations = flatten([
    for name, table in local.tables : [
      for subnet in toset(table.subnet_keys) : { key = "${name}/${subnet}", table = name, subnet = subnet }
    ]
  ])
}
resource "terraform_data" "validate" {
  count = length(local.tables) > 0 ? 1 : 0
  lifecycle {
    precondition {
      condition = (length(distinct([for association in local.associations : association.subnet])) == length(local.associations) &&
      alltrue([for association in local.associations : contains(keys(var.subnet_ids), association.subnet)]))
      error_message = "Use known local subnets with one route table association each."
    }
  }
}
resource "azurerm_route_table" "this" {
  for_each                      = local.tables
  name                          = "${var.name}-${each.key}"
  location                      = var.location
  resource_group_name           = var.resource_group_name
  bgp_route_propagation_enabled = !each.value.disable_bgp_route_propagation
  tags                          = var.tags
  dynamic "route" {
    for_each = each.value.routes
    content {
      name                   = route.value.name
      address_prefix         = route.value.address_prefix
      next_hop_type          = route.value.next_hop_type
      next_hop_in_ip_address = route.value.next_hop_in_ip_address
    }
  }
  depends_on = [terraform_data.validate]
}
resource "azurerm_subnet_route_table_association" "this" {
  for_each       = { for association in local.associations : association.key => association }
  subnet_id      = try(var.subnet_ids[each.value.subnet], null)
  route_table_id = azurerm_route_table.this[each.value.table].id
  depends_on     = [terraform_data.validate]
}
