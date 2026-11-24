mock_provider "azurerm" {}

variables {
  name                 = "hub-test"
  resource_group_name  = "rg-test"
  virtual_network_name = "vnet-test"
  location             = "westeurope"
  tags                 = {}
}

run "disabled_allocates_nothing" {
  command = plan
  variables {
    config = { enabled = false, type = "Vpn", vpn_type = "RouteBased", sku = "VpnGw1AZ", subnet_prefix = "10.40.4.0/27", active_active = false, enable_bgp = false }
  }
  assert {
    condition     = output.gateway_id == null && length(azurerm_public_ip.gateway) == 0 && length(azurerm_subnet.gateway) == 0
    error_message = "A disabled VPN gateway allocates no resources."
  }
}

run "active_active_creates_reserved_subnet_and_two_ips" {
  command = plan
  variables {
    config = { enabled = true, type = "Vpn", vpn_type = "RouteBased", sku = "VpnGw1AZ", subnet_prefix = "10.40.4.0/27", active_active = true, enable_bgp = true }
  }
  assert {
    condition = (azurerm_subnet.gateway[0].name == "GatewaySubnet" &&
      length(azurerm_public_ip.gateway) == 2 &&
      alltrue([for ip in azurerm_public_ip.gateway : ip.sku == "Standard"]) &&
    azurerm_virtual_network_gateway.vpn[0].bgp_enabled)
    error_message = "Active-active VPN requires two Standard public IPs and the selected BGP configuration."
  }
}

run "small_gateway_subnet_is_rejected" {
  command = plan
  variables {
    config = { enabled = true, type = "Vpn", vpn_type = "RouteBased", sku = "VpnGw1AZ", subnet_prefix = "10.40.4.0/28", active_active = false, enable_bgp = false }
  }
  expect_failures = [var.config]
}
