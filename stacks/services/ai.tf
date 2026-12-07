locals {
  ai_settings = try(local.settings.ai, {})
  # Endpoint placement belongs to the service instance configuration.  The
  # legacy common reference remains a compatible fallback for resolved input.
  ai_openai_subnet_reference   = try(local.ai_settings.openai_private_endpoint_subnet_ref, local.ai_settings.private_endpoint_subnet_ref, null)
  ai_search_subnet_reference   = try(local.ai_settings.search_private_endpoint_subnet_ref, local.ai_settings.private_endpoint_subnet_ref, null)
  ai_openai_uses_network_state = local.ai_openai_subnet_reference != null
  ai_search_uses_network_state = local.ai_search_subnet_reference != null
  ai_openai_parts              = split(".", coalesce(local.ai_openai_subnet_reference, "unset"))
  ai_search_parts              = split(".", coalesce(local.ai_search_subnet_reference, "unset"))
  ai_openai_network_key        = try("spokes.${local.location}.${local.ai_openai_parts[0]}", null)
  ai_search_network_key        = try("spokes.${local.location}.${local.ai_search_parts[0]}", null)
  ai_networks = try(merge(
    try(data.terraform_remote_state.runner_network[0].outputs.external_runner_spokes, {}),
    data.terraform_remote_state.runner_network[0].outputs.networks
  ), {})
  ai_openai_network   = try(local.ai_networks[local.ai_openai_network_key], null)
  ai_search_network   = try(local.ai_networks[local.ai_search_network_key], null)
  ai_openai_subnet_id = local.ai_openai_uses_network_state ? try(local.ai_openai_network.subnet_ids[local.ai_openai_parts[1]], null) : try(local.ai_settings.openai_private_endpoint_subnet_id, local.ai_settings.private_endpoint_subnet_id, null)
  ai_search_subnet_id = local.ai_search_uses_network_state ? try(local.ai_search_network.subnet_ids[local.ai_search_parts[1]], null) : try(local.ai_settings.search_private_endpoint_subnet_id, local.ai_settings.private_endpoint_subnet_id, null)
  ai_dns              = try(data.terraform_remote_state.runner_network[0].outputs.central_private_dns_zone_ids, {})
  ai_central_dns = contains(keys(local.ai_dns), "privatelink.openai.azure.com") ? {
    openai = local.ai_dns["privatelink.openai.azure.com"]
    search = try(local.ai_dns["privatelink.search.windows.net"], null)
  } : null
  ai_openai_vnet_id = local.ai_openai_uses_network_state ? try(local.ai_openai_network.virtual_network_id, null) : try(local.ai_settings.virtual_network_id, null)
  ai_search_vnet_id = local.ai_search_uses_network_state ? try(local.ai_search_network.virtual_network_id, null) : try(local.ai_settings.virtual_network_id, null)
}

resource "terraform_data" "ai_guard" {
  count = local.ai ? 1 : 0
  lifecycle {
    precondition {
      condition = (
        (!try(local.ai_settings.require_central_private_dns, false) || local.ai_central_dns != null) &&
        (local.ai_central_dns == null || !try(local.ai_settings.search_enabled, true) || try(local.ai_central_dns.search != null, false))
      )
      error_message = "Apply Network with its central OpenAI and enabled Search zones before deploying enterprise AI."
    }
    precondition {
      condition = alltrue([
        for field in ["public_network_access_enabled", "local_auth_enabled", "search_public_network_access_enabled", "search_local_auth_enabled"] :
        try(local.ai_settings[field], false) == false
      ])
      error_message = "Enterprise AI requires private network access and Microsoft Entra authentication."
    }
    precondition {
      condition     = (!local.ai_openai_uses_network_state || length(local.ai_openai_parts) == 2) && (!local.ai_search_uses_network_state || length(local.ai_search_parts) == 2)
      error_message = "Set each AI endpoint subnet reference to spoke.subnet in the primary region."
    }
    precondition {
      condition = try(local.ai_settings.rbac_assignments.role, "Cognitive Services OpenAI User") == "Cognitive Services OpenAI User" && alltrue([
        for principal in try(local.ai_settings.rbac_assignments.principal_ids, []) :
        can(regex("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", principal))
      ])
      error_message = "Specify Entra object IDs for the Cognitive Services OpenAI User role."
    }
    precondition {
      condition     = !try(local.ai_settings.search_enabled, true) || contains(["basic", "standard", "standard2", "standard3", "storage_optimized_l1", "storage_optimized_l2"], try(local.ai_settings.search_sku, "basic"))
      error_message = "Select a Search tier supporting private endpoints."
    }
    precondition {
      condition     = !try(local.ai_settings.search_enabled, true) || !try(local.ai_settings.search_diagnostics_enabled, false) || local.logging
      error_message = "Azure AI Search diagnostics require Platform Ops logging."
    }
  }
}

