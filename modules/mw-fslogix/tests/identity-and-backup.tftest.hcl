mock_provider "azurerm" {
  mock_resource "azurerm_storage_account" {
    defaults = {
      id   = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.Storage/storageAccounts/stprofiletest001"
      name = "stprofiletest001"
    }
  }
  mock_resource "azurerm_storage_share" {
    defaults = {
      id            = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.Storage/storageAccounts/stprofiletest001/fileServices/default/shares/fslogix-profiles"
      rbac_scope_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.Storage/storageAccounts/stprofiletest001/fileServices/default/fileshares/fslogix-profiles"
    }
  }
}

run "configures_entra_kerberos_identity" {
  command = apply

  variables {
    name_prefix                   = "avd-test-weu-001"
    resource_group_name           = "rg-workplace"
    location                      = "westeurope"
    storage_enabled               = true
    storage_account_name          = "stprofiletest001"
    account_tier                  = "Premium"
    account_kind                  = "FileStorage"
    account_replication_type      = "LRS"
    share_name                    = "fslogix-profiles"
    share_quota_gb                = 5120
    network_access_restricted     = false
    public_network_access_enabled = true
    network_rules_bypass          = ["AzureServices"]
    allowed_subnet_ids            = []
    identity = {
      type                           = "AADKERBEROS"
      default_share_level_permission = "None"
      active_directory               = null
    }
    share_access_groups = [
      {
        key                  = "profile-users"
        object_id            = "11111111-2222-4333-8444-555555555555"
        role_definition_name = "Storage File Data SMB Share Contributor"
      }
    ]
    backup = {
      enabled = false
    }
    tags = { environment = "test" }
  }

  assert {
    condition     = azurerm_storage_account.this[0].azure_files_authentication[0].directory_type == "AADKERB"
    error_message = "The YAML AADKERBEROS option must map to AzureRM's AADKERB value."
  }

  assert {
    condition     = length(azurerm_storage_account.this[0].azure_files_authentication[0].active_directory) == 0
    error_message = "Entra Kerberos must not emit an Active Directory configuration block."
  }

  assert {
    condition     = azurerm_role_assignment.share_access["profile-users"].scope == azurerm_storage_share.this[0].rbac_scope_id
    error_message = "Azure Files share access must be scoped to the profile share."
  }
}

run "configures_active_directory_identity" {
  command = plan

  variables {
    name_prefix                   = "avd-test-weu-001"
    resource_group_name           = "rg-workplace"
    location                      = "westeurope"
    storage_enabled               = true
    storage_account_name          = "stprofiletest001"
    account_tier                  = "Premium"
    account_kind                  = "FileStorage"
    account_replication_type      = "LRS"
    share_name                    = "fslogix-profiles"
    share_quota_gb                = 5120
    network_access_restricted     = false
    public_network_access_enabled = true
    network_rules_bypass          = ["AzureServices"]
    allowed_subnet_ids            = []
    identity = {
      type                           = "ActiveDirectory"
      default_share_level_permission = "None"
      active_directory = {
        domain_name         = "example.invalid"
        domain_guid         = "11111111-2222-4333-8444-555555555555"
        domain_sid          = "S-1-5-21-111111111-222222222-333333333"
        storage_sid         = "S-1-5-21-111111111-222222222-333333333-4444"
        forest_name         = "example.invalid"
        netbios_domain_name = "EXAMPLE"
      }
    }
    backup = {
      enabled = false
    }
    tags = { environment = "test" }
  }

  assert {
    condition     = azurerm_storage_account.this[0].azure_files_authentication[0].directory_type == "AD"
    error_message = "The YAML ActiveDirectory option must map to AzureRM's AD value."
  }
}

