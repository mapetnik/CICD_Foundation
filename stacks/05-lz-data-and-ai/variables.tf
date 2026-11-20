variable "environment" {
  description = "Deployment environment short name (e.g. prod, test)."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "location_short" {
  description = "Short code for the Azure region, used in resource names (e.g. weu)."
  type        = string
}

variable "instance" {
  description = "Instance suffix distinguishing multiple deployments of this project in the same environment/region."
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

variable "tags" {
  description = "Common tags applied to all resources in this stack."
  type        = map(string)
  default = {
    stack      = "05-lz-data-and-ai"
    managed_by = "terraform"
  }
}
