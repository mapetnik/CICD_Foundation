output "names" {
  description = "Map of resource-type key to generated hyphenated name."
  value       = local.names
}

output "stack_names" {
  description = "Legacy stack names; long Key Vault names are shortened with a deterministic hash."
  value       = local.stack_names
}

output "storage_account_safe_name" {
  description = "Generated name safe for azurerm_storage_account.name (lowercase, no hyphens, <= 24 chars)."
  value       = local.storage_account_safe_name
}

output "prefix" {
  description = "Company/country prefix, for ad hoc naming not covered by the names map."
  value       = local.prefix
}

output "suffix" {
  description = "Workload/environment/location/instance suffix (e.g. \"HUB-PROD-WEU-001\"), for ad hoc naming not covered by the names map."
  value       = local.suffix
}
