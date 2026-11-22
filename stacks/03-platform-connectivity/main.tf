# 03-platform-connectivity
#
# Base infrastructure shared by all workloads: the hub virtual network with
# its standard subnets/NSGs and an Azure Firewall with forced tunneling.
# Other stacks (e.g. 04-lz-modern-workplace-infra) read this stack's outputs via
# terraform_remote_state to peer their spoke VNets to the hub and route
# egress through its firewall. Central Log Analytics lives in
# 02-platform-core, not here, so this stack can be fully disabled
# (environments/<environment>.yaml's stacks.platform_connectivity.enabled) without
# taking down shared logging.
locals {
  # Single Source of Truth: core/cross-cutting values (region, naming,
  # cost-center/owner tags) come from environments/<environment>.yaml
  # rather than being duplicated across stack variable files. See
  # docs/architecture-guide.md.
  config = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))

  # Main switch: this stack's module/resources are only built when
  # stacks.platform_connectivity.enabled is true in environments/<environment>.yaml.
  # Defaults to true if the key is absent, so pre-modular system environment
  # files keep working without edits.
  is_enabled = try(local.config.stacks.platform_connectivity.enabled, true)

  # Firewall policy + Bastion are an independently togglable add-on to the
  # always-created hub network, following the same Main switch pattern.
  security_enabled = local.is_enabled && try(local.config.stacks.security.enabled, false)

  tags = merge(local.config.global.tags, local.config.global.stack_tags.platform_connectivity, {
    cost_center = local.config.global.tags.cost_center
    owner       = local.config.global.tags.owner
    environment = local.config.global.environment
  })
}

resource "azurerm_resource_group" "hub" {
  count = local.is_enabled ? 1 : 0

  name     = "rg-${local.config.global.naming.workloads.hub}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.platform_connectivity}"
  location = local.config.global.location

  tags = local.tags
}

# Created ahead of the hub network so its firewall_policy_id can be wired
# into modules.hub_network's firewall; the Bastion subnet (which needs
# the hub VNet's name) still only depends on hub_network's own virtual
# network resource, so there is no module-level cycle.
module "security" {
  count  = local.security_enabled ? 1 : 0
  source = "../../modules/core-security"

  name_prefix          = "${local.config.global.naming.workloads.hub}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.platform_connectivity}"
  resource_group_name  = azurerm_resource_group.hub[0].name
  location             = azurerm_resource_group.hub[0].location
  virtual_network_name = module.hub_network[0].virtual_network_name

  firewall_policy = try(local.config.stacks.security.firewall_policy, { enabled = false })
  bastion         = try(local.config.stacks.security.bastion, { enabled = false })

  tags = local.tags
}

module "hub_network" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/net-hub-boundary"

  name                = "vnet-${local.config.global.naming.workloads.hub}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.platform_connectivity}"
  resource_group_name = azurerm_resource_group.hub[0].name
  location            = azurerm_resource_group.hub[0].location
  address_space       = local.config.stacks.platform_connectivity.hub_address_space
  subnets             = local.config.stacks.platform_connectivity.hub_subnets

  enable_firewall                = true
  firewall_subnet_address_prefix = local.config.stacks.platform_connectivity.firewall_subnet_address_prefix
  firewall_sku_tier              = local.config.stacks.platform_connectivity.firewall_sku_tier
  firewall_policy_id             = local.security_enabled ? module.security[0].firewall_policy_id : null

  tags = local.tags
}
