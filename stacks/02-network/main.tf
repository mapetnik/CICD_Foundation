terraform {
  required_version = ">= 1.6.0"
  backend "azurerm" {
    use_oidc         = true
    use_azuread_auth = true
    key              = "greenfield/network.tfstate"
  }
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.15"
    }
  }
}

variable "config_path" {
  type    = string
  default = null
}

variable "environment" {
  type = string
  validation {
    condition     = try(yamldecode(file("${path.module}/../../environments/registry.yml")).environments[var.environment].enabled, false) == true
    error_message = "environment must be enabled in the environment registry."
  }
}

provider "azurerm" {
  use_oidc                        = true
  subscription_id                 = local.config.global.subscription_id
  tenant_id                       = local.config.global.tenant_id
  resource_provider_registrations = "none"
  features {}
}

resource "terraform_data" "validate" {
  lifecycle {
    precondition {
      condition = alltrue([
        for item in local.networks : !(
          (try(item.settings.firewall.enabled, false) || try(item.settings.enable_firewall, false) ||
          try(item.settings.egress.mode, "") == "azure_firewall") &&
          (try(item.settings.nva.enabled, false) || try(item.settings.egress.mode, "") == "nva")
        )
      ])
      error_message = "Azure Firewall and NVA cannot be enabled in the same hub."
    }
    precondition {
      condition = alltrue(flatten([
        for item in local.networks : [
          for name, subnet in local.subnet_policies["${item.kind}.${item.key}"] :
          (subnet.nsg_ref == null ? true : can(local.security_groups[item.region][subnet.nsg_ref])) &&
          (subnet.route_table_ref == null ? true : can(local.vnet_route_tables["${item.kind}.${item.key}"][subnet.route_table_ref]))
        ]
      ]))
      error_message = "A subnet has a dangling NSG or route table reference."
    }
    precondition {
      condition = alltrue([
        for item in local.networks : try(item.settings.nva.nsg_ref, null) == null ||
        can(local.security_groups[item.region][item.settings.nva.nsg_ref])
      ])
      error_message = "An NVA subnet has a dangling NSG reference."
    }
    precondition {
      condition = alltrue(flatten([
        for item in local.networks : [
          for name, subnet in merge(local.subnet_policies["${item.kind}.${item.key}"], {
            for name, service in { GatewaySubnet = "vpn_gateway", AzureFirewallSubnet = "firewall" } : name => {
              nsg_ref                            = try(item.settings[service].nsg_ref, null)
              route_table_ref                    = try(item.settings[service].route_table_ref, null)
            } if can(item.settings[service])
          }) : subnet.nsg_ref == null && subnet.route_table_ref == null
          if contains(["GatewaySubnet", "AzureFirewallSubnet"], name)
        ]
        ])) && alltrue(flatten([
        for item in local.networks : [
          for name, subnet in local.subnet_policies["${item.kind}.${item.key}"] : subnet.nsg_ref == null && subnet.route_table_ref == null
          if contains(["GatewaySubnet", "AzureFirewallSubnet"], name)
        ]
        ])) && alltrue(flatten([
        for tables in values(local.vnet_route_tables) : [
          for table in values(tables) : length(setintersection(toset(table.subnet_keys), toset(["GatewaySubnet", "AzureFirewallSubnet"]))) == 0
        ]
      ]))
      error_message = "GatewaySubnet and AzureFirewallSubnet cannot declare NSG or route table references."
    }
    precondition {
      condition = alltrue(flatten([
        for item in local.networks : [
          for ref, table in local.vnet_route_tables["${item.kind}.${item.key}"] :
          !anytrue([for route in table.routes : route.address_prefix == "0.0.0.0/0"])
          if contains(table.subnet_keys, "AzureBastionSubnet") || try(item.settings.subnets.AzureBastionSubnet.route_table_ref == ref, false)
        ]
      ]))
      error_message = "AzureBastionSubnet cannot use a route table containing an IPv4 default route."
    }
    precondition {
      condition = alltrue([for item in local.active_networks : alltrue(flatten([
        for table in values(local.vnet_route_tables["${item.kind}.${item.key}"]) : [
          for subnet in table.subnet_keys :
          !coalesce(try(item.settings.subnets[subnet].route_via_firewall, null), try(item.settings.route_via_firewall, null), false) &&
          !(contains(["azure_firewall", "nva"], try(item.settings.egress.mode, "")) && contains(try(item.settings.egress.subnet_names, []), subnet)) &&
          !(contains(["azure_firewall", "nva"], try(item.settings.egress_mode, "")) && contains(try(item.settings.egress_subnet_keys, keys(item.settings.subnets)), subnet))
        ] if table.enabled
      ]))])
      error_message = "A declarative route table cannot share a subnet with an appliance or legacy route table."
    }
    precondition {
      condition = alltrue([for key, spoke in local.spokes : try(spoke.settings.egress_mode, "none") == "none" ? true : (
        try(spoke.settings.egress, null) == null && !try(spoke.settings.enable_firewall, false) &&
        !anytrue([for subnet in values(spoke.settings.subnets) : coalesce(try(subnet.route_via_firewall, null), try(spoke.settings.route_via_firewall, null), false)]) &&
        contains(["nat_gateway", "azure_firewall", "nva"], spoke.settings.egress_mode) &&
        try(local.hubs[local.spoke_hubs[key]].settings[spoke.settings.egress_mode == "azure_firewall" ? "firewall" : spoke.settings.egress_mode].enabled, false) &&
        alltrue([for subnet in try(spoke.settings.egress_subnet_keys, keys(spoke.settings.subnets)) : contains(keys(spoke.settings.subnets), subnet)])
      )])
      error_message = "Spoke egress requires the selected service on an enabled hub and unambiguous local subnet associations."
    }
    precondition {
      condition     = alltrue([for key, spoke in local.spokes : !try(spoke.settings.use_remote_gateways, false) || contains(keys(local.hub_vpns), try(local.spoke_hubs[key], ""))])
      error_message = "Remote gateway transit requires an enabled hub VPN gateway."
    }
    precondition {
      condition = alltrue([for key, hub in local.hubs : !(contains(keys(local.hub_firewalls), key) &&
      (try(hub.settings.enable_firewall, false) || try(hub.settings.egress.mode, "") == "azure_firewall"))])
      error_message = "Choose one Azure Firewall definition per hub."
    }
    precondition {
      condition     = try(local.config.network, null) == null || can(keys(local.config.network))
      error_message = "network must be a mapping."
    }
    precondition {
      condition     = alltrue([for ref in values(local.spoke_hubs) : contains(keys(local.hubs), ref)])
      error_message = "Each spoke hub_ref must point to an enabled hub."
    }
    precondition {
      condition     = local.region_codes_valid
      error_message = "Every enabled region needs a unique 2-6 character lowercase alphanumeric short code in tenant/00-global.yaml."
    }
    precondition {
      condition = alltrue([
        for item in local.active_networks :
        !anytrue([for subnet in values(item.settings.subnets) : coalesce(try(subnet.route_via_firewall, null), try(item.settings.route_via_firewall, null), false)]) ||
        try(item.settings.enable_firewall, false) ||
        try(local.hubs[local.spoke_hubs[item.key]].settings.enable_firewall, false) ||
        contains(["azure_firewall", "nva"], try(local.hubs[local.spoke_hubs[item.key]].settings.egress.mode, ""))
      ])
      error_message = "Routed subnets require a local firewall or an enabled referenced hub appliance."
    }
    precondition {
      condition = alltrue([for item in local.networks : try(item.settings.egress, null) == null || (
        !try(item.settings.enable_firewall, false) &&
        alltrue([for key in try(item.settings.egress.subnet_names, []) : contains(keys(item.settings.subnets), key) &&
        !coalesce(try(item.settings.subnets[key].route_via_firewall, null), try(item.settings.route_via_firewall, null), false)])
      )])
      error_message = "An explicit egress mode cannot coexist with legacy local firewall deployment or a second route on a selected subnet."
    }
    precondition {
      condition     = try(local.config.global.environment, var.environment) == var.environment
      error_message = "The selected YAML environment does not match var.environment."
    }
    precondition {
      condition = alltrue([
        for item in local.networks :
        contains(["true", "false"], jsonencode(try(item.settings.enabled, null))) &&
        can(regex("^[a-z][a-z0-9]*$", item.region)) &&
        can(regex("^[a-z][a-z0-9]*(-[a-z0-9]+)*$", item.name))
      ])
      error_message = "Every network needs a boolean enabled flag, a lowercase region, and a lowercase instance slug."
    }
  }
}

