terraform {
  required_version = ">= 1.6.0"
  backend "azurerm" {
    use_oidc         = true
    use_azuread_auth = true
    key              = "greenfield/w365.tfstate"
  }
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.14"
    }
    msgraph = {
      source  = "microsoft/msgraph"
      version = "~> 0.6.0"
    }
  }
}

variable "config_path" {
  type    = string
  default = null
}

variable "environment" {
  type    = string
  default = "prod"
  validation {
    condition     = contains(["test", "prod"], var.environment)
    error_message = "environment must be test or prod."
  }
}

provider "azurerm" {
  use_oidc                        = true
  subscription_id                 = local.config.global.subscription_id
  tenant_id                       = local.config.global.tenant_id
  resource_provider_registrations = "none"
  features {}
}

provider "msgraph" {
  use_oidc = true
}

resource "terraform_data" "validate" {
  lifecycle {
    precondition {
      condition     = try(local.config.w365, null) == null || can(keys(local.config.w365))
      error_message = "w365 must be a mapping."
    }
    precondition {
      condition     = try(local.config.global.environment, var.environment) == var.environment
      error_message = "The selected YAML environment does not match var.environment."
    }
    precondition {
      condition     = local.region_codes_valid
      error_message = "Every enabled region needs a unique 2-6 character lowercase alphanumeric short code in tenant/00-tenant-global.yaml."
    }
    precondition {
      condition = alltrue([
        for policy in local.policies :
        contains(["true", "false"], jsonencode(try(policy.settings.enabled, null))) &&
        can(regex("^[a-z][a-z0-9]*$", policy.region)) &&
        can(regex("^[a-z][a-z0-9]*(-[a-z0-9]+)*$", policy.name)) &&
        (try(policy.settings.storage, null) == null || contains(["true", "false"], jsonencode(try(policy.settings.storage.enabled, null))))
      ])
      error_message = "Every W365 policy needs a boolean enabled flag, a lowercase region, and a lowercase instance slug."
    }
  }
}

resource "azurerm_resource_group" "storage" {
  for_each = local.storage_regions
  name     = "${local.prefixes.resource_group}-${local.company}-${local.prefixes.w365}-${var.environment}-${lookup(local.region_codes, each.key, "invalid")}-001"
  location = each.key
  tags     = local.tags
}

module "storage" {
  source   = "../../modules/mw-w365"
  for_each = local.active_storage

  resource_group_name           = azurerm_resource_group.storage[each.value.region].name
  location                      = each.value.region
  fslogix_storage_account_name  = each.value.settings.storage.account_name
  fslogix_share_quota_gb        = try(each.value.settings.storage.share_quota_gb, 1024)
  subnet_id                     = each.value.settings.storage.subnet_id
  cloud_pc_user_group_object_id = try(each.value.settings.storage.cloud_pc_user_group_object_id, null)
  tags                          = merge(local.tags, try(each.value.settings.tags, {}))
}

module "policies" {
  source     = "../../modules/domain-w365-policy"
  for_each   = local.active_policies
  depends_on = [terraform_data.validate]

  body = merge(try(each.value.settings.body, {}), {
    displayName = coalesce(try(each.value.settings.display_name, each.value.settings.body.displayName, null), "${local.prefixes.w365}-${local.company}-${var.environment}-${lookup(local.region_codes, each.value.region, "invalid")}-${each.value.name}")
    imageId     = try(each.value.settings.image_id, each.value.settings.body.imageId, null)
    imageType   = try(each.value.settings.image_type, each.value.settings.body.imageType, "gallery")
    domainJoinConfigurations = try(each.value.settings.body.domainJoinConfigurations, [merge(
      { domainJoinType = try(each.value.settings.domain_join_type, "azureADJoin") },
      try(each.value.settings.external_network_connection_id, null) == null ?
      { regionName = each.value.region } :
      { onPremisesConnectionId = each.value.settings.external_network_connection_id }
    )])
    enableSingleSignOn = coalesce(try(each.value.settings.sso_enabled, each.value.settings.body.enableSingleSignOn, null), true)
    localAdminEnabled  = coalesce(try(each.value.settings.local_admin_enabled, each.value.settings.body.localAdminEnabled, null), false)
  })
  assignment_group_ids = coalesce(try(each.value.settings.assignment_group_ids, null), [])
}

output "policy_ids" {
  value = { for key, policy in module.policies : key => policy.id }
}
