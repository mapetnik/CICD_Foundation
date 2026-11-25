terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.14"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.0"
    }
  }
}

variable "name" { type = string }
variable "region" { type = string }
variable "company" { type = string }
variable "region_code" { type = string }
variable "environment" {
  type    = string
  default = "prod"
}
variable "resource_group_name" { type = string }
variable "settings" {
  type = object({
    type                          = string
    friendly_name                 = string
    registration_token_expiration = string
    description                   = optional(string)
    custom_rdp_properties         = optional(string)
    load_balancer_type            = optional(string, "BreadthFirst")
    max_sessions                  = optional(number, 10)
    max_session_limit             = optional(number)
    start_vm_on_connect           = optional(bool, true)
    validate_environment          = optional(bool, false)
    session_hosts = optional(object({
      count           = optional(number, 0)
      subnet_id       = optional(string)
      login_group_ids = optional(set(string), [])
      join_type       = optional(string, "entra_id")
      active_directory = optional(object({
        domain_name        = string
        user               = string
        ou_path            = optional(string, "")
        password_secret_id = optional(string)
        secret_uri         = optional(string)
        vault_id           = optional(string)
      }))
      vm_size                    = optional(string, "Standard_D4s_v5")
      os_disk_type               = optional(string, "Premium_LRS")
      trusted_launch_enabled     = optional(bool)
      encryption_at_host_enabled = optional(bool)
      vm_login_role              = optional(string, "Virtual Machine User Login")
      admin_username             = optional(string, "avdadmin")
      dsc_modules_url            = optional(string, "https://wvdportalstorageblob.blob.core.windows.net/galleryartifacts/Configuration_1.0.02990.431.zip")
    }), {})
    image_source = optional(object({
      type      = string
      id        = optional(string)
      publisher = optional(string)
      offer     = optional(string)
      sku       = optional(string)
      version   = optional(string)
    }))
  })

  validation {
    condition = var.settings.session_hosts.count == 0 || (
      var.settings.session_hosts.count > 0 && var.settings.session_hosts.count <= 100 &&
      floor(var.settings.session_hosts.count) == var.settings.session_hosts.count &&
      try(length(trimspace(var.settings.session_hosts.subnet_id)) > 0, false) &&
      (var.settings.session_hosts.join_type == "entra_id" ||
        (var.settings.session_hosts.join_type == "active_directory" && try(var.settings.session_hosts.active_directory.password_secret_id != null, false)) ||
        (var.settings.session_hosts.join_type == "hybrid_ad" && try(
          can(regex("^[a-zA-Z0-9-]+(\\.[a-zA-Z0-9-]+)+$", var.settings.session_hosts.active_directory.domain_name)) &&
          startswith(var.settings.session_hosts.active_directory.ou_path, "OU=") &&
          can(regex("(?i)^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft.KeyVault/vaults/[^/]+$", var.settings.session_hosts.active_directory.vault_id)) &&
          can(regex("^https://[a-zA-Z0-9-]+[.]vault[.]azure[.]net/secrets/[a-zA-Z0-9-]+/[a-fA-F0-9]{32}$", var.settings.session_hosts.active_directory.secret_uri)) &&
      lower(split("/", var.settings.session_hosts.active_directory.secret_uri)[2]) == "${lower(reverse(split("/", var.settings.session_hosts.active_directory.vault_id))[0])}.vault.azure.net", false))) &&
      contains(["Virtual Machine User Login", "Virtual Machine Administrator Login"], var.settings.session_hosts.vm_login_role) &&
      try(var.settings.image_source.type == "gallery" ? length(trimspace(var.settings.image_source.id)) > 0 :
        var.settings.image_source.type == "marketplace" && alltrue([
          for v in [var.settings.image_source.publisher, var.settings.image_source.offer, var.settings.image_source.sku, var.settings.image_source.version] :
          try(length(trimspace(v)) > 0, false)
      ]), false)
    )
    error_message = "Session hosts require a subnet ID and a complete gallery or marketplace image source; count must be 0-100."
  }
}
variable "tags" { type = map(string) }

resource "azurerm_virtual_desktop_host_pool" "this" {
  name                     = "vdpool-${var.company}-${var.environment}-${var.region_code}-${var.name}"
  resource_group_name      = var.resource_group_name
  location                 = var.region
  type                     = var.settings.type
  load_balancer_type       = var.settings.type == "Pooled" ? var.settings.load_balancer_type : "Persistent"
  maximum_sessions_allowed = var.settings.type == "Pooled" ? coalesce(var.settings.max_session_limit, var.settings.max_sessions) : null
  start_vm_on_connect      = var.settings.start_vm_on_connect
  custom_rdp_properties    = var.settings.custom_rdp_properties != null ? var.settings.custom_rdp_properties : (var.settings.session_hosts.join_type == "entra_id" ? "targetisaadjoined:i:1;enablerdsaadauth:i:1;" : null)
  validate_environment     = var.settings.validate_environment
  friendly_name            = var.settings.friendly_name
  description              = coalesce(var.settings.description, var.settings.friendly_name)
  tags                     = var.tags
}

resource "azurerm_virtual_desktop_host_pool_registration_info" "this" {
  hostpool_id     = azurerm_virtual_desktop_host_pool.this.id
  expiration_date = var.settings.registration_token_expiration
}

output "id" {
  value = azurerm_virtual_desktop_host_pool.this.id
}
