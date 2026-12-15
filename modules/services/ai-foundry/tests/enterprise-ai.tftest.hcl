mock_provider "azurerm" {}

variables {
  name_prefix                       = "ai-test"
  resource_group_name               = "test"
  location                          = "westeurope"
  search_sku                        = "basic"
  openai_private_endpoint_subnet_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke/subnets/endpoints"
  search_private_endpoint_subnet_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke/subnets/endpoints"
  openai_virtual_network_id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke"
  search_virtual_network_id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke"
  openai_user_principal_ids         = ["00000000-0000-0000-0000-000000000001"]
  search_index_reader_principal_ids = ["00000000-0000-0000-0000-000000000001"]
  search_semantic_sku               = "free"
  search_diagnostics_enabled        = true
  search_log_analytics_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/platform"
  deployments = {
    gpt-4o-mini = {
      enabled         = true
      model_version   = "2024-07-18"
      sku_name        = "GlobalStandard"
      capacity        = 10
      rai_policy_name = "Microsoft.DefaultV2"
    }
    text-embedding-3-large = {
      enabled         = false
      model_version   = "1"
      sku_name        = "Standard"
      capacity        = 10
      rai_policy_name = "Microsoft.DefaultV2"
    }
  }
}

run "both_services_are_private_and_keyless" {
  command = plan

  assert {
    condition     = !azurerm_cognitive_account.openai[0].public_network_access_enabled && !azurerm_cognitive_account.openai[0].local_auth_enabled && !azurerm_search_service.this[0].public_network_access_enabled && !azurerm_search_service.this[0].local_authentication_enabled
    error_message = "OpenAI and Search must require private access and Entra authentication."
  }
  assert {
    condition     = length(azurerm_cognitive_deployment.model) == 1 && azurerm_cognitive_deployment.model["gpt-4o-mini"].sku[0].capacity == 10 && azurerm_cognitive_deployment.model["gpt-4o-mini"].rai_policy_name == "Microsoft.DefaultV2"
    error_message = "Only enabled model deployments may be created."
  }
  assert {
    condition     = azurerm_role_assignment.openai_user["00000000-0000-0000-0000-000000000001"].role_definition_name == "Cognitive Services OpenAI User"
    error_message = "The assignment must use the OpenAI inference role."
  }
  assert {
    condition     = azurerm_search_service.this[0].identity[0].type == "SystemAssigned" && azurerm_search_service.this[0].semantic_search_sku == "free" && contains([for log in azurerm_monitor_diagnostic_setting.search[0].enabled_log : log.category], "OperationLogs") && azurerm_role_assignment.search_index_reader["00000000-0000-0000-0000-000000000001"].role_definition_name == "Search Index Data Reader"
    error_message = "Search must support managed identity, semantic ranking, diagnostics, and data-plane RBAC."
  }
}

run "disabled_search_has_no_search_resources" {
  command = plan
  variables {
    search_enabled = false
  }

  assert {
    condition     = length(azurerm_search_service.this) == 0 && length(azurerm_private_endpoint.search) == 0 && length(azurerm_private_dns_zone.search) == 0 && length(azurerm_monitor_diagnostic_setting.search) == 0 && length(azurerm_role_assignment.search_index_reader) == 0
    error_message = "A disabled Search service must create no Search resources."
  }
}

run "uses_central_endpoint_zone_groups_without_creating_duplicate_zones" {
  command = plan
  variables {
    central_dns_zone_ids = {
      openai = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/central/providers/Microsoft.Network/privateDnsZones/privatelink.openai.azure.com"
      search = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/central/providers/Microsoft.Network/privateDnsZones/privatelink.search.windows.net"
    }
  }

  assert {
    condition = (
      length(azurerm_private_dns_zone.openai) == 0 && length(azurerm_private_dns_zone.search) == 0 &&
      length(azurerm_private_dns_zone_virtual_network_link.openai) == 0 &&
      contains(azurerm_private_endpoint.openai[0].private_dns_zone_group[0].private_dns_zone_ids, var.central_dns_zone_ids.openai) &&
      contains(azurerm_private_endpoint.search[0].private_dns_zone_group[0].private_dns_zone_ids, var.central_dns_zone_ids.search)
    )
    error_message = "Both AI endpoint zone groups must use the centrally managed zones."
  }
}