resource "azurerm_resource_group" "network" {
  for_each = local.regions
  name     = "${local.prefixes.resource_group}-${local.company}-network-${var.environment}-${lookup(local.region_codes, each.key, "invalid")}-001"
  location = each.key
  tags     = local.tags
}

resource "azurerm_management_lock" "network" {
  for_each   = local.locked_regions
  name       = "protect-network-${lookup(local.region_codes, each.key, "invalid")}"
  scope      = azurerm_resource_group.network[each.key].id
  lock_level = "CanNotDelete"
}

module "hubs" {
  source   = "../../modules/02-network/network"
  for_each = local.hubs

  region              = each.value.region
  instance            = each.value.name
  name_segment        = try(each.value.settings.name_segment, local.prefixes[each.value.kind == "hubs" ? "hub" : "spoke"])
  kind                = each.value.kind
  environment         = var.environment
  company             = local.company
  region_code         = lookup(local.region_codes, each.value.region, "invalid")
  resource_group_name = azurerm_resource_group.network[each.value.region].name
  strict_topology     = var.config_path == null
  bastion             = try(each.value.settings.bastion, { enabled = false })
  egress              = try(each.value.settings.egress, null)
  route_tables        = local.vnet_route_tables["${each.value.kind}.${each.key}"]
  security_group_ids = {
    for name, subnet in each.value.settings.subnets : name => module.network_security[each.value.region].security_group_ids["${each.value.region}.${subnet.nsg_ref}"]
    if try(local.security_groups[each.value.region][subnet.nsg_ref].enabled, false)
  }
  config = merge(each.value.settings, {
    dns_servers = try(each.value.settings.dns_servers, local.config.network.defaults.dns_servers, [])
    subnets = {
      for name, subnet in each.value.settings.subnets : name => merge(subnet, {
        route_via_firewall                = coalesce(try(subnet.route_via_firewall, null), try(each.value.settings.route_via_firewall, null), false)
        use_managed_nsg                   = try(local.security_groups[each.value.region][subnet.nsg_ref].enabled, false)
        private_endpoint_network_policies = try(subnet.nsg_ref == "nsg-endpoints" && local.security_groups[each.value.region][subnet.nsg_ref].enabled, false) ? "NetworkSecurityGroupEnabled" : "Disabled"
      })
    }
  })
  depends_on = [terraform_data.validate]
  tags       = merge(local.tags, try(each.value.settings.tags, {}))
}

