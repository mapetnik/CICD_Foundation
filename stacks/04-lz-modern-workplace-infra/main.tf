# stacks/04-lz-modern-workplace-infra
#
# Merges the former 04-lz-modern-workplace-infra and 04-lz-modern-workplace-infra into a single "modern
# workplace" landing-zone stack, per the v3 Master-Blueprint. Each
# workload keeps its own independent Main switch
# (`stacks.w365.enabled` / `stacks.avd.enabled`) and its own spoke VNet —
# merging only combines their Terraform state and root-module boilerplate,
# not their network topology or resource lifecycle.
#
# AVD was NOT previously migrated to the environments/<environment>.yaml
# Configuration-as-Data pattern (it read var.location/var.location_short
# directly and hardcoded its two terraform_remote_state backend configs).
# As part of this merge it has been brought up to the same pattern W365
# already used, since both workloads now share one locals.config block.
locals {
  config = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))

  is_w365_enabled = try(local.config.stacks.w365.enabled, true)
  is_avd_enabled  = try(local.config.stacks.avd.enabled, true)
  avd_fslogix_storage_enabled = local.is_avd_enabled && try(
    local.config.stacks.avd.storage.enabled,
    false
  )
  avd_fslogix_enabled = local.is_avd_enabled && (
    try(local.config.stacks.avd.storage.enabled, false) ||
    try(local.config.stacks.avd.storage.backup.enabled, false)
  )
  avd_fslogix_network_restricted = local.avd_fslogix_storage_enabled && try(
    local.config.stacks.avd.storage.network_access_restricted,
    true
  )
  avd_spoke_subnets = local.avd_fslogix_network_restricted ? merge(
    local.config.stacks.avd.spoke_subnets,
    {
      "snet-avd" = merge(
        local.config.stacks.avd.spoke_subnets["snet-avd"],
        {
          service_endpoints = distinct(concat(
            try(local.config.stacks.avd.spoke_subnets["snet-avd"].service_endpoints, []),
            ["Microsoft.Storage"]
          ))
        }
      )
    }
  ) : local.config.stacks.avd.spoke_subnets
  avd_host_pools = local.is_avd_enabled ? {
    for name, pool in local.config.stacks.avd.host_pools : name => pool
    if pool.enabled
  } : {}

  compute_gallery_enabled = try(local.config.global.compute_gallery.enabled, false)

  # Host pools that source session hosts from a core-image-gallery image
  # definition rather than a marketplace image.
  avd_gallery_sourced_pools = local.compute_gallery_enabled ? {
    for key, pool in local.avd_host_pools : key => pool
    if try(pool.image_source.type, "marketplace") == "gallery"
  } : {}

  # YAML key into stacks.operations.data_collection_rules (configured in
  # stacks/02-platform-core) that AVD session hosts should ingest
  # Windows Event Log/perf data through. Null skips association
  # entirely, e.g. when stacks.operations is disabled.
  avd_data_collection_rule_key = try(local.config.stacks.avd.data_collection_rule_key, null)

  tags = merge(local.config.global.tags, local.config.global.stack_tags.modern_workplace, {
    cost_center = local.config.global.tags.cost_center
    owner       = local.config.global.tags.owner
    environment = local.config.global.environment
  })
}

data "terraform_remote_state" "network" {
  backend = "azurerm"

  config = {
    use_oidc             = true
    resource_group_name  = local.config.global.state.resource_group_name
    storage_account_name = local.config.global.state.storage_account_name
    container_name       = local.config.global.state.container_name
    key                  = "03-platform-connectivity.tfstate"
  }
}

data "terraform_remote_state" "platform_core" {
  backend = "azurerm"

  config = {
    use_oidc             = true
    resource_group_name  = local.config.global.state.resource_group_name
    storage_account_name = local.config.global.state.storage_account_name
    container_name       = local.config.global.state.container_name
    key                  = "02-platform-core.tfstate"
  }
}

locals {
  avd_data_collection_rule_id = local.avd_data_collection_rule_key == null ? null : try(
    data.terraform_remote_state.platform_core.outputs.data_collection_rule_ids[local.avd_data_collection_rule_key],
    null
  )
}

# =============================================================================
# Windows 365 (formerly 04-lz-modern-workplace-infra)
# =============================================================================

resource "azurerm_resource_group" "w365" {
  count = local.is_w365_enabled ? 1 : 0

  name     = "rg-${local.config.global.naming.workloads.w365}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}"
  location = local.config.global.location

  tags = local.tags
}

