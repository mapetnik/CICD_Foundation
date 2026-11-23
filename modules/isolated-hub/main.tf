terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

variable "region" {
  type = string
}

variable "instance" {
  type = string
}

variable "name_segment" {
  type    = string
  default = null
}

variable "kind" {
  type = string
}

variable "environment" {
  type    = string
  default = "prod"
}

variable "company" { type = string }
variable "region_code" { type = string }
variable "resource_group_name" { type = string }

variable "config" {
  type = object({
    address_space = list(string)
    subnets = map(object({
      address_prefixes   = list(string)
      service_endpoints  = optional(list(string), [])
      route_via_firewall = optional(bool, false)
      delegation = optional(object({
        name         = string
        service_name = string
        actions      = list(string)
      }))
      nsg_rules = optional(list(object({
        name                       = string
        priority                   = number
        direction                  = string
        access                     = string
        protocol                   = string
        source_port_range          = string
        destination_port_range     = string
        source_address_prefix      = string
        destination_address_prefix = string
      })), [])
    }))
    dns_servers                    = optional(list(string), [])
    enable_firewall                = optional(bool, false)
    firewall_subnet_address_prefix = optional(string)
    firewall_sku_tier              = optional(string, "Standard")
    firewall_policy_id             = optional(string)
    diagnostic_workspace_id        = optional(string)
  })
}

variable "tags" {
  type = map(string)
}

module "network" {
  source = "../net-hub-boundary"

  name                           = "vnet-${var.company}-${var.environment}-${var.region_code}-${var.kind}-${var.instance}"
  resource_group_name            = var.resource_group_name
  location                       = var.region
  address_space                  = var.config.address_space
  subnets                        = var.config.subnets
  dns_servers                    = var.config.dns_servers
  enable_firewall                = var.config.enable_firewall
  firewall_subnet_address_prefix = var.config.firewall_subnet_address_prefix
  firewall_sku_tier              = var.config.firewall_sku_tier
  firewall_policy_id             = var.config.firewall_policy_id
  diagnostic_workspace_id        = var.config.diagnostic_workspace_id
  include_vnet_name_in_nsg       = true
  tags                           = var.tags
}

output "virtual_network_id" {
  value = module.network.virtual_network_id
}

output "virtual_network_name" {
  value = module.network.virtual_network_name
}

output "resource_group_name" {
  value = var.resource_group_name
}

output "subnet_ids" {
  value = module.network.subnet_ids
}

output "firewall_private_ip" {
  value = module.network.firewall_private_ip
}
