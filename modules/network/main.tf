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
      address_prefixes                  = list(string)
      service_endpoints                 = optional(list(string), [])
      route_via_firewall                = optional(bool, false)
      use_managed_nsg                   = optional(bool, false)
      private_endpoint_network_policies = optional(string, "Disabled")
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

variable "egress" {
  type    = any
  default = null
}

module "egress" {
  source               = "./firewall"
  count                = var.egress == null ? 0 : 1
  egress               = var.egress
  name                 = module.network.virtual_network_name
  virtual_network_name = module.network.virtual_network_name
  location             = var.region
  resource_group_name  = var.resource_group_name
  subnet_ids           = module.network.subnet_ids
  tags                 = var.tags
}

output "egress_next_hop_ip" {
  value = var.egress == null ? module.network.firewall_private_ip : module.egress[0].egress_next_hop_ip
}

output "firewall_id" {
  value = var.egress == null ? module.network.firewall_id : module.egress[0].firewall_id
}

output "nva_id" {
  value = try(module.egress[0].nva_id, null)
}

variable "tags" {
  type = map(string)
}

variable "route_tables" {
  type    = any
  default = {}
}

variable "security_group_ids" {
  type    = map(string)
  default = {}
}

module "subnet_security" {
  source = "./network-security-group"
  bindings = {
    for name, id in var.security_group_ids : "${var.region}.${var.instance}.${name}" => {
      subnet_id = module.network.subnet_ids[name]
      nsg_id    = id
    }
  }
}

module "udr" {
  source              = "./routing"
  name                = module.network.virtual_network_name
  resource_group_name = var.resource_group_name
  location            = var.region
  subnet_ids          = module.network.subnet_ids
  route_tables        = var.route_tables
  tags                = var.tags
}

module "network" {
  source = "../net-hub-boundary"

  name                           = "vnet-${var.company}-${var.environment}-${var.region_code}-${var.kind}-${var.instance}"
  resource_group_name            = var.resource_group_name
  location                       = var.region
  address_space                  = var.kind == "hubs" ? module.hub[0].address_space : module.spoke[0].address_space
  subnets                        = var.config.subnets
  dns_servers                    = var.config.dns_servers
  enable_firewall                = var.egress == null && var.config.enable_firewall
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

variable "strict_topology" {
  type    = bool
  default = false
}

variable "bastion" {
  type    = object({ enabled = bool })
  default = { enabled = false }
}

module "hub" {
  source        = "./hub"
  count         = var.kind == "hubs" ? 1 : 0
  address_space = var.config.address_space
  strict        = var.strict_topology
}

module "spoke" {
  source        = "./spoke"
  count         = var.kind == "spokes" ? 1 : 0
  address_space = var.config.address_space
  strict        = var.strict_topology
}

module "bastion" {
  source              = "./bastion"
  count               = var.kind == "hubs" && var.bastion.enabled ? 1 : 0
  name                = module.network.virtual_network_name
  location            = var.region
  resource_group_name = var.resource_group_name
  subnet_id           = try(module.network.subnet_ids["AzureBastionSubnet"], null)
  tags                = var.tags
  depends_on          = [module.subnet_security]
}

output "subnet_security_association_ids" {
  value = module.subnet_security.subnet_association_ids
}
