terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm" }
  }
}

variable "name" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "virtual_network_name" { type = string }
variable "subnet_ids" { type = map(string) }
variable "tags" { type = map(string) }
variable "egress" {
  type = object({
    mode                 = string
    subnet_names         = optional(set(string), [])
    prefix_length        = optional(number, 28)
    public_ip_count      = optional(number, 0)
    idle_timeout_minutes = optional(number, 4)
    azure_firewall = optional(object({
      subnet_cidr            = string
      sku_tier               = optional(string)
      management_subnet_cidr = optional(string)
      egress_fqdn_allowlist = map(object({
        source_cidrs = list(string)
        fqdns        = list(string)
        inspect_tls  = optional(bool, false)
      }))
      tls_inspection = optional(object({
        identity_id           = string
        certificate_secret_id = string
      }))
    }))
    nva = optional(object({
      vendor             = optional(string)
      subnet_name        = string
      subnet_cidr        = string
      private_ip_address = optional(string)
      vm_size            = optional(string)
      admin_username     = optional(string)
      ssh_public_key     = optional(string)
      source_cidrs       = optional(list(string), [])
      use_managed_nsg    = optional(bool, false)
      managed_nsg_id     = optional(string)
      image = optional(object({
        publisher = string
        offer     = string
        sku       = string
        version   = string
      }))
      image_id = optional(string)
      marketplace_plan = optional(object({
        publisher = string
        product   = string
        name      = string
      }))
      ha = optional(object({ probe_port = number }))
    }))
  })
  validation {
    condition = (contains(["none", "nat_gateway", "azure_firewall", "nva"], var.egress.mode) &&
      (var.egress.mode != "nat_gateway" || length(var.egress.subnet_names) > 0) &&
      (var.egress.mode != "azure_firewall" || try(can(cidrnetmask(var.egress.azure_firewall.subnet_cidr)) &&
        tonumber(split("/", var.egress.azure_firewall.subnet_cidr)[1]) <= 26 &&
        length(var.egress.azure_firewall.egress_fqdn_allowlist) > 0 &&
        alltrue([for rule in values(var.egress.azure_firewall.egress_fqdn_allowlist) :
      !rule.inspect_tls || var.egress.azure_firewall.tls_inspection != null]), false)) &&
      (var.egress.mode != "nva" || try(contains(["fortigate", "paloalto", "opnsense", "custom"], var.egress.nva.vendor) &&
        (var.egress.nva.image == null) != (var.egress.nva.image_id == null) &&
        alltrue([for value in [var.egress.nva.vm_size, var.egress.nva.admin_username, var.egress.nva.ssh_public_key] :
    length(trimspace(value)) > 0]) && length(var.egress.nva.source_cidrs) > 0, false)))
    error_message = "Select a supported egress mode and supply only the active appliance's required configuration."
  }
}

locals {
  firewall      = var.egress.mode == "azure_firewall"
  nva           = var.egress.mode == "nva"
  nat           = contains(["nat_gateway", "nva"], var.egress.mode)
  ha            = local.nva && try(var.egress.nva.ha != null, false)
  node_count    = local.nva ? (local.ha ? 2 : 1) : 0
  firewall_tier = local.firewall ? coalesce(var.egress.azure_firewall.sku_tier, var.egress.azure_firewall.tls_inspection == null ? "Standard" : "Premium") : null
  next_hop = local.firewall ? azurerm_firewall.egress[0].ip_configuration[0].private_ip_address : (
    local.ha ? cidrhost(var.egress.nva.subnet_cidr, 6) :
    local.nva ? azurerm_network_interface.nva[0].private_ip_address : null
  )
}

resource "azurerm_public_ip_prefix" "nat" {
  count               = local.nat && var.egress.public_ip_count == 0 ? 1 : 0
  name                = "${var.name}-nat-prefix"
  location            = var.location
  resource_group_name = var.resource_group_name
  sku                 = "Standard"
  prefix_length       = var.egress.prefix_length
  tags                = var.tags
}

resource "azurerm_nat_gateway" "egress" {
  count                   = local.nat ? 1 : 0
  name                    = "${var.name}-nat"
  location                = var.location
  resource_group_name     = var.resource_group_name
  sku_name                = "Standard"
  idle_timeout_in_minutes = var.egress.idle_timeout_minutes
  tags                    = var.tags
}

resource "azurerm_nat_gateway_public_ip_prefix_association" "egress" {
  count               = length(azurerm_public_ip_prefix.nat)
  nat_gateway_id      = azurerm_nat_gateway.egress[0].id
  public_ip_prefix_id = azurerm_public_ip_prefix.nat[0].id
}

resource "azurerm_public_ip" "nat" {
  count               = local.nat ? var.egress.public_ip_count : 0
  name                = "${var.name}-nat-ip-${count.index + 1}"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "Standard"
  allocation_method   = "Static"
  tags                = var.tags
}

