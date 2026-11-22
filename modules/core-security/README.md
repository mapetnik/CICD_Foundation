# core-security

Provisions platform-level network security controls on top of the hub
network created by [`net-hub-boundary`](/modules/net-hub-boundary/README.md):

- An `azurerm_firewall_policy` with a single outbound network rule
  collection, attached to the hub's `azurerm_firewall` via its
  `firewall_policy_id` input. Everything not explicitly allowed is denied
  by Azure Firewall's default-deny behaviour.
- An `azurerm_bastion_host` for secure, private administrative (RDP/SSH)
  access to infrastructure VMs, with its own dedicated
  `AzureBastionSubnet` (the platform-reserved subnet name Bastion
  requires) carved out of the hub VNet.

Both features are independently toggleable; either can be enabled on its
own.

## Why a module

Keeps outbound traffic policy and administrative access as a reusable,
YAML-driven platform concern, following
[docs/module-implementation-guide.md](/docs/module-implementation-guide.md).

## YAML schema

Configured under `stacks.security` in `environments/<environment>.yaml`,
consumed by `stacks/03-platform-connectivity`:

```yaml
stacks:
  security:
    firewall_policy:
      enabled: true
      sku: "Standard"
      outbound_rules:
        - name: "allow-dns"
          protocols: ["UDP"]
          source_addresses: ["10.0.0.0/16"]
          destination_addresses: ["*"]
          destination_ports: ["53"]
        - name: "allow-https"
          protocols: ["TCP"]
          source_addresses: ["10.0.0.0/16"]
          destination_addresses: ["*"]
          destination_ports: ["443"]
    bastion:
      enabled: true
      sku: "Standard"
      subnet_address_prefix: "10.0.255.128/26"
```

- `firewall_policy.enabled` / `bastion.enabled` — independent switches;
  the consuming stack gracefully skips either resource when `false` or
  when the `stacks.security` block is absent entirely.
- `firewall_policy.outbound_rules` — list of allowed flows; each becomes
  one rule in a single network rule collection. `protocols` must be one
  of `TCP`, `UDP`, `ICMP`, `Any`.
- `bastion.subnet_address_prefix` — CIDR for the dedicated
  `AzureBastionSubnet` (minimum `/26`); must not overlap any other subnet
  in the hub VNet's address space.

## Inputs / Outputs

See [variables.tf](./variables.tf) and [outputs.tf](./outputs.tf).

## Consumers

- `stacks/03-platform-connectivity` — instantiates this module (gated by
  `stacks.security`) and passes `firewall_policy_id` into
  `modules/net-hub-boundary`'s `azurerm_firewall` resource.
