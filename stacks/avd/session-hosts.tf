locals {
  hybrid_identity = try(yamldecode(var.resolved_tenant_json != null ? var.resolved_tenant_json : file("${path.module}/../../scopes/tenant/identity/identity.yaml")).stacks.identity.identity.hybrid_identity, {})
  session_host_counts = {
    for key, pool in local.hostpools : key => try(pool.settings.session_hosts.enabled, true) ? try(pool.settings.session_hosts.count, 0) : 0
  }
  session_host_refs = {
    for key, pool in local.hostpools : key => try(pool.settings.session_hosts.subnet_ref, null)
    if local.session_host_counts[key] > 0 && try(pool.settings.session_hosts.subnet_ref, null) != null
  }
  endpoint_refs = {
    for key, pool in local.fslogix_pools : key => try(pool.settings.fslogix.private_endpoint_subnet_ref, "")
  }
  subnet_refs = {
    for key, ref in merge(
      { for k, ref in local.session_host_refs : "host/${k}" => { ref = ref, region = local.hostpools[k].region } },
      { for k, ref in local.endpoint_refs : "files/${k}" => { ref = ref, region = local.hostpools[k].region } }
      ,
      merge([
        for key, pool in local.fslogix_pools : {
          for ref in try(pool.settings.fslogix.allowed_subnet_refs, []) : "allow/${key}/${ref}" => {
            ref    = ref
            region = pool.region
          }
        }
      ]...)
      ) : key => split(".", startswith(ref.ref, "hubs.") || startswith(ref.ref, "spokes.") ?
      "${split(".", ref.ref)[0]}.${ref.region}.${join(".", slice(split(".", ref.ref), 1, length(split(".", ref.ref))))}" :
      length(split(".", ref.ref)) == 4 ? join(".", [split(".", ref.ref)[1], split(".", ref.ref)[0], split(".", ref.ref)[2], split(".", ref.ref)[3]]) :
      length(split(".", ref.ref)) == 2 ? "spokes.${ref.region}.${ref.ref}" :
    "spokes.${ref.ref}")
  }
  subnet_ids = {
    for key, ref in local.subnet_refs : key => try(
      data.terraform_remote_state.network[0].outputs.networks[join(".", slice(ref, 0, 3))].subnet_ids[ref[3]],
      data.terraform_remote_state.network[0].outputs.networks["${ref[0]}/${ref[1]}/${ref[2]}"].subnet_ids[ref[3]],
      null
    )
  }

  hostpool_settings = {
    for key, pool in local.hostpools : key => merge(try(local.config.avd.defaults, {}), pool.settings, {
      session_hosts = merge(try(pool.settings.session_hosts, {}), {
        count     = local.session_host_counts[key]
        subnet_id = try(local.subnet_ids["host/${key}"], pool.settings.session_hosts.subnet_id, null)
        login_group_ids = toset(flatten([
          for group_key, group in local.appgroups : concat(
            try(group.settings.assigned_group_ids, []),
            [for name in try(group.settings.assigned_group_names, []) : data.azuread_group.avd[name].object_id]
          )
          if local.hostpool_refs[group_key] == key
        ]))
        }, try(pool.settings.session_hosts.join_type, "entra_id") == "hybrid_ad" && local.session_host_counts[key] > 0 ? {
        active_directory = {
          domain_name = try(local.hybrid_identity.ad_domain_name, null)
          user        = try(local.hybrid_identity.domain_join_user, null)
          ou_path     = try(local.hybrid_identity.default_ou_path, null)
          secret_uri  = try(local.hybrid_identity.domain_join_secret_uri, null)
          vault_id    = try(local.hybrid_identity.domain_join_vault_id, null)
        }
      } : {})
      image_source = contains(keys(local.image_sources), key) ? merge(local.image_sources[key], {
        id = try(
          azurerm_shared_image_version.published[local.gallery_sources[key].publication_key].id,
          data.azurerm_shared_image_version.selected[key].id,
          local.image_sources[key].id,
          null
        )
      }) : null
    })
  }
}

