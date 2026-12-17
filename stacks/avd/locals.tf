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
    for name in sort(concat(["env.yaml"], tolist(fileset(local.environment_dir, "services/shared-images/**/*.yaml")), tolist(fileset(local.environment_dir, "avd/**/*.yaml")))) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    avd = merge(merge([for fragment in local.fragments : try(fragment.avd, {})]...), {
      for kind in ["hostpools", "appgroups", "workspaces"] : kind => merge(
        merge([for fragment in local.fragments : try(fragment.avd[kind], {})]...),
        {
          for region in distinct(flatten([
            for fragment in local.fragments : try([
              for key, value in try(fragment.avd[kind], {}) : key if can(keys(value))
            ], [])
            ])) : region => {
            for key in distinct(flatten([
              for fragment in local.fragments : try(keys(fragment.avd[kind][region]), [])
              ])) : key => merge([
              for fragment in local.fragments : try(fragment.avd[kind][region][key], {})
            ]...)
          }
        }
      )
    })
    compute_gallery   = merge([for fragment in local.fragments : try(fragment.compute_gallery, {})]...)
    image_definitions = merge([for fragment in local.fragments : try(fragment.image_definitions, {})]...)
  })
  instances = flatten([
    for kind in ["hostpools", "appgroups", "workspaces"] : [
      for region in try(local.config.avd[kind], null) == null ? [] : keys(local.config.avd[kind]) : [
        for name in local.config.avd[kind][region] == null ? [] : keys(local.config.avd[kind][region]) : {
          key      = "${region}.${name}"
          kind     = kind
          region   = region
          name     = name
          settings = local.config.avd[kind][region][name]
        }
      ]
    ]
  ])
  hostpools  = { for i in local.instances : i.key => i if i.kind == "hostpools" && coalesce(try(i.settings.enabled, null), false) == true }
  appgroups  = { for i in local.instances : i.key => i if i.kind == "appgroups" && coalesce(try(i.settings.enabled, null), false) == true }
  workspaces = { for i in local.instances : i.key => i if i.kind == "workspaces" && coalesce(try(i.settings.enabled, null), false) == true }
  regions    = toset([for i in local.instances : i.region if coalesce(try(i.settings.enabled, null), false) == true])
  hostpool_refs = {
    for key, group in local.appgroups : key => try(strcontains(group.settings.hostpool_ref, ".") ? group.settings.hostpool_ref : "${group.region}.${group.settings.hostpool_ref}", "")
  }
  appgroup_refs = {
    for key, workspace in local.workspaces : key => {
      for ref in try(workspace.settings.appgroup_refs, []) : ref => strcontains(ref, ".") ? ref : "${workspace.region}.${ref}"
    }
  }
}

