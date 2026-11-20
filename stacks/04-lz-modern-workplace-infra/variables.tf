variable "environment" {
  description = "Environment short code (test/prod), used to select environments/<environment>.yaml."
  type        = string
}

variable "instance" {
  description = "Instance/sequence number for this deployment."
  type        = string
  default     = "001"
}

# --- Windows 365 ------------------------------------------------------------

variable "fslogix_storage_account_name" {
  description = "Globally unique name for the FSLogix profile storage account (lowercase, 3-24 chars)."
  type        = string
}

variable "cloud_pc_user_group_object_id" {
  description = "Object ID of the Entra ID group containing Cloud PC users. Leave null to skip the FSLogix RBAC role assignment."
  type        = string
  default     = null
}

variable "w365_spoke_address_space" {
  description = "Address space of the w365 spoke virtual network (must not overlap the hub or other spokes)."
  type        = list(string)
}

variable "w365_spoke_subnets" {
  description = "Subnets to create in the w365 spoke VNet. Must include a 'snet-w365' key. See modules/net-hub-boundary for the full object shape."
  type        = any
}

variable "enable_network_connection" {
  description = "If true, create the Windows 365 Azure Network Connection (ANC) via the Microsoft Graph API."
  type        = bool
  default     = true
}

variable "ad_domain_name" {
  description = "Active Directory domain name Cloud PCs join. Required when domain_join_type is 'hybridAzureADJoin'."
  type        = string
  default     = ""
}

variable "organizational_unit" {
  description = "Distinguished name of the organizational unit Cloud PC computer objects are created in. Only used for 'hybridAzureADJoin'."
  type        = string
  default     = ""
}

variable "domain_join_type" {
  description = "Cloud PC domain join type: 'azureADJoin' or 'hybridAzureADJoin'."
  type        = string
  default     = "azureADJoin"
}

# --- Azure Virtual Desktop ---------------------------------------------------

variable "avd_friendly_name" {
  description = "Friendly name shown to end users for the host pool, application group, and workspace."
  type        = string
  default     = "Corporate Desktop"
}

variable "avd_description" {
  description = "Description shown to end users."
  type        = string
  default     = "Company-standard Azure Virtual Desktop pooled host pool."
}

variable "avd_host_pool_type" {
  description = "Host pool type: 'Pooled' or 'Personal'."
  type        = string
  default     = "Pooled"
}

variable "avd_load_balancer_type" {
  description = "Load balancer algorithm for pooled host pools: 'BreadthFirst' or 'DepthFirst'."
  type        = string
  default     = "BreadthFirst"
}

variable "avd_max_sessions_per_host" {
  description = "Maximum number of sessions per session host (pooled host pools only)."
  type        = number
  default     = 10
}

variable "avd_start_vm_on_connect" {
  description = "Whether to enable Start VM On Connect for this host pool."
  type        = bool
  default     = true
}

variable "avd_validate_environment" {
  description = "Whether this host pool is a validation/canary environment."
  type        = bool
  default     = false
}

variable "avd_registration_token_expiration" {
  description = "RFC3339 expiration timestamp for the host pool registration token. Rotate periodically rather than computing inline with timestamp(), to avoid unnecessary recreation on every apply."
  type        = string
}

variable "avd_spoke_address_space" {
  description = "Address space of the avd spoke virtual network (must not overlap the hub or other spokes)."
  type        = list(string)
}

variable "avd_spoke_subnets" {
  description = "Subnets to create in the avd spoke VNet. Must include a 'snet-avd' key. See modules/net-hub-boundary for the full object shape."
  type        = any
}

variable "avd_session_host_count" {
  description = "Number of session host VMs to provision. Set to 0 to manage session hosts via a separate pipeline instead."
  type        = number
  default     = 0
}

variable "avd_session_host_vm_size" {
  description = "VM size for session hosts."
  type        = string
  default     = "Standard_D4s_v5"
}

variable "avd_local_admin_username" {
  description = "Local administrator username for session host VMs."
  type        = string
  default     = "avdadmin"
}

variable "tags" {
  description = "Common tags applied to all resources in this stack."
  type        = map(string)
  default = {
    stack      = "04-lz-modern-workplace-infra"
    managed_by = "terraform"
  }
}
