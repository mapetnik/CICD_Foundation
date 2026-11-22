# --- Azure Firewall Policy (basic outbound traffic guardrails) -------------
#
# Associated with the hub's Azure Firewall via modules/net-hub-boundary's
# firewall_policy_id input, rather than being created inside that module,
# so the policy (and its rule collections) can evolve independently of
# the firewall resource itself.
resource "azurerm_firewall_policy" "this" {
  count = var.firewall_policy.enabled ? 1 : 0

  name                = "fwpol-${var.name_prefix}"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = var.firewall_policy.sku

  tags = var.tags
}

resource "azurerm_firewall_policy_rule_collection_group" "outbound" {
  count = var.firewall_policy.enabled && length(var.firewall_policy.outbound_rules) > 0 ? 1 : 0

  name               = "rcg-${var.name_prefix}-outbound"
  firewall_policy_id = azurerm_firewall_policy.this[0].id
  priority           = 500

  network_rule_collection {
    name     = "outbound-network-rules"
    priority = 500
    action   = "Allow"

    dynamic "rule" {
      for_each = var.firewall_policy.outbound_rules

      content {
        name                  = rule.value.name
        protocols             = rule.value.protocols
        source_addresses      = rule.value.source_addresses
        destination_addresses = rule.value.destination_addresses
        destination_ports     = rule.value.destination_ports
      }
    }
  }
}

# --- Azure Bastion (secure, private administrative access) -----------------
#
# Requires a dedicated "AzureBastionSubnet" (exact, reserved name) in the
# hub VNet; created here rather than via the subnets map in
# modules/net-hub-boundary since Bastion's subnet has that platform-fixed
# name requirement.
resource "azurerm_public_ip" "bastion" {
  count = var.bastion.enabled ? 1 : 0

  name                = "pip-bas-${var.name_prefix}"
  resource_group_name = var.resource_group_name
  location            = var.location
  allocation_method   = "Static"
  sku                 = "Standard"

  tags = var.tags
}

resource "azurerm_subnet" "bastion" {
  count = var.bastion.enabled ? 1 : 0

  name                 = "AzureBastionSubnet"
  resource_group_name  = var.resource_group_name
  virtual_network_name = var.virtual_network_name
  address_prefixes     = [var.bastion.subnet_address_prefix]
}

resource "azurerm_bastion_host" "this" {
  count = var.bastion.enabled ? 1 : 0

  name                = "bas-${var.name_prefix}"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = var.bastion.sku

  ip_configuration {
    name                 = "bastion-ipconfig"
    subnet_id            = azurerm_subnet.bastion[0].id
    public_ip_address_id = azurerm_public_ip.bastion[0].id
  }

  tags = var.tags
}
