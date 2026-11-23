# 00-tenant-identity-sec
#
# Zero Trust identity baseline: Conditional Access policies requiring MFA
# and compliant devices for all cloud app access. See
# docs/architecture-guide.md for the design rationale, and
# modules/sec-conditional-access/README.md for the break-glass safety requirement.
locals {
  environment_dir = "${path.module}/../../environments/${var.environment}"
  fragments = [
    for name in sort(tolist(fileset(local.environment_dir, "*.yaml"))) :
    yamldecode(file("${local.environment_dir}/${name}"))
  ]
  config = merge(merge(local.fragments...), {
    stacks = merge([for fragment in local.fragments : try(fragment.stacks, {})]...)
  })
  is_enabled = try(local.config.stacks.tenant_identity_sec.enabled, true)
}

data "azuread_group" "break_glass" {
  display_name     = local.config.stacks.tenant_identity_sec.break_glass_group_display_name
  security_enabled = true
}

module "conditional_access" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/sec-conditional-access"

  break_glass_group_object_ids    = [data.azuread_group.break_glass.object_id]
  policy_state                    = local.config.stacks.tenant_identity_sec.policy_state
  included_applications           = local.config.stacks.tenant_identity_sec.included_applications
  enable_require_mfa              = local.config.stacks.tenant_identity_sec.enable_require_mfa
  enable_require_compliant_device = local.config.stacks.tenant_identity_sec.enable_require_compliant_device
}
