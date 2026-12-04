variables {
  environment = "prod"
}

mock_provider "azurerm" {
  alias = "central_dns"
}

mock_provider "azurerm" {
  mock_resource "azurerm_virtual_network" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/test"
    }
  }
}

run "enabled_instances_across_regions_and_kinds" {
  command = apply
  variables {
    config_path = "../../tests/fixtures/domains.yaml"
  }
  assert {
    condition = toset(concat([for k in keys(module.hubs) : "hubs/${k}"], [for k in keys(module.spokes) : "spokes/${k}"])) == toset([
      "hubs/westeurope.hub-1", "hubs/eastus.hub-1", "spokes/westeurope.hub-1"
    ])
    error_message = "Only enabled hubs and spokes from all regions must be planned."
  }
  assert {
    condition     = module.hubs["westeurope.hub-1"].virtual_network_name != module.spokes["westeurope.hub-1"].virtual_network_name
    error_message = "Hub and spoke names must not collide."
  }
  assert {
    condition     = toset(keys(azurerm_virtual_network_peering.spoke_to_hub)) == toset(["westeurope.hub-1"]) && toset(keys(azurerm_virtual_network_peering.hub_to_spoke)) == toset(["westeurope.hub-1"])
    error_message = "An enabled spoke referencing a hub must create both peerings."
  }
  assert {
    condition     = azurerm_virtual_network_peering.hub_to_spoke["westeurope.hub-1"].resource_group_name == "rg-example-network-prod-eus-001"
    error_message = "An explicitly qualified hub reference must peer from the referenced region."
  }
}

run "additional_region_and_spoke" {
  command = plan
  variables {
    resolved_scope_json = jsonencode(merge(yamldecode(file("../../tests/fixtures/domains.yaml")), {
      network = merge(yamldecode(file("../../tests/fixtures/domains.yaml")).network, {
        hubs = merge(yamldecode(file("../../tests/fixtures/domains.yaml")).network.hubs, {
          eastus  = { hub-1 = { enabled = true, address_space = ["10.41.0.0/23"], subnets = {} } }
          uksouth = { hub-extra = { enabled = true, address_space = ["10.80.0.0/23"], subnets = {} } }
        })
        spokes = merge(yamldecode(file("../../tests/fixtures/domains.yaml")).network.spokes, {
          uksouth = { spoke-extra = { enabled = true, hub_ref = "hub-extra", address_space = ["10.81.0.0/24"], subnets = {} } }
        })
      })
    }))
  }
  assert {
    condition = (contains(keys(module.hubs), "uksouth.hub-extra") && contains(keys(module.spokes), "uksouth.spoke-extra") &&
      contains(keys(azurerm_virtual_network_peering.spoke_to_hub), "uksouth.spoke-extra") &&
    local.spoke_hubs["uksouth.spoke-extra"] == "uksouth.hub-extra")
    error_message = "An additional configured region, hub and spoke must be discovered and peered."
  }
}

run "disabling_other_networks_keeps_the_hub" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/partial-domains.yaml"
  }
  assert {
    condition     = toset(concat([for k in keys(module.hubs) : "hubs/${k}"], [for k in keys(module.spokes) : "spokes/${k}"])) == toset(["hubs/westeurope.hub-1"])
    error_message = "Disabling other networks must leave the enabled hub in the desired configuration."
  }
}

run "disabled_instances_are_absent" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/disabled-domains.yaml"
  }

  assert {
    condition     = length(module.hubs) == 0 && length(module.spokes) == 0
    error_message = "A disabled network must not remain in the desired configuration."
  }
}

run "invalid_enabled_flag_is_rejected" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/invalid-flags.yaml"
  }

  expect_failures = [terraform_data.validate]
}

run "removed_or_null_maps_are_empty" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/empty-domains.yaml"
  }

  assert {
    condition     = length(module.hubs) == 0 && length(module.spokes) == 0
    error_message = "Removed or null maps must produce an empty desired configuration."
  }
}

run "test_environment_names_are_isolated" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/domains.yaml"
  }
  assert {
    condition     = module.hubs["westeurope.hub-1"].resource_group_name == "rg-example-network-test-weu-001"
    error_message = "Test resources must not use production names."
  }
}

run "loads_split_environment" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition = local.config.global.environment == "test" && alltrue([
      for field in ["subnets", "route_tables", "azure_firewall", "nat_gateway", "vpn_gateway", "bastion"] :
      contains(keys(local.config.network.hubs.westeurope["hub-1"]), field)
    ])
    error_message = "The Network loader must join hub properties from all resource fragments."
  }
}
