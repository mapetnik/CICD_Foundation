output "require_mfa_policy_id" {
  description = "Object ID of the 'require MFA' Conditional Access policy, or null if disabled."
  value       = try(azuread_conditional_access_policy.this["require_mfa"].id, null)
}

output "require_compliant_device_policy_id" {
  description = "Object ID of the 'require compliant device' Conditional Access policy, or null if disabled."
  value       = try(azuread_conditional_access_policy.this["require_compliant_device"].id, null)
}

output "policy_ids" {
  description = "Object IDs keyed by declarative Conditional Access policy key."
  value       = { for key, policy in azuread_conditional_access_policy.this : key => policy.id }
}
