variable "break_glass_group_object_ids" {
  description = "Object IDs of Entra ID group(s) holding break-glass/emergency-access accounts, excluded from every policy in this module. MUST NOT be empty in production - an unexcluded break-glass account defeats its purpose."
  type        = list(string)
  default     = []
}

variable "policy_state" {
  description = "State applied to every policy created by this module: 'enabled', 'disabled', or 'enabledForReportingButNotEnforced'. Defaults to report-only so a new rollout can be observed before enforcement."
  type        = string
  default     = "enabledForReportingButNotEnforced"

  validation {
    condition     = contains(["enabled", "disabled", "enabledForReportingButNotEnforced"], var.policy_state)
    error_message = "policy_state must be one of: enabled, disabled, enabledForReportingButNotEnforced."
  }
}

variable "included_applications" {
  description = "Application IDs the policies apply to. Defaults to 'All' cloud apps."
  type        = list(string)
  default     = ["All"]
}

variable "enable_require_mfa" {
  description = "Whether to create the 'require MFA for all users' policy."
  type        = bool
  default     = true
}

variable "enable_require_compliant_device" {
  description = "Whether to create the 'require compliant device' policy."
  type        = bool
  default     = true
}