module "w365_spoke_network" {
  count  = local.is_w365_enabled ? 1 : 0
  source = "../../modules/net-hub-boundary"

  name                = "vnet-${local.config.global.naming.workloads.w365}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}"
  resource_group_name = azurerm_resource_group.w365[0].name
  location            = azurerm_resource_group.w365[0].location
  address_space       = local.config.stacks.w365.spoke_address_space
  subnets             = local.config.stacks.w365.spoke_subnets

  # The spoke has no firewall of its own; it relies on the hub's firewall
  # via peering + its own route table below.
  enable_firewall = false

  tags = local.tags
}

resource "azurerm_virtual_network_peering" "w365_spoke_to_hub" {
  count = local.is_w365_enabled ? 1 : 0

  name                      = "peer-${local.config.global.naming.workloads.w365}-to-${local.config.global.naming.workloads.hub}"
  resource_group_name       = azurerm_resource_group.w365[0].name
  virtual_network_name      = module.w365_spoke_network[0].virtual_network_name
  remote_virtual_network_id = data.terraform_remote_state.network.outputs.virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit        = false
  use_remote_gateways          = false
}

resource "azurerm_virtual_network_peering" "hub_to_w365_spoke" {
  count = local.is_w365_enabled ? 1 : 0

  name                      = "peer-${local.config.global.naming.workloads.hub}-to-${local.config.global.naming.workloads.w365}"
  resource_group_name       = data.terraform_remote_state.network.outputs.resource_group_name
  virtual_network_name      = data.terraform_remote_state.network.outputs.virtual_network_name
  remote_virtual_network_id = module.w365_spoke_network[0].virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit        = true
  use_remote_gateways          = false
}

resource "azurerm_route_table" "w365_spoke_forced_tunnel" {
  count = local.is_w365_enabled ? 1 : 0

  name                = "rt-${local.config.global.naming.workloads.w365}-to-${local.config.global.naming.workloads.hub}-fw"
  resource_group_name = azurerm_resource_group.w365[0].name
  location            = azurerm_resource_group.w365[0].location

  route {
    name                   = "default-via-hub-firewall"
    address_prefix         = "0.0.0.0/0"
    next_hop_type          = "VirtualAppliance"
    next_hop_in_ip_address = data.terraform_remote_state.network.outputs.firewall_private_ip
  }

  tags = local.tags
}

resource "azurerm_subnet_route_table_association" "w365_spoke_forced_tunnel" {
  count = local.is_w365_enabled ? 1 : 0

  subnet_id      = module.w365_spoke_network[0].subnet_ids["snet-w365"]
  route_table_id = azurerm_route_table.w365_spoke_forced_tunnel[0].id
}

module "w365" {
  count  = local.is_w365_enabled ? 1 : 0
  source = "../../modules/mw-w365"

  name_prefix                   = "${local.config.global.naming.workloads.w365}-${local.config.global.environment}-${local.config.global.location_short}"
  resource_group_name           = azurerm_resource_group.w365[0].name
  location                      = azurerm_resource_group.w365[0].location
  fslogix_storage_account_name  = local.config.global.naming.fslogix_storage_account_name
  subnet_id                     = module.w365_spoke_network[0].subnet_ids["snet-w365"]
  cloud_pc_user_group_object_id = local.config.stacks.w365.cloud_pc_user_group_object_id

  enable_network_connection            = local.config.stacks.w365.enable_network_connection
  virtual_network_id                   = module.w365_spoke_network[0].virtual_network_id
  network_connection_resource_group_id = azurerm_resource_group.w365[0].id
  ad_domain_name                       = local.config.stacks.w365.ad_domain_name
  organizational_unit                  = local.config.stacks.w365.organizational_unit
  domain_join_type                     = local.config.stacks.w365.domain_join_type

  tags = local.tags
}

# =============================================================================
# Azure Virtual Desktop (formerly 04-lz-modern-workplace-infra)
# =============================================================================

resource "azurerm_resource_group" "avd" {
  count = local.is_avd_enabled ? 1 : 0

  name     = "rg-${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}"
  location = local.config.global.location

  tags = local.tags
}

# --- Shared Compute Gallery (golden AVD images) -----------------------
#
# Independent of the AVD toggle: other stacks/workloads could consume the
# same gallery in future, so it gets its own resource group rather than
# being nested under azurerm_resource_group.avd.
resource "azurerm_resource_group" "compute_gallery" {
  count = local.compute_gallery_enabled ? 1 : 0

  name     = "rg-gallery-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}"
  location = local.config.global.location

  tags = local.tags
}

