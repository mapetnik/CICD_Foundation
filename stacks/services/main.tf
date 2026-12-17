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
  environment_dir = "${path.module}/../../scopes/${yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].configuration_scope}"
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
      ai = merge(merge([for fragment in local.fragments : try(fragment.platform_ops.ai, {})]...), {
        instances = merge([for fragment in local.fragments : try(fragment.platform_ops.ai.instances, {})]...)
      })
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
  for_each = local.enabled_ai_instances
  source   = "../../modules/services/ai-foundry"

  name_prefix                       = "ai-${local.company}-${var.environment}-${replace(replace(each.key, "/", "-"), "_", "-")}"
  resource_group_name               = azurerm_resource_group.platform[0].name
  location                          = local.ai_regions[each.key]
  openai_enabled                    = each.value.kind != "search"
  openai_sku_name                   = try(each.value.openai_sku_name, "S0")
  search_sku                        = try(each.value.search_sku, "basic")
  openai_private_endpoint_subnet_id = try(local.ai_subnets[each.key].openai, "")
  search_private_endpoint_subnet_id = try(local.ai_subnets[each.key].search, "")
  openai_virtual_network_id         = try(local.ai_virtual_networks[each.key].openai, "")
  search_virtual_network_id         = try(local.ai_virtual_networks[each.key].search, "")
  central_dns_zone_ids = {
    openai = local.ai_central_dns[each.key].openai
    search = local.ai_central_dns[each.key].search
  }
  custom_subdomain_name             = try(each.value.custom_subdomain_name, null)
  search_enabled                    = local.ai_search_enabled[each.key]
  search_semantic_sku               = try(each.value.search_semantic_sku, null)
  search_index_reader_principal_ids = try(each.value.search_index_reader_principal_ids, [])
  search_diagnostics_enabled        = try(each.value.search_diagnostics_enabled, false)
  search_log_analytics_workspace_id = try(data.terraform_remote_state.platform[0].outputs.log_analytics_workspace_id, null)
  deployments                       = try(each.value.deployments, {})
  openai_user_principal_ids         = try(each.value.rbac_assignments.principal_ids, [])
  depends_on                        = [terraform_data.validate, terraform_data.ai_guard]
  tags                              = local.tags
}

output "ai_instances" {
  value = {
    for key, instance in module.ai : key => {
      openai_account_id   = instance.openai_account_id
      openai_endpoint     = instance.openai_endpoint
      search_service_id   = instance.search_service_id
      search_service_name = instance.search_service_name
    }
  }
}

moved {
  from = module.ai[0]
  to   = module.ai["default"]
}

data "terraform_remote_state" "platform" {
  count   = local.enabled || length(local.image_builders) > 0 ? 1 : 0
  backend = "azurerm"
  config = {
    resource_group_name  = local.config.global.state_backend.resource_group_name
    storage_account_name = local.config.global.state_backend.storage_account_name
    container_name       = local.config.global.state_backend.container_name
    key                  = yamldecode(file("${path.module}/../../scopes/registry.yml")).bindings[var.environment].platform
    use_oidc             = true
    use_azuread_auth     = true
  }
}


