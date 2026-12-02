resource "random_password" "session_host_admin" {
  count            = var.settings.session_hosts.count
  length           = 24
  special          = true
  override_special = "!@#$%&*()-_="
}

resource "azurerm_network_interface" "session_host" {
  count               = var.settings.session_hosts.count
  name                = "nic-${var.company}-${var.environment}-${var.region_code}-${var.name}-${count.index}"
  resource_group_name = var.resource_group_name
  location            = var.region
  tags                = var.tags
  ip_configuration {
    name                          = "internal"
    subnet_id                     = var.settings.session_hosts.subnet_id
    private_ip_address_allocation = "Dynamic"
  }
}

resource "azurerm_windows_virtual_machine" "session_host" {
  count                      = var.settings.session_hosts.count
  name                       = "sh${var.region_code}${substr(sha256("${var.company}/${var.environment}/${var.region}/${var.name}"), 0, 6)}${format("%02d", count.index)}"
  resource_group_name        = var.resource_group_name
  location                   = var.region
  size                       = var.settings.session_hosts.vm_size
  admin_username             = var.settings.session_hosts.admin_username
  admin_password             = random_password.session_host_admin[count.index].result
  network_interface_ids      = [azurerm_network_interface.session_host[count.index].id]
  source_image_id            = try(var.settings.image_source.type == "gallery" ? var.settings.image_source.id : null, null)
  secure_boot_enabled        = var.settings.session_hosts.trusted_launch_enabled
  vtpm_enabled               = var.settings.session_hosts.trusted_launch_enabled
  encryption_at_host_enabled = var.settings.session_hosts.encryption_at_host_enabled
  tags                       = var.tags

  identity { type = "SystemAssigned" }
  os_disk {
    caching              = "ReadWrite"
    storage_account_type = var.settings.session_hosts.os_disk_type
  }
  dynamic "source_image_reference" {
    for_each = try(var.settings.image_source.type == "marketplace", false) ? [var.settings.image_source] : []
    content {
      publisher = source_image_reference.value.publisher
      offer     = source_image_reference.value.offer
      sku       = source_image_reference.value.sku
      version   = source_image_reference.value.version
    }
  }
}

resource "azurerm_virtual_machine_extension" "entra_join" {
  count                      = var.settings.session_hosts.join_type == "entra_id" ? var.settings.session_hosts.count : 0
  name                       = "AADLoginForWindows"
  virtual_machine_id         = azurerm_windows_virtual_machine.session_host[count.index].id
  publisher                  = "Microsoft.Azure.ActiveDirectory"
  type                       = "AADLoginForWindows"
  type_handler_version       = "2.2"
  auto_upgrade_minor_version = true
}

data "azurerm_key_vault_secret" "domain_join" {
  count        = var.settings.session_hosts.join_type == "active_directory" && var.settings.session_hosts.count > 0 ? 1 : 0
  key_vault_id = split("/secrets/", var.settings.session_hosts.active_directory.password_secret_id)[0]
  name         = split("/", split("/secrets/", var.settings.session_hosts.active_directory.password_secret_id)[1])[0]
  version      = try(split("/", split("/secrets/", var.settings.session_hosts.active_directory.password_secret_id)[1])[1], null)
}

resource "azurerm_virtual_machine_extension" "domain_join" {
  count                      = contains(["active_directory", "hybrid_ad"], var.settings.session_hosts.join_type) ? var.settings.session_hosts.count : 0
  name                       = "JsonADDomainExtension"
  virtual_machine_id         = azurerm_windows_virtual_machine.session_host[count.index].id
  publisher                  = "Microsoft.Compute"
  type                       = "JsonADDomainExtension"
  type_handler_version       = "1.3"
  auto_upgrade_minor_version = true

  settings = jsonencode({
    Name    = var.settings.session_hosts.active_directory.domain_name
    User    = var.settings.session_hosts.active_directory.user
    OUPath  = var.settings.session_hosts.active_directory.ou_path
    Restart = "true"
    Options = "3"
  })
  protected_settings = var.settings.session_hosts.join_type == "active_directory" ? jsonencode({ Password = data.azurerm_key_vault_secret.domain_join[0].value }) : null
  dynamic "protected_settings_from_key_vault" {
    for_each = var.settings.session_hosts.join_type == "hybrid_ad" ? [var.settings.session_hosts.active_directory] : []
    content {
      secret_url      = protected_settings_from_key_vault.value.secret_uri
      source_vault_id = protected_settings_from_key_vault.value.vault_id
    }
  }
}

resource "azurerm_virtual_machine_extension" "register" {
  count                      = var.settings.session_hosts.count
  name                       = "Microsoft.PowerShell.DSC"
  virtual_machine_id         = azurerm_windows_virtual_machine.session_host[count.index].id
  publisher                  = "Microsoft.Powershell"
  type                       = "DSC"
  type_handler_version       = "2.73"
  auto_upgrade_minor_version = true
  settings = jsonencode({
    modulesUrl            = var.settings.session_hosts.dsc_modules_url
    configurationFunction = "Configuration.ps1\\AddSessionHost"
    properties            = { hostPoolName = azurerm_virtual_desktop_host_pool.this.name }
  })
  protected_settings = jsonencode({
    properties = { registrationInfoToken = azurerm_virtual_desktop_host_pool_registration_info.this.token }
  })
  depends_on = [azurerm_virtual_machine_extension.entra_join, azurerm_virtual_machine_extension.domain_join]
}

resource "azurerm_role_assignment" "session_host_login" {
  for_each = {
    for entry in setproduct(range(var.settings.session_hosts.count), var.settings.session_hosts.login_group_ids) :
    "${entry[0]}/${entry[1]}" => { host = entry[0], group = entry[1] }
    if var.settings.session_hosts.join_type == "entra_id"
  }

  scope                = azurerm_windows_virtual_machine.session_host[each.value.host].id
  role_definition_name = var.settings.session_hosts.vm_login_role
  principal_id         = each.value.group
  principal_type       = "Group"
}
