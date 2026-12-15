# Secure Azure AI platform: Azure OpenAI (via azurerm_cognitive_account,
# kind = "OpenAI") and Azure AI Search, both with public network access
# disabled and reachable only through private endpoints injected into an
# existing subnet (typically the hub's shared-services subnet). Matching
# private DNS zones are linked to the given VNet so name resolution for
# the private endpoints works without extra client configuration.
resource "azurerm_cognitive_account" "openai" {
  count               = var.openai_enabled ? 1 : 0
  name                = "${var.name_prefix}-openai"
  resource_group_name = var.resource_group_name
  location            = var.location
  kind                = "OpenAI"
  sku_name            = var.openai_sku_name

  custom_subdomain_name         = coalesce(var.custom_subdomain_name, "${var.name_prefix}-openai")
  local_auth_enabled            = false
  public_network_access_enabled = false

  tags = var.tags
}

resource "azurerm_search_service" "this" {
  count                        = var.search_enabled ? 1 : 0
  name                         = "${var.name_prefix}-search"
  resource_group_name          = var.resource_group_name
  location                     = var.location
  sku                          = var.search_sku
  local_authentication_enabled = false
  semantic_search_sku          = var.search_semantic_sku

  public_network_access_enabled = false

  identity {
    type = "SystemAssigned"
  }

  tags = var.tags
}

resource "azurerm_role_assignment" "search_index_reader" {
  for_each             = var.search_enabled ? var.search_index_reader_principal_ids : toset([])
  scope                = azurerm_search_service.this[0].id
  role_definition_name = "Search Index Data Reader"
  principal_id         = each.value
}

resource "azurerm_monitor_diagnostic_setting" "search" {
  count                      = var.search_enabled && var.search_diagnostics_enabled ? 1 : 0
  name                       = "search-operations"
  target_resource_id         = azurerm_search_service.this[0].id
  log_analytics_workspace_id = var.search_log_analytics_workspace_id

  enabled_log {
    category = "OperationLogs"
  }

  enabled_metric {
    category = "AllMetrics"
  }

  lifecycle {
    precondition {
      condition     = var.search_log_analytics_workspace_id != null
      error_message = "Supply a Log Analytics workspace ID when Search diagnostics are enabled."
    }
  }
}

resource "azurerm_private_dns_zone" "openai" {
  count               = var.openai_enabled && try(var.central_dns_zone_ids.openai, null) == null ? 1 : 0
  name                = "privatelink.openai.azure.com"
  resource_group_name = var.resource_group_name

  tags = var.tags
}

resource "azurerm_private_dns_zone" "search" {
  count               = var.search_enabled && try(var.central_dns_zone_ids.search, null) == null ? 1 : 0
  name                = "privatelink.search.windows.net"
  resource_group_name = var.resource_group_name

  tags = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "openai" {
  count                 = var.openai_enabled && try(var.central_dns_zone_ids.openai, null) == null ? 1 : 0
  name                  = "${var.name_prefix}-openai-link"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.openai[0].name
  virtual_network_id    = var.openai_virtual_network_id
  registration_enabled  = false

  tags = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "search" {
  count                 = var.search_enabled && try(var.central_dns_zone_ids.search, null) == null ? 1 : 0
  name                  = "${var.name_prefix}-search-link"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.search[0].name
  virtual_network_id    = var.search_virtual_network_id
  registration_enabled  = false

  tags = var.tags
}

resource "azurerm_private_endpoint" "openai" {
  count               = var.openai_enabled ? 1 : 0
  name                = "${var.name_prefix}-openai-pe"
  resource_group_name = var.resource_group_name
  location            = var.location
  subnet_id           = var.openai_private_endpoint_subnet_id

  private_service_connection {
    name                           = "${var.name_prefix}-openai-psc"
    private_connection_resource_id = azurerm_cognitive_account.openai[0].id
    subresource_names              = ["account"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "openai-dns-zone-group"
    private_dns_zone_ids = [try(var.central_dns_zone_ids.openai, null) == null ? azurerm_private_dns_zone.openai[0].id : var.central_dns_zone_ids.openai]
  }

  tags = var.tags
}

resource "azurerm_private_endpoint" "search" {
  count               = var.search_enabled ? 1 : 0
  name                = "${var.name_prefix}-search-pe"
  resource_group_name = var.resource_group_name
  location            = var.location
  subnet_id           = var.search_private_endpoint_subnet_id

  private_service_connection {
    name                           = "${var.name_prefix}-search-psc"
    private_connection_resource_id = azurerm_search_service.this[0].id
    subresource_names              = ["searchService"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "search-dns-zone-group"
    private_dns_zone_ids = [try(var.central_dns_zone_ids.search, null) == null ? azurerm_private_dns_zone.search[0].id : var.central_dns_zone_ids.search]
  }

  tags = var.tags
}

moved {
  from = azurerm_search_service.this
  to   = azurerm_search_service.this[0]
}

moved {
  from = azurerm_private_dns_zone.search
  to   = azurerm_private_dns_zone.search[0]
}

moved {
  from = azurerm_private_dns_zone_virtual_network_link.search
  to   = azurerm_private_dns_zone_virtual_network_link.search[0]
}

moved {
  from = azurerm_private_endpoint.search
  to   = azurerm_private_endpoint.search[0]
}

resource "azurerm_cognitive_deployment" "model" {
  for_each = var.openai_enabled ? { for name, settings in var.deployments : name => settings if settings.enabled } : {}

  name                 = each.key
  cognitive_account_id = azurerm_cognitive_account.openai[0].id
  rai_policy_name      = each.value.rai_policy_name

  model {
    format  = "OpenAI"
    name    = each.key
    version = each.value.model_version
  }
  sku {
    name     = each.value.sku_name
    capacity = each.value.capacity
  }
}

resource "azurerm_role_assignment" "openai_user" {
  for_each = var.openai_enabled ? var.openai_user_principal_ids : toset([])

  scope                = azurerm_cognitive_account.openai[0].id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = each.key
}

moved {
  from = azurerm_private_dns_zone.openai
  to   = azurerm_private_dns_zone.openai[0]
}

moved {
  from = azurerm_private_dns_zone_virtual_network_link.openai
  to   = azurerm_private_dns_zone_virtual_network_link.openai[0]
}

moved {
  from = azurerm_cognitive_account.openai
  to   = azurerm_cognitive_account.openai[0]
}

moved {
  from = azurerm_private_endpoint.openai
  to   = azurerm_private_endpoint.openai[0]
}
