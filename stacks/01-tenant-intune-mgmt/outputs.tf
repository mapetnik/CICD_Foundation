output "applied_templates" {
  description = "Template keys that were pushed to Microsoft Graph in this apply. Empty list when stacks.tenant_intune_mgmt.enabled is false."
  value       = local.is_enabled ? module.intune[0].applied_templates : []
}
