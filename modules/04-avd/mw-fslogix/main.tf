locals {
  azure_directory_type = {
    AADKERBEROS     = "AADKERB"
    ActiveDirectory = "AD"
    AADDS           = "AADDS"
  }

  share_access_groups = {
    for group in var.share_access_groups : group.key => group
  }

  enabled_backup = var.backup.enabled ? { configured = var.backup } : {}
}

resource "azurerm_storage_account" "this" {
  count = var.storage_enabled ? 1 : 0

  name                = var.storage_account_name
  resource_group_name = var.resource_group_name
  location            = var.location

  account_tier             = var.account_tier
  account_replication_type = var.account_replication_type
  account_kind             = var.account_kind

  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  public_network_access_enabled   = var.public_network_access_enabled
  allow_nested_items_to_be_public = false

  dynamic "network_rules" {
    for_each = var.network_access_restricted ? [true] : []

    content {
      default_action             = "Deny"
      virtual_network_subnet_ids = var.allowed_subnet_ids
      bypass                     = var.network_rules_bypass
    }
  }

  azure_files_authentication {
    directory_type                 = local.azure_directory_type[var.identity.type]
    default_share_level_permission = var.identity.default_share_level_permission

    dynamic "active_directory" {
      for_each = var.identity.type == "ActiveDirectory" ? [var.identity.active_directory] : []

      content {
        domain_name         = active_directory.value.domain_name
        domain_guid         = active_directory.value.domain_guid
        domain_sid          = active_directory.value.domain_sid
        storage_sid         = active_directory.value.storage_sid
        forest_name         = active_directory.value.forest_name
        netbios_domain_name = active_directory.value.netbios_domain_name
      }
    }
  }

  tags = var.tags

  lifecycle {
    precondition {
      condition = (
        (var.account_tier == "Premium" && var.account_kind == "FileStorage" && contains(["LRS", "ZRS"], var.account_replication_type)) ||
        (var.account_tier == "Standard" && var.account_kind == "StorageV2")
      )
      error_message = "Premium Azure Files requires FileStorage; Standard Azure Files requires StorageV2."
    }
    precondition {
      condition     = !var.network_access_restricted || length(var.allowed_subnet_ids) > 0
      error_message = "Restricted network access requires at least one allowed subnet."
    }
  }
}

resource "azurerm_storage_share" "this" {
  count = var.storage_enabled ? 1 : 0

  name               = var.share_name
  storage_account_id = azurerm_storage_account.this[0].id
  quota              = var.share_quota_gb
  enabled_protocol   = "SMB"

  lifecycle {
    precondition {
      condition = (
        floor(var.share_quota_gb) == var.share_quota_gb &&
        (
          (var.account_tier == "Premium" && var.share_quota_gb >= 100 && var.share_quota_gb <= 102400) ||
          (var.account_tier == "Standard" && var.share_quota_gb >= 1 && var.share_quota_gb <= 5120)
        )
      )
      error_message = "Premium Azure Files shares require a 100-102400 GB quota; Standard shares require 1-5120 GB."
    }
  }
}

resource "azurerm_role_assignment" "share_access" {
  for_each = var.storage_enabled ? local.share_access_groups : {}

  scope                = azurerm_storage_share.this[0].rbac_scope_id
  role_definition_name = each.value.role_definition_name
  principal_id         = each.value.object_id
  principal_type       = "Group"
}

resource "azurerm_recovery_services_vault" "this" {
  for_each = local.enabled_backup

  name                = "rsv-${var.name_prefix}"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "Standard"

  storage_mode_type             = each.value.vault.storage_mode_type
  public_network_access_enabled = each.value.vault.public_network_access_enabled
  cross_region_restore_enabled  = each.value.vault.cross_region_restore_enabled

  tags = var.tags
}

resource "azurerm_backup_container_storage_account" "this" {
  for_each = local.enabled_backup

  resource_group_name = var.resource_group_name
  recovery_vault_name = azurerm_recovery_services_vault.this[each.key].name
  storage_account_id  = azurerm_storage_account.this[0].id
}

resource "azurerm_backup_policy_file_share" "this" {
  for_each = local.enabled_backup

  name                       = "policy-${var.name_prefix}-fslogix"
  resource_group_name        = var.resource_group_name
  recovery_vault_name        = azurerm_recovery_services_vault.this[each.key].name
  backup_tier                = each.value.model
  timezone                   = each.value.policy.timezone
  snapshot_retention_in_days = each.value.policy.snapshot_retention_in_days

  backup {
    frequency = each.value.policy.frequency
    time      = each.value.policy.time

    dynamic "hourly" {
      for_each = each.value.policy.hourly == null ? [] : [each.value.policy.hourly]

      content {
        interval        = hourly.value.interval
        start_time      = hourly.value.start_time
        window_duration = hourly.value.window_duration
      }
    }
  }

  retention_daily {
    count = each.value.policy.retention_daily.count
  }

  dynamic "retention_weekly" {
    for_each = each.value.policy.retention_weekly == null ? [] : [each.value.policy.retention_weekly]

    content {
      count    = retention_weekly.value.count
      weekdays = retention_weekly.value.weekdays
    }
  }

  dynamic "retention_monthly" {
    for_each = each.value.policy.retention_monthly == null ? [] : [each.value.policy.retention_monthly]

    content {
      count             = retention_monthly.value.count
      weekdays          = retention_monthly.value.weekdays
      weeks             = retention_monthly.value.weeks
      days              = retention_monthly.value.days
      include_last_days = retention_monthly.value.include_last_days
    }
  }

  dynamic "retention_yearly" {
    for_each = each.value.policy.retention_yearly == null ? [] : [each.value.policy.retention_yearly]

    content {
      count             = retention_yearly.value.count
      months            = retention_yearly.value.months
      weekdays          = retention_yearly.value.weekdays
      weeks             = retention_yearly.value.weeks
      days              = retention_yearly.value.days
      include_last_days = retention_yearly.value.include_last_days
    }
  }

  depends_on = [azurerm_backup_container_storage_account.this]
}

resource "azurerm_backup_protected_file_share" "this" {
  for_each = local.enabled_backup

  resource_group_name       = var.resource_group_name
  recovery_vault_name       = azurerm_recovery_services_vault.this[each.key].name
  source_storage_account_id = azurerm_backup_container_storage_account.this[each.key].storage_account_id
  source_file_share_name    = azurerm_storage_share.this[0].name
  backup_policy_id          = azurerm_backup_policy_file_share.this[each.key].id
}
