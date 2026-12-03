output "applied_templates" {
  description = "Template keys that were pushed to Microsoft Graph in this apply."
  value       = keys(null_resource.intune_config)
}
