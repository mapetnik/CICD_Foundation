terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm" }
  }
}

variable "name" {
  type = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,14}$", var.name))
    error_message = "Use a valid Windows computer name of at most 15 characters."
  }
}
variable "api_version" {
  type    = string
  default = "2024-07-01"
}
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "subnet_id" {
  type    = string
  default = null
}
variable "tags" { type = map(string) }
variable "config" {
  type = object({
    enabled                    = bool
    role                       = string
    os_type                    = string
    vm_size                    = string
    zone                       = optional(string)
    private_ip_allocation      = string
    private_ip_address         = optional(string)
    os_disk_type               = string
    trusted_launch_enabled     = bool
    encryption_at_host_enabled = bool
    admin_username             = string
    admin_password_secret_uri  = string
    admin_password_vault_id    = string
    image = optional(object({
      publisher = string
      offer     = string
      sku       = string
      version   = string
      }), {
      publisher = "MicrosoftWindowsServer"
      offer     = "WindowsServer"
      sku       = "2022-datacenter-g2"
      version   = "latest"
    })
    data_disks = list(object({
      lun                  = number
      disk_size_gb         = number
      storage_account_type = string
      caching              = string
    }))
    auto_shutdown = object({
      enabled   = bool
      time      = string
      time_zone = string
    })
    ad_ds_config = optional(object({
      domain_name                         = string
      safe_mode_admin_password_secret_uri = string
    }))
  })
  validation {
    condition = !var.config.enabled || (
      var.config.os_type == "windows" &&
      contains(["domain_controller", "windows_server"], var.config.role) &&
      (var.config.zone == null || contains(["1", "2", "3"], coalesce(var.config.zone, "none"))) &&
      contains(["Static", "Dynamic"], var.config.private_ip_allocation) &&
      (var.config.private_ip_allocation == "Dynamic" ? var.config.private_ip_address == null :
      try(can(cidrhost("${var.config.private_ip_address}/32", 0)), false)) &&
      length(distinct([for disk in var.config.data_disks : disk.lun])) == length(var.config.data_disks) &&
      (var.config.role != "domain_controller" || try(
        var.config.private_ip_allocation == "Static" && var.config.trusted_launch_enabled && var.config.encryption_at_host_enabled &&
        can(regex("^[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+$", var.config.ad_ds_config.domain_name)) &&
        can(regex("^https://[a-z0-9-]+[.]vault[.]azure[.]net/secrets/[a-z0-9-]+/[a-f0-9]{32}$", lower(var.config.ad_ds_config.safe_mode_admin_password_secret_uri))) &&
      anytrue([for disk in var.config.data_disks : disk.lun == 0 && disk.disk_size_gb >= 32 && disk.caching == "None"]), false))
    )
    error_message = "Enabled Windows VMs require unique LUNs and a valid IP mode. A domain controller requires a static IP, protected host, AD configuration and an uncached LUN 0 of at least 32 GiB."
  }
}

resource "terraform_data" "validate" {
  count = var.config.enabled ? 1 : 0
  lifecycle {
    precondition {
      condition = try(
        var.subnet_id != null &&
        can(regex("(?i)^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft.KeyVault/vaults/[^/]+$", var.config.admin_password_vault_id)) &&
        can(regex("^https://[a-z0-9-]+[.]vault[.]azure[.]net/secrets/[a-z0-9-]+/[a-f0-9]{32}$", lower(var.config.admin_password_secret_uri))) &&
      lower(split("/", var.config.admin_password_secret_uri)[2]) == "${lower(reverse(split("/", var.config.admin_password_vault_id))[0])}.vault.azure.net", false)
      error_message = "An enabled VM requires a subnet and a versioned administrator secret in the selected Key Vault."
    }
  }
}

locals {
  vm_id        = var.config.enabled ? jsondecode(azurerm_resource_group_template_deployment.this[0].output_content).vmId.value : null
  disk_configs = { for disk in var.config.data_disks : tostring(disk.lun) => disk if var.config.enabled }
}

resource "azurerm_network_interface" "this" {
  count               = var.config.enabled ? 1 : 0
  name                = "nic-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags

  ip_configuration {
    name                          = "internal"
    subnet_id                     = var.subnet_id
    private_ip_address_allocation = var.config.private_ip_allocation
    private_ip_address            = var.config.private_ip_address
  }
}

resource "azurerm_resource_group_template_deployment" "this" {
  count               = var.config.enabled ? 1 : 0
  name                = "${var.name}-vm"
  resource_group_name = var.resource_group_name
  deployment_mode     = "Incremental"
  tags                = var.tags
  parameters_content = jsonencode({
    adminPassword = { reference = {
      keyVault      = { id = var.config.admin_password_vault_id }
      secretName    = try(split("/", var.config.admin_password_secret_uri)[4], null)
      secretVersion = try(split("/", var.config.admin_password_secret_uri)[5], null)
    } }
  })
  template_content = jsonencode({
    "$schema"      = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"
    contentVersion = "1.0.0.0"
    parameters     = { adminPassword = { type = "secureString" } }
    resources = [{
      type       = "Microsoft.Compute/virtualMachines"
      apiVersion = var.api_version
      name       = var.name
      location   = var.location
      tags       = var.tags
      zones      = var.config.zone == null ? null : [var.config.zone]
      properties = {
        hardwareProfile = { vmSize = var.config.vm_size }
        osProfile = {
          computerName         = var.name
          adminUsername        = var.config.admin_username
          adminPassword        = "[parameters('adminPassword')]"
          windowsConfiguration = { provisionVMAgent = true }
        }
        networkProfile = { networkInterfaces = [{ id = azurerm_network_interface.this[0].id }] }
        securityProfile = merge({ encryptionAtHost = var.config.encryption_at_host_enabled }, {
          for key, value in {
            securityType = "TrustedLaunch"
            uefiSettings = { secureBootEnabled = true, vTpmEnabled = true }
          } : key => value if var.config.trusted_launch_enabled
        })
        storageProfile = {
          imageReference = var.config.image
          osDisk = {
            createOption = "FromImage"
            deleteOption = "Delete"
            caching      = "ReadWrite"
            managedDisk  = { storageAccountType = var.config.os_disk_type }
          }
          dataDisks = [for key, disk in azurerm_managed_disk.data : {
            lun          = tonumber(key)
            caching      = local.disk_configs[key].caching
            createOption = "Attach"
            managedDisk  = { id = disk.id }
          }]
        }
      }
    }]
    outputs = {
      vmId = { type = "string", value = "[resourceId('Microsoft.Compute/virtualMachines', '${var.name}')]" }
    }
  })
  depends_on = [terraform_data.validate]
}

resource "azurerm_managed_disk" "data" {
  for_each             = local.disk_configs
  name                 = "${var.name}-data-${each.key}"
  resource_group_name  = var.resource_group_name
  location             = var.location
  zone                 = var.config.zone
  storage_account_type = each.value.storage_account_type
  create_option        = "Empty"
  disk_size_gb         = each.value.disk_size_gb
  tags                 = var.tags
}

resource "azurerm_dev_test_global_vm_shutdown_schedule" "this" {
  count                 = var.config.enabled && var.config.auto_shutdown.enabled ? 1 : 0
  virtual_machine_id    = local.vm_id
  location              = var.location
  enabled               = true
  daily_recurrence_time = var.config.auto_shutdown.time
  timezone              = var.config.auto_shutdown.time_zone
  tags                  = var.tags
  notification_settings {
    enabled = false
  }
}

output "id" {
  value = local.vm_id
}
output "private_ip_address" {
  value = try(azurerm_network_interface.this[0].private_ip_address, null)
}
