variable "name_prefix" {
  description = "Prefix used to derive resource names (e.g. 'ai-prod-weu-001')."
  type        = string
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
  default     = "standard"
}

variable "private_endpoint_subnet_id" {
  description = "Subnet ID the private endpoints are placed in (typically the hub's shared-services subnet)."
  type        = string
}

variable "virtual_network_id" {
  description = "VNet ID the private DNS zones are linked to, so private endpoint names resolve correctly from within that network."
  type        = string
}

variable "tags" {
  description = "Tags applied to all resources created by this module."
  type        = map(string)
  default     = {}
}
