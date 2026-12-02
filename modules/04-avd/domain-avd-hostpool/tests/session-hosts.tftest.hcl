mock_provider "azurerm" {
  source = "../../../tests/fixtures/provider-mocks/avd-hostpool"
}
mock_provider "random" {}

variables {
  name                = "finance"
  company             = jsondecode(file("../../../tests/fixtures/module-identities.json")).company
  environment         = "test"
  region              = "northeurope"
  region_code         = "neu"
  resource_group_name = "rg-test"
  tags                = {}
}

run "gallery_session_hosts" {
  command = plan
  variables {
    settings = {
      type                          = "Pooled"
      friendly_name                 = "Finance"
      registration_token_expiration = "2026-12-01T00:00:00Z"
      max_session_limit             = 7
      session_hosts = {
        count     = 2
        subnet_id = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).subscription}/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/vnet/subnets/hosts"
      }
      image_source = {
        type = "gallery"
        id   = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).subscription}/resourceGroups/test/providers/Microsoft.Compute/galleries/gallery/images/image/versions/1.0.0"
      }
    }
  }
  assert {
    condition     = length(azurerm_windows_virtual_machine.session_host) == 2 && azurerm_virtual_desktop_host_pool.this.maximum_sessions_allowed == 7
    error_message = "Gallery settings must create two hosts and set the requested session limit."
  }
  assert {
    condition     = azurerm_windows_virtual_machine.session_host[0].identity[0].type == "SystemAssigned" && azurerm_virtual_desktop_host_pool.this.custom_rdp_properties == "targetisaadjoined:i:1;enablerdsaadauth:i:1;"
    error_message = "Entra session hosts must have a managed identity and the standard Entra RDP settings."
  }
  assert {
    condition     = azurerm_windows_virtual_machine.session_host[0].source_image_id == var.settings.image_source.id
    error_message = "Session hosts must use the configured gallery image."
  }
}

run "missing_image_is_rejected" {
  command = plan
  variables {
    settings = {
      type                          = "Pooled"
      friendly_name                 = "Finance"
      registration_token_expiration = "2026-12-01T00:00:00Z"
      session_hosts                 = { count = 1, subnet_id = "subnet" }
    }
  }
  expect_failures = [var.settings]
}

run "active_directory_session_host" {
  command = plan
  variables {
    settings = {
      type                          = "Pooled"
      friendly_name                 = "Finance"
      registration_token_expiration = "2027-02-17T00:00:00Z"
      session_hosts = {
        count     = 1
        subnet_id = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).subscription}/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/vnet/subnets/hosts"
        join_type = "active_directory"
        active_directory = {
          domain_name        = jsondecode(file("../../../tests/fixtures/module-identities.json")).join_domain
          user               = "join@${jsondecode(file("../../../tests/fixtures/module-identities.json")).join_domain}"
          password_secret_id = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).subscription}/resourceGroups/test/providers/Microsoft.KeyVault/vaults/domain-secrets/secrets/join-password"
        }
      }
      image_source = {
        type      = "marketplace"
        publisher = "MicrosoftWindowsDesktop"
        offer     = "windows-11"
        sku       = "win11-24h2-avd"
        version   = "1.0.2"
      }
    }
  }
  assert {
    condition     = length(azurerm_virtual_machine_extension.entra_join) == 0 && azurerm_virtual_machine_extension.domain_join[0].type == "JsonADDomainExtension" && azurerm_windows_virtual_machine.session_host[0].source_image_reference[0].version == "1.0.2"
    error_message = "AD-joined session hosts must run the domain join extension and pin the Marketplace version."
  }
}

run "hybrid_session_host_uses_versioned_key_vault_reference" {
  command = plan
  variables {
    settings = {
      type                          = "Pooled"
      friendly_name                 = "Hybrid"
      registration_token_expiration = "2027-02-17T00:00:00Z"
      session_hosts = {
        count                      = 1
        subnet_id                  = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).subscription}/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/vnet/subnets/hosts"
        join_type                  = "hybrid_ad"
        vm_size                    = "Standard_B2s"
        os_disk_type               = "StandardSSD_LRS"
        trusted_launch_enabled     = true
        encryption_at_host_enabled = true
        active_directory = {
          domain_name = jsondecode(file("../../../tests/fixtures/module-identities.json")).join_domain
          user        = "join@${jsondecode(file("../../../tests/fixtures/module-identities.json")).join_domain}"
          ou_path     = "OU=AVD,DC=fixture,DC=test"
          vault_id    = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).subscription}/resourceGroups/test/providers/Microsoft.KeyVault/vaults/domain-secrets"
          secret_uri  = "https://domain-secrets.vault.azure.net/secrets/join/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        }
      }
      image_source = {
        type      = "marketplace"
        publisher = "MicrosoftWindowsDesktop"
        offer     = "windows-11"
        sku       = "win11-24h2-avd"
        version   = "1.0.2"
      }
    }
  }
  assert {
    condition = (length(data.azurerm_key_vault_secret.domain_join) == 0 &&
      length(azurerm_virtual_machine_extension.entra_join) == 0 &&
      one(azurerm_virtual_machine_extension.domain_join[0].protected_settings_from_key_vault).secret_url == var.settings.session_hosts.active_directory.secret_uri &&
      azurerm_windows_virtual_machine.session_host[0].secure_boot_enabled &&
      azurerm_windows_virtual_machine.session_host[0].vtpm_enabled &&
      azurerm_windows_virtual_machine.session_host[0].encryption_at_host_enabled &&
    azurerm_windows_virtual_machine.session_host[0].os_disk[0].storage_account_type == "StandardSSD_LRS")
    error_message = "Hybrid join must use the Key Vault reference without reading secret contents and preserve host security."
  }
}
