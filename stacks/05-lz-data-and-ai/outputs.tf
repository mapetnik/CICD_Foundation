output "openai_account_id" {
  description = "Resource ID of the Azure OpenAI account. Null when stacks.data_and_ai.enabled is false."
  value       = local.is_enabled ? module.ai_platform[0].openai_account_id : null
}

output "openai_endpoint" {
  description = "Endpoint URL of the Azure OpenAI account (reachable only from the private network). Null when stacks.data_and_ai.enabled is false."
  value       = local.is_enabled ? module.ai_platform[0].openai_endpoint : null
}

output "search_service_id" {
  description = "Resource ID of the Azure AI Search service. Null when stacks.data_and_ai.enabled is false."
  value       = local.is_enabled ? module.ai_platform[0].search_service_id : null
}

output "search_service_name" {
  description = "Name of the Azure AI Search service. Null when stacks.data_and_ai.enabled is false."
  value       = local.is_enabled ? module.ai_platform[0].search_service_name : null
}
