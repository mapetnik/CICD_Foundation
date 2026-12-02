# net-hub-boundary

Company-standard networking building block. Creates a VNet with one or more
subnets, each with its own Network Security Group automatically created and
associated (no subnet can be left without an NSG). Optionally deploys an
Azure Firewall plus a forced-tunneling route table, for use as the hub
network's physical boundary (previously named `network-standard`, then
`network-boundary`, then `01-core-network`; renamed again to
`net-hub-boundary` as part of the v3 modular system module renaming - see
[docs/architecture-guide.md](../../docs/architecture-guide.md)).

## Usage

```hcl
module "hub_network" {
  source              = "../../modules/02-network/net-hub-boundary"
  name                = "vnet-${local.config.global.naming.workloads.hub}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.platform_connectivity}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  address_space       = ["10.10.0.0/23"]

  enable_firewall                 = true
  firewall_subnet_address_prefix = "10.10.0.192/26"

  subnets = {
    "snet-shared-services" = {
      address_prefixes  = ["10.10.1.0/25"]
      route_via_firewall = true
      nsg_rules = [
        {
          name                       = "allow-https-inbound"
          priority                   = 100
          direction                  = "Inbound"
          access                     = "Allow"
          protocol                   = "Tcp"
          source_port_range          = "*"
          destination_port_range     = "443"
          source_address_prefix      = "VirtualNetwork"
          destination_address_prefix = "*"
        }
      ]
    }
    "snet-gateway" = {
      address_prefixes = ["10.10.0.32/27"]
    }
  }

  tags = local.tags
}
```

## Inputs

See [variables.tf](./variables.tf): `name`, `resource_group_name`, `location`,
`address_space`, `dns_servers`, `subnets` (map supporting per-subnet address
prefixes, service endpoints, delegations, NSG rules, and
`route_via_firewall`), `enable_firewall`, `firewall_subnet_address_prefix`,
`firewall_sku_tier`, `tags`.

## Outputs

| Name                 | Description                                       |
| -------------------- | -------------------------------------------------- |
| virtual_network_id   | Resource ID of the virtual network                  |
| virtual_network_name | Name of the virtual network                         |
| subnet_ids           | Map of subnet name -> subnet resource ID            |
| nsg_ids              | Map of subnet name -> associated NSG resource ID    |
| firewall_id          | Resource ID of the Azure Firewall (null if disabled) |
| firewall_private_ip  | Firewall private IP, used as spoke forced-tunnel next hop (null if disabled) |

## Firewall / forced tunneling

When `enable_firewall = true`, the module creates the mandatory
`AzureFirewallSubnet`, a Standard (or Premium) SKU Azure Firewall, and a
route table sending `0.0.0.0/0` to the firewall's private IP. Any subnet in
`var.subnets` with `route_via_firewall = true` gets that route table
associated - typically every subnet except the gateway/firewall subnets
themselves. Spoke VNets (workload stacks) do not enable the firewall
locally; they peer to the hub and rely on this hub-side firewall plus their
own route table pointing at `firewall_private_ip` (see
`stacks/02-network`'s
outputs) for egress filtering.
