# endpoint
#
# Pushes JSON-defined Intune configuration (compliance policy, update
# ring, security baseline, and the Windows 365 provisioning policy) to
# Microsoft Graph via modules/endpoint/ep-intune-policies (az rest, following the
# same pattern as the Windows 365 Azure Network Connection in
# modules/w365/mw-w365).
#
# NOTE: these are creates, not idempotent upserts - re-running `apply`
# after a manual change in the Intune portal, or after changing a
# template's content, will create a *new* object rather than updating the
# existing one. Review the `terraform plan` output and the Intune portal
# carefully before applying changes to an existing template.
locals {
  # Single Source of Truth - see
  # docs/architecture-guide.md
  # and stacks/platform-connectivity/main.tf for the same pattern
  # applied to Azure resources.
  environment_dir = "${path.module}/../../scopes/${var.environment}"
  fragments = concat([
    for name in sort(concat(["env.yaml"], tolist(fileset(local.environment_dir, "endpoint/**/*.yaml")))) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for config_path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(config_path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    stacks = {
      endpoint = merge(merge([for fragment in local.fragments : try(fragment.stacks.endpoint, {})]...), {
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
  is_enabled = try(local.config.stacks.endpoint.enabled, true)
}

module "intune" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/endpoint/intune-policies"

  graph_api_version             = yamldecode(file("${path.module}/../../scopes/global.yaml")).tenant.technical.graph_api.device_management
  feature_updates_deferral_days = local.config.stacks.endpoint.w365_update_ring_deferral_days
  enabled_templates             = local.config.stacks.endpoint.enabled_templates
}


