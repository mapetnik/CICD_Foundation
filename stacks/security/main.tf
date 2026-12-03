# Zero Trust Conditional Access policy baseline.
locals {
  scope_dir = "${path.module}/../../scopes"
  fragments = concat([
    for name in sort(concat(
      ["global.yaml", "tenant/env.yaml"],
      formatlist("tenant/security/%s", fileset("${local.scope_dir}/tenant/security", "**/*.yaml"))
    )) :
    yamldecode(file("${local.scope_dir}/${name}")) if var.resolved_scope_json == null
  ], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    security = merge([for fragment in local.fragments : try(fragment.security, {})]...)
  })
  is_enabled = try(local.config.security.enabled, true)
}

data "azuread_group" "break_glass" {
  display_name     = local.config.security.break_glass_group_display_name
  security_enabled = true
}

module "conditional_access" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/security/conditional-access"

  break_glass_group_object_ids    = [data.azuread_group.break_glass.object_id]
  policy_state                    = local.config.security.policy_state
  included_applications           = local.config.security.included_applications
  enable_require_mfa              = local.config.security.enable_require_mfa
  enable_require_compliant_device = local.config.security.enable_require_compliant_device
}
