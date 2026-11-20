mock_provider "azurerm" {}

override_data {
  target = data.terraform_remote_state.network
  values = {
    outputs = {
      subnet_ids = {
        snet-shared-services = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example/providers/Microsoft.Network/virtualNetworks/example/subnets/example"
      }
      virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example/providers/Microsoft.Network/virtualNetworks/example"
    }
  }
}

run "uses_selected_environment_configuration" {
  command = plan

  variables {
    environment = "test"
  }

  assert {
    condition     = local.is_enabled ? azurerm_resource_group.ai[0].name == "rg-${local.config.global.naming.workloads.data_and_ai}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.data_and_ai}" : length(azurerm_resource_group.ai) == 0
    error_message = "The resource group name must use the selected environment's workload, environment, and region."
  }

  assert {
    condition     = local.is_enabled ? azurerm_resource_group.ai[0].location == local.config.global.location : length(azurerm_resource_group.ai) == 0
    error_message = "The resource group location must come from the selected environment."
  }

  assert {
    condition = local.is_enabled ? azurerm_resource_group.ai[0].tags == tomap(merge(local.config.global.tags, local.config.global.stack_tags.data_and_ai, {
      cost_center = local.config.global.tags.cost_center
      owner       = local.config.global.tags.owner
      environment = local.config.global.environment
    })) : length(azurerm_resource_group.ai) == 0
    error_message = "All resource group tags must come from the selected environment."
  }
}
