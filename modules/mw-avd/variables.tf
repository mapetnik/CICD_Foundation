variable "name_prefix" {
  description = "Prefix used to derive resource names, e.g. 'avd-prod-weu'."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group in which to create the AVD resources."
  type        = string
}

variable "location" {
  description = "Azure region, e.g. westeurope."
  type        = string
}

variable "host_pool_type" {
  description = "Host pool type: 'Pooled' or 'Personal'."
  type        = string
  default     = "Pooled"

  validation {
    condition     = contains(["Pooled", "Personal"], var.host_pool_type)
    error_message = "host_pool_type must be 'Pooled' or 'Personal'."
  }
}

variable "load_balancer_type" {
  description = "Load balancer algorithm for pooled host pools: 'BreadthFirst' or 'DepthFirst'. Ignored for Personal host pools."
  type        = string
  default     = "BreadthFirst"
}

variable "max_sessions_per_host" {
  description = "Maximum number of sessions per session host (pooled host pools only)."
  type        = number
  default     = 10
}

variable "start_vm_on_connect" {
  description = "Whether to enable Start VM On Connect for this host pool."
  type        = bool
  default     = true
}

variable "validate_environment" {
  description = "Whether this host pool is a validation/canary environment, updated before production host pools."
  type        = bool
  default     = false
}

variable "friendly_name" {
  description = "Friendly name shown to end users for the host pool, desktop application group, and workspace."
  type        = string
}

variable "description" {
  description = "Description shown to end users."
  type        = string
  default     = ""
}

variable "registration_token_expiration" {
  description = "RFC3339 expiration timestamp for the host pool registration token used by session hosts to join the pool."
  type        = string
}

variable "session_host_count" {
  description = "Number of session host VMs to provision directly. Set to 0 (default) to manage session hosts via a separate image/VMSS pipeline instead."
  type        = number
  default     = 0
}

variable "subnet_id" {
  description = "Subnet ID session host NICs are placed in. Required when session_host_count > 0."
  type        = string
  default     = null
}

variable "session_host_vm_size" {
  description = "VM size for session hosts."
  type        = string
  default     = "Standard_D4s_v5"
}

variable "local_admin_username" {
  description = "Local administrator username for session host VMs."
  type        = string
  default     = "avdadmin"
}

variable "local_admin_password" {
  description = "Local administrator password for session host VMs. Leave null to auto-generate one with random_password (not output in plain text)."
  type        = string
  default     = null
  sensitive   = true
}

variable "source_image_reference" {
  description = "Marketplace image reference for session hosts (default: Windows 11 multi-session + Microsoft 365 Apps)."
  type = object({
    publisher = string
    offer     = string
    sku       = string
    version   = string
  })
  default = {
    publisher = "MicrosoftWindowsDesktop"
    offer     = "office-365"
    sku       = "win11-23h2-avd-m365"
    version   = "latest"
  }
}

variable "avd_dsc_modules_url" {
  description = "URL of the AVD DSC configuration package used to register session hosts. Defaults to the current Microsoft-hosted package; pin to a specific version for reproducible builds."
  type        = string
  default     = "https://wvdportalstorageblob.blob.core.windows.net/galleryartifacts/Configuration_1.0.02990.431.zip"
}

variable "tags" {
  description = "Tags applied to all resources created by this module."
  type        = map(string)
  default     = {}
}
