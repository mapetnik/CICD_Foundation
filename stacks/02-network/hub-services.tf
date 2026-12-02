locals {
  hub_firewalls = { for key, hub in local.hubs : key => hub if try(hub.settings.firewall.enabled, false) }
  hub_nvas      = { for key, hub in local.hubs : key => hub if try(hub.settings.nva.enabled, false) }
  hub_vpns      = { for key, hub in local.hubs : key => hub if try(hub.settings.vpn_gateway.enabled, false) }
  hub_nat = {
    for key, hub in local.hubs : "hubs.${key}" => {
      network     = key
      kind        = "hubs"
      settings    = hub.settings.nat_gateway
      subnet_keys = try(hub.settings.nat_gateway.subnet_keys, [])
      region      = hub.region
    } if try(hub.settings.nat_gateway.enabled, false) && length(try(hub.settings.nat_gateway.subnet_keys, [])) > 0
  }
  spoke_nat = {
    for key, spoke in local.peered_spokes : "spokes.${key}" => {
      network     = key
      kind        = "spokes"
      settings    = local.hubs[local.spoke_hubs[key]].settings.nat_gateway
      subnet_keys = try(spoke.settings.egress_subnet_keys, keys(spoke.settings.subnets))
      region      = spoke.region
    } if try(spoke.settings.egress_mode, "none") == "nat_gateway" && try(local.hubs[local.spoke_hubs[key]].settings.nat_gateway.enabled, false)
  }
  spoke_appliances = {
    for key, spoke in local.peered_spokes : key => spoke
    if contains(["azure_firewall", "nva"], try(spoke.settings.egress_mode, "none"))
  }
  spoke_appliance_subnets = {
    for item in flatten([
      for key, spoke in local.spoke_appliances : [
        for subnet in try(spoke.settings.egress_subnet_keys, keys(spoke.settings.subnets)) :
        { key = key, subnet = subnet }
      ]
    ]) : "${item.key}/${item.subnet}" => item
  }
}

module "hub_firewall" {
  source               = "../../modules/02-network/network/firewall"
  for_each             = local.hub_firewalls
  name                 = module.hubs[each.key].virtual_network_name
  virtual_network_name = module.hubs[each.key].virtual_network_name
  resource_group_name  = module.hubs[each.key].resource_group_name
  location             = each.value.region
  subnet_ids           = module.hubs[each.key].subnet_ids
  tags                 = local.tags
  egress = {
    mode = "azure_firewall"
    azure_firewall = {
      subnet_cidr            = each.value.settings.firewall.subnet_prefix
      sku_tier               = each.value.settings.firewall.sku_tier
      management_subnet_cidr = try(each.value.settings.firewall.management_subnet_prefix, null)
      egress_fqdn_allowlist  = each.value.settings.firewall.egress_fqdn_allowlist
      tls_inspection = try(each.value.settings.firewall.tls_inspection.enabled, false) ? {
        identity_id           = each.value.settings.firewall.tls_inspection.identity_id
        certificate_secret_id = each.value.settings.firewall.tls_inspection.key_vault_certificate_secret_id
      } : null
    }
  }
}

module "hub_nva" {
  source               = "../../modules/02-network/network/firewall"
  for_each             = local.hub_nvas
  name                 = "${module.hubs[each.key].virtual_network_name}-edge"
  virtual_network_name = module.hubs[each.key].virtual_network_name
  resource_group_name  = module.hubs[each.key].resource_group_name
  location             = each.value.region
  subnet_ids           = module.hubs[each.key].subnet_ids
  tags                 = local.tags
  egress = {
    mode = "nva"
    nva = merge(each.value.settings.nva, {
      subnet_cidr     = each.value.settings.nva.subnet_prefix
      use_managed_nsg = try(local.security_groups[each.value.region][each.value.settings.nva.nsg_ref].enabled, false)
      managed_nsg_id  = try(module.network_security[each.value.region].security_group_ids["${each.value.region}.${each.value.settings.nva.nsg_ref}"], null)
      image           = try(each.value.settings.nva.marketplace_image, null)
      ha              = each.value.settings.nva.ha_enabled ? { probe_port = each.value.settings.nva.health_probe_port } : null
    })
  }
}

module "selected_nat" {
  source               = "../../modules/02-network/network/nat-gateway"
  for_each             = merge(local.hub_nat, local.spoke_nat)
  name                 = each.value.kind == "hubs" ? module.hubs[each.value.network].virtual_network_name : module.spokes[each.value.network].virtual_network_name
  virtual_network_name = each.value.kind == "hubs" ? module.hubs[each.value.network].virtual_network_name : module.spokes[each.value.network].virtual_network_name
  resource_group_name  = azurerm_resource_group.network[each.value.region].name
  location             = each.value.region
  subnet_ids           = each.value.kind == "hubs" ? module.hubs[each.value.network].subnet_ids : module.spokes[each.value.network].subnet_ids
  tags                 = local.tags
  egress = {
    mode                 = "nat_gateway"
    subnet_names         = each.value.subnet_keys
    public_ip_count      = each.value.settings.public_ip_count
    idle_timeout_minutes = each.value.settings.idle_timeout_minutes
  }
}

module "hub_vpn" {
  source               = "../../modules/02-network/network/vpn-gateway"
  for_each             = local.hub_vpns
  name                 = module.hubs[each.key].virtual_network_name
  virtual_network_name = module.hubs[each.key].virtual_network_name
  resource_group_name  = module.hubs[each.key].resource_group_name
  location             = each.value.region
  tags                 = local.tags
  config               = each.value.settings.vpn_gateway
}

resource "azurerm_route_table" "spoke_appliance" {
  for_each            = local.spoke_appliances
  name                = "${module.spokes[each.key].virtual_network_name}-egress"
  location            = each.value.region
  resource_group_name = module.spokes[each.key].resource_group_name
  tags                = local.tags
  route {
    name                   = "default-via-hub-appliance"
    address_prefix         = "0.0.0.0/0"
    next_hop_type          = "VirtualAppliance"
    next_hop_in_ip_address = each.value.settings.egress_mode == "azure_firewall" ? try(module.hub_firewall[local.spoke_hubs[each.key]].egress_next_hop_ip, null) : try(module.hub_nva[local.spoke_hubs[each.key]].egress_next_hop_ip, null)
  }
}

resource "azurerm_subnet_route_table_association" "spoke_appliance" {
  for_each       = local.spoke_appliance_subnets
  subnet_id      = module.spokes[each.value.key].subnet_ids[each.value.subnet]
  route_table_id = azurerm_route_table.spoke_appliance[each.value.key].id
}

output "hub_services" {
  value = {
    for key in keys(local.hubs) : key => {
      firewall_id       = try(module.hub_firewall[key].firewall_id, null)
      firewall_next_hop = try(module.hub_firewall[key].egress_next_hop_ip, null)
      nva_id            = try(module.hub_nva[key].nva_id, null)
      nva_next_hop      = try(module.hub_nva[key].egress_next_hop_ip, null)
      vpn_gateway_id    = try(module.hub_vpn[key].gateway_id, null)
    }
  }
}