module "image_gallery" {
  count  = local.compute_gallery_enabled ? 1 : 0
  source = "../../modules/core-image-gallery"

  name                = local.config.global.compute_gallery.name
  resource_group_name = azurerm_resource_group.compute_gallery[0].name
  location            = azurerm_resource_group.compute_gallery[0].location
  description         = try(local.config.global.compute_gallery.description, null)
  images              = local.config.global.compute_gallery.images

  tags = local.tags
}

# Resolves each gallery-sourced host pool's configured image key/version
# (YAML: stacks.avd.host_pools.<pool>.image_source) to a concrete
# azurerm_shared_image_version ID. "latest" picks the highest version
# with replication complete in the gallery's own region; publishing new
# versions is left to a separate imaging pipeline.
data "azurerm_shared_image_version" "avd" {
  for_each = local.avd_gallery_sourced_pools

  name                = try(each.value.image_source.image_version, "latest")
  image_name          = module.image_gallery[0].image_definition_names[each.value.image_source.gallery_image_key]
  gallery_name        = module.image_gallery[0].gallery_name
  resource_group_name = module.image_gallery[0].resource_group_name
}

module "avd_spoke_network" {
  count  = local.is_avd_enabled ? 1 : 0
  source = "../../modules/net-hub-boundary"

  name                = "vnet-${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}"
  resource_group_name = azurerm_resource_group.avd[0].name
  location            = azurerm_resource_group.avd[0].location
  address_space       = local.config.stacks.avd.spoke_address_space
  subnets             = local.avd_spoke_subnets

  enable_firewall = false

  tags = local.tags
}

resource "azurerm_virtual_network_peering" "avd_spoke_to_hub" {
  count = local.is_avd_enabled ? 1 : 0

  name                      = "peer-${local.config.global.naming.workloads.avd}-to-${local.config.global.naming.workloads.hub}"
  resource_group_name       = azurerm_resource_group.avd[0].name
  virtual_network_name      = module.avd_spoke_network[0].virtual_network_name
  remote_virtual_network_id = data.terraform_remote_state.network.outputs.virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit        = false
  use_remote_gateways          = false
}

resource "azurerm_virtual_network_peering" "hub_to_avd_spoke" {
  count = local.is_avd_enabled ? 1 : 0

  name                      = "peer-${local.config.global.naming.workloads.hub}-to-${local.config.global.naming.workloads.avd}"
  resource_group_name       = data.terraform_remote_state.network.outputs.resource_group_name
  virtual_network_name      = data.terraform_remote_state.network.outputs.virtual_network_name
  remote_virtual_network_id = module.avd_spoke_network[0].virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit        = true
  use_remote_gateways          = false
}

resource "azurerm_route_table" "avd_spoke_forced_tunnel" {
  count = local.is_avd_enabled ? 1 : 0

  name                = "rt-${local.config.global.naming.workloads.avd}-to-${local.config.global.naming.workloads.hub}-fw"
  resource_group_name = azurerm_resource_group.avd[0].name
  location            = azurerm_resource_group.avd[0].location

  route {
    name                   = "default-via-hub-firewall"
    address_prefix         = "0.0.0.0/0"
    next_hop_type          = "VirtualAppliance"
    next_hop_in_ip_address = data.terraform_remote_state.network.outputs.firewall_private_ip
  }

  tags = local.tags
}

resource "azurerm_subnet_route_table_association" "avd_spoke_forced_tunnel" {
  count = local.is_avd_enabled ? 1 : 0

  subnet_id      = module.avd_spoke_network[0].subnet_ids["snet-avd"]
  route_table_id = azurerm_route_table.avd_spoke_forced_tunnel[0].id
}

module "avd" {
  for_each = local.avd_host_pools
  source   = "../../modules/mw-avd"

  name_prefix         = trimsuffix("${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}-${each.value.name_suffix}", "-")
  resource_group_name = azurerm_resource_group.avd[0].name
  resource_group_id   = azurerm_resource_group.avd[0].id
  location            = azurerm_resource_group.avd[0].location

  friendly_name = each.value.friendly_name
  description   = each.value.description

  host_pool_type        = each.value.host_pool_type
  load_balancer_type    = each.value.load_balancer_type
  max_sessions_per_host = each.value.max_sessions
  start_vm_on_connect   = each.value.start_vm_on_connect
  validate_environment  = each.value.validate_environment

  registration_token_expiration = local.config.stacks.avd.registration_token_expiration

