output "applied_templates" {
  description = "Template keys managed as native Microsoft Graph resources."
  value       = keys(msgraph_resource.intune_config)
}

output "policy_ids" {
  description = "Microsoft Graph policy IDs keyed by template key."
  value       = { for key, policy in msgraph_resource.intune_config : key => policy.id }
}

output "assigned_templates" {
  description = "Template keys with native Graph assignment actions."
  value       = keys(msgraph_resource_action.assign)
}

output "empty_assignment_templates" {
  description = "Template keys whose native assignment action explicitly clears prior assignments."
  value = [
    for key, action in msgraph_resource_action.assign : key
    if length(action.body.assignments) == 0
  ]
}
