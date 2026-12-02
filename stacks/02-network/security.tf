locals {
  security_groups = try(local.config.network.security_groups, {})
  regional_routes = try(local.config.network.route_tables, {})
  nsg_regions = toset([
    for region, groups in local.security_groups : region if anytrue([for group in groups : group.enabled])
  ])
  subnet_policies = {
    for item in local.networks : "${item.kind}.${item.key}" => {
      for name, subnet in try(item.settings.subnets, {}) : name => {
        nsg_ref         = try(subnet.nsg_ref, null)
        route_table_ref = try(subnet.route_table_ref, null)
      }
    }
  }
  vnet_route_tables = {
    for item in local.networks : "${item.kind}.${item.key}" => {
      for ref, table in merge(try(local.regional_routes[item.region], {}), try(item.settings.route_tables, {})) : ref => merge(table, {
        subnet_keys = distinct(concat(try(table.subnet_keys, []), [
          for name, subnet in local.subnet_policies["${item.kind}.${item.key}"] : name if subnet.route_table_ref == ref
        ]))
        }) if can(item.settings.route_tables[ref]) || anytrue([
        for subnet in values(local.subnet_policies["${item.kind}.${item.key}"]) : subnet.route_table_ref == ref
      ])
    }
  }
}

module "network_security" {
  source              = "../../modules/02-network/network/network-security-group"
  for_each            = local.nsg_regions
  location            = each.key
  resource_group_name = azurerm_resource_group.network[each.key].name
  tags                = local.tags
  groups = {
    for name, group in local.security_groups[each.key] : "${each.key}.${name}" => {
      name = "${name}-${local.company}-${var.environment}-${local.region_codes[each.key]}"
      rules = {
        for key, rule in group.rules : key => merge(rule, {
          source_tag        = try(tostring(rule.source), null)
          source_cidrs      = try(tolist(rule.source), null)
          destination_tag   = try(tostring(rule.destination), null)
          destination_cidrs = try(tolist(rule.destination), null)
        })
      }
    } if group.enabled
  }
  depends_on = [terraform_data.validate]
}

output "network_security_group_ids" {
  value = merge({}, [for region in values(module.network_security) : region.security_group_ids]...)
}
