variable "management_group_id" {
  description = "Resource ID of the management group built-in guardrail assignments are scoped to. Required when builtin_guardrails.enabled is true."
  type        = string
  default     = null
}

variable "enforce" {
  description = "Whether built-in guardrail assignments actively enforce ('Default') or only report ('DoNotEnforce')."
  type        = bool
  default     = true
}

variable "builtin_guardrails" {
  description = <<-EOT
    YAML-configured assignments of Azure's built-in policy definitions
    (looked up by display name, not hardcoded GUIDs, so the exact
    definition version is always the one currently published by Azure).
    An empty allowed_locations/allowed_vm_skus list skips that specific
    assignment even when builtin_guardrails.enabled is true.
  EOT
  type = object({
    enabled           = bool
    allowed_locations = optional(list(string), [])
    allowed_vm_skus   = optional(list(string), [])
  })
  default = { enabled = false }

  validation {
    condition     = !var.builtin_guardrails.enabled || var.management_group_id != null
    error_message = "management_group_id is required when builtin_guardrails.enabled is true."
  }
}

variable "defender_for_cloud" {
  description = <<-EOT
    YAML-configured Microsoft Defender for Cloud (CSPM) plan tier per
    resource type, applied at subscription scope. plans is a map of
    azurerm_security_center_subscription_pricing resource_type -> tier
    (e.g. { VirtualMachines = "Standard", KeyVaults = "Standard" }).
  EOT
  type = object({
    enabled = bool
    plans   = optional(map(string), {})
  })
  default = { enabled = false }

  validation {
    condition = !var.defender_for_cloud.enabled || alltrue([
      for tier in values(var.defender_for_cloud.plans) : contains(["Free", "Standard"], tier)
    ])
    error_message = "Each defender_for_cloud.plans tier must be 'Free' or 'Standard'."
  }
}
