terraform {
  required_version = ">= 1.9.0"
  backend "azurerm" {
    key              = "greenfield/platform-ops.tfstate"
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
  type    = string
  default = "prod"

  validation {
    condition     = contains(["test", "prod"], var.environment)
    error_message = "Select test or prod."
  }
}

variable "config_path" {
  type    = string
  default = null
}

locals {
  environment_dir = "${path.module}/../../environments/${var.environment}"
  fragments = concat([
    for name in sort(concat(
      ["00-global.yaml"],
      tolist(fileset(local.environment_dir, "02-platform-ops/**/*.yaml")),
      tolist(fileset(local.environment_dir, "03-shared-images/**/*.yaml")),
      tolist(fileset(local.environment_dir, "04-compute-vms/**/*.yaml")),
      tolist(fileset(local.environment_dir, "05-ai-services/**/*.yaml"))
    )) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    platform_ops = merge(merge([for fragment in local.fragments : try(fragment.platform_ops, {})]...), {
      ai = merge([for fragment in local.fragments : try(fragment.platform_ops.ai, {})]...)
    })
    compute_gallery   = merge([for fragment in local.fragments : try(fragment.compute_gallery, {})]...)
    image_definitions = merge([for fragment in local.fragments : try(fragment.image_definitions, {})]...)
    compute_vms = merge(merge([for fragment in local.fragments : try(fragment.compute_vms, {})]...), {
      for kind in ["domain_controllers", "management_hosts"] : kind =>
      merge([for fragment in local.fragments : try(fragment.compute_vms[kind], {})]...)
    })
  })
  tenant     = yamldecode(var.resolved_tenant_json != null ? var.resolved_tenant_json : file("${path.module}/../../environments/tenant/00-tenant-global.yaml")).tenant
  settings   = local.config.platform_ops
  enabled    = local.settings.enabled
  location   = local.config.global.location
  company    = replace(lower(local.config.global.company_code), "/[^a-z0-9]/", "")
  suffix     = "${local.company}-${var.environment}-${lookup(local.tenant.naming_standards.region_short_codes, local.location, "invalid")}"
  tags       = merge(local.tenant.global_tags, local.config.global.tags)
  logging    = local.enabled && try(local.settings.logging.enabled, false)
  operations = local.enabled && try(local.settings.operations.enabled, false)
  ai         = local.enabled && try(local.settings.ai.enabled, false)
  guardrails = try(local.settings.governance.builtin_guardrails, { enabled = false })
  defender   = try(local.settings.governance.defender_for_cloud, { enabled = false })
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
      condition     = !local.operations || local.logging
      error_message = "Platform operations DCRs and Sentinel require logging.enabled."
    }
    precondition {
      condition     = !local.ai || (local.ai_subnet_id != null && local.ai_vnet_id != null)
      error_message = "AI requires existing private endpoint subnet and virtual network IDs."
    }
  }
}

resource "azurerm_resource_group" "platform" {
  count      = local.logging || local.ai ? 1 : 0
  name       = "${local.tenant.naming_standards.prefixes.resource_group}-${local.suffix}-platform-ops"
  location   = local.location
  tags       = local.tags
  depends_on = [terraform_data.validate]
}

module "logging" {
  count  = local.logging ? 1 : 0
  source = "../../modules/core-logging-kv"

  resource_group_name          = azurerm_resource_group.platform[0].name
  location                     = local.location
  tenant_id                    = local.config.global.tenant_id
  log_analytics_workspace_name = "log-${local.suffix}-platform"
  log_analytics_retention_days = try(local.settings.logging.retention_days, 90)
  key_vault_name               = "kv-${substr(sha256("${local.config.global.subscription_id}/${local.suffix}"), 0, 20)}"
  tags                         = local.tags
}

module "governance" {
  count  = local.enabled && (local.guardrails.enabled || local.defender.enabled) ? 1 : 0
  source = "../../modules/core-governance"

  management_group_id = try(local.guardrails.management_group_id, null)
  enforce             = try(local.settings.governance.enforce, false)
  builtin_guardrails  = local.guardrails
  defender_for_cloud  = local.defender
  depends_on          = [terraform_data.validate]
}

module "operations" {
  count  = local.operations && local.logging ? 1 : 0
  source = "../../modules/core-operations"

  resource_group_name        = azurerm_resource_group.platform[0].name
  location                   = local.location
  log_analytics_workspace_id = module.logging[0].log_analytics_workspace_id
  data_collection_rules      = try(local.settings.operations.data_collection_rules, {})
  sentinel                   = try(local.settings.operations.sentinel, { enabled = false })
  tags                       = local.tags
}

module "ai" {
  count  = local.ai ? 1 : 0
  source = "../../modules/ai-foundry-secure"

  name_prefix                       = "ai-${local.suffix}"
  resource_group_name               = azurerm_resource_group.platform[0].name
  location                          = local.location
  openai_sku_name                   = try(local.settings.ai.openai_sku_name, "S0")
  search_sku                        = try(local.settings.ai.search_sku, "basic")
  private_endpoint_subnet_id        = local.ai_subnet_id
  virtual_network_id                = local.ai_vnet_id
  central_dns_zone_ids              = local.ai_central_dns
  custom_subdomain_name             = try(local.settings.ai.custom_subdomain_name, null)
  search_enabled                    = try(local.settings.ai.search_enabled, true)
  search_semantic_sku               = try(local.ai_settings.search_semantic_sku, null)
  search_index_reader_principal_ids = try(local.ai_settings.search_index_reader_principal_ids, [])
  search_diagnostics_enabled        = try(local.ai_settings.search_diagnostics_enabled, false)
  search_log_analytics_workspace_id = try(module.logging[0].log_analytics_workspace_id, null)
  deployments                       = try(local.settings.ai.deployments, {})
  openai_user_principal_ids         = try(local.settings.ai.rbac_assignments.principal_ids, [])
  depends_on                        = [terraform_data.validate, terraform_data.ai_guard]
  tags                              = local.tags
}
