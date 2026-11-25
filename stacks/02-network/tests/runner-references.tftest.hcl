mock_provider "azurerm" {
  alias = "central_dns"
}

mock_provider "azurerm" {}

run "derives_all_zone_ids_from_explicit_subscription_references" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/runner-network-topology.yaml"
  }
  assert {
    condition = alltrue([
      for name, dns in {
        local  = "/subscriptions/11111111-1111-1111-1111-111111111111/resourceGroups/rg-dns"
        shared = "/subscriptions/22222222-2222-2222-2222-222222222222/resourceGroups/rg-shared-dns"
        } : output.private_dns_zones[name] == {
        blob  = "${dns}/providers/Microsoft.Network/privateDnsZones/privatelink.blob.core.windows.net"
        queue = "${dns}/providers/Microsoft.Network/privateDnsZones/privatelink.queue.core.windows.net"
        table = "${dns}/providers/Microsoft.Network/privateDnsZones/privatelink.table.core.windows.net"
        sites = "${dns}/providers/Microsoft.Network/privateDnsZones/privatelink.azurewebsites.net"
      }
    ])
    error_message = "All DNS IDs must use the explicitly selected subscription and canonical zone names."
  }
  assert {
    condition     = startswith(output.external_runner_spokes["spokes.westeurope.workload"].subnet_ids.runner, "/subscriptions/11111111-1111-1111-1111-111111111111/")
    error_message = "An external workload subnet stays in the VMSS subscription."
  }
}

run "links_existing_central_zones_without_auto_registration" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/central-private-dns.yaml"
  }
  assert {
    condition = (
      length(azurerm_private_dns_zone_virtual_network_link.central) == 5 &&
      alltrue([for link in azurerm_private_dns_zone_virtual_network_link.central :
        !link.registration_enabled && link.resource_group_name == "rg-central-dns"
      ]) &&
      endswith(output.private_dns_zones.central.queue, "/privateDnsZones/privatelink.queue.core.windows.net")
    )
    error_message = "Central DNS records must use existing zones and links without DNS auto-registration."
  }
}
