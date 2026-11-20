variable "name_prefix" {
  description = "Prefix used to derive resource names, e.g. 'w365-prod-weu'."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group in which to create the Cloud PC resources."
  type        = string
}

variable "location" {
  description = "Azure region, e.g. westeurope."
  type        = string
}

variable "fslogix_storage_account_name" {
  description = "Globally unique name for the FSLogix profile storage account (lowercase, 3-24 chars)."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]{3,24}$", var.fslogix_storage_account_name))
    error_message = "fslogix_storage_account_name must be 3-24 lowercase alphanumeric characters."
  }
}

variable "fslogix_share_quota_gb" {
  description = "Quota (in GB) for the FSLogix profile container file share."
  type        = number
  default     = 1024
}

variable "subnet_id" {
  description = "Subnet ID (typically a hub subnet from the network-boundary module) used for the storage account's private endpoint/service endpoint. Required when network_access_restricted is true."
  type        = string
  default     = null
}

variable "network_access_restricted" {
  description = "If true, the storage account denies public network access by default and only allows the given subnet_id."
  type        = bool
  default     = true
}

variable "cloud_pc_user_group_object_id" {
  description = "Object ID of the Entra ID (Azure AD) group containing Cloud PC users who need SMB access to the FSLogix share. Leave null to skip the role assignment."
  type        = string
  default     = null
}

variable "enable_network_connection" {
  description = "If true, create a Windows 365 Azure Network Connection (ANC) via the Microsoft Graph beta API, joining Cloud PCs to this subnet."
  type        = bool
  default     = true
}

variable "virtual_network_id" {
  description = "Resource ID of the (spoke) virtual network the ANC's subnet belongs to. Required when enable_network_connection is true."
  type        = string
  default     = null
}

variable "network_connection_resource_group_id" {
  description = "Resource ID of the resource group containing the ANC's virtual network. Required when enable_network_connection is true."
  type        = string
  default     = null
}

variable "ad_domain_name" {
  description = "Active Directory domain name Cloud PCs join, e.g. 'corp.contoso.com'. Required when domain_join_type is 'hybridAzureADJoin'; ignored for 'azureADJoin'."
  type        = string
  default     = ""
}

variable "organizational_unit" {
  description = "Distinguished name of the organizational unit Cloud PC computer objects are created in. Only used for 'hybridAzureADJoin'."
  type        = string
  default     = ""
}

variable "domain_join_type" {
  description = "Cloud PC domain join type: 'azureADJoin' (no on-prem AD needed) or 'hybridAzureADJoin' (requires ad_domain_name/organizational_unit and line-of-sight to a domain controller)."
  type        = string
  default     = "azureADJoin"

  validation {
    condition     = contains(["azureADJoin", "hybridAzureADJoin"], var.domain_join_type)
    error_message = "domain_join_type must be 'azureADJoin' or 'hybridAzureADJoin'."
  }
}

variable "tags" {
  description = "Tags applied to all resources created by this module."
  type        = map(string)
  default     = {}
}
