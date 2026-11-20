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
  # rather than being duplicated across every project's variables.tf.
  # Workload-specific values (CIDRs, instance numbers) stay in this
  # project's own terraform.tfvars. See
  # docs/architecture-guide.md.
  config = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))

  # Main switch: this stack's module/resources are only built when
  # stacks.platform_connectivity.enabled is true in environments/<environment>.yaml.
  # Defaults to true if the key is absent, so pre-modular system environment
  # files keep working without edits.
  is_enabled = try(local.config.stacks.platform_connectivity.enabled, true)

  tags = merge(var.tags, {
    cost_center = local.config.naming.cost_center
    owner       = local.config.naming.owner
  })
}

resource "azurerm_resource_group" "hub" {
  count = local.is_enabled ? 1 : 0

  name     = "rg-hub-${var.environment}-${local.config.core.location_short}-${var.instance}"
  location = local.config.core.location

  tags = local.tags
}

module "hub_network" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/net-hub-boundary"

  name                = "vnet-hub-${var.environment}-${local.config.core.location_short}-${var.instance}"
  resource_group_name = azurerm_resource_group.hub[0].name
  location            = azurerm_resource_group.hub[0].location
  address_space       = var.hub_address_space
  subnets             = var.hub_subnets

  enable_firewall                = true
  firewall_subnet_address_prefix = var.firewall_subnet_address_prefix
  firewall_sku_tier              = var.firewall_sku_tier

  tags = local.tags
}
