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
      tolist(fileset(local.environment_dir, "services/shared-images/**/*.yaml"))
    )) :
    yamldecode(file("${local.environment_dir}/${name}")) if var.resolved_scope_json == null && var.config_path == null
  ], [for path in(var.resolved_scope_json == null ? var.config_path : null)[*] : yamldecode(file(path))], [for document in var.resolved_scope_json[*] : jsondecode(document)])
  config = merge(merge(local.fragments...), {
    global = merge([for fragment in local.fragments : try(fragment.global, {})]...)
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
  tenant     = yamldecode(var.resolved_tenant_json != null ? var.resolved_tenant_json : file("${path.module}/../../scopes/global.yaml")).tenant
  settings   = local.config.platform_ops
  enabled    = local.settings.enabled
  location   = local.config.global.location
  company    = replace(lower(local.config.global.company_code), "/[^a-z0-9]/", "")
  suffix     = "${local.company}-${var.environment}-${lookup(local.tenant.naming_standards.region_short_codes, local.location, "invalid")}"
  tags       = merge(local.tenant.global_tags, local.config.global.tags)
  logging    = local.enabled && try(local.settings.logging.enabled, false)
  operations = local.enabled && try(local.settings.operations.enabled, false)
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
  }
}

resource "azurerm_resource_group" "platform" {
  count      = local.logging ? 1 : 0
  name       = "${local.tenant.naming_standards.prefixes.resource_group}-${local.suffix}-platform-ops"
  location   = local.location
  tags       = local.tags
  depends_on = [terraform_data.validate]
}

module "logging" {
  count  = local.logging ? 1 : 0
  source = "../../modules/platform/logging-key-vault"

  resource_group_name          = azurerm_resource_group.platform[0].name
  location                     = local.location
  tenant_id                    = local.config.global.tenant_id
  log_analytics_workspace_name = coalesce(try(local.settings.logging.workspace_name, null), "log-${local.suffix}-platform")
  log_analytics_retention_days = try(local.settings.logging.retention_days, 90)
  key_vault_name               = coalesce(try(local.settings.logging.key_vault_name, null), "kv-${substr(sha256("${local.config.global.subscription_id}/${local.suffix}"), 0, 20)}")
  tags                         = local.tags
}

module "governance" {
  count  = local.enabled && (local.guardrails.enabled || local.defender.enabled) ? 1 : 0
  source = "../../modules/platform/governance"

  management_group_id = try(local.guardrails.management_group_id, null)
  enforce             = try(local.settings.governance.enforce, false)
  builtin_guardrails  = local.guardrails
  defender_for_cloud  = local.defender
  depends_on          = [terraform_data.validate]
}

module "operations" {
  count  = local.operations && local.logging ? 1 : 0
  source = "../../modules/platform/operations"

  resource_group_name        = azurerm_resource_group.platform[0].name
  location                   = local.location
  log_analytics_workspace_id = module.logging[0].log_analytics_workspace_id
  data_collection_rules      = try(local.settings.operations.data_collection_rules, {})
  sentinel                   = try(local.settings.operations.sentinel, { enabled = false })
  tags                       = local.tags
}

output "log_analytics_workspace_id" {
  value = try(module.logging[0].log_analytics_workspace_id, null)
}

output "key_vault_id" {
  value = try(module.logging[0].key_vault_id, null)
}

output "key_vault_uri" {
  value = try(module.logging[0].key_vault_uri, null)
}

output "published_image_version_ids" {
  value = { for key, version in azurerm_shared_image_version.published : key => version.id }
}

output "managed_image_definition_ids" {
  value = { for key, image in azurerm_shared_image.definition : key => image.id }
}



