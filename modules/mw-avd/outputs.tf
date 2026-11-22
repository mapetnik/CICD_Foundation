output "host_pool_id" {
  description = "Resource ID of the AVD host pool."
  value       = azurerm_virtual_desktop_host_pool.this.id
}

output "host_pool_name" {
  description = "Name of the AVD host pool."
  value       = azurerm_virtual_desktop_host_pool.this.name
}

output "registration_token" {
  description = "Registration token session hosts use to join the host pool. Treat as a secret."
  value       = azurerm_virtual_desktop_host_pool_registration_info.this.token
  sensitive   = true
}

output "desktop_application_group_id" {
  description = "Resource ID of the Desktop application group."
  value       = azurerm_virtual_desktop_application_group.desktop.id
}

output "workspace_id" {
  description = "Resource ID of the AVD workspace."
  value       = azurerm_virtual_desktop_workspace.this.id
}

output "session_host_names" {
  description = "Names of provisioned session host VMs (empty if session_host_count is 0)."
  value       = azurerm_windows_virtual_machine.session_host[*].name
}

output "session_host_ids" {
  description = "Resource IDs of provisioned session host VMs, consumed by other stacks (e.g. Data Collection Rule associations). Empty if session_host_count is 0."
  value       = azurerm_windows_virtual_machine.session_host[*].id
}

output "session_host_local_admin_password" {
  description = "Auto-generated local admin password for session hosts, when local_admin_password was left null. Null otherwise."
  value       = length(random_password.local_admin) > 0 ? random_password.local_admin[0].result : null
  sensitive   = true
}
