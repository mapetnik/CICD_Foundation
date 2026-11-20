variable "environment" {
  description = "Environment short code (test/prod), used to select environments/<environment>.yaml for the enabled/disabled Hauptschalter."
  type        = string
}

variable "break_glass_group_display_name" {
  description = "Display name of the existing Entra ID group containing break-glass/emergency-access accounts. The group itself is NOT managed by this project (deliberately out-of-band from CA policy automation)."
  type        = string
}

variable "policy_state" {
  description = "State applied to all Conditional Access policies: 'enabled', 'disabled', or 'enabledForReportingButNotEnforced'. Keep at report-only until sign-in log review confirms no unexpected impact."
  type        = string
  default     = "enabledForReportingButNotEnforced"
}

variable "included_applications" {
  description = "Application IDs the policies apply to."
  type        = list(string)
  default     = ["All"]
}

variable "enable_require_mfa" {
  description = "Whether to create the 'require MFA' policy."
  type        = bool
  default     = true
}

variable "enable_require_compliant_device" {
  description = "Whether to create the 'require compliant device' policy."
  type        = bool
  default     = true
}
