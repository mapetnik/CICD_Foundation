locals {
  connectivity = try(local.config.network.connectivity, {})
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

module "private_dns" {
  source        = "../../modules/02-network/network/private-dns"
  profiles      = try(local.config.network.private_dns_zones, {})
  subscriptions = local.network_subscriptions
  zone_catalog  = try(local.config.network.private_dns_zone_catalog, [])
}

output "private_dns_zone_catalog" {
  value = module.private_dns.zone_catalog
}

output "private_dns_zones" {
  value = merge(module.private_dns.zone_ids, local.central_dns_enabled ? {
    central = {
      for service, prefix in { blob = "blob.core.windows.net", queue = "queue.core.windows.net", table = "table.core.windows.net", sites = "azurewebsites.net" } :
      service => local.central_dns_zone_ids["privatelink.${prefix}"]
    }
  } : {})
}
