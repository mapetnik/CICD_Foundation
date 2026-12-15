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
    stacks = merge(merge([for fragment in local.fragments : try(fragment.stacks, {})]...), {
      security = merge([for fragment in local.fragments : try(fragment.stacks.security, {})]...)
    })
  })
  is_enabled = try(local.config.stacks.security.enabled, true)
}

data "azuread_group" "break_glass" {
  count            = local.is_enabled ? 1 : 0
  display_name     = local.config.stacks.security.break_glass_group_display_name
  security_enabled = true
}

module "conditional_access" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/security/conditional-access"

  break_glass_group_object_ids    = try([data.azuread_group.break_glass[0].object_id], [])
  policy_state                    = try(local.config.stacks.security.policy_state, "enabledForReportingButNotEnforced")
  included_applications           = try(local.config.stacks.security.included_applications, ["All"])
  included_users                  = try(local.config.stacks.security.included_users, ["All"])
  included_groups                 = try(local.config.stacks.security.included_groups, [])
  policies                        = try(local.config.stacks.security.policies, {})
  enable_require_mfa              = try(local.config.stacks.security.enable_require_mfa, true)
  enable_require_compliant_device = try(local.config.stacks.security.enable_require_compliant_device, true)
}
