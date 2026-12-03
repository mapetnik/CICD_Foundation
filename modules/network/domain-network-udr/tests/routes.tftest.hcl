mock_provider "azurerm" {}

variables {
  name                = "vnet-test"
  location            = "westeurope"
  resource_group_name = "rg-test"
  subnet_ids = {
    workload = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/workload"
  }
  tags = {}
}

run "deploys_route_and_local_association" {
  command = plan
  variables {
    route_tables = {
      udr-workload = {
        enabled                       = true
        disable_bgp_route_propagation = true
        subnet_keys                   = ["workload"]
        routes                        = [{ name = "default", address_prefix = "0.0.0.0/0", next_hop_type = "VirtualAppliance", next_hop_in_ip_address = "10.30.0.4" }]
      }
      udr-disabled = { enabled = false, subnet_keys = ["workload"], routes = [] }
    }
  }
  assert {
    condition = (length(azurerm_route_table.this) == 1 &&
      !azurerm_route_table.this["udr-workload"].bgp_route_propagation_enabled &&
      one(azurerm_route_table.this["udr-workload"].route).next_hop_in_ip_address == "10.30.0.4" &&
    length(azurerm_subnet_route_table_association.this) == 1)
    error_message = "Only enabled UDRs are deployed with the configured next hop and BGP behavior."
  }
}

run "rejects_duplicate_subnet_binding" {
  command = plan
  variables {
    route_tables = {
      udr-first  = { enabled = true, subnet_keys = ["workload"], routes = [] }
      udr-second = { enabled = true, subnet_keys = ["workload"], routes = [] }
    }
  }
  expect_failures = [terraform_data.validate]
}
