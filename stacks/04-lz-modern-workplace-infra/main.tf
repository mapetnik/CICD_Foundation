# stacks/04-lz-modern-workplace-infra
#
# Merges the former 04-lz-modern-workplace-infra and 04-lz-modern-workplace-infra into a single "modern
# workplace" landing-zone stack, per the v3 Master-Blueprint. Each
# workload keeps its own independent Hauptschalter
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

  tags = merge(var.tags, {
    cost_center = local.config.naming.cost_center
    owner       = local.config.naming.owner
  })
}

data "terraform_remote_state" "network" {
  backend = "azurerm"

  config = {
    use_oidc             = true
    resource_group_name  = local.config.state.resource_group_name
    storage_account_name = local.config.state.storage_account_name
    container_name       = local.config.state.container_name
    key                  = "03-platform-connectivity.tfstate"
  }
}

data "terraform_remote_state" "platform_core" {
  backend = "azurerm"

  config = {
    use_oidc             = true
    resource_group_name  = local.config.state.resource_group_name
    storage_account_name = local.config.state.storage_account_name
    container_name       = local.config.state.container_name
    key                  = "02-platform-core.tfstate"
  }
}

# =============================================================================
# Windows 365 (formerly 04-lz-modern-workplace-infra)
# =============================================================================

resource "azurerm_resource_group" "w365" {
  count = local.is_w365_enabled ? 1 : 0

  name     = "rg-w365-${var.environment}-${local.config.core.location_short}-${var.instance}"
  location = local.config.core.location

  tags = local.tags
}

module "w365_spoke_network" {
  count  = local.is_w365_enabled ? 1 : 0
  source = "../../modules/net-hub-boundary"

  name                = "vnet-w365-${var.environment}-${local.config.core.location_short}-${var.instance}"
  resource_group_name = azurerm_resource_group.w365[0].name
  location            = azurerm_resource_group.w365[0].location
  address_space       = var.w365_spoke_address_space
  subnets             = var.w365_spoke_subnets

  # The spoke has no firewall of its own; it relies on the hub's firewall
  # via peering + its own route table below.
  enable_firewall = false

  tags = local.tags
}

resource "azurerm_virtual_network_peering" "w365_spoke_to_hub" {
  count = local.is_w365_enabled ? 1 : 0

  name                      = "peer-w365-to-hub"
  resource_group_name       = azurerm_resource_group.w365[0].name
  virtual_network_name      = module.w365_spoke_network[0].virtual_network_name
  remote_virtual_network_id = data.terraform_remote_state.network.outputs.virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit         = false
  use_remote_gateways           = false
}

resource "azurerm_virtual_network_peering" "hub_to_w365_spoke" {
  count = local.is_w365_enabled ? 1 : 0

  name                      = "peer-hub-to-w365"
  resource_group_name       = data.terraform_remote_state.network.outputs.resource_group_name
  virtual_network_name      = data.terraform_remote_state.network.outputs.virtual_network_name
  remote_virtual_network_id = module.w365_spoke_network[0].virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit         = true
  use_remote_gateways           = false
}

resource "azurerm_route_table" "w365_spoke_forced_tunnel" {
  count = local.is_w365_enabled ? 1 : 0

  name                = "rt-w365-to-hub-fw"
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

  name_prefix                   = "w365-${var.environment}-${local.config.core.location_short}"
  resource_group_name           = azurerm_resource_group.w365[0].name
  location                      = azurerm_resource_group.w365[0].location
  fslogix_storage_account_name  = var.fslogix_storage_account_name
  subnet_id                     = module.w365_spoke_network[0].subnet_ids["snet-w365"]
  cloud_pc_user_group_object_id = var.cloud_pc_user_group_object_id

  enable_network_connection            = var.enable_network_connection
  virtual_network_id                   = module.w365_spoke_network[0].virtual_network_id
  network_connection_resource_group_id = azurerm_resource_group.w365[0].id
  ad_domain_name                        = var.ad_domain_name
  organizational_unit                   = var.organizational_unit
  domain_join_type                      = var.domain_join_type

  tags = local.tags
}

# =============================================================================
# Azure Virtual Desktop (formerly 04-lz-modern-workplace-infra)
# =============================================================================

resource "azurerm_resource_group" "avd" {
  count = local.is_avd_enabled ? 1 : 0

  name     = "rg-avd-${var.environment}-${local.config.core.location_short}-${var.instance}"
  location = local.config.core.location

  tags = local.tags
}

module "avd_spoke_network" {
  count  = local.is_avd_enabled ? 1 : 0
  source = "../../modules/net-hub-boundary"

  name                = "vnet-avd-${var.environment}-${local.config.core.location_short}-${var.instance}"
  resource_group_name = azurerm_resource_group.avd[0].name
  location            = azurerm_resource_group.avd[0].location
  address_space       = var.avd_spoke_address_space
  subnets             = var.avd_spoke_subnets

  enable_firewall = false

  tags = local.tags
}

resource "azurerm_virtual_network_peering" "avd_spoke_to_hub" {
  count = local.is_avd_enabled ? 1 : 0

  name                      = "peer-avd-to-hub"
  resource_group_name       = azurerm_resource_group.avd[0].name
  virtual_network_name      = module.avd_spoke_network[0].virtual_network_name
  remote_virtual_network_id = data.terraform_remote_state.network.outputs.virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit         = false
  use_remote_gateways           = false
}

resource "azurerm_virtual_network_peering" "hub_to_avd_spoke" {
  count = local.is_avd_enabled ? 1 : 0

  name                      = "peer-hub-to-avd"
  resource_group_name       = data.terraform_remote_state.network.outputs.resource_group_name
  virtual_network_name      = data.terraform_remote_state.network.outputs.virtual_network_name
  remote_virtual_network_id = module.avd_spoke_network[0].virtual_network_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
  allow_gateway_transit         = true
  use_remote_gateways           = false
}

resource "azurerm_route_table" "avd_spoke_forced_tunnel" {
  count = local.is_avd_enabled ? 1 : 0

  name                = "rt-avd-to-hub-fw"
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
  count  = local.is_avd_enabled ? 1 : 0
  source = "../../modules/mw-avd"

  name_prefix         = "avd-${var.environment}-${local.config.core.location_short}"
  resource_group_name = azurerm_resource_group.avd[0].name
  location            = azurerm_resource_group.avd[0].location

  friendly_name = var.avd_friendly_name
  description   = var.avd_description

  host_pool_type        = var.avd_host_pool_type
  load_balancer_type    = var.avd_load_balancer_type
  max_sessions_per_host = var.avd_max_sessions_per_host
  start_vm_on_connect   = var.avd_start_vm_on_connect
  validate_environment  = var.avd_validate_environment

  registration_token_expiration = var.avd_registration_token_expiration

  session_host_count   = var.avd_session_host_count
  subnet_id            = module.avd_spoke_network[0].subnet_ids["snet-avd"]
  session_host_vm_size = var.avd_session_host_vm_size
  local_admin_username = var.avd_local_admin_username

  tags = local.tags
}

# Send host pool diagnostics to the central Log Analytics workspace created
# by stacks/02-platform-core.
resource "azurerm_monitor_diagnostic_setting" "avd_host_pool" {
  count = local.is_avd_enabled ? 1 : 0

  name                       = "diag-${module.avd[0].host_pool_name}"
  target_resource_id         = module.avd[0].host_pool_id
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
