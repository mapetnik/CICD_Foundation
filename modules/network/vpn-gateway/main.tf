terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm" }
  }
}

variable "name" { type = string }
variable "resource_group_name" { type = string }
variable "virtual_network_name" { type = string }
variable "location" { type = string }
variable "tags" { type = map(string) }
variable "config" {
  type = object({
    enabled       = bool
    type          = string
    vpn_type      = string
    sku           = string
    subnet_prefix = string
    active_active = bool
    enable_bgp    = bool
    p2s = optional(object({
      address_space     = list(string)
      root_certificates = map(string)
    }))
  })
  validation {
    condition = !var.config.enabled || try(
      var.config.type == "Vpn" && var.config.vpn_type == "RouteBased" &&
      contains(["Basic", "VpnGw1", "VpnGw1AZ", "VpnGw2AZ"], var.config.sku) &&
      can(cidrnetmask(var.config.subnet_prefix)) && tonumber(split("/", var.config.subnet_prefix)[1]) <= 27 &&
    (var.config.sku != "Basic" || (!var.config.active_active && !var.config.enable_bgp)), false)
    error_message = "Use a supported route-based VPN SKU and an IPv4 GatewaySubnet of at least /27. Basic excludes BGP and active-active."
  }
}

module "implementation" {
  source               = "../../domain-network-vpn"
  name                 = var.name
  resource_group_name  = var.resource_group_name
  virtual_network_name = var.virtual_network_name
  location             = var.location
  tags                 = var.tags
  config               = var.config
}

output "gateway_id" { value = module.implementation.gateway_id }

moved {
  from = azurerm_subnet.gateway
  to   = module.implementation.azurerm_subnet.gateway
}

moved {
  from = azurerm_public_ip.gateway
  to   = module.implementation.azurerm_public_ip.gateway
}

moved {
  from = azurerm_virtual_network_gateway.vpn
  to   = module.implementation.azurerm_virtual_network_gateway.vpn
}
