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
