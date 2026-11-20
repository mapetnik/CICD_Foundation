output "require_mfa_policy_id" {
  description = "Object ID of the 'require MFA' Conditional Access policy, or null if disabled."
  value       = length(azuread_conditional_access_policy.require_mfa) > 0 ? azuread_conditional_access_policy.require_mfa[0].id : null
}

output "require_compliant_device_policy_id" {
  description = "Object ID of the 'require compliant device' Conditional Access policy, or null if disabled."
  value       = length(azuread_conditional_access_policy.require_compliant_device) > 0 ? azuread_conditional_access_policy.require_compliant_device[0].id : null
}
