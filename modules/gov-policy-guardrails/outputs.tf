output "policy_definition_ids" {
  description = "Map of policy definition name to its resource ID."
  value       = { for k, v in azurerm_policy_definition.this : k => v.id }
}

output "policy_assignment_ids" {
  description = "Map of policy assignment name to its resource ID."
  value       = { for k, v in azurerm_management_group_policy_assignment.this : k => v.id }
}
