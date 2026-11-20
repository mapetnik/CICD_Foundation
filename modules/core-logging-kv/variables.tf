variable "resource_group_name" {
  description = "Name of the resource group these resources are created in. Not created by this module — the calling stack owns the resource group."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "tenant_id" {
  description = "Entra ID tenant ID, used as the Key Vault's tenant_id."
  type        = string
}

variable "log_analytics_workspace_name" {
  description = "Name of the central Log Analytics workspace."
  type        = string
}

variable "log_analytics_retention_days" {
  description = "Retention period (days) for the central Log Analytics workspace."
  type        = number
  default     = 90
}

variable "key_vault_name" {
  description = "Globally unique name of the shared Key Vault (3-24 chars, lowercase alphanumeric and hyphens)."
  type        = string
}

variable "tags" {
  description = "Tags applied to both resources."
  type        = map(string)
  default     = {}
}
