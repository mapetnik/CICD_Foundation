# 00-tenant-identity-sec
#
# Zero Trust identity baseline: Conditional Access policies requiring MFA
# and compliant devices for all cloud app access. See
# docs/architecture-guide.md for the design rationale, and
# modules/sec-conditional-access/README.md for the break-glass safety requirement.
locals {
  environment_dir = "${path.module}/../../environments/${var.environment}"
  fragments = concat([
    for name in sort(concat(["00-tenant-global.yaml"], tolist(fileset(local.environment_dir, "00-identity-security/**/*.yaml")))) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null
  ], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    stacks = {
      tenant_identity_sec = merge([for fragment in local.fragments : try(fragment.stacks.tenant_identity_sec, {})]...)
    }
  })
  is_enabled      = try(local.config.stacks.tenant_identity_sec.enabled, true)
  hybrid_identity = try(local.config.stacks.tenant_identity_sec.identity.hybrid_identity, {})
}

resource "terraform_data" "hybrid_identity_contract" {
  count = try(local.hybrid_identity.enabled, false) ? 1 : 0
  lifecycle {
    precondition {
      condition = try(
        contains(["entra_connect_sync", "cloud_sync"], local.hybrid_identity.mode) &&
        can(regex("^[a-zA-Z0-9-]+(\\.[a-zA-Z0-9-]+)+$", local.hybrid_identity.ad_domain_name)) &&
        startswith(local.hybrid_identity.default_ou_path, "OU=") &&
        can(regex("^https://[a-zA-Z0-9-]+[.]vault[.]azure[.]net/secrets/[a-zA-Z0-9-]+/[a-fA-F0-9]{32}$", local.hybrid_identity.domain_join_secret_uri)), false
      )
      error_message = "Hybrid identity requires an explicit synchronization mode, AD domain, OU and versioned Key Vault reference."
    }
  }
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
