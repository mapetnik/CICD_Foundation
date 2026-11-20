# 00-tenant-identity-sec
#
# Zero Trust identity baseline: Conditional Access policies requiring MFA
# and compliant devices for all cloud app access. See
# docs/architecture-guide.md for the design rationale, and
# modules/sec-conditional-access/README.md for the break-glass safety requirement.
locals {
  config     = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))
  is_enabled = try(local.config.stacks.tenant_identity_sec.enabled, true)
}

data "azuread_group" "break_glass" {
  display_name     = var.break_glass_group_display_name
  security_enabled = true
}

module "conditional_access" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/sec-conditional-access"

  break_glass_group_object_ids    = [data.azuread_group.break_glass.object_id]
  policy_state                    = var.policy_state
  included_applications           = var.included_applications
  enable_require_mfa              = var.enable_require_mfa
  enable_require_compliant_device = var.enable_require_compliant_device
}