run "configures_entra_domain_services_identity" {
  command = plan

  variables {
    name_prefix                   = "avd-test-weu-001"
    resource_group_name           = "rg-workplace"
    location                      = "westeurope"
    storage_enabled               = true
    storage_account_name          = "stprofiletest001"
    account_tier                  = "Premium"
    account_kind                  = "FileStorage"
    account_replication_type      = "LRS"
    share_name                    = "fslogix-profiles"
    share_quota_gb                = 5120
    network_access_restricted     = false
    public_network_access_enabled = true
    network_rules_bypass          = ["AzureServices"]
    allowed_subnet_ids            = []
    identity = {
      type                           = "AADDS"
      default_share_level_permission = "None"
      active_directory               = null
    }
    backup = {
      enabled = false
    }
    tags = { environment = "test" }
  }

  assert {
    condition     = azurerm_storage_account.this[0].azure_files_authentication[0].directory_type == "AADDS"
    error_message = "The YAML AADDS option must be passed through to AzureRM."
  }

  assert {
    condition     = length(azurerm_storage_account.this[0].azure_files_authentication[0].active_directory) == 0
    error_message = "AADDS must let Azure manage its Active Directory properties."
  }
}

run "configures_snapshot_backup_from_yaml" {
  command = plan

  variables {
    name_prefix                   = "avd-test-weu-001"
    resource_group_name           = "rg-workplace"
    location                      = "westeurope"
    storage_enabled               = true
    storage_account_name          = "stprofiletest001"
    account_tier                  = "Premium"
    account_kind                  = "FileStorage"
    account_replication_type      = "LRS"
    share_name                    = "fslogix-profiles"
    share_quota_gb                = 5120
    network_access_restricted     = false
    public_network_access_enabled = true
    network_rules_bypass          = ["AzureServices"]
    allowed_subnet_ids            = []
    identity = {
      type                           = "AADKERBEROS"
      default_share_level_permission = "None"
      active_directory               = null
    }
    backup = {
      enabled = true
      model   = "snapshot"
      vault = {
        storage_mode_type             = "LocallyRedundant"
        public_network_access_enabled = true
        cross_region_restore_enabled  = false
      }
      policy = {
        frequency                  = "Daily"
        time                       = "23:00"
        timezone                   = "UTC"
        snapshot_retention_in_days = 14
        retention_daily            = { count = 30 }
      }
    }
    tags = { environment = "test" }
  }

  assert {
    condition     = azurerm_backup_policy_file_share.this["configured"].backup_tier == "snapshot"
    error_message = "The snapshot backup model must be selected through the input configuration."
  }

  assert {
    condition     = azurerm_backup_policy_file_share.this["configured"].snapshot_retention_in_days == 14 && azurerm_backup_policy_file_share.this["configured"].retention_daily[0].count == 30
    error_message = "Snapshot and daily retention must come from the input configuration."
  }
}

run "configures_vault_standard_hourly_backup_from_yaml" {
  command = plan

  variables {
    name_prefix                   = "avd-test-weu-001"
    resource_group_name           = "rg-workplace"
    location                      = "westeurope"
    storage_enabled               = true
    storage_account_name          = "stprofiletest001"
    account_tier                  = "Premium"
    account_kind                  = "FileStorage"
    account_replication_type      = "LRS"
    share_name                    = "fslogix-profiles"
    share_quota_gb                = 5120
    network_access_restricted     = false
    public_network_access_enabled = true
    network_rules_bypass          = ["AzureServices"]
    allowed_subnet_ids            = []
    identity = {
      type                           = "AADKERBEROS"
      default_share_level_permission = "None"
      active_directory               = null
    }
    backup = {
      enabled = true
      model   = "vault-standard"
      vault = {
        storage_mode_type             = "LocallyRedundant"
        public_network_access_enabled = true
        cross_region_restore_enabled  = false
      }
      policy = {
        frequency                  = "Hourly"
        timezone                   = "UTC"
        snapshot_retention_in_days = 7
        hourly = {
          interval        = 4
          start_time      = "00:00"
          window_duration = 12
        }
        retention_daily = { count = 30 }
      }
    }
    tags = { environment = "test" }
  }

  assert {
    condition     = azurerm_backup_policy_file_share.this["configured"].backup_tier == "vault-standard"
    error_message = "The vault-standard backup model must be selected through the input configuration."
  }

  assert {
    condition     = azurerm_backup_policy_file_share.this["configured"].backup[0].frequency == "Hourly" && azurerm_backup_policy_file_share.this["configured"].backup[0].hourly[0].interval == 4
    error_message = "Hourly backup cadence must be passed from the input configuration."
  }
}
