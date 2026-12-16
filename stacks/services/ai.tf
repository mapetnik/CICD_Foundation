locals {
  ai_defaults = local.settings.ai
  ai_instances = merge(
    {
      for key, instance in try(local.settings.ai.instances, {}) : key => merge(local.ai_defaults, instance, {
        kind = try(instance.kind, "combined")
      })
    },
    length(try(local.settings.ai.instances, {})) == 0 ? {
      default = merge(local.ai_defaults, { kind = "combined" })
    } : {}
  )
  enabled_ai_instances = {
    for key, instance in local.ai_instances : key => instance
    if local.enabled && try(instance.enabled, false)
  }
  ai_search_enabled = {
    for key, instance in local.enabled_ai_instances :
    key => instance.kind == "search" || (instance.kind == "combined" && try(instance.search_enabled, true))
  }
  ai_regions = {
    for key, instance in local.enabled_ai_instances :
    key => coalesce(try(instance.location, null), strcontains(key, "/") ? lookup(
      { for region, code in local.tenant.naming_standards.subnet_region_short_codes : code => region },
      split("/", key)[0],
      local.location
    ) : local.location)
  }
  ai_subnet_references = {
    for key, instance in local.enabled_ai_instances : key => {
      openai = try(instance.openai_private_endpoint_subnet_ref, instance.private_endpoint_subnet_ref, null)
      search = try(instance.search_private_endpoint_subnet_ref, instance.private_endpoint_subnet_ref, null)
    }
  }
  ai_networks = try(merge(
    try(data.terraform_remote_state.runner_network[0].outputs.external_runner_spokes, {}),
    data.terraform_remote_state.runner_network[0].outputs.networks
  ), {})
  ai_network_parts = {
    for key, refs in local.ai_subnet_references : key => {
      for service, ref in refs : service => ref == null ? [] : split(".", ref)
    }
  }
  ai_network = {
    for key, refs in local.ai_subnet_references : key => {
      for service, ref in refs : service => try(
        local.ai_networks["${length(local.ai_network_parts[key][service]) == 2 ? "spokes" : local.ai_network_parts[key][service][0]}.${length(local.ai_network_parts[key][service]) == 2 ? local.ai_regions[key] : local.ai_network_parts[key][service][1]}.${length(local.ai_network_parts[key][service]) == 2 ? local.ai_network_parts[key][service][0] : local.ai_network_parts[key][service][2]}"],
        null
      )
    }
  }
  ai_subnets = {
    for key, refs in local.ai_subnet_references : key => {
      for service, ref in refs : service =>
      ref != null ?
      try(local.ai_network[key][service].subnet_ids[element(local.ai_network_parts[key][service], length(local.ai_network_parts[key][service]) - 1)], null) :
      try(local.enabled_ai_instances[key]["${service}_private_endpoint_subnet_id"], null)
    }
  }
  ai_virtual_networks = {
    for key, refs in local.ai_subnet_references : key => {
      for service, ref in refs : service =>
      ref != null ? try(local.ai_network[key][service].virtual_network_id, null) :
      try(local.enabled_ai_instances[key].virtual_network_id, null)
    }
  }
  ai_dns = try(data.terraform_remote_state.runner_network[0].outputs.central_private_dns_zone_ids, {})
  ai_central_dns = {
    for key, instance in local.enabled_ai_instances : key => {
      openai = instance.kind == "search" ? null : try(local.ai_dns["privatelink.openai.azure.com"], null)
      search = instance.kind == "openai" ? null : try(local.ai_dns["privatelink.search.windows.net"], null)
    }
  }
}

resource "terraform_data" "ai_guard" {
  for_each = local.enabled_ai_instances
  lifecycle {
    precondition {
      condition = alltrue([
        for service, ref in local.ai_subnet_references[each.key] :
        ref == null || contains([2, 3, 4], length(split(".", ref)))
      ])
      error_message = "Each AI subnet reference must use a supported two-, three-, or four-part network reference."
    }
    precondition {
      condition = contains(["openai", "search", "combined"], each.value.kind) && (
        each.value.kind == "search" ||
        (local.ai_subnets[each.key].openai != null && local.ai_virtual_networks[each.key].openai != null)
        ) && (
        !local.ai_search_enabled[each.key] ||
        (local.ai_subnets[each.key].search != null && local.ai_virtual_networks[each.key].search != null)
      )
      error_message = "Each enabled AI instance needs a valid kind and private endpoint subnet/VNet for every service it creates."
    }
    precondition {
      condition = !try(each.value.require_central_private_dns, false) || (
        (each.value.kind == "search" || local.ai_central_dns[each.key].openai != null) &&
        (!local.ai_search_enabled[each.key] || local.ai_central_dns[each.key].search != null)
      )
      error_message = "Apply Network central DNS zones before enabling the AI instance."
    }
    precondition {
      condition = alltrue([
        for field in ["public_network_access_enabled", "local_auth_enabled"] :
        try(each.value[field], false) == false
        ]) && (!local.ai_search_enabled[each.key] || alltrue([
          for field in ["search_public_network_access_enabled", "search_local_auth_enabled"] :
          try(each.value[field], false) == false
      ]))
      error_message = "Enterprise AI requires private network access and Microsoft Entra authentication."
    }
    precondition {
      condition = try(each.value.rbac_assignments.role, "Cognitive Services OpenAI User") == "Cognitive Services OpenAI User" && alltrue([
        for principal in try(each.value.rbac_assignments.principal_ids, []) :
        can(regex("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", principal))
      ])
      error_message = "Specify Entra object IDs for the Cognitive Services OpenAI User role."
    }
    precondition {
      condition     = !local.ai_search_enabled[each.key] || contains(["basic", "standard", "standard2", "standard3", "storage_optimized_l1", "storage_optimized_l2"], try(each.value.search_sku, "basic"))
      error_message = "Select a Search tier supporting private endpoints."
    }
    precondition {
      condition     = !local.ai_search_enabled[each.key] || !try(each.value.search_diagnostics_enabled, false) || local.logging
      error_message = "Azure AI Search diagnostics require Platform Ops logging."
    }
  }
}