resource "azurerm_nat_gateway_public_ip_association" "egress" {
  count                = length(azurerm_public_ip.nat)
  nat_gateway_id       = azurerm_nat_gateway.egress[0].id
  public_ip_address_id = azurerm_public_ip.nat[count.index].id
}

resource "azurerm_subnet_nat_gateway_association" "workload" {
  for_each       = var.egress.mode == "nat_gateway" ? var.egress.subnet_names : toset([])
  subnet_id      = var.subnet_ids[each.key]
  nat_gateway_id = azurerm_nat_gateway.egress[0].id
}

resource "azurerm_subnet_nat_gateway_association" "nva" {
  count          = local.nva ? 1 : 0
  subnet_id      = azurerm_subnet.nva[0].id
  nat_gateway_id = azurerm_nat_gateway.egress[0].id
}

resource "azurerm_subnet" "firewall" {
  count                = local.firewall ? 1 : 0
  name                 = "AzureFirewallSubnet"
  resource_group_name  = var.resource_group_name
  virtual_network_name = var.virtual_network_name
  address_prefixes     = [var.egress.azure_firewall.subnet_cidr]
}

resource "azurerm_public_ip" "firewall" {
  count               = local.firewall ? 1 : 0
  name                = "${var.name}-fw-ip"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "Standard"
  allocation_method   = "Static"
  tags                = var.tags
}

resource "azurerm_subnet" "firewall_management" {
  count                = local.firewall_tier == "Basic" ? 1 : 0
  name                 = "AzureFirewallManagementSubnet"
  resource_group_name  = var.resource_group_name
  virtual_network_name = var.virtual_network_name
  address_prefixes     = [var.egress.azure_firewall.management_subnet_cidr]
}

resource "azurerm_public_ip" "firewall_management" {
  count               = local.firewall_tier == "Basic" ? 1 : 0
  name                = "${var.name}-fw-management-ip"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "Standard"
  allocation_method   = "Static"
  tags                = var.tags
}

resource "azurerm_firewall_policy" "egress" {
  count                    = local.firewall ? 1 : 0
  name                     = "${var.name}-egress"
  location                 = var.location
  resource_group_name      = var.resource_group_name
  sku                      = local.firewall_tier
  threat_intelligence_mode = local.firewall_tier == "Basic" ? "Alert" : "Deny"
  tags                     = var.tags

  dynamic "identity" {
    for_each = var.egress.azure_firewall.tls_inspection[*]
    content {
      type         = "UserAssigned"
      identity_ids = [identity.value.identity_id]
    }
  }

  dynamic "tls_certificate" {
    for_each = var.egress.azure_firewall.tls_inspection[*]
    content {
      name                = "egress-ca"
      key_vault_secret_id = tls_certificate.value.certificate_secret_id
    }
  }
}

resource "azurerm_firewall_policy_rule_collection_group" "egress" {
  count              = local.firewall ? 1 : 0
  name               = "egress"
  firewall_policy_id = azurerm_firewall_policy.egress[0].id
  priority           = 300

  application_rule_collection {
    name     = "approved-https"
    priority = 300
    action   = "Allow"
    dynamic "rule" {
      for_each = var.egress.azure_firewall.egress_fqdn_allowlist
      content {
        name              = rule.key
        source_addresses  = rule.value.source_cidrs
        destination_fqdns = rule.value.fqdns
        terminate_tls     = rule.value.inspect_tls
        protocols {
          type = "Https"
          port = 443
        }
      }
    }
  }
}

resource "azurerm_firewall" "egress" {
  count               = local.firewall ? 1 : 0
  name                = "${var.name}-fw"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku_name            = "AZFW_VNet"
  sku_tier            = azurerm_firewall_policy.egress[0].sku
  firewall_policy_id  = azurerm_firewall_policy.egress[0].id
  tags                = var.tags
  ip_configuration {
    name                 = "egress"
    subnet_id            = azurerm_subnet.firewall[0].id
    public_ip_address_id = azurerm_public_ip.firewall[0].id
  }
  dynamic "management_ip_configuration" {
    for_each = azurerm_subnet.firewall_management
    content {
      name                 = "management"
      subnet_id            = management_ip_configuration.value.id
      public_ip_address_id = azurerm_public_ip.firewall_management[management_ip_configuration.key].id
    }
  }
}

resource "azurerm_subnet" "nva" {
  count                = local.nva ? 1 : 0
  name                 = var.egress.nva.subnet_name
  resource_group_name  = var.resource_group_name
  virtual_network_name = var.virtual_network_name
  address_prefixes     = [var.egress.nva.subnet_cidr]
}

