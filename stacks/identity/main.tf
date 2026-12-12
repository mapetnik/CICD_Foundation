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
