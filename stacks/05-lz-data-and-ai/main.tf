# 05-lz-data-and-ai
#
# Secure Azure OpenAI + AI Search platform. Private endpoints are placed
# directly into the hub's existing shared-services subnet (via
# 03-platform-connectivity's state) rather than a dedicated spoke VNet +
# peering — these are PaaS resources with no VM/compute footprint, so
# there is no workload network of their own to peer.
locals {
  config     = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))
  is_enabled = try(local.config.stacks.data_and_ai.enabled, true)
}

data "terraform_remote_state" "network" {
  backend = "azurerm"

  config = {
    use_oidc              = true
    resource_group_name   = local.config.state.resource_group_name
    storage_account_name  = local.config.state.storage_account_name
    container_name        = local.config.state.container_name
    key                   = "03-platform-connectivity.tfstate"
  }
}

resource "azurerm_resource_group" "ai" {
  count = local.is_enabled ? 1 : 0

  name     = "rg-ai-${var.environment}-${var.location_short}-${var.instance}"
  location = var.location

  tags = var.tags
}

module "ai_platform" {
  count  = local.is_enabled ? 1 : 0
  source = "../../modules/ai-foundry-secure"

  name_prefix         = "ai-${var.environment}-${var.location_short}-${var.instance}"
  resource_group_name = azurerm_resource_group.ai[0].name
  location            = azurerm_resource_group.ai[0].location

  openai_sku_name = var.openai_sku_name
  search_sku      = var.search_sku

  private_endpoint_subnet_id = data.terraform_remote_state.network.outputs.subnet_ids["snet-shared-services"]
  virtual_network_id         = data.terraform_remote_state.network.outputs.virtual_network_id

  tags = var.tags
}
