variable "storage_tables_api_version" {
  type    = string
  default = "2023-05-01"
}

locals {
  function_roles = var.functions == null ? toset([]) : toset(["ingress", "control", "reaper"])
  storage_name   = "strun${substr(sha256(var.pool.subnet_id), 0, 19)}"
}

resource "azurerm_service_plan" "runner" {
  count               = var.functions == null ? 0 : 1
  name                = "${var.pool.name}-functions"
  resource_group_name = var.pool.resource_group
  location            = var.pool.location
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = var.pool.tags
}

resource "azurerm_storage_account" "runner" {
  count                           = var.functions == null ? 0 : 1
  name                            = local.storage_name
  resource_group_name             = var.pool.resource_group
  location                        = var.pool.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  public_network_access_enabled   = false
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false
  tags                            = var.pool.tags
}

resource "azurerm_private_endpoint" "storage" {
  for_each            = var.functions == null ? toset([]) : toset(["blob", "queue", "table"])
  name                = "${var.pool.name}-${each.key}"
  resource_group_name = var.pool.resource_group
  location            = var.pool.location
  subnet_id           = var.functions.endpoint_subnet_id
  tags                = var.pool.tags

  private_service_connection {
    name                           = "runner-${each.key}"
    private_connection_resource_id = azurerm_storage_account.runner[0].id
    subresource_names              = [each.key]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "runner-${each.key}"
    private_dns_zone_ids = [var.functions.storage_dns_zones[each.key]]
  }
}

resource "azurerm_storage_container" "deployment" {
  for_each           = local.function_roles
  name               = "deploy-${each.key}"
  storage_account_id = azurerm_storage_account.runner[0].id
}

resource "azurerm_resource_group_template_deployment" "receipts" {
  count               = var.functions == null ? 0 : 1
  name                = "runner-receipts"
  resource_group_name = var.pool.resource_group
  deployment_mode     = "Incremental"
  tags                = var.pool.tags
  # AzureRM's storage table resource reads and writes ACLs using Shared Key.
  template_content = jsonencode({
    "$schema"      = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"
    contentVersion = "1.0.0.0"
    resources = [{
      type       = "Microsoft.Storage/storageAccounts/tableServices/tables"
      apiVersion = var.storage_tables_api_version
      name       = "${azurerm_storage_account.runner[0].name}/default/runnerreceipts"
      properties = {}
    }]
  })
}

resource "azurerm_storage_queue" "jobs" {
  count              = var.functions == null ? 0 : 1
  name               = "runner-jobs"
  storage_account_id = azurerm_storage_account.runner[0].id
}

