# ai-foundry-secure

Deploys a secure, private-only Azure AI platform:

- Azure OpenAI (`azurerm_cognitive_account`, `kind = "OpenAI"`)
- Azure AI Search (`azurerm_search_service`)

Both have `public_network_access_enabled = false` and are reachable only
through private endpoints placed into an existing subnet (typically the
hub's shared-services subnet, rather than a dedicated spoke VNet, since
these are PaaS resources with no VM/compute footprint of their own).
Matching private DNS zones (`privatelink.openai.azure.com`,
`privatelink.search.windows.net`) are created and linked to the given
VNet, so names resolve correctly from inside that network without extra
client-side configuration.

This module pairs with `gov-policy-guardrails`'s
`deny-public-endpoints.json`, which denies any Cognitive Services/AI
Search resource left with public network access enabled - defense in
depth rather than relying on this module alone.

## Usage

```hcl
module "ai_platform" {
  source = "../../modules/platform/ai-foundry-secure"

  name_prefix         = "${local.config.global.naming.workloads.data_and_ai}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.data_and_ai}"
  resource_group_name = azurerm_resource_group.ai.name
  location            = azurerm_resource_group.ai.location

  openai_private_endpoint_subnet_id = data.terraform_remote_state.network.outputs.subnet_ids["snet-shared-services"]
  search_private_endpoint_subnet_id = data.terraform_remote_state.network.outputs.subnet_ids["snet-shared-services"]
  openai_virtual_network_id         = data.terraform_remote_state.network.outputs.virtual_network_id
  search_virtual_network_id         = data.terraform_remote_state.network.outputs.virtual_network_id

  tags = local.tags
}
```

## Inputs

See [variables.tf](./variables.tf): `name_prefix`, `resource_group_name`,
`location`, `openai_sku_name`, `search_sku`,
`openai_private_endpoint_subnet_id`, `search_private_endpoint_subnet_id`,
`openai_virtual_network_id`, `search_virtual_network_id`, `tags`.

## Outputs

| Name                  | Description                                             |
| ----------------------- | ----------------------------------------------------------- |
| openai_account_id     | Resource ID of the Azure OpenAI account                 |
| openai_endpoint       | Endpoint URL (reachable only from the private network)  |
| search_service_id     | Resource ID of the Azure AI Search service               |
| search_service_name   | Name of the Azure AI Search service                       |
