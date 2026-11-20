# Secure Azure AI platform: Azure OpenAI (via azurerm_cognitive_account,
# kind = "OpenAI") and Azure AI Search, both with public network access
# disabled and reachable only through private endpoints injected into an
# existing subnet (typically the hub's shared-services subnet). Matching
# private DNS zones are linked to the given VNet so name resolution for
# the private endpoints works without extra client configuration.
resource "azurerm_cognitive_account" "openai" {
  name                = "${var.name_prefix}-openai"
  resource_group_name = var.resource_group_name
  location            = var.location
  kind                = "OpenAI"
  sku_name            = var.openai_sku_name

  custom_subdomain_name         = "${var.name_prefix}-openai"
  public_network_access_enabled = false

  tags = var.tags
}

resource "azurerm_search_service" "this" {
  name                = "${var.name_prefix}-search"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = var.search_sku

  public_network_access_enabled = false

  tags = var.tags
}

resource "azurerm_private_dns_zone" "openai" {
  name                = "privatelink.openai.azure.com"
  resource_group_name = var.resource_group_name

  tags = var.tags
}

resource "azurerm_private_dns_zone" "search" {
  name                = "privatelink.search.windows.net"
  resource_group_name = var.resource_group_name

  tags = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "openai" {
  name                  = "${var.name_prefix}-openai-link"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.openai.name
  virtual_network_id    = var.virtual_network_id

  tags = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "search" {
  name                  = "${var.name_prefix}-search-link"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.search.name
  virtual_network_id    = var.virtual_network_id

  tags = var.tags
}

resource "azurerm_private_endpoint" "openai" {
  name                = "${var.name_prefix}-openai-pe"
  resource_group_name = var.resource_group_name
  location            = var.location
  subnet_id           = var.private_endpoint_subnet_id

  private_service_connection {
    name                           = "${var.name_prefix}-openai-psc"
    private_connection_resource_id = azurerm_cognitive_account.openai.id
    subresource_names              = ["account"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "openai-dns-zone-group"
    private_dns_zone_ids = [azurerm_private_dns_zone.openai.id]
  }

  tags = var.tags
}

resource "azurerm_private_endpoint" "search" {
  name                = "${var.name_prefix}-search-pe"
  resource_group_name = var.resource_group_name
  location            = var.location
  subnet_id           = var.private_endpoint_subnet_id

  private_service_connection {
    name                           = "${var.name_prefix}-search-psc"
    private_connection_resource_id = azurerm_search_service.this.id
    subresource_names              = ["searchService"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "search-dns-zone-group"
    private_dns_zone_ids = [azurerm_private_dns_zone.search.id]
  }

  tags = var.tags
}