  session_host_count       = each.value.session_host_count
  subnet_id                = module.avd_spoke_network[0].subnet_ids["snet-avd"]
  session_host_vm_size     = local.config.stacks.avd.session_host_vm_size
  local_admin_username     = local.config.stacks.avd.local_admin_username
  application_group_access = try(each.value.application_group_access, [])
  source_image_id          = try(data.azurerm_shared_image_version.avd[each.key].id, null)

  tags = merge(local.tags, {
    (local.config.global.naming.avd_host_pool_tag_key) = each.key
  })

  budget = each.value.budget_limit == null ? null : {
    amount         = each.value.budget_limit
    time_grain     = each.value.budget_time_grain
    tag_name       = local.config.global.naming.avd_host_pool_tag_key
    tag_value      = each.key
    contact_emails = each.value.budget_alert_recipients
    notifications  = each.value.budget_alerts
  }
}

# Generates an Azure Files-compatible name from environment configuration
# without requiring a second storage account name to maintain.
module "avd_fslogix_naming" {
  count  = local.avd_fslogix_enabled ? 1 : 0
  source = "../../modules/core-naming"

  company_code   = local.config.global.company_code
  country_code   = local.config.global.country_code
  environment    = local.config.global.environment
  location_short = local.config.global.location_short
  workload       = local.config.global.naming.workloads.avd_fslogix
  instance       = local.config.global.naming.instances.modern_workplace
}

module "avd_fslogix" {
  count  = local.avd_fslogix_enabled ? 1 : 0
  source = "../../modules/mw-fslogix"

  name_prefix         = "${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}"
  resource_group_name = azurerm_resource_group.avd[0].name
  location            = azurerm_resource_group.avd[0].location

  storage_enabled          = local.config.stacks.avd.storage.enabled
  storage_account_name     = module.avd_fslogix_naming[0].storage_account_safe_name
  account_tier             = local.config.stacks.avd.storage.account_tier
  account_kind             = local.config.stacks.avd.storage.account_kind
  account_replication_type = local.config.stacks.avd.storage.account_replication_type
  share_name               = local.config.stacks.avd.storage.share_name
  share_quota_gb           = local.config.stacks.avd.storage.share_quota_gb

  network_access_restricted     = local.config.stacks.avd.storage.network_access_restricted
  public_network_access_enabled = local.config.stacks.avd.storage.public_network_access_enabled
  network_rules_bypass          = local.config.stacks.avd.storage.network_rules_bypass
  allowed_subnet_ids = local.config.stacks.avd.storage.network_access_restricted ? [
    module.avd_spoke_network[0].subnet_ids["snet-avd"]
  ] : []

  identity            = local.config.stacks.avd.storage.identity
  share_access_groups = local.config.stacks.avd.storage.share_access_groups
  backup              = local.config.stacks.avd.storage.backup

  tags = local.tags
}

# Preserve the existing single-pool state address and resource names.
moved {
  from = module.avd[0]
  to   = module.avd["pooled"]
}

# Send host pool diagnostics to the central Log Analytics workspace created
# by stacks/02-platform-core.
resource "azurerm_monitor_diagnostic_setting" "avd_host_pool" {
  for_each = module.avd

  name                       = "diag-${each.value.host_pool_name}"
  target_resource_id         = each.value.host_pool_id
  log_analytics_workspace_id = data.terraform_remote_state.platform_core.outputs.log_analytics_workspace_id

  enabled_log {
    category = "Checkpoint"
  }

  enabled_log {
    category = "Error"
  }

  enabled_log {
    category = "Connection"
  }
}

moved {
  from = azurerm_monitor_diagnostic_setting.avd_host_pool[0]
  to   = azurerm_monitor_diagnostic_setting.avd_host_pool["pooled"]
}

# Associates every provisioned AVD session host with the configured Data
# Collection Rule (stacks.avd.data_collection_rule_key, resolved against
# stacks/02-platform-core's stacks.operations.data_collection_rules), so
# Windows Event Log/perf ingestion is controlled per DCR rather than left
# unmanaged. Skipped entirely (empty for_each) when no key is configured
# or stacks.operations is disabled.
locals {
  avd_session_host_ids = local.avd_data_collection_rule_id == null ? {} : merge([
    for pool_key, pool in module.avd : {
      for idx, vm_id in pool.session_host_ids : "${pool_key}-${idx}" => vm_id
    }
  ]...)
}

resource "azurerm_monitor_data_collection_rule_association" "avd_session_hosts" {
  for_each = local.avd_session_host_ids

  name                    = "dcra-${each.key}"
  target_resource_id      = each.value
  data_collection_rule_id = local.avd_data_collection_rule_id
}
