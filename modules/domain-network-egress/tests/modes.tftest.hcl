mock_provider "azurerm" {}

variables {
  name                 = "vnet-test"
  location             = "westeurope"
  resource_group_name  = "rg-test"
  virtual_network_name = "vnet-test"
  subnet_ids = {
    workload = "/subscriptions/${jsondecode(file("../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/workload"
  }
  tags = {}
}

run "none_allocates_no_egress" {
  command = plan
  variables {
    egress = { mode = "none", nva = { subnet_name = "reserved", subnet_cidr = "10.10.2.192/27" } }
  }
  assert {
    condition     = output.egress_next_hop_ip == null && output.firewall_id == null && output.nva_id == null && length(azurerm_nat_gateway.egress) == 0
    error_message = "None must have null next hop and appliance IDs."
  }
}

run "nat_uses_prefix_and_selected_subnet" {
  command = plan
  variables {
    egress = { mode = "nat_gateway", subnet_names = ["workload"], prefix_length = 29 }
  }
  assert {
    condition     = azurerm_public_ip_prefix.nat[0].prefix_length == 29 && length(azurerm_nat_gateway_public_ip_prefix_association.egress) == 1 && length(azurerm_subnet_nat_gateway_association.workload) == 1 && length(azurerm_route_table.egress) == 0
    error_message = "NAT must use the selected subnet, a Public IP Prefix, and no appliance UDR."
  }
}

run "firewall_builds_policy_and_default_route" {
  command = plan
  variables {
    egress = {
      mode         = "azure_firewall"
      subnet_names = ["workload"]
      azure_firewall = {
        subnet_cidr = "10.10.2.192/26"
        egress_fqdn_allowlist = {
          github = { source_cidrs = ["10.10.2.160/27"], fqdns = ["api.github.com"] }
        }
      }
    }
  }
  assert {
    condition = (azurerm_firewall_policy.egress[0].sku == "Standard" &&
      toset(one(one(azurerm_firewall_policy_rule_collection_group.egress[0].application_rule_collection).rule).destination_fqdns) == toset(["api.github.com"]) &&
    one(azurerm_route_table.egress[0].route).next_hop_type == "VirtualAppliance")
    error_message = "Azure Firewall must build the declared policy, rules, and appliance route."
  }
}

run "nva_ha_has_forwarding_and_internal_lb" {
  command = plan
  variables {
    egress = {
      mode         = "nva"
      subnet_names = ["workload"]
      nva = {
        vendor           = "fortigate"
        subnet_name      = "appliance"
        subnet_cidr      = "10.10.2.192/27"
        vm_size          = "Standard_D2s_v5"
        admin_username   = "appliance"
        ssh_public_key   = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJemm1rngcanplDMwLBEzAeDpv2H2nOliUwKFpu0ayWC"
        source_cidrs     = ["10.10.2.160/27"]
        image            = { publisher = "fortinet", offer = "fortinet_fortigate-vm_v5", sku = "fortinet_fg-vm", version = "7.4.0" }
        marketplace_plan = { publisher = "fortinet", product = "fortinet_fortigate-vm_v5", name = "fortinet_fg-vm" }
        ha               = { probe_port = 8008 }
      }
    }
  }
  assert {
    condition = (length(azurerm_linux_virtual_machine.nva) == 2 &&
      alltrue([for nic in azurerm_network_interface.nva : nic.ip_forwarding_enabled]) &&
      azurerm_lb_rule.nva[0].protocol == "All" &&
      one(azurerm_route_table.egress[0].route).next_hop_in_ip_address == "10.10.2.198" &&
    length(azurerm_subnet_nat_gateway_association.nva) == 1)
    error_message = "HA NVA must route to the internal frontend and use IP-forwarding backend NICs."
  }
}

run "nat_uses_individual_public_ips_and_idle_timeout" {
  command = plan
  variables {
    egress = { mode = "nat_gateway", subnet_names = ["workload"], public_ip_count = 2, idle_timeout_minutes = 10 }
  }
  assert {
    condition = (length(azurerm_public_ip.nat) == 2 && length(azurerm_nat_gateway_public_ip_association.egress) == 2 &&
    length(azurerm_public_ip_prefix.nat) == 0 && azurerm_nat_gateway.egress[0].idle_timeout_in_minutes == 10)
    error_message = "The NAT service attaches individual public IPs and applies its idle timeout."
  }
}

run "small_firewall_subnet_is_rejected" {
  command = plan
  variables {
    egress = {
      mode = "azure_firewall"
      azure_firewall = {
        subnet_cidr           = "10.10.2.192/27"
        egress_fqdn_allowlist = { github = { source_cidrs = ["10.10.2.160/27"], fqdns = ["api.github.com"] } }
      }
    }
  }
  expect_failures = [var.egress]
}
