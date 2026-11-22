# Encapsulates the Azure Virtual Desktop control-plane resources for one
# workload: a host pool, its registration info (token session hosts use to
# join), a Desktop application group, and a workspace exposing that app
# group to end users. Session hosts (VMs) themselves are provisioned
# separately (e.g. via an image/VMSS pipeline) and join using the
# registration token output below.
resource "azurerm_virtual_desktop_host_pool" "this" {
  name                = "vdpool-${var.name_prefix}"
  resource_group_name = var.resource_group_name
  location            = var.location

  type                     = var.host_pool_type
  load_balancer_type       = var.host_pool_type == "Pooled" ? var.load_balancer_type : "Persistent"
  maximum_sessions_allowed = var.host_pool_type == "Pooled" ? var.max_sessions_per_host : null
  start_vm_on_connect      = var.start_vm_on_connect
  validate_environment     = var.validate_environment

  friendly_name = var.friendly_name
  description   = var.description

  tags = var.tags
}

# Persist the first-apply timestamp so the budget start does not move on later plans.
resource "time_static" "budget_start" {
  for_each = var.budget == null ? {} : { configured = true }
}

resource "azurerm_consumption_budget_resource_group" "this" {
  for_each = var.budget == null ? {} : { configured = var.budget }

  name              = "budget-${var.name_prefix}"
  resource_group_id = var.resource_group_id
  amount            = each.value.amount
  time_grain        = each.value.time_grain

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00'Z'", time_static.budget_start[each.key].rfc3339)
  }

  filter {
    tag {
      name     = each.value.tag_name
      operator = "In"
      values   = [each.value.tag_value]
    }
  }

  dynamic "notification" {
    for_each = each.value.notifications

    content {
      enabled        = true
      threshold      = notification.value.threshold
      threshold_type = notification.value.threshold_type
      operator       = notification.value.operator
      contact_emails = each.value.contact_emails
    }
  }
}

resource "azurerm_virtual_desktop_host_pool_registration_info" "this" {
  hostpool_id     = azurerm_virtual_desktop_host_pool.this.id
  expiration_date = var.registration_token_expiration
}

resource "azurerm_virtual_desktop_application_group" "desktop" {
  name                = "vdag-${var.name_prefix}-desktop"
  resource_group_name = var.resource_group_name
  location            = var.location
  host_pool_id        = azurerm_virtual_desktop_host_pool.this.id

  type          = "Desktop"
  friendly_name = var.friendly_name
  description   = var.description

  tags = var.tags
}

resource "azurerm_role_assignment" "application_group_access" {
  for_each = {
    for assignment in var.application_group_access : assignment.key => assignment
  }

  scope                = azurerm_virtual_desktop_application_group.desktop.id
  role_definition_name = each.value.role_definition_name
  principal_id         = each.value.group_object_id
  principal_type       = "Group"
}

resource "azurerm_virtual_desktop_workspace" "this" {
  name                = "vdws-${var.name_prefix}"
  resource_group_name = var.resource_group_name
  location            = var.location

  friendly_name = var.friendly_name
  description   = var.description

  tags = var.tags
}

resource "azurerm_virtual_desktop_workspace_application_group_association" "this" {
  workspace_id         = azurerm_virtual_desktop_workspace.this.id
  application_group_id = azurerm_virtual_desktop_application_group.desktop.id
}

# --- Session hosts ---------------------------------------------------------
#
# Optional: provisions session host VMs directly, Entra ID-joined (no
# on-prem AD required) and registered to the host pool above via the
# standard AVD DSC extension. Set session_host_count = 0 (the default) to
# skip VM provisioning entirely and manage session hosts via a separate
# image/VMSS pipeline instead.

resource "random_password" "local_admin" {
  count = var.session_host_count > 0 && var.local_admin_password == null ? 1 : 0

  length           = 20
  special          = true
  override_special = "!@#$%&*()-_=+"
}

resource "azurerm_network_interface" "session_host" {
  count = var.session_host_count

  name                = "nic-${var.name_prefix}-sh-${count.index}"
  resource_group_name = var.resource_group_name
  location            = var.location

  ip_configuration {
    name                          = "ipconfig1"
    subnet_id                     = var.subnet_id
    private_ip_address_allocation = "Dynamic"
  }

  tags = var.tags
}

resource "azurerm_windows_virtual_machine" "session_host" {
  count = var.session_host_count

  name                = "vm-${var.name_prefix}-sh-${count.index}"
  resource_group_name = var.resource_group_name
  location            = var.location
  size                = var.session_host_vm_size

  admin_username = var.local_admin_username
  admin_password = coalesce(var.local_admin_password, try(random_password.local_admin[0].result, null))

  network_interface_ids = [azurerm_network_interface.session_host[count.index].id]

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
  }

  # Build from a gallery-published golden image when source_image_id is
  # set (see modules/core-image-gallery); otherwise fall back to the
  # marketplace image reference. azurerm_windows_virtual_machine rejects
  # both being set simultaneously, hence the dynamic block.
  source_image_id = var.source_image_id

  dynamic "source_image_reference" {
    for_each = var.source_image_id == null ? [1] : []

    content {
      publisher = var.source_image_reference.publisher
      offer     = var.source_image_reference.offer
      sku       = var.source_image_reference.sku
      version   = var.source_image_reference.version
    }
  }

  tags = var.tags
}

# Entra ID-joins the session host (no on-prem AD / line-of-sight to a
# domain controller required).
resource "azurerm_virtual_machine_extension" "aad_login" {
  count = var.session_host_count

  name                       = "AADLoginForWindows"
  virtual_machine_id         = azurerm_windows_virtual_machine.session_host[count.index].id
  publisher                  = "Microsoft.Azure.ActiveDirectory"
  type                       = "AADLoginForWindows"
  type_handler_version       = "2.2"
  auto_upgrade_minor_version = true
}

# Registers the session host into the host pool using the standard AVD DSC
# configuration package.
resource "azurerm_virtual_machine_extension" "avd_dsc" {
  count = var.session_host_count

  name                       = "Microsoft.PowerShell.DSC"
  virtual_machine_id         = azurerm_windows_virtual_machine.session_host[count.index].id
  publisher                  = "Microsoft.Powershell"
  type                       = "DSC"
  type_handler_version       = "2.73"
  auto_upgrade_minor_version = true

  settings = jsonencode({
    modulesUrl            = var.avd_dsc_modules_url
    configurationFunction = "Configuration.ps1\\AddSessionHost"
    properties = {
      hostPoolName = azurerm_virtual_desktop_host_pool.this.name
    }
  })

  protected_settings = jsonencode({
    properties = {
      registrationInfoToken = azurerm_virtual_desktop_host_pool_registration_info.this.token
    }
  })

  depends_on = [azurerm_virtual_machine_extension.aad_login]
}