resource "azurerm_network_security_group" "nva" {
  count               = local.nva && !try(var.egress.nva.use_managed_nsg, false) ? 1 : 0
  name                = "${var.name}-nva"
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags
  security_rule {
    name                       = "workload-transit"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefixes    = var.egress.nva.source_cidrs
    destination_address_prefix = "*"
  }
  dynamic "security_rule" {
    for_each = var.egress.nva.ha[*]
    content {
      name                       = "health-probe"
      priority                   = 110
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_port_range          = "*"
      destination_port_range     = tostring(security_rule.value.probe_port)
      source_address_prefix      = "AzureLoadBalancer"
      destination_address_prefix = "*"
    }
  }
  security_rule {
    name                       = "deny-other-inbound"
    priority                   = 120
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "nva" {
  count                     = local.nva ? 1 : 0
  subnet_id                 = azurerm_subnet.nva[0].id
  network_security_group_id = var.egress.nva.use_managed_nsg ? var.egress.nva.managed_nsg_id : azurerm_network_security_group.nva[0].id
}

resource "azurerm_network_interface" "nva" {
  count                 = local.node_count
  name                  = "${var.name}-nva-${count.index + 1}"
  location              = var.location
  resource_group_name   = var.resource_group_name
  ip_forwarding_enabled = true
  tags                  = var.tags
  ip_configuration {
    name                          = "inside"
    subnet_id                     = azurerm_subnet.nva[0].id
    private_ip_address_allocation = "Static"
    private_ip_address            = count.index == 0 ? coalesce(var.egress.nva.private_ip_address, cidrhost(var.egress.nva.subnet_cidr, 4)) : cidrhost(var.egress.nva.subnet_cidr, 5)
  }
}

resource "azurerm_linux_virtual_machine" "nva" {
  count                           = local.node_count
  name                            = azurerm_network_interface.nva[count.index].name
  resource_group_name             = var.resource_group_name
  location                        = var.location
  size                            = var.egress.nva.vm_size
  admin_username                  = var.egress.nva.admin_username
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.nva[count.index].id]
  source_image_id                 = var.egress.nva.image_id
  tags                            = var.tags
  admin_ssh_key {
    username   = var.egress.nva.admin_username
    public_key = var.egress.nva.ssh_public_key
  }
  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
  }
  dynamic "source_image_reference" {
    for_each = var.egress.nva.image[*]
    content {
      publisher = source_image_reference.value.publisher
      offer     = source_image_reference.value.offer
      sku       = source_image_reference.value.sku
      version   = source_image_reference.value.version
    }
  }
  dynamic "plan" {
    for_each = var.egress.nva.marketplace_plan[*]
    content {
      publisher = plan.value.publisher
      product   = plan.value.product
      name      = plan.value.name
    }
  }
}

resource "azurerm_lb" "nva" {
  count               = local.ha ? 1 : 0
  name                = "${var.name}-nva"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "Standard"
  tags                = var.tags
  frontend_ip_configuration {
    name                          = "inside"
    subnet_id                     = azurerm_subnet.nva[0].id
    private_ip_address_allocation = "Static"
    private_ip_address            = local.next_hop
  }
}

resource "azurerm_lb_backend_address_pool" "nva" {
  count           = local.ha ? 1 : 0
  name            = "appliances"
  loadbalancer_id = azurerm_lb.nva[0].id
}

resource "azurerm_network_interface_backend_address_pool_association" "nva" {
  count                   = local.ha ? local.node_count : 0
  network_interface_id    = azurerm_network_interface.nva[count.index].id
  ip_configuration_name   = "inside"
  backend_address_pool_id = azurerm_lb_backend_address_pool.nva[0].id
}

resource "azurerm_lb_probe" "nva" {
  count           = local.ha ? 1 : 0
  name            = "health"
  loadbalancer_id = azurerm_lb.nva[0].id
  port            = var.egress.nva.ha.probe_port
  protocol        = "Tcp"
}

resource "azurerm_lb_rule" "nva" {
  count                          = local.ha ? 1 : 0
  name                           = "ha-ports"
  loadbalancer_id                = azurerm_lb.nva[0].id
  frontend_ip_configuration_name = "inside"
  backend_address_pool_ids       = [azurerm_lb_backend_address_pool.nva[0].id]
  probe_id                       = azurerm_lb_probe.nva[0].id
  protocol                       = "All"
  frontend_port                  = 0
  backend_port                   = 0
  floating_ip_enabled            = true
}

resource "azurerm_route_table" "egress" {
  count               = (local.firewall || local.nva) && length(var.egress.subnet_names) > 0 ? 1 : 0
  name                = "${var.name}-egress"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
  route {
    name                   = "default-via-appliance"
    address_prefix         = "0.0.0.0/0"
    next_hop_type          = "VirtualAppliance"
    next_hop_in_ip_address = local.next_hop
  }
}

resource "azurerm_subnet_route_table_association" "egress" {
  for_each       = local.firewall || local.nva ? var.egress.subnet_names : toset([])
  subnet_id      = var.subnet_ids[each.key]
  route_table_id = azurerm_route_table.egress[0].id
}

output "egress_next_hop_ip" { value = local.next_hop }
output "firewall_id" { value = try(azurerm_firewall.egress[0].id, null) }
output "nva_id" { value = try(azurerm_linux_virtual_machine.nva[0].id, null) }
