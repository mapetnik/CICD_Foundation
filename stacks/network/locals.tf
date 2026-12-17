locals {
  tenant              = yamldecode(var.resolved_tenant_json != null ? var.resolved_tenant_json : file("${path.module}/../../scopes/global.yaml")).tenant
  naming              = local.tenant.naming_standards
  region_codes        = local.naming.region_short_codes
  prefixes            = { for key, prefix in local.naming.prefixes : key => replace(lower(prefix), "/[^a-z0-9]/", "") }
  company             = replace(lower(try(local.config.global.company_code, local.tenant.company_code)), "/[^a-z0-9]/", "")
  tags                = merge(local.tenant.global_tags, try(local.config.global.tags, {}))
  active_region_codes = [for region in local.regions : lookup(local.region_codes, region, "")]
  region_codes_valid = length(distinct(local.active_region_codes)) == length(local.active_region_codes) && alltrue([
    for code in local.active_region_codes : can(regex("^[a-z][a-z0-9]{1,5}$", code))
  ])

  environment_dir = "${path.module}/../../scopes/${yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].configuration_scope}"
  fragments = concat([
    for name in sort(concat(["env.yaml"], tolist(fileset(local.environment_dir, "network/**/*.yaml")))) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    network = merge(merge([for fragment in local.fragments : try(fragment.network, {})]...), {
      for kind in ["hubs", "spokes"] : kind => {
        for region in distinct(flatten([
          for fragment in local.fragments : try(keys(fragment.network[kind]), [])
          ])) : region => {
          for name in distinct(flatten([
            for fragment in local.fragments : try(keys(fragment.network[kind][region]), [])
            ])) : name => merge([
            for fragment in local.fragments : try(fragment.network[kind][region][name], {})
          ]...)
        }
      }
      }, {
      for kind in ["security_groups", "route_tables"] : kind => {
        for region in distinct(flatten([
          for fragment in local.fragments : try(keys(fragment.network[kind]), [])
          ])) : region => merge([
          for fragment in local.fragments : try(fragment.network[kind][region], {})
        ]...)
      }
    })
  })
  networks = flatten([
    for kind in ["hubs", "spokes"] : [
      for region in try(local.config.network[kind], null) == null ? [] : keys(local.config.network[kind]) : [
        for name in local.config.network[kind][region] == null ? [] : keys(local.config.network[kind][region]) : {
          key    = "${region}.${name}"
          kind   = kind
          region = region
          name   = name
          settings = merge(local.config.network[kind][region][name],
            try(local.config.network[kind][region][name].azure_firewall, null) == null ? {} : {
              firewall = local.config.network[kind][region][name].azure_firewall
            }
          )
        }
      ]
    ]
  ])
  hubs            = { for item in local.networks : item.key => item if item.kind == "hubs" && coalesce(try(item.settings.enabled, null), false) == true }
  spokes          = { for item in local.networks : item.key => item if item.kind == "spokes" && coalesce(try(item.settings.enabled, null), false) == true }
  active_networks = concat(values(local.hubs), values(local.spokes))
  regions         = setunion(toset([for item in local.active_networks : item.region]), local.nsg_regions)
  locked_regions  = toset([for item in local.active_networks : item.region if try(item.settings.delete_lock, false) == true])
  spoke_hubs = {
    for key, item in local.spokes :
    key => try(strcontains(item.settings.hub_ref, ".") ? item.settings.hub_ref : "${try(item.settings.hub_region, item.region)}.${item.settings.hub_ref}", null)
    if try(item.settings.hub_ref, null) != null
  }
  peered_spokes = { for key, ref in local.spoke_hubs : key => local.spokes[key] if contains(keys(local.hubs), ref) }
  routed_spokes = {
    for key, item in local.peered_spokes : key => item
    if !try(item.settings.enable_firewall, false) && anytrue([
      for subnet in values(item.settings.subnets) : coalesce(try(subnet.route_via_firewall, null), try(item.settings.route_via_firewall, null), false)
    ])
  }
  routed_subnets = {
    for item in flatten([
      for key, spoke in local.routed_spokes : [
        for name, subnet in spoke.settings.subnets : {
          key       = "${key}/${name}"
          spoke_key = key
          name      = name
        } if coalesce(try(subnet.route_via_firewall, null), try(spoke.settings.route_via_firewall, null), false)
      ]
    ]) : item.key => item
  }
}

