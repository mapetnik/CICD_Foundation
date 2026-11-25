terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm" }
  }
}

variable "groups" {
  type = map(object({
    name = string
    rules = map(object({
      priority          = number
      direction         = string
      access            = string
      protocol          = string
      source_tag        = optional(string)
      source_cidrs      = optional(list(string))
      destination_tag   = optional(string)
      destination_cidrs = optional(list(string))
      destination_ports = list(string)
    }))
  }))
  default = {}
}

variable "location" {
  type    = string
  default = null
}

variable "resource_group_name" {
  type    = string
  default = null
}

variable "tags" {
  type    = map(string)
  default = {}
}

variable "bindings" {
  type = map(object({
    subnet_id = string
    nsg_id    = string
  }))
  default = {}
}

locals {
  rules = {
    for rule in flatten([
      for group, settings in var.groups : [
        for name, rule in settings.rules : merge(rule, { group = group, name = name })
      ]
    ]) : "${rule.group}.${rule.name}" => rule
  }
}

resource "azurerm_network_security_group" "this" {
  for_each            = var.groups
  name                = each.value.name
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags
}

resource "azurerm_network_security_rule" "this" {
  for_each                     = local.rules
  name                         = each.value.name
  resource_group_name          = var.resource_group_name
  network_security_group_name  = azurerm_network_security_group.this[each.value.group].name
  priority                     = each.value.priority
  direction                    = each.value.direction
  access                       = each.value.access
  protocol                     = each.value.protocol
  source_port_range            = "*"
  destination_port_range       = length(each.value.destination_ports) == 1 ? each.value.destination_ports[0] : null
  destination_port_ranges      = length(each.value.destination_ports) > 1 ? each.value.destination_ports : null
  source_address_prefix        = each.value.source_tag
  source_address_prefixes      = each.value.source_cidrs
  destination_address_prefix   = each.value.destination_tag
  destination_address_prefixes = each.value.destination_cidrs
}

resource "azurerm_subnet_network_security_group_association" "this" {
  for_each                  = var.bindings
  subnet_id                 = each.value.subnet_id
  network_security_group_id = each.value.nsg_id
}

output "security_group_ids" {
  value      = { for key, group in azurerm_network_security_group.this : key => group.id }
  depends_on = [azurerm_network_security_rule.this]
}

output "subnet_association_ids" {
  value = { for key, association in azurerm_subnet_network_security_group_association.this : key => association.id }
}
