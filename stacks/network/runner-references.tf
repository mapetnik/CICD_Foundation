locals {
  connectivity = try(local.config.network.connectivity, {})
  dns_suffixes = {
    blob  = "privatelink.blob.core.windows.net"
    queue = "privatelink.queue.core.windows.net"
    table = "privatelink.table.core.windows.net"
    sites = "privatelink.azurewebsites.net"
  }
  network_subscriptions = {
    platform     = local.config.global.subscription_id
    connectivity = try(local.connectivity.subscription_id, null)
  }
  external_runner_spokes = {
    for ref, spoke in try(local.config.network.external_runner_spokes, {}) : ref => {
      virtual_network_id = "/subscriptions/${local.network_subscriptions.platform}/resourceGroups/${spoke.resource_group_name}/providers/Microsoft.Network/virtualNetworks/${spoke.name}"
      subnet_ids = {
        for subnet in spoke.subnets : subnet =>
        "/subscriptions/${local.network_subscriptions.platform}/resourceGroups/${spoke.resource_group_name}/providers/Microsoft.Network/virtualNetworks/${spoke.name}/subnets/${subnet}"
      }
    }
  }
}

output "external_runner_spokes" {
  value = local.external_runner_spokes
}

output "private_dns_zones" {
  value = {
    for key, profile in try(local.config.network.private_dns_zones, {}) : key => {
      for service, zone in local.dns_suffixes : service =>
      "/subscriptions/${local.network_subscriptions[profile.subscription_ref]}/resourceGroups/${profile.resource_group_name}/providers/Microsoft.Network/privateDnsZones/${zone}"
    }
  }
  precondition {
    condition = alltrue([
      for profile in values(try(local.config.network.private_dns_zones, {})) :
      try(
        can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", local.network_subscriptions[profile.subscription_ref])) &&
        trim(local.network_subscriptions[profile.subscription_ref], "0-") != "", false
      )
    ])
    error_message = "Each DNS profile must reference a configured, nonzero Platform Ops or Connectivity subscription ID."
  }
}
