variable "name" {
  description = "Name of the virtual network."
  type        = string
}

variable "include_vnet_name_in_nsg" {
  type    = bool
  default = false
}

variable "diagnostic_workspace_id" {
  type    = string
  default = null
}

variable "resource_group_name" {
  description = "Resource group in which to create the network resources."
  type        = string
}

variable "location" {
  description = "Azure region, e.g. westeurope."
  type        = string
}

variable "address_space" {
  description = "Address space of the virtual network, e.g. [\"10.10.0.0/23\"]."
  type        = list(string)
}

variable "dns_servers" {
  description = "Optional custom DNS servers for the virtual network."
  type        = list(string)
  default     = []
}

variable "subnets" {
  description = <<-EOT
    Map of subnets to create, keyed by subnet name. Each subnet gets its own
    NSG unless nsg_rules is omitted, in which case a default-deny NSG is
    still attached (company standard: every subnet has an NSG).
  EOT
  type = map(object({
    address_prefixes  = list(string)
    service_endpoints = optional(list(string), [])
    delegation = optional(object({
      name         = string
      service_name = string
      actions      = list(string)
    }), null)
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
    route_via_firewall                = optional(bool, false)
    use_managed_nsg                   = optional(bool, false)
    private_endpoint_network_policies = optional(string, "Disabled")
  }))
  default = {}
}

variable "enable_firewall" {
  description = "If true, deploy an Azure Firewall in a dedicated AzureFirewallSubnet plus a forced-tunneling route table for subnets with route_via_firewall = true."
  type        = bool
  default     = false
}

variable "firewall_subnet_address_prefix" {
  description = "Address prefix for the AzureFirewallSubnet (minimum /26). Required when enable_firewall is true."
  type        = string
  default     = null
}

variable "firewall_sku_tier" {
  description = "Azure Firewall SKU tier: 'Standard' or 'Premium'."
  type        = string
  default     = "Standard"

  validation {
    condition     = contains(["Standard", "Premium"], var.firewall_sku_tier)
    error_message = "firewall_sku_tier must be 'Standard' or 'Premium'."
  }
}

variable "firewall_policy_id" {
  description = "Optional resource ID of an Azure Firewall Policy (e.g. from modules/core-security) to associate with the firewall. Null applies no policy (classic rule model)."
  type        = string
  default     = null
}

variable "tags" {
  description = "Tags applied to all resources created by this module."
  type        = map(string)
  default     = {}
}