module "spokes" {
  source   = "../../modules/02-network/network"
  for_each = local.spokes

  region              = each.value.region
  instance            = each.value.name
  name_segment        = try(each.value.settings.name_segment, local.prefixes[each.value.kind == "hubs" ? "hub" : "spoke"])
  kind                = each.value.kind
  environment         = var.environment
  company             = local.company
  region_code         = lookup(local.region_codes, each.value.region, "invalid")
  resource_group_name = azurerm_resource_group.network[each.value.region].name
  strict_topology     = var.config_path == null
  bastion             = try(each.value.settings.bastion, { enabled = false })
  egress              = try(each.value.settings.egress, null)
  route_tables        = local.vnet_route_tables["${each.value.kind}.${each.key}"]
  security_group_ids = {
    for name, subnet in each.value.settings.subnets : name => module.network_security[each.value.region].security_group_ids["${each.value.region}.${subnet.nsg_ref}"]
    if try(local.security_groups[each.value.region][subnet.nsg_ref].enabled, false)
  }
  config = merge(each.value.settings, {
    dns_servers = try(each.value.settings.dns_servers, local.config.network.defaults.dns_servers, [])
    subnets = {
      for name, subnet in each.value.settings.subnets : name => merge(subnet, {
        route_via_firewall                = coalesce(try(subnet.route_via_firewall, null), try(each.value.settings.route_via_firewall, null), false)
        use_managed_nsg                   = try(local.security_groups[each.value.region][subnet.nsg_ref].enabled, false)
        private_endpoint_network_policies = try(subnet.nsg_ref == "nsg-endpoints" && local.security_groups[each.value.region][subnet.nsg_ref].enabled, false) ? "NetworkSecurityGroupEnabled" : "Disabled"
      })
    }
  })
  depends_on = [terraform_data.validate]
  tags       = merge(local.tags, try(each.value.settings.tags, {}))
}

