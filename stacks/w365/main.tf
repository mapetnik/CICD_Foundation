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
      version = "~> 4.0"
    }
    msgraph = {
      source  = "microsoft/msgraph"
      version = "~> 0.6.0"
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

provider "msgraph" {
  use_oidc = true
}

provider "azuread" {
  use_oidc = true
}

locals {
  w365_group_names = setunion(
    toset(flatten([
      for policy in values(local.active_policies) : concat(
        try(policy.settings.assignment_group_names, []),
        try(policy.settings.exclusion_group_names, []),
        try(policy.settings.storage.cloud_pc_user_group_names, [])
      )
    ])),
    toset(flatten([
      for policy in values(local.user_settings) : concat(
        try(policy.assignment_group_names, []),
        try(policy.exclusion_group_names, [])
      )
    ]))
  )
  w365_image_sources = {
    for key, policy in local.active_policies : key => try(policy.settings.gallery_image_key, null)
    if try(policy.settings.gallery_image_key, null) != null
  }
  w365_storage_subnet_refs = {
    for key, policy in local.active_storage : key => policy.settings.storage.subnet_ref
    if try(policy.settings.storage.subnet_ref, null) != null
  }
}

data "azuread_group" "w365" {
  for_each = local.w365_group_names

  display_name     = each.key
  security_enabled = true
}

data "terraform_remote_state" "platform" {
  count   = length(local.w365_image_sources) > 0 ? 1 : 0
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

data "terraform_remote_state" "network" {
  count   = length(local.w365_storage_subnet_refs) > 0 ? 1 : 0
  backend = "azurerm"
  config = {
    resource_group_name  = local.config.global.state_backend.resource_group_name
    storage_account_name = local.config.global.state_backend.storage_account_name
    container_name       = local.config.global.state_backend.container_name
    key                  = "${yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].state_prefix}/network.tfstate"
    use_oidc             = true
    use_azuread_auth     = true
  }
}

resource "terraform_data" "validate" {
  lifecycle {
    precondition {
      condition = alltrue([
        for key, ref in local.w365_storage_subnet_refs :
        length(split(".", ref)) == 2 &&
        try(contains(keys(data.terraform_remote_state.network[0].outputs.networks), "spokes.${local.active_storage[key].region}.${split(".", ref)[0]}"), false) &&
        try(contains(keys(data.terraform_remote_state.network[0].outputs.networks["spokes.${local.active_storage[key].region}.${split(".", ref)[0]}"].subnet_ids), split(".", ref)[1]), false)
      ])
      error_message = "Each W365 storage subnet reference must resolve to a network.spoke subnet in the policy region."
    }
    precondition {
      condition = alltrue([
        for key, image in local.w365_image_sources :
        try(local.active_policies[key].settings.image_id, null) != null ||
        try(contains(keys(data.terraform_remote_state.platform[0].outputs.published_image_version_ids), "${image}/${local.active_policies[key].settings.gallery_image_version}") ||
        contains(keys(data.terraform_remote_state.platform[0].outputs.managed_image_definition_ids), image), false)
      ])
      error_message = "Each W365 gallery image reference must resolve to a published image version or managed gallery definition."
    }
    precondition {
      condition = alltrue([for policy in values(local.active_policies) :
        try(policy.settings.join_type, "entra_id") != "hybrid_ad" || try(
          local.hybrid_identity.enabled && contains(["entra_connect_sync", "cloud_sync"], local.hybrid_identity.mode) &&
          can(regex("^[a-zA-Z0-9-]+(\\.[a-zA-Z0-9-]+)+$", local.hybrid_identity.ad_domain_name)) &&
          startswith(local.hybrid_identity.default_ou_path, "OU=") &&
          can(regex("^https://[a-zA-Z0-9-]+[.]vault[.]azure[.]net/secrets/[a-zA-Z0-9-]+/[a-fA-F0-9]{32}$", local.hybrid_identity.domain_join_secret_uri)) &&
        can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", policy.settings.external_network_connection_id)), false)
      ])
      error_message = "Hybrid Cloud PCs require the enabled tenant AD/OU/Key Vault contract and a hybrid Azure Network Connection ID."
    }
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
      error_message = "Every enabled region needs a unique 2-6 character lowercase alphanumeric short code in tenant/00-global.yaml."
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
  source   = "../../modules/w365/mw-w365"
  for_each = local.active_storage

  resource_group_name          = azurerm_resource_group.storage[each.value.region].name
  location                     = each.value.region
  fslogix_storage_account_name = each.value.settings.storage.account_name
  fslogix_share_quota_gb       = try(each.value.settings.storage.share_quota_gb, 1024)
  subnet_id = try(
    each.value.settings.storage.subnet_id,
    data.terraform_remote_state.network[0].outputs.networks[
      "spokes.${each.value.region}.${split(".", each.value.settings.storage.subnet_ref)[0]}"
    ].subnet_ids[split(".", each.value.settings.storage.subnet_ref)[1]],
    null
  )
  cloud_pc_user_group_object_id = try(
    each.value.settings.storage.cloud_pc_user_group_object_id,
    data.azuread_group.w365[each.value.settings.storage.cloud_pc_user_group_name].object_id,
    null
  )
  tags = merge(local.tags, try(each.value.settings.tags, {}))
}

module "policies" {
  source     = "../../modules/w365/domain-w365-policy"
  for_each   = local.active_policies
  depends_on = [terraform_data.validate, terraform_data.steering]

  body = merge(try(each.value.settings.body, {}), {
    displayName = coalesce(try(each.value.settings.display_name, each.value.settings.body.displayName, null), "${local.prefixes.w365}-${local.company}-${var.environment}-${lookup(local.region_codes, each.value.region, "invalid")}-${each.value.name}")
    imageId = try(
      each.value.settings.image_id,
      data.terraform_remote_state.platform[0].outputs.published_image_version_ids[
        "${each.value.settings.gallery_image_key}/${each.value.settings.gallery_image_version}"
      ],
      "${data.terraform_remote_state.platform[0].outputs.managed_image_definition_ids[each.value.settings.gallery_image_key]}/versions/${each.value.settings.gallery_image_version}",
      each.value.settings.body.imageId,
      null
    )
    imageType = try(each.value.settings.image_type, each.value.settings.body.imageType, "gallery")
    domainJoinConfigurations = try(each.value.settings.join_type, "") == "hybrid_ad" ? [{
      domainJoinType         = "hybridAzureADJoin"
      onPremisesConnectionId = each.value.settings.external_network_connection_id
      }] : try(each.value.settings.body.domainJoinConfigurations, [merge(
        { domainJoinType = try(each.value.settings.domain_join_type, "azureADJoin") },
        try(each.value.settings.external_network_connection_id, null) == null ?
        { regionName = each.value.region } :
        { onPremisesConnectionId = each.value.settings.external_network_connection_id }
    )])
    enableSingleSignOn = coalesce(try(each.value.settings.sso_enabled, each.value.settings.body.enableSingleSignOn, null), true)
    localAdminEnabled  = coalesce(try(each.value.settings.local_admin_enabled, each.value.settings.body.localAdminEnabled, null), false)
    }, try(each.value.settings.autopatch_enabled, false) ? {
    autopatch               = { autopatchGroupId = each.value.settings.autopatch_group_id }
    microsoftManagedDesktop = { managedType = "starterManaged" }
    } : {}, try(local.host_configuration.enabled, false) ? {
    windowsSetting = { locale = local.host_configuration.language_pack }
  } : {})
  assignment_group_ids = toset(concat(
    try(each.value.settings.assignment_group_ids, []),
    [for name in try(each.value.settings.assignment_group_names, []) : data.azuread_group.w365[name].object_id]
  ))
  exclusion_group_ids = toset(concat(
    try(each.value.settings.exclusion_group_ids, []),
    [for name in try(each.value.settings.exclusion_group_names, []) : data.azuread_group.w365[name].object_id]
  ))
}

output "policy_ids" {
  value = { for key, policy in module.policies : key => policy.id }
}
