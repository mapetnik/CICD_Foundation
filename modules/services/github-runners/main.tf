terraform {
  required_providers {
    azurerm = {
      source = "hashicorp/azurerm"
    }
  }
}

variable "pool" {
  type = object({
    name            = string
    location        = string
    resource_group  = string
    source_image_id = string
    vm_size         = optional(string, "Standard_D4ds_v5")
    subnet_id       = string
    tags            = map(string)
  })
}

variable "functions" {
  type = object({
    subnet_id                        = string
    endpoint_subnet_id               = string
    storage_dns_zones                = map(string)
    webhook_secret_uri               = string
    webhook_secondary_secret_uri     = optional(string)
    secondary_signing_key_secret_uri = optional(string)
    repository_id                    = number
    installation_id                  = number
    workspace_id                     = optional(string)
    diagnostics_enabled              = optional(bool, false)
    control_settings                 = optional(map(string), {})
  })
  default = null
}

resource "azurerm_network_security_group" "runner" {
  name                = "${var.pool.name}-nic"
  resource_group_name = var.pool.resource_group
  location            = var.pool.location
  tags                = var.pool.tags

  security_rule {
    name                       = "DenyInbound"
    direction                  = "Inbound"
    access                     = "Deny"
    priority                   = 100
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_linux_virtual_machine_scale_set" "runner" {
  name                            = var.pool.name
  resource_group_name             = var.pool.resource_group
  location                        = var.pool.location
  sku                             = var.pool.vm_size
  instances                       = 0
  overprovision                   = false
  upgrade_mode                    = "Manual"
  admin_username                  = "runneradmin"
  disable_password_authentication = true
  source_image_id                 = var.pool.source_image_id
  secure_boot_enabled             = true
  vtpm_enabled                    = true
  tags                            = var.pool.tags

  admin_ssh_key {
    username = "runneradmin"
    # Azure requires public key material even when SSH is blocked. Only this
    # public half was retained from a one-time in-memory generation.
    public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJemm1rngcanplDMwLBEzAeDpv2H2nOliUwKFpu0ayWC"
  }

  custom_data = base64encode(<<-CLOUD_INIT
    #cloud-config
    ssh_pwauth: false
    runcmd:
      - [systemctl, mask, --now, ssh.service, ssh.socket]
  CLOUD_INIT
  )

  identity {
    type = "SystemAssigned"
  }

  automatic_instance_repair {
    enabled = false
  }

  os_disk {
    storage_account_type = "Premium_LRS"
    caching              = "None"
    diff_disk_settings {
      option    = "Local"
      placement = "ResourceDisk"
    }
  }

  network_interface {
    name                      = "runner"
    primary                   = true
    network_security_group_id = azurerm_network_security_group.runner.id
    ip_configuration {
      name      = "private"
      primary   = true
      subnet_id = var.pool.subnet_id
    }
  }

  lifecycle {
    ignore_changes = [instances]
    precondition {
      condition     = var.pool.vm_size == "Standard_D4ds_v5"
      error_message = "Use the reviewed runner VM SKU until additional SKUs are validated."
    }
    precondition {
      condition     = can(regex("(?i)/versions/[0-9]+[.][0-9]+[.][0-9]+$", var.pool.source_image_id))
      error_message = "Pin the runner image to a concrete Gallery version."
    }
  }
}
