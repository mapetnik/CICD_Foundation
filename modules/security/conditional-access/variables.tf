variable "break_glass_group_object_ids" {
  description = "Object IDs of Entra ID group(s) holding break-glass/emergency-access accounts, excluded from every policy in this module. MUST NOT be empty in production - an unexcluded break-glass account defeats its purpose."
  type        = list(string)
  default     = []

  validation {
    condition     = length(var.break_glass_group_object_ids) > 0
    error_message = "At least one emergency-access group must be excluded from every Conditional Access policy."
  }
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

variable "included_users" {
  description = "Users targeted by each policy. Defaults to All; use an empty list with included_groups for group-only targeting."
  type        = list(string)
  default     = ["All"]

  validation {
    condition     = length(var.included_users) > 0 || length(var.included_groups) > 0
    error_message = "Conditional Access needs at least one included user or group."
  }
  validation {
    condition     = length(distinct(var.included_users)) == length(var.included_users) && alltrue([for user in var.included_users : user == "All" || can(regex("^[0-9a-fA-F-]{36}$", user))])
    error_message = "Included users must be unique and must be All or Entra object IDs."
  }
  validation {
    condition     = !(contains(var.included_users, "All") && length(var.included_groups) > 0)
    error_message = "All users cannot be combined with included groups; use explicit user IDs or group-only targeting."
  }
}

variable "included_groups" {
  description = "Entra group object IDs targeted by each policy."
  type        = list(string)
  default     = []

  validation {
    condition     = length(distinct(var.included_groups)) == length(var.included_groups) && alltrue([for group in var.included_groups : can(regex("^[0-9a-fA-F-]{36}$", group))])
    error_message = "Included groups must be unique Entra object IDs."
  }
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

variable "policies" {
  description = "Optional declarative Conditional Access policy instances. When empty, the two compatibility baseline policies are generated."
  type        = any
  default     = {}

  validation {
    condition = can(keys(var.policies)) && alltrue([
      for policy in values(var.policies) :
      alltrue([for name in keys(policy) : contains([
        "enabled", "display_name", "state", "included_users", "excluded_users",
        "included_groups", "excluded_groups", "included_roles", "excluded_roles",
        "included_applications", "excluded_applications", "client_app_types",
        "sign_in_risk_levels", "user_risk_levels", "grant_control_operator",
        "built_in_controls", "session_controls"
      ], name)]) &&
      length(try(policy.display_name, "")) > 0 &&
      contains(["enabled", "disabled", "enabledForReportingButNotEnforced"], try(policy.state, var.policy_state)) &&
      length(try(policy.built_in_controls, [])) > 0 &&
      contains(["OR", "AND"], try(policy.grant_control_operator, "OR")) &&
      length(try(policy.included_users, var.included_users)) + length(try(policy.included_groups, var.included_groups)) + length(try(policy.included_roles, [])) > 0 &&
      !(contains(try(policy.included_users, var.included_users), "All") && (length(try(policy.included_groups, var.included_groups)) > 0 || length(try(policy.included_roles, [])) > 0))
    ])
    error_message = "Conditional Access policies require a name, controls, valid state/operator, supported properties, and unambiguous targeting."
  }
}
