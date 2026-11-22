variable "name" {
  description = "Name of the Azure Compute Gallery (Shared Image Gallery), e.g. 'gal__COMPANY_CODE__weu001'."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group in which to create the gallery and its image definitions."
  type        = string
}

variable "location" {
  description = "Azure region, e.g. westeurope."
  type        = string
}

variable "description" {
  description = "Description of the gallery, shown to users browsing it."
  type        = string
  default     = null
}

variable "images" {
  description = <<-EOT
    YAML-configured map of golden image definitions to create in this
    gallery, keyed by a stable short name (e.g. 'office-worker',
    'heavy-dev'). Each entry declares only the *definition* (os type,
    hyper-v generation, identifier); individual image versions are
    published separately (e.g. by an imaging pipeline) via
    azurerm_shared_image_version, which is intentionally out of scope for
    this module.
  EOT
  type = map(object({
    os_type                = string
    hyperv_generation      = optional(string, "V2")
    specialized            = optional(bool, false)
    trusted_launch_enabled = optional(bool, true)
    description            = optional(string)
    identifier = object({
      publisher = string
      offer     = string
      sku       = string
    })
  }))
  default = {}

  validation {
    condition = alltrue([
      for key, image in var.images :
      contains(["Windows", "Linux"], image.os_type) &&
      contains(["V1", "V2"], image.hyperv_generation) &&
      length(trimspace(image.identifier.publisher)) > 0 &&
      length(trimspace(image.identifier.offer)) > 0 &&
      length(trimspace(image.identifier.sku)) > 0
    ])
    error_message = "Each image requires os_type of 'Windows' or 'Linux', hyperv_generation of 'V1' or 'V2', and a non-empty identifier (publisher/offer/sku)."
  }
}

variable "tags" {
  description = "Tags applied to the gallery and all image definitions."
  type        = map(string)
  default     = {}
}
