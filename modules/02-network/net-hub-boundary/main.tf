# Company-standard networking building block: a VNet with one or more
# subnets, each protected by its own Network Security Group. Every subnet
# gets an NSG by default (a company standard baseline deny-by-default rule
# set, extendable via per-subnet nsg_rules), association is handled
# automatically so callers never forget to attach the NSG.
#
# When enable_firewall is true, also deploys an Azure Firewall in a
# dedicated AzureFirewallSubnet, plus a route table forcing 0.0.0.0/0 from
# any subnet with route_via_firewall = true through the firewall's private
# IP (hub-and-spoke "forced tunneling" pattern).
resource "azurerm_virtual_network" "this" {
  name                = var.name
  resource_group_name = var.resource_group_name
  location            = var.location
  address_space       = var.address_space
  dns_servers         = var.dns_servers

  tags = var.tags
}

resource "azurerm_subnet" "this" {
  for_each = var.subnets

  name                              = each.key
  resource_group_name               = var.resource_group_name
  virtual_network_name              = azurerm_virtual_network.this.name
  address_prefixes                  = each.value.address_prefixes
  service_endpoints                 = each.value.service_endpoints
  private_endpoint_network_policies = each.value.private_endpoint_network_policies

  dynamic "delegation" {
    for_each = each.value.delegation != null ? [each.value.delegation] : []
    content {
      name = delegation.value.name
      service_delegation {
        name    = delegation.value.service_name
        actions = delegation.value.actions
      }
    }
  }
}

resource "azurerm_network_security_group" "this" {
  for_each = { for name, subnet in var.subnets : name => subnet if !contains(["AzureBastionSubnet", "GatewaySubnet", "AzureFirewallSubnet"], name) && !subnet.use_managed_nsg }

  name                = var.include_vnet_name_in_nsg ? "nsg-${var.name}-${each.key}" : "nsg-${each.key}"
  resource_group_name = var.resource_group_name
  location            = var.location

  dynamic "security_rule" {
    for_each = each.value.nsg_rules
    content {
      name                       = security_rule.value.name
      priority                   = security_rule.value.priority
      direction                  = security_rule.value.direction
      access                     = security_rule.value.access
      protocol                   = security_rule.value.protocol
      source_port_range          = security_rule.value.source_port_range
      destination_port_range     = security_rule.value.destination_port_range
      source_address_prefix      = security_rule.value.source_address_prefix
      destination_address_prefix = security_rule.value.destination_address_prefix
    }
  }

  tags = var.tags
}

resource "azurerm_subnet_network_security_group_association" "this" {
  for_each = azurerm_network_security_group.this

  subnet_id                 = azurerm_subnet.this[each.key].id
  network_security_group_id = azurerm_network_security_group.this[each.key].id
}

data "azurerm_monitor_diagnostic_categories" "vnet" {
  count       = var.diagnostic_workspace_id == null ? 0 : 1
  resource_id = azurerm_virtual_network.this.id
}

resource "azurerm_monitor_diagnostic_setting" "vnet" {
  count                      = var.diagnostic_workspace_id == null ? 0 : 1
  name                       = "diag-${var.name}"
  target_resource_id         = azurerm_virtual_network.this.id
  log_analytics_workspace_id = var.diagnostic_workspace_id

  dynamic "enabled_log" {
    for_each = data.azurerm_monitor_diagnostic_categories.vnet[0].log_category_types
    content {
      category = enabled_log.value
    }
  }
  dynamic "enabled_metric" {
    for_each = data.azurerm_monitor_diagnostic_categories.vnet[0].metrics
    content {
      category = enabled_metric.value
    }
  }
}

# --- Azure Firewall + forced tunneling (hub boundary) ---------------------

resource "azurerm_public_ip" "firewall" {
  count = var.enable_firewall ? 1 : 0

  name                = "pip-fw-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.location
  allocation_method   = "Static"
  sku                 = "Standard"

  tags = var.tags
}

resource "azurerm_subnet" "firewall" {
  count = var.enable_firewall ? 1 : 0

  name                 = "AzureFirewallSubnet"
  resource_group_name  = var.resource_group_name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [var.firewall_subnet_address_prefix]
}

resource "azurerm_firewall" "this" {
  count = var.enable_firewall ? 1 : 0

  name                = "fw-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku_name            = "AZFW_VNet"
  sku_tier            = var.firewall_sku_tier

  ip_configuration {
    name                 = "fw-ipconfig"
    subnet_id            = azurerm_subnet.firewall[0].id
    public_ip_address_id = azurerm_public_ip.firewall[0].id
  }

  firewall_policy_id = var.firewall_policy_id

  tags = var.tags
}

# Forced-tunneling route table: any subnet opting in via
# route_via_firewall = true gets its default route sent to the firewall's
# private IP instead of the Azure default system route.
resource "azurerm_route_table" "firewall_forced_tunnel" {
  count = var.enable_firewall ? 1 : 0

  name                = "rt-fw-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.location

  route {
    name                   = "default-via-firewall"
    address_prefix         = "0.0.0.0/0"
    next_hop_type          = "VirtualAppliance"
    next_hop_in_ip_address = azurerm_firewall.this[0].ip_configuration[0].private_ip_address
  }

  tags = var.tags
}

resource "azurerm_subnet_route_table_association" "firewall_forced_tunnel" {
  for_each = var.enable_firewall ? { for k, v in var.subnets : k => v if v.route_via_firewall } : {}

  subnet_id      = azurerm_subnet.this[each.key].id
  route_table_id = azurerm_route_table.firewall_forced_tunnel[0].id
}
