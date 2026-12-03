# Link the already-owned central zones to the networks managed by this root.
locals {
  central_dns              = try(local.config.network.central_private_dns, {})
  central_dns_enabled      = try(local.central_dns.enabled, false)
  central_dns_subscription = try(local.network_subscriptions[try(local.central_dns.subscription_ref, "platform")], null)
  central_dns_names        = toset(concat(try(local.config.network.private_dns_zone_catalog, []), try(local.central_dns.additional_zone_names, [])))
  central_dns_zone_ids = {
    for zone in local.central_dns_names : zone =>
    "/subscriptions/${local.central_dns_subscription}/resourceGroups/${local.central_dns.resource_group_name}/providers/Microsoft.Network/privateDnsZones/${zone}"
    if local.central_dns_enabled
  }
  central_dns_vnets = merge(
    { for key, entry in local.external_runner_spokes : key => entry.virtual_network_id },
    { for key, hub in module.hubs : "hubs.${key}" => hub.virtual_network_id },
    { for key, spoke in module.spokes : "spokes.${key}" => spoke.virtual_network_id }
  )
  central_dns_links = {
    for pair in setproduct(keys(local.central_dns_vnets), keys(local.central_dns_zone_ids)) :
    "${pair[0]}/${pair[1]}" => { vnet = pair[0], zone = pair[1] }
  }
}

provider "azurerm" {
  alias                           = "central_dns"
  use_oidc                        = true
  subscription_id                 = local.central_dns_enabled ? local.central_dns_subscription : local.config.global.subscription_id
  tenant_id                       = local.config.global.tenant_id
  resource_provider_registrations = "none"
  features {}
}

resource "azurerm_private_dns_zone_virtual_network_link" "central" {
  provider              = azurerm.central_dns
  for_each              = local.central_dns_links
  name                  = replace(each.value.vnet, ".", "-")
  resource_group_name   = local.central_dns.resource_group_name
  private_dns_zone_name = each.value.zone
  virtual_network_id    = local.central_dns_vnets[each.value.vnet]
  registration_enabled  = false
  tags                  = local.tags

  lifecycle {
    precondition {
      condition     = !strcontains(local.central_dns.resource_group_name, "__")
      error_message = "Set the resource group that owns the central Private Link zones."
    }
  }
}

output "central_private_dns_zone_ids" {
  value      = local.central_dns_zone_ids
  depends_on = [azurerm_private_dns_zone_virtual_network_link.central]
}
