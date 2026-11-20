mock_provider "azurerm" {}

run "uses_selected_environment_network_settings" {
  command = plan

  variables {
    environment = "test"
  }

  assert {
    condition     = local.is_enabled ? module.hub_network[0].virtual_network_name == "vnet-${local.config.global.naming.workloads.hub}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.platform_connectivity}" : length(module.hub_network) == 0
    error_message = "The hub name must use the selected environment configuration."
  }

  assert {
    condition     = local.is_enabled ? azurerm_resource_group.hub[0].tags["environment"] == local.config.global.environment : length(azurerm_resource_group.hub) == 0
    error_message = "The environment tag must come from the selected environment."
  }
}
