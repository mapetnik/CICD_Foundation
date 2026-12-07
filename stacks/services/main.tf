terraform {
  required_version = ">= 1.9.0"
  backend "azurerm" {
    key              = "greenfield/services.tfstate"
    use_oidc         = true
    use_azuread_auth = true
  }
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

variable "environment" {
  type = string

  validation {
    condition     = try(yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].enabled, false) == true
    error_message = "environment must be enabled in the environment registry."
  }
}

variable "config_path" {
  type    = string
  default = null
}

locals {
  environment_dir = "${path.module}/../../scopes/${var.environment}"
  fragments = concat([
    for name in sort(concat(
      ["env.yaml"],
      tolist(fileset(local.environment_dir, "platform/**/*.yaml")),
      [for name in fileset(local.environment_dir, "services/**/*.yaml") : name if !startswith(name, "services/runners/")]
    )) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    global = merge([for fragment in local.fragments : try(fragment.global, {})]...)
    platform_ops = merge(merge([for fragment in local.fragments : try(fragment.platform_ops, {})]...), {
      ai = merge([for fragment in local.fragments : try(fragment.platform_ops.ai, {})]...)
      github_vmss_runners = merge({
        for name in fileset(local.environment_dir, "services/runners/*/*/runner.yaml") :
        join("/", slice(split("/", name), 2, 4)) => yamldecode(file("${local.environment_dir}/${name}")).platform_ops.github_vmss_runners if var.resolved_scope_json == null && var.config_path == null
      }, merge([for fragment in local.fragments : try(fragment.platform_ops.github_vmss_runners, {})]...))
    })
    compute_gallery   = merge([for fragment in local.fragments : try(fragment.compute_gallery, {})]...)
    image_definitions = merge([for fragment in local.fragments : try(fragment.image_definitions, {})]...)
    compute_vms = merge(merge([for fragment in local.fragments : try(fragment.compute_vms, {})]...), {
      for kind in ["domain_controllers", "management_hosts"] : kind =>
      merge([for fragment in local.fragments : try(fragment.compute_vms[kind], {})]...)
    })
  })
  tenant   = yamldecode(var.resolved_tenant_json != null ? var.resolved_tenant_json : file("${path.module}/../../scopes/global.yaml")).tenant
  settings = local.config.platform_ops
  enabled  = local.settings.enabled
  location = local.config.global.location
  company  = replace(lower(local.config.global.company_code), "/[^a-z0-9]/", "")
  suffix   = "${local.company}-${var.environment}-${lookup(local.tenant.naming_standards.region_short_codes, local.location, "invalid")}"
  tags     = merge(local.tenant.global_tags, local.config.global.tags)
  logging  = try(data.terraform_remote_state.platform[0].outputs.log_analytics_workspace_id != null, false)
  ai       = local.enabled && try(local.settings.ai.enabled, false)
}

provider "azurerm" {
  features {}
  use_oidc                        = true
  tenant_id                       = local.config.global.tenant_id
  subscription_id                 = local.config.global.subscription_id
  resource_provider_registrations = "none"
}

resource "terraform_data" "validate" {
  count = local.enabled ? 1 : 0
  lifecycle {
    precondition {
      condition     = contains(keys(local.tenant.naming_standards.region_short_codes), local.location)
      error_message = "The platform operations location must have a tenant region short code."
    }
    precondition {
      condition     = !local.ai || (local.ai_openai_subnet_id != null && local.ai_openai_vnet_id != null && local.ai_search_subnet_id != null && local.ai_search_vnet_id != null)
      error_message = "AI requires existing private endpoint subnet and virtual network IDs for each service."
    }
  }
}

resource "azurerm_resource_group" "platform" {
  count      = local.logging || local.ai ? 1 : 0
  name       = "${local.tenant.naming_standards.prefixes.resource_group}-${local.suffix}-services"
  location   = local.location
  tags       = local.tags
  depends_on = [terraform_data.validate]
}

module "ai" {
  count  = local.ai ? 1 : 0
  source = "../../modules/services/ai-foundry"

  name_prefix                       = "ai-${local.suffix}"
  resource_group_name               = azurerm_resource_group.platform[0].name
  location                          = local.location
  openai_sku_name                   = try(local.settings.ai.openai_sku_name, "S0")
  search_sku                        = try(local.settings.ai.search_sku, "basic")
  openai_private_endpoint_subnet_id = local.ai_openai_subnet_id
  search_private_endpoint_subnet_id = local.ai_search_subnet_id
  openai_virtual_network_id         = local.ai_openai_vnet_id
  search_virtual_network_id         = local.ai_search_vnet_id
  central_dns_zone_ids              = local.ai_central_dns
  custom_subdomain_name             = try(local.settings.ai.custom_subdomain_name, null)
  search_enabled                    = try(local.settings.ai.search_enabled, true)
  search_semantic_sku               = try(local.ai_settings.search_semantic_sku, null)
  search_index_reader_principal_ids = try(local.ai_settings.search_index_reader_principal_ids, [])
  search_diagnostics_enabled        = try(local.ai_settings.search_diagnostics_enabled, false)
  search_log_analytics_workspace_id = try(data.terraform_remote_state.platform[0].outputs.log_analytics_workspace_id, null)
  deployments                       = try(local.settings.ai.deployments, {})
  openai_user_principal_ids         = try(local.settings.ai.rbac_assignments.principal_ids, [])
  depends_on                        = [terraform_data.validate, terraform_data.ai_guard]
  tags                              = local.tags
}

data "terraform_remote_state" "platform" {
  count   = local.enabled || length(local.image_builders) > 0 ? 1 : 0
  backend = "azurerm"
  config = {
    resource_group_name  = local.config.global.state_backend.resource_group_name
    storage_account_name = local.config.global.state_backend.storage_account_name
    container_name       = local.config.global.state_backend.container_name
    key                  = "${yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].state_prefix}/platform-ops.tfstate"
    use_oidc             = true
    use_azuread_auth     = true
  }
}


