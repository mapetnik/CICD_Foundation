variable "feature_updates_deferral_days" {
  description = "Value injected into templates/update-ring-w365.json.tpl's featureUpdatesDeferralPeriodInDays. Typically sourced from scopes/<environment>.yaml's stacks.tenant_intune_mgmt.w365_update_ring_deferral_days."
  type        = number
}

variable "graph_api_version" {
  type    = string
  default = "beta"
}

variable "enabled_templates" {
  description = "Set of template keys (one of: compliance-w11, update-ring-w365, security-baseline, w365-provisioning) to push to Microsoft Graph. Lets a new template be added to the repo and reviewed before being enabled."
  type        = set(string)
  default = [
    "compliance-w11",
    "update-ring-w365",
    "security-baseline",
    "w365-provisioning",
  ]

  validation {
    condition = alltrue([
      for t in var.enabled_templates : contains(
        ["compliance-w11", "update-ring-w365", "security-baseline", "w365-provisioning"],
        t
      )
    ])
    error_message = "enabled_templates entries must match a key defined in main.tf's local.intune_templates."
  }

}

variable "template_instances" {
  description = "Stable-keyed template instances. When empty, enabled_templates keeps its legacy behavior."
  type = map(object({
    template = string
    enabled  = optional(bool, true)
  }))
  default = {}

  validation {
    condition = alltrue([
      for instance in values(var.template_instances) :
      contains(["compliance-w11", "update-ring-w365", "security-baseline", "w365-provisioning"], instance.template)
    ])
    error_message = "template_instances entries must reference a built-in Intune template."
  }
}

variable "assignments" {
  description = "Assignment and exclusion group IDs keyed by enabled template instance."
  type        = any
  default     = {}

  validation {
    condition = alltrue([
      for assignment in values(var.assignments) :
      alltrue([for name in keys(assignment) : contains(["assignment_group_ids", "exclusion_group_ids"], name)])
    ])
    error_message = "Template assignments support group ID lists."
  }
}
