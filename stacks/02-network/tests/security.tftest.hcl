mock_provider "azurerm" {
  alias = "central_dns"
}

mock_provider "azurerm" {
  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/spoke/subnets/endpoints"
    }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/networkSecurityGroups/nsg-endpoints"
    }
  }
  mock_resource "azurerm_route_table" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/routeTables/route-no-internet"
    }
  }
}

run "regional_nsg_rules_and_subnet_association" {
  command = apply

  variables {
    environment = "test"
    config_path = "../../tests/fixtures/network-security.yaml"
  }

  assert {
    condition     = contains(keys(output.network_security_group_ids), "westeurope.nsg-endpoints")
    error_message = "Network must publish the regional NSG ID."
  }

  assert {
    condition = (
      local.vnet_route_tables["spokes.westeurope.spoke-1"]["route-no-internet"].subnet_keys == tolist(["we-test-snet-endpoints"]) &&
      contains(keys(module.spokes["westeurope.spoke-1"].subnet_security_association_ids), "westeurope.spoke-1.we-test-snet-endpoints")
    )
    error_message = "The regional route table must bind to the selected local subnet."
  }
}

run "reject_reserved_subnet_routes_and_conflicting_appliances" {
  command = plan

  variables {
    environment = "test"
    config_path = "../../tests/fixtures/network-security-invalid.yaml"
  }

  expect_failures = [terraform_data.validate]
}