resource "azurerm_virtual_network_peering" "spoke_to_hub" {
  for_each = local.peered_spokes

  name                         = "peer-to-hub"
  resource_group_name          = module.spokes[each.key].resource_group_name
  virtual_network_name         = module.spokes[each.key].virtual_network_name
  remote_virtual_network_id    = module.hubs[local.spoke_hubs[each.key]].virtual_network_id
  allow_virtual_network_access = true
  allow_forwarded_traffic      = try(local.config.network.defaults.allow_forwarded_traffic, true)
  use_remote_gateways          = try(each.value.settings.use_remote_gateways, false)
  depends_on                   = [module.hub_vpn]
}

resource "azurerm_virtual_network_peering" "hub_to_spoke" {
  for_each = local.peered_spokes

  name                         = "peer-${each.value.region}-${each.value.name}"
  resource_group_name          = module.hubs[local.spoke_hubs[each.key]].resource_group_name
  virtual_network_name         = module.hubs[local.spoke_hubs[each.key]].virtual_network_name
  remote_virtual_network_id    = module.spokes[each.key].virtual_network_id
  allow_virtual_network_access = true
  allow_forwarded_traffic      = try(local.config.network.defaults.allow_forwarded_traffic, true)
  allow_gateway_transit        = try(each.value.settings.use_remote_gateways, false)
  depends_on                   = [module.hub_vpn]
}

resource "azurerm_route_table" "spoke_firewall" {
  for_each            = local.routed_spokes
  name                = "rt-${local.company}-${var.environment}-${lookup(local.region_codes, each.value.region, "invalid")}-${each.value.name}"
  resource_group_name = module.spokes[each.key].resource_group_name
  location            = each.value.region
  tags                = merge(local.tags, try(each.value.settings.tags, {}))

  route {
    name                   = "default-via-hub-firewall"
    address_prefix         = "0.0.0.0/0"
    next_hop_type          = "VirtualAppliance"
    next_hop_in_ip_address = module.hubs[local.spoke_hubs[each.key]].egress_next_hop_ip
  }
}

resource "azurerm_subnet_route_table_association" "spoke_firewall" {
  for_each       = local.routed_subnets
  subnet_id      = module.spokes[each.value.spoke_key].subnet_ids[each.value.name]
  route_table_id = azurerm_route_table.spoke_firewall[each.value.spoke_key].id
}

output "networks" {
  value = {
    for key, network in merge(
      { for key, hub in module.hubs : "hubs.${key}" => hub },
      { for key, spoke in module.spokes : "spokes.${key}" => spoke }
      ) : key => {
      virtual_network_id = network.virtual_network_id
      subnet_ids         = network.subnet_ids
      egress_next_hop_ip = network.egress_next_hop_ip
      firewall_id        = network.firewall_id
      nva_id             = network.nva_id
    }
  }
}
