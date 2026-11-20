variable "environment" {
  description = "Environment short code (test/prod), used to select environments/<environment>.yaml."
  type        = string
}

variable "instance" {
  description = "Instance/sequence number for this deployment."
  type        = string
  default     = "001"
}

variable "hub_address_space" {
  description = "Address space of the hub virtual network."
  type        = list(string)
}

variable "hub_subnets" {
  description = "Subnets to create in the hub VNet. See modules/net-hub-boundary for the full object shape (including route_via_firewall)."
  type        = any
}

variable "firewall_subnet_address_prefix" {
  description = "Address prefix for the mandatory AzureFirewallSubnet (minimum /26)."
  type        = string
}

variable "firewall_sku_tier" {
  description = "Azure Firewall SKU tier: 'Standard' or 'Premium'."
  type        = string
  default     = "Standard"
}

variable "tags" {
  description = "Common tags applied to all resources in this stack."
  type        = map(string)
  default = {
    stack      = "03-platform-connectivity"
    managed_by = "terraform"
  }
}
