output "require_mfa_policy_id" {
  description = "Object ID of the 'require MFA' Conditional Access policy, or null if disabled (either stacks.tenant_identity_sec.enabled or enable_require_mfa is false)."
  value       = local.is_enabled ? module.conditional_access[0].require_mfa_policy_id : null
}

output "require_compliant_device_policy_id" {
  description = "Object ID of the 'require compliant device' Conditional Access policy, or null if disabled (either stacks.tenant_identity_sec.enabled or enable_require_compliant_device is false)."
  value       = local.is_enabled ? module.conditional_access[0].require_compliant_device_policy_id : null
}
