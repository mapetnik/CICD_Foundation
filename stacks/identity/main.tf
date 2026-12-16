# Tenant identity contract. Resource deployment remains owned by dedicated
# tenant workflows; this root validates and records hybrid identity intent.
locals {
  scope_dir = "${path.module}/../../scopes"
  fragments = concat([
    for name in sort(concat(
      ["global.yaml", "tenant/env.yaml"],
      formatlist("tenant/identity/%s", fileset("${local.scope_dir}/tenant/identity", "**/*.yaml"))
    )) :
    yamldecode(file("${local.scope_dir}/${name}")) if var.resolved_scope_json == null
  ], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    stacks = merge(merge([for fragment in local.fragments : try(fragment.stacks, {})]...), {
      identity = merge([for fragment in local.fragments : try(fragment.stacks.identity, {})]...)
    })
  })
  hybrid_identity = try(local.config.stacks.identity.identity.hybrid_identity, {})
  managed_groups  = try(local.config.stacks.identity.managed_groups, {})
  managed_group_members = merge([
    for group_key, group in local.managed_groups : {
      for member_key, member_id in merge(
        { for member_id in toset(try(group.member_ids, [])) : "id:${member_id}" => member_id },
        { for ref in toset(try(group.member_group_refs, [])) : "group:${ref}" => ref }
      ) :
      "${group_key}/${member_key}" => {
        group_key = group_key
        member_id = member_id
        group_ref = startswith(member_key, "group:")
      }
    } if try(group.enabled, true)
  ]...)
}

resource "terraform_data" "hybrid_identity_contract" {
  lifecycle {
    precondition {
      condition = try(local.hybrid_identity.enabled == false, false) ? true : try(
        (local.hybrid_identity.enabled == true && contains(["entra_connect_sync", "cloud_sync"], local.hybrid_identity.mode) &&
          can(regex("^[a-zA-Z0-9-]+(\\.[a-zA-Z0-9-]+)+$", local.hybrid_identity.ad_domain_name)) &&
          can(regex("^(OU|CN)=.*[,]DC=", local.hybrid_identity.default_ou_path)) &&
          can(regex("^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$", local.hybrid_identity.domain_join_user)) &&
          can(regex("^/subscriptions/[a-fA-F0-9-]+/resourceGroups/[^/]+/providers/Microsoft[.]KeyVault/vaults/[^/]+$", local.hybrid_identity.domain_join_vault_id)) &&
          can(regex(format("^https://%s[.]vault[.]azure[.]net/secrets/[a-zA-Z0-9-]+/[a-fA-F0-9]{32}$", element(split("/", local.hybrid_identity.domain_join_vault_id), 8)), local.hybrid_identity.domain_join_secret_uri)) &&
        local.hybrid_identity.kerberos_cloud_trust_enabled == true), false
      )
      error_message = "Hybrid identity requires an explicit synchronization mode, AD domain, OU, delegated user, matching versioned Key Vault reference, and Cloud Kerberos Trust."
    }
  }
}

resource "terraform_data" "managed_groups_validation" {
  count = length(local.managed_groups) > 0 ? 1 : 0

  lifecycle {
    precondition {
      condition = alltrue([
        for key, group in local.managed_groups :
        can(regex("^[A-Za-z0-9][A-Za-z0-9._ -]{0,255}$", try(group.display_name, key)))
      ])
      error_message = "Each managed group needs a non-empty display_name (or a valid stable key)."
    }
    precondition {
      condition     = length(setintersection(toset(keys(local.managed_groups)), toset(keys(try(local.config.stacks.identity.pim_for_groups.groups, {}))))) == 0
      error_message = "A managed group key cannot also declare a PIM group ID; reference the managed key directly."
    }
    precondition {
      condition = alltrue([
        for group in values(local.managed_groups) :
        alltrue([for name in keys(group) : contains(["enabled", "display_name", "description", "member_ids", "member_group_refs"], name)]) &&
        alltrue([for id in try(group.member_ids, []) : can(regex("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", id))])
      ])
      error_message = "Managed groups support stable member group references and valid member object IDs only."
    }
    precondition {
      condition = alltrue([
        for group_key, group in local.managed_groups : alltrue([
          for ref in try(group.member_group_refs, []) :
          contains(keys(local.managed_groups), ref) &&
          ref != group_key &&
          (!try(group.enabled, true) || try(local.managed_groups[ref].enabled, true))
        ])
      ])
      error_message = "Managed group member references must name another enabled managed group."
    }
  }
}

resource "azuread_group" "managed" {
  for_each = {
    for key, group in local.managed_groups : key => group
    if try(group.enabled, true)
  }

  display_name            = try(each.value.display_name, each.key)
  description             = try(each.value.description, null)
  security_enabled        = true
  mail_enabled            = false
  prevent_duplicate_names = true
  depends_on              = [terraform_data.managed_groups_validation]
}

resource "azuread_group_member" "managed" {
  for_each = local.managed_group_members

  group_object_id  = azuread_group.managed[each.value.group_key].object_id
  member_object_id = each.value.group_ref ? azuread_group.managed[each.value.member_id].object_id : each.value.member_id
  depends_on       = [terraform_data.managed_groups_validation]
}

output "managed_group_ids" {
  value = { for key, group in azuread_group.managed : key => group.object_id }
}