resource "azurerm_function_app_flex_consumption" "runner" {
  for_each                                       = local.function_roles
  name                                           = "${local.storage_name}-${each.key}"
  resource_group_name                            = var.pool.resource_group
  location                                       = var.pool.location
  service_plan_id                                = azurerm_service_plan.runner[0].id
  runtime_name                                   = "python"
  runtime_version                                = "3.11"
  storage_container_type                         = "blobContainer"
  storage_container_endpoint                     = "${azurerm_storage_account.runner[0].primary_blob_endpoint}${azurerm_storage_container.deployment[each.key].name}"
  storage_authentication_type                    = "SystemAssignedIdentity"
  virtual_network_subnet_id                      = var.functions.subnet_id
  public_network_access_enabled                  = each.key == "ingress"
  https_only                                     = true
  webdeploy_publish_basic_authentication_enabled = false
  tags                                           = var.pool.tags

  identity {
    type = "SystemAssigned"
  }

  app_settings = merge(each.key == "ingress" ? {} : var.functions.control_settings, {
    AzureWebJobsStorage__accountName        = azurerm_storage_account.runner[0].name
    AzureWebJobsStorage__credential         = "managedidentity"
    RUNNER_POOL                             = var.pool.name
    RUNNER_SERVICE_ROLE                     = each.key
    RUNNER_TABLE_ENDPOINT                   = azurerm_storage_account.runner[0].primary_table_endpoint
    RUNNER_QUEUE_ENDPOINT                   = azurerm_storage_account.runner[0].primary_queue_endpoint
    RUNNER_WORK_QUEUE                       = azurerm_storage_queue.jobs[0].name
    RUNNER_RECEIPT_TABLE                    = "runnerreceipts"
    RUNNER_VMSS_ID                          = azurerm_linux_virtual_machine_scale_set.runner.id
    RUNNER_VM_PRINCIPAL_ID                  = azurerm_linux_virtual_machine_scale_set.runner.identity[0].principal_id
    RUNNER_REPOSITORY_ID                    = tostring(var.functions.repository_id)
    RUNNER_INSTALLATION_ID                  = tostring(var.functions.installation_id)
    "AzureWebJobs.consume_receipt.Disabled" = each.key == "control" ? "false" : "true"
    "AzureWebJobs.reconcile_pool.Disabled"  = each.key == "ingress" ? "true" : "false"
    }, each.key == "ingress" ? {
    RUNNER_WEBHOOK_SECRET = "@Microsoft.KeyVault(SecretUri=${var.functions.webhook_secret_uri})"
    } : {}, each.key == "ingress" && var.functions.webhook_secondary_secret_uri != null ? {
    RUNNER_WEBHOOK_SECONDARY_SECRET = "@Microsoft.KeyVault(SecretUri=${var.functions.webhook_secondary_secret_uri})"
    } : {}, each.key != "ingress" && var.functions.secondary_signing_key_secret_uri != null ? {
    RUNNER_GITHUB_APP_SECONDARY_KEY = "@Microsoft.KeyVault(SecretUri=${var.functions.secondary_signing_key_secret_uri})"
  } : {})

  site_config {}

  depends_on = [azurerm_resource_group_template_deployment.receipts]
}

resource "azurerm_private_endpoint" "control" {
  count               = var.functions == null ? 0 : 1
  name                = "${var.pool.name}-control"
  resource_group_name = var.pool.resource_group
  location            = var.pool.location
  subnet_id           = var.functions.endpoint_subnet_id
  tags                = var.pool.tags

  private_service_connection {
    name                           = "runner-control"
    private_connection_resource_id = azurerm_function_app_flex_consumption.runner["control"].id
    subresource_names              = ["sites"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "runner-control"
    private_dns_zone_ids = [var.functions.storage_dns_zones["sites"]]
  }
}

resource "azurerm_private_endpoint" "reaper" {
  count               = var.functions == null ? 0 : 1
  name                = "${var.pool.name}-reaper"
  resource_group_name = var.pool.resource_group
  location            = var.pool.location
  subnet_id           = var.functions.endpoint_subnet_id
  tags                = var.pool.tags

  private_service_connection {
    name                           = "runner-reaper"
    private_connection_resource_id = azurerm_function_app_flex_consumption.runner["reaper"].id
    subresource_names              = ["sites"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "runner-reaper"
    private_dns_zone_ids = [var.functions.storage_dns_zones["sites"]]
  }
}

output "deployment_targets" {
  value = {
    vmss_id    = azurerm_linux_virtual_machine_scale_set.runner.id
    storage_id = try(azurerm_storage_account.runner[0].id, null)
    apps       = { for role, app in azurerm_function_app_flex_consumption.runner : role => app.name }
  }
}

output "function_principal_ids" {
  value = { for role, app in azurerm_function_app_flex_consumption.runner : role => app.identity[0].principal_id }
}

resource "azurerm_monitor_diagnostic_setting" "functions" {
  for_each                       = try(var.functions.diagnostics_enabled, false) ? local.function_roles : toset([])
  name                           = "runner-function-logs"
  target_resource_id             = azurerm_function_app_flex_consumption.runner[each.key].id
  log_analytics_workspace_id     = var.functions.workspace_id
  log_analytics_destination_type = "Dedicated"

  enabled_log {
    category = "FunctionAppLogs"
  }
}
