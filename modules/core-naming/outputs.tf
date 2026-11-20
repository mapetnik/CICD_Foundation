output "names" {
  description = "Map of resource-type key (see variables.tf abbreviations) to generated hyphenated name, e.g. names.resource_group = \"DE-ENA4-RG-HUB-PROD-WEU-001\"."
  value       = local.names
}

output "storage_account_safe_name" {
  description = "Generated name safe for azurerm_storage_account.name (lowercase, no hyphens, <= 24 chars)."
  value       = local.storage_account_safe_name
}

output "prefix" {
  description = "Company/country prefix (e.g. \"DE-ENA4\"), for ad hoc naming not covered by the names map."
  value       = local.prefix
}

output "suffix" {
  description = "Workload/environment/location/instance suffix (e.g. \"HUB-PROD-WEU-001\"), for ad hoc naming not covered by the names map."
  value       = local.suffix
}
