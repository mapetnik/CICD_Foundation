output "openai_account_id" {
  description = "Resource ID of the Azure OpenAI (Cognitive Services) account."
  value       = try(azurerm_cognitive_account.openai[0].id, null)
}

output "openai_endpoint" {
  description = "Endpoint URL of the Azure OpenAI account (only reachable from within the private network)."
  value       = try(azurerm_cognitive_account.openai[0].endpoint, null)
}

output "search_service_id" {
  description = "Resource ID of the Azure AI Search service."
  value       = try(azurerm_search_service.this[0].id, null)
}

output "search_service_name" {
  description = "Name of the Azure AI Search service."
  value       = try(azurerm_search_service.this[0].name, null)
}
