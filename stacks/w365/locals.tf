locals {
  hybrid_identity     = try(yamldecode(var.resolved_tenant_json != null ? var.resolved_tenant_json : file("${path.module}/../../scopes/tenant/identity/identity.yaml")).stacks.identity.identity.hybrid_identity, {})
  tenant              = yamldecode(var.resolved_tenant_json != null ? var.resolved_tenant_json : file("${path.module}/../../scopes/global.yaml")).tenant
  naming              = local.tenant.naming_standards
  region_codes        = local.naming.region_short_codes
  prefixes            = { for key, prefix in local.naming.prefixes : key => replace(lower(prefix), "/[^a-z0-9]/", "") }
  company             = replace(lower(try(local.config.global.company_code, local.tenant.company_code)), "/[^a-z0-9]/", "")
  tags                = merge(local.tenant.global_tags, try(local.config.global.tags, {}))
  active_region_codes = [for region in toset([for p in values(local.active_policies) : p.region]) : lookup(local.region_codes, region, "")]
  region_codes_valid = length(distinct(local.active_region_codes)) == length(local.active_region_codes) && alltrue([
    for code in local.active_region_codes : can(regex("^[a-z][a-z0-9]{1,5}$", code))
  ])

  environment_dir = "${path.module}/../../scopes/${yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].configuration_scope}"
  fragments = concat([
    for name in sort(concat(["env.yaml"], tolist(fileset(local.environment_dir, "w365/**/*.yaml")))) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    w365 = merge(merge([for fragment in local.fragments : try(fragment.w365, {})]...), {
      for kind in ["provisioning_policies", "user_settings_policies"] : kind => merge(
        merge([for fragment in local.fragments : try(fragment.w365[kind], {})]...),
        {
          for region in distinct(flatten([
            for fragment in local.fragments : try([
              for key, value in try(fragment.w365[kind], {}) : key if can(keys(value))
            ], [])
            ])) : region => {
            for key in distinct(flatten([
              for fragment in local.fragments : try(keys(fragment.w365[kind][region]), [])
              ])) : key => merge([
              for fragment in local.fragments : try(fragment.w365[kind][region][key], {})
            ]...)
          }
        }
      ) if anytrue([for fragment in local.fragments : can(fragment.w365[kind])])
    })
  })
  policy_config = try(local.config.w365.provisioning_policies, local.config.w365)
  policies = flatten([
    for region in try(keys(local.policy_config), []) : [
      for name in local.policy_config[region] == null ? [] : keys(local.policy_config[region]) : {
        key      = "${region}.${name}"
        region   = region
        name     = name
        settings = local.policy_config[region][name]
      }
    ]
  ])
  active_policies = {
    for policy in local.policies : policy.key => policy if coalesce(try(policy.settings.enabled, null), false) == true
  }
  active_storage = {
    for key, policy in local.active_policies : key => policy
    if try(policy.settings.storage.enabled, false) == true
  }
  storage_regions = toset([for policy in values(local.active_storage) : policy.region])
}

