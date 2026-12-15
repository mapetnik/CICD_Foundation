locals {
  network_backend = try(local.config.global.state_backend, {})
  fslogix_dns_zone_ids = {
    for key, pool in local.fslogix_pools : key =>
    try(data.terraform_remote_state.network[0].outputs.central_private_dns_zone_ids["privatelink.file.core.windows.net"],
    pool.settings.fslogix.private_dns_zone_id, null)
  }
  fslogix_pools = {
    for key, pool in local.hostpools : key => pool
    if try(pool.settings.fslogix.enabled, false) == true
  }

}

data "terraform_remote_state" "network" {
  count   = length(local.subnet_refs) == 0 ? 0 : 1
  backend = "azurerm"
  config = {
    resource_group_name  = local.network_backend.resource_group_name
    storage_account_name = local.network_backend.storage_account_name
    container_name       = local.network_backend.container_name
    key                  = "${yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].state_prefix}/network.tfstate"
    use_oidc             = true
    use_azuread_auth     = true
  }
}

module "fslogix" {
  source   = "../../modules/avd/mw-fslogix"
  for_each = local.fslogix_pools

  name_prefix                   = "${local.company}-${var.environment}-${local.region_codes[each.value.region]}-${each.value.name}"
  resource_group_name           = azurerm_resource_group.avd[each.value.region].name
  location                      = each.value.region
  storage_enabled               = true
  storage_account_name          = try(each.value.settings.fslogix.account_name, "${local.prefixes.storage}${local.region_codes[each.value.region]}${substr(sha256("${local.config.global.subscription_id}/${var.environment}/${each.key}"), 0, 12)}")
  account_tier                  = try(split("_", each.value.settings.fslogix.storage_sku)[0], "Premium")
  account_kind                  = try(startswith(each.value.settings.fslogix.storage_sku, "Standard_") ? "StorageV2" : "FileStorage", "FileStorage")
  account_replication_type      = try(split("_", each.value.settings.fslogix.storage_sku)[1], each.value.settings.fslogix.replication_type, "LRS")
  share_name                    = try(each.value.settings.fslogix.share_name, "profiles")
  share_quota_gb                = try(each.value.settings.fslogix.quota_gb, each.value.settings.fslogix.share_quota_gb, 1024)
  network_access_restricted     = try(each.value.settings.fslogix.network_access_restricted, false)
  public_network_access_enabled = try(each.value.settings.fslogix.public_network_access_enabled, false)
  network_rules_bypass          = try(each.value.settings.fslogix.network_rules_bypass, [])
  allowed_subnet_ids = try(each.value.settings.fslogix.network_access_restricted, false) ? distinct(concat(
    try(each.value.settings.fslogix.allowed_subnet_ids, []),
    [for ref in try(each.value.settings.fslogix.allowed_subnet_refs, []) : local.subnet_ids["allow/${each.key}/${ref}"]]
  )) : []
  identity = each.value.settings.fslogix.identity
  share_access_groups = [
    for group in try(each.value.settings.fslogix.share_access_groups, []) : merge(group, {
      object_id = try(group.object_id, data.azuread_group.avd[group.group_name].object_id, null)
    })
  ]
  backup = { enabled = false }
  tags   = merge(local.tags, try(each.value.settings.tags, {}))
}

resource "azurerm_private_endpoint" "fslogix" {
  for_each            = local.fslogix_pools
  name                = "pe-${local.company}-${var.environment}-${local.region_codes[each.value.region]}-${each.value.name}"
  resource_group_name = azurerm_resource_group.avd[each.value.region].name
  location            = try(local.subnet_refs["files/${each.key}"][1], each.value.region)
  subnet_id           = local.subnet_ids["files/${each.key}"]
  tags                = merge(local.tags, try(each.value.settings.tags, {}))

  private_service_connection {
    name                           = "fslogix"
    private_connection_resource_id = module.fslogix[each.key].storage_account_id
    subresource_names              = ["file"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "file"
    private_dns_zone_ids = [local.fslogix_dns_zone_ids[each.key]]
  }
  lifecycle {
    precondition {
      condition     = try(can(regex("(?i)/privateDnsZones/privatelink[.]file[.]core[.]windows[.]net$", local.fslogix_dns_zone_ids[each.key])), false)
      error_message = "FSLogix requires the central File Private Link DNS zone or an explicit valid legacy zone ID."
    }
    precondition {
      condition     = local.subnet_ids["files/${each.key}"] != null
      error_message = "private_endpoint_subnet_ref must resolve to a subnet in the applied network state."
    }
  }
}
