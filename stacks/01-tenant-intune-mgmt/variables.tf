variable "environment" {
  description = "Environment short code (test/prod), used to select environments/<environment>.yaml for the update-ring-w365 template's deferral_days value."
  type        = string
}

variable "enabled_templates" {
  description = "Set of template keys (from templates/, one of: compliance-w11, update-ring-w365, security-baseline, w365-provisioning) to push to Microsoft Graph. Lets a new template be added to the repo and reviewed before being enabled."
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
