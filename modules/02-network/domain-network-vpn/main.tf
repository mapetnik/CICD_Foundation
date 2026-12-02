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

locals {
  az_sku   = endswith(var.config.sku, "AZ")
  ip_count = !var.config.enabled ? 0 : !var.config.active_active ? 1 : local.az_sku && var.config.p2s != null ? 3 : 2
}

resource "azurerm_subnet" "gateway" {
  count                = var.config.enabled ? 1 : 0
  name                 = "GatewaySubnet"
  resource_group_name  = var.resource_group_name
  virtual_network_name = var.virtual_network_name
  address_prefixes     = [var.config.subnet_prefix]
}

resource "azurerm_public_ip" "gateway" {
  count               = local.ip_count
  name                = "${var.name}-vpn-${count.index + 1}"
  resource_group_name = var.resource_group_name
  location            = var.location
  allocation_method   = "Static"
  sku                 = "Standard"
  zones               = local.az_sku ? ["1", "2", "3"] : null
  tags                = var.tags
}

resource "azurerm_virtual_network_gateway" "vpn" {
  count               = var.config.enabled ? 1 : 0
  name                = "${var.name}-vpn"
  resource_group_name = var.resource_group_name
  location            = var.location
  type                = var.config.type
  vpn_type            = var.config.vpn_type
  sku                 = var.config.sku
  active_active       = var.config.active_active
  bgp_enabled         = var.config.enable_bgp
  tags                = var.tags

  dynamic "ip_configuration" {
    for_each = azurerm_public_ip.gateway
    content {
      name                          = "gateway-${ip_configuration.key + 1}"
      subnet_id                     = azurerm_subnet.gateway[0].id
      private_ip_address_allocation = "Dynamic"
      public_ip_address_id          = ip_configuration.value.id
    }
  }

  dynamic "vpn_client_configuration" {
    for_each = var.config.p2s[*]
    content {
      address_space        = vpn_client_configuration.value.address_space
      vpn_client_protocols = ["SSTP"]
      dynamic "root_certificate" {
        for_each = vpn_client_configuration.value.root_certificates
        content {
          name             = root_certificate.key
          public_cert_data = root_certificate.value
        }
      }
    }
  }
}

output "gateway_id" {
  value = try(azurerm_virtual_network_gateway.vpn[0].id, null)
}
