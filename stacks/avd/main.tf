terraform {
  required_version = ">= 1.6.0"
  backend "azurerm" {
    use_oidc         = true
    use_azuread_auth = true
    key              = "greenfield/avd.tfstate"
  }
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.0"
    }
  }
}

variable "config_path" {
  type    = string
  default = null
}

variable "environment" {
  type = string
  validation {
    condition     = try(yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].enabled, false) == true
    error_message = "environment must be enabled in the environment registry."
  }
}

provider "azurerm" {
  use_oidc                        = true
  subscription_id                 = local.config.global.subscription_id
  tenant_id                       = local.config.global.tenant_id
  resource_provider_registrations = "none"
  features {}
}

provider "azuread" {
  use_oidc = true
}

locals {
  avd_group_names = toset(flatten(concat(
    [for group in values(local.appgroups) : try(group.settings.assigned_group_names, [])],
    [for group in values(local.appgroups) : [
      for access in try(group.settings.application_group_access, []) : access.group_name
      if try(access.group_name, null) != null
    ]]
  )))
  fslogix_group_names = toset(flatten([
    for pool in values(local.fslogix_pools) : [
      for group in try(pool.settings.fslogix.share_access_groups, []) : group.group_name
      if try(group.group_name, null) != null
    ]
  ]))
}

data "azuread_group" "avd" {
  for_each = setunion(local.avd_group_names, local.fslogix_group_names)

  display_name     = each.key
  security_enabled = true
}

resource "terraform_data" "validate" {
  lifecycle {
    precondition {
      condition = alltrue([for key, pool in local.hostpools :
        local.session_host_counts[key] == 0 || try(pool.settings.session_hosts.join_type, "entra_id") != "hybrid_ad" ||
        try(local.hybrid_identity.enabled && contains(["entra_connect_sync", "cloud_sync"], local.hybrid_identity.mode), false)
      ])
      error_message = "Hybrid session hosts require the enabled tenant identity contract."
    }
    precondition {
      condition     = try(local.config.avd, null) == null || can(keys(local.config.avd))
      error_message = "avd must be a mapping."
    }
    precondition {
      condition     = try(local.config.global.environment, var.environment) == var.environment
      error_message = "The selected YAML environment does not match var.environment."
    }
    precondition {
      condition     = alltrue([for ref in values(local.hostpool_refs) : contains(keys(local.hostpools), ref)]) && alltrue(flatten([for refs in values(local.appgroup_refs) : [for ref in values(refs) : contains(keys(local.appgroups), ref)]]))
      error_message = "AVD references must point to enabled host pools and application groups."
    }
    precondition {
      condition = alltrue([
        for key, ref in local.session_host_refs : try(
          local.subnet_ids["host/${key}"] != null && local.subnet_refs["host/${key}"][1] == local.hostpools[key].region,
          false
        )
      ])
      error_message = "Each session host subnet_ref must resolve to an applied network subnet in the host pool region."
    }
    precondition {
      condition     = local.region_codes_valid
      error_message = "Every enabled region needs a unique 2-6 character lowercase alphanumeric short code in tenant/00-global.yaml."
    }
    precondition {
      condition = alltrue([
        for i in local.instances :
        contains(["true", "false"], jsonencode(try(i.settings.enabled, null))) &&
        can(regex("^[a-z][a-z0-9]*$", i.region)) &&
        can(regex("^[a-z][a-z0-9]*(-[a-z0-9]+)*$", i.name))
      ])
      error_message = "Every AVD instance needs a boolean enabled flag, a lowercase region, and a lowercase instance slug."
    }
  }
}

resource "azurerm_resource_group" "avd" {
  for_each = local.regions
  name     = "${local.prefixes.resource_group}-${local.company}-${local.prefixes.avd}-${var.environment}-${lookup(local.region_codes, each.key, "invalid")}-001"
  location = each.key
  tags     = local.tags
}

module "hostpools" {
  source     = "../../modules/avd/domain-avd-hostpool"
  for_each   = local.hostpools
  depends_on = [terraform_data.validate]

  name                = each.value.name
  company             = local.company
  region_code         = lookup(local.region_codes, each.value.region, "invalid")
  environment         = var.environment
  region              = each.value.region
  resource_group_name = azurerm_resource_group.avd[each.value.region].name
  settings            = local.hostpool_settings[each.key]
  tags                = merge(local.tags, try(each.value.settings.tags, {}))
}

module "appgroups" {
  source     = "../../modules/avd/domain-avd-appgroup"
  for_each   = local.appgroups
  depends_on = [terraform_data.validate]

  name                = each.value.name
  company             = local.company
  region_code         = lookup(local.region_codes, each.value.region, "invalid")
  environment         = var.environment
  region              = each.value.region
  resource_group_name = azurerm_resource_group.avd[each.value.region].name
  settings = merge(each.value.settings, {
    assigned_group_ids = toset(concat(
      try(each.value.settings.assigned_group_ids, []),
      [for name in try(each.value.settings.assigned_group_names, []) : data.azuread_group.avd[name].object_id]
    ))
    application_group_access = [
      for access in try(each.value.settings.application_group_access, []) : merge(access, {
        group_object_id = try(access.group_object_id, data.azuread_group.avd[access.group_name].object_id, null)
      })
    ]
  })
  host_pool_id = try(module.hostpools[local.hostpool_refs[each.key]].id, null)
  tags         = merge(local.tags, try(each.value.settings.tags, {}))
}

module "workspaces" {
  source     = "../../modules/avd/domain-avd-workspace"
  for_each   = local.workspaces
  depends_on = [terraform_data.validate]

  name                = each.value.name
  company             = local.company
  region_code         = lookup(local.region_codes, each.value.region, "invalid")
  environment         = var.environment
  region              = each.value.region
  resource_group_name = azurerm_resource_group.avd[each.value.region].name
  friendly_name       = each.value.settings.friendly_name
  appgroup_ids = {
    for ref, resolved in local.appgroup_refs[each.key] :
    ref => module.appgroups[resolved].id if contains(keys(local.appgroups), resolved)
  }
  tags = merge(local.tags, try(each.value.settings.tags, {}))
}

output "host_pool_ids" {
  value = { for key, pool in module.hostpools : key => pool.id }
}

output "application_group_ids" {
  value = { for key, group in module.appgroups : key => group.id }
}

output "workspace_ids" {
  value = { for key, workspace in module.workspaces : key => workspace.id }
}
