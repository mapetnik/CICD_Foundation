mock_provider "azurerm" {
  alias = "central_dns"
}

mock_provider "azurerm" {}

run "template_has_no_appliance_or_vpn" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition = (length(module.selected_nat) == 0 && length(module.hub_firewall) == 0 &&
      length(module.hub_nva) == 0 && length(module.hub_vpn) == 0 && length(azurerm_route_table.spoke_appliance) == 0 &&
    length(module.virtual_machines) == 0)
    error_message = "The template must allocate no egress service or VPN."
  }
}

run "hub_services_and_spoke_routes_are_wired" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/network-hub-services.yaml"
  }
  assert {
    condition = (toset(keys(module.selected_nat)) == toset(["hubs.westeurope.hub-1", "spokes.westeurope.nat"]) &&
      length(module.hub_firewall) == 1 && length(module.hub_nva) == 1 && length(module.hub_vpn) == 1 &&
      toset(keys(azurerm_route_table.spoke_appliance)) == toset(["westeurope.firewall", "westeurope.nva"]) &&
      alltrue([for table in azurerm_route_table.spoke_appliance : one(table.route).next_hop_type == "VirtualAppliance"]) &&
    length(azurerm_subnet_route_table_association.spoke_appliance) == 2)
    error_message = "The hub supplies separate NAT profiles and appliance next hops to the selected spokes."
  }
}
