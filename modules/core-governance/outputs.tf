output "allowed_locations_assignment_id" {
  description = "Resource ID of the 'Allowed locations' built-in policy assignment. Null when not configured."
  value       = length(azurerm_management_group_policy_assignment.allowed_locations) > 0 ? azurerm_management_group_policy_assignment.allowed_locations[0].id : null
}

output "allowed_vm_skus_assignment_id" {
  description = "Resource ID of the 'Allowed virtual machine size SKUs' built-in policy assignment. Null when not configured."
  value       = length(azurerm_management_group_policy_assignment.allowed_vm_skus) > 0 ? azurerm_management_group_policy_assignment.allowed_vm_skus[0].id : null
}

output "defender_pricing_ids" {
  description = "Map of resource_type -> azurerm_security_center_subscription_pricing resource ID. Empty map when defender_for_cloud.enabled is false."
  value       = { for resource_type, pricing in azurerm_security_center_subscription_pricing.this : resource_type => pricing.id }
}
