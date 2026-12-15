variable "name_prefix" {
  description = "Prefix used to derive resource names (e.g. 'ai-prod-weu-001')."
  type        = string
}

variable "openai_enabled" {
  description = "Create the Azure OpenAI account for this independent AI service instance."
  type        = bool
  default     = true
}

variable "resource_group_name" {
  description = "Resource group these resources are created in."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "openai_sku_name" {
  description = "SKU for the Azure OpenAI Cognitive Services account."
  type        = string
  default     = "S0"
}

variable "search_sku" {
  description = "SKU for the Azure AI Search service."
  type        = string
  default     = "basic"
}

variable "search_semantic_sku" {
  type    = string
  default = null
  validation {
    condition     = var.search_semantic_sku == null || contains(["free", "standard"], coalesce(var.search_semantic_sku, "unset"))
    error_message = "Use free, standard, or null for the Search semantic ranker."
  }
}

variable "search_index_reader_principal_ids" {
  type    = set(string)
  default = []
}

variable "search_diagnostics_enabled" {
  type    = bool
  default = false
}

variable "search_log_analytics_workspace_id" {
  type    = string
  default = null
}

variable "openai_private_endpoint_subnet_id" {
  description = "Subnet ID for the Azure OpenAI private endpoint."
  type        = string
}

variable "search_private_endpoint_subnet_id" {
  description = "Subnet ID for the Azure AI Search private endpoint."
  type        = string
}

variable "openai_virtual_network_id" {
  description = "VNet ID for the Azure OpenAI private DNS link."
  type        = string
}

variable "search_virtual_network_id" {
  description = "VNet ID for the Azure AI Search private DNS link."
  type        = string
}

variable "tags" {
  description = "Tags applied to all resources created by this module."
  type        = map(string)
  default     = {}
}

variable "custom_subdomain_name" {
  type    = string
  default = null
}

variable "search_enabled" {
  type    = bool
  default = true
}

variable "openai_user_principal_ids" {
  type    = set(string)
  default = []
}

variable "deployments" {
  type = map(object({
    enabled         = bool
    model_version   = string
    sku_name        = string
    capacity        = number
    rai_policy_name = string
  }))
  default = {}
}

variable "central_dns_zone_ids" {
  type = object({
    openai = optional(string)
    search = optional(string)
  })
  default = null
}
