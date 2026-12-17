# Endpoint configuration managed through the native Microsoft Graph provider.
locals {
  # Single Source of Truth - see
  # docs/architecture-guide.md
  graph_api_version = yamldecode(file("${path.module}/../../scopes/global.yaml")).tenant.technical.graph_api.device_management
  environment_dir   = "${path.module}/../../scopes/${var.environment}"
  fragments = concat([
    for name in sort(concat(["env.yaml"], tolist(fileset(local.environment_dir, "endpoint/**/*.yaml")))) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for config_path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(config_path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    stacks = {
      endpoint = merge(merge([for fragment in local.fragments : try(fragment.stacks.endpoint, {})]...), {
        template_instances = merge([
          for fragment in local.fragments : try(fragment.stacks.endpoint.template_instances, {})
        ]...)
        host_configuration = merge(merge([
          for fragment in local.fragments : try(fragment.stacks.endpoint.host_configuration, {})
          ]...), {
          profiles = merge([
            for fragment in local.fragments : try(fragment.stacks.endpoint.host_configuration.profiles, {})
          ]...)
        })
      })
    }
  })
  is_enabled           = try(local.config.stacks.endpoint.enabled, true)
  template_assignments = try(local.config.stacks.endpoint.template_assignments, {})
  template_instances   = try(local.config.stacks.endpoint.template_instances, {})
  endpoint_group_names = local.is_enabled ? toset(flatten(concat(
    [for key, assignment in local.template_assignments : concat(
      try(assignment.assignment_group_names, []),
      try(assignment.exclusion_group_names, [])
    ) if contains(local.config.stacks.endpoint.enabled_templates, key) || contains(keys(local.template_instances), key)],
    [for profile in values(try(local.config.stacks.endpoint.host_configuration.profiles, {})) : concat(
      try(profile.assignment_group_names, []),
      try(profile.exclusion_group_names, [])
    ) if try(local.config.stacks.endpoint.host_configuration.enabled, false) && try(profile.enabled, false)]
  ))) : toset([])
}

data "azuread_group" "endpoint" {
  for_each = local.endpoint_group_names

  display_name     = each.key
  security_enabled = true
}

module "intune" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/endpoint/intune-policies"

  graph_api_version             = local.graph_api_version
  feature_updates_deferral_days = local.config.stacks.endpoint.w365_update_ring_deferral_days
  enabled_templates             = local.config.stacks.endpoint.enabled_templates
  template_instances            = local.template_instances
  assignments = {
    for key, assignment in local.template_assignments : key => {
      assignment_group_ids = distinct(concat(
        try(assignment.assignment_group_ids, []),
        [for name in try(assignment.assignment_group_names, []) : data.azuread_group.endpoint[name].object_id]
      ))
      exclusion_group_ids = distinct(concat(
        try(assignment.exclusion_group_ids, []),
        [for name in try(assignment.exclusion_group_names, []) : data.azuread_group.endpoint[name].object_id]
      ))
    }
  }
}


