variable "name_prefix" {
  description = "Prefix used to derive resource names, e.g. 'hub-prod-weu-001'."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group in which to create the firewall policy and Bastion resources."
  type        = string
}

variable "location" {
  description = "Azure region, e.g. westeurope."
  type        = string
}

variable "virtual_network_name" {
  description = "Name of the hub VNet the Bastion subnet is created in. Required when bastion.enabled is true."
  type        = string
  default     = null
}

variable "firewall_policy" {
  description = <<-EOT
    YAML-configured Azure Firewall Policy, applied to the hub's Azure
    Firewall (modules/net-hub-boundary) via its firewall_policy_id input.
    outbound_rules become a single network rule collection allowing the
    listed flows; everything else is implicitly denied by Azure
    Firewall's default-deny policy.
  EOT
  type = object({
    enabled = bool
    sku     = optional(string, "Standard")
    outbound_rules = optional(list(object({
      name                  = string
      protocols             = list(string)
      source_addresses      = list(string)
      destination_addresses = list(string)
      destination_ports     = list(string)
    })), [])
  })
  default = { enabled = false }

  validation {
    condition = !var.firewall_policy.enabled || alltrue([
      for rule in var.firewall_policy.outbound_rules :
      length(trimspace(rule.name)) > 0 &&
      length(rule.protocols) > 0 &&
      alltrue([for protocol in rule.protocols : contains(["TCP", "UDP", "ICMP", "Any"], protocol)]) &&
      length(rule.source_addresses) > 0 &&
      length(rule.destination_addresses) > 0 &&
      length(rule.destination_ports) > 0
    ])
    error_message = "Each outbound_rule requires a non-empty name, protocols from [TCP, UDP, ICMP, Any], and non-empty source_addresses/destination_addresses/destination_ports."
  }
}

variable "bastion" {
  description = "YAML-configured Azure Bastion host for secure, private administrative access (no public IP needed on target VMs)."
  type = object({
    enabled               = bool
    sku                   = optional(string, "Standard")
    subnet_address_prefix = optional(string)
  })
  default = { enabled = false }

  validation {
    condition     = !var.bastion.enabled || (var.bastion.subnet_address_prefix != null && can(cidrhost(var.bastion.subnet_address_prefix, 0)))
    error_message = "bastion.subnet_address_prefix must be a valid CIDR block (minimum /26) when bastion.enabled is true."
  }
}

variable "tags" {
  description = "Tags applied to all resources created by this module."
  type        = map(string)
  default     = {}
}
