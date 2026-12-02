# Module implementation guide

Use the numbered root paths for CI discovery and preserve the established backend keys. Platform Ops loads `03-platform/`, `03-platform/shared-images/`, `03-platform/compute-vms/`, and `03-platform/ai-services/`. [Foundation root and state mapping](deployment-guide.md#foundation-deployment-order)

## Shared domain stacks

Network, AVD, and Windows 365 each have one Terraform root. Reusable child modules live under modules/ and accept normalized inputs from their domain root. Keep references, region mappings, operational defaults, and instance declarations in the environment YAML.

Maintain shared tenant metadata in `environments/tenant/00-global.yaml`.
Each workload root reads its environment's `00-global.yaml` for subscription,
tenant, naming prefix, primary location, tags, contacts and backend names.
The other YAML files describe domain resources and references. Regional map
keys select intentional per-resource placement. Platform Ops and Gallery
version publication inherit the primary location unless the Gallery version
declares an explicit placement. Tenant state continues to use the production
backend. Backend configuration and bootstrap both consume that same base file.

Run Terraform formatting, validation, and mocked tests when changing domain code. Operations follow the [deployment runbook](deployment-guide.md).

## Network egress module

The Network root still owns hub and spoke resources. Its existing
`isolated-hub` module calls `domain-network-egress` when the network
declares an explicit mode. The Network `networks` output adds the local
`egress_next_hop_ip`, `firewall_id` and `nva_id` fields. Legacy firewall
configuration keeps the existing resource addresses. Plan and review any
migration from legacy resources to the explicit module before using it.

A spoke can select its own local egress or use the existing
`route_via_firewall` flag to route selected subnets to a referenced hub
appliance. Keep one association per subnet. NAT Gateway is attached directly
to its local subnets. NVA hosting attaches NAT to the appliance subnet.

### Hub service wiring

The Network root normalizes the hub service blocks into the existing
`domain-network-egress` contract. It instantiates the enabled firewall or
NVA and adds a separate VPN module with a reserved `GatewaySubnet`. Both
default and active-active VPN use Standard public IPs. NAT with individual
public IPs and explicit idle timeouts is separate from the legacy
prefix-based NAT mode. Per-spoke NAT resources are scoped to a single VNet.

The YAML preflight checks aggregate hub subnet containment and overlap,
reserved subnet sizes, CAF names for the new contract and that a selected
spoke mode has an enabled hub service. Mocked Terraform plans cover both
disabled and enabled service graphs.

## Cloud PC host configuration implementation

The W365 root retains its existing provisioning module instances and uses
the same assignment module for the separate `userSettings` collection.
The supported restore intervals map to Graph frequency enum values.
The YAML self-service toggle controls both self-service reset and restore.
Provisioning sends Windows locale and the explicit Autopatch group when
configured. License membership and the requested compute tier remain
license-side controls. [Graph user settings](https://learn.microsoft.com/en-us/graph/api/resources/cloudpcusersetting?view=graph-rest-1.0)
[Graph provisioning policies](https://learn.microsoft.com/en-us/graph/api/resources/cloudpcprovisioningpolicy?view=graph-rest-1.0)

The tenant Intune root creates named Settings Catalog profiles from approved Graph settings when no existing ID is given. It sends bounded assignment lists through Graph beta. It leaves the legacy tenant
templates in place. Timezone, Credential Guard, BitLocker, Defender, ASR,
session restrictions and diagnostic delivery are supplied by the approved
profile definitions. Trusted Launch and encryption at host are managed
Cloud PC platform requirements that need provider or pilot evidence.
The Graph provisioning schema exposes no ARM switches for those controls.

## Network composition

The Network root merges the role-based fragments recursively into the existing state. `modules/02-network/network/main.tf` composes the VNet boundary, `hub` and `spoke` address contracts, `routing`, `firewall`, `network-security-group`, and `bastion`. The stack also wires `nat-gateway`, `vpn-gateway`, and `private-dns` to the existing hub, spoke, and DNS outputs. Routing, NAT, firewall, and VPN adapters delegate to the shared implementation. Their Terraform moved declarations preserve resource ownership as module paths change.

VNet settings use `nsg_ref` and `route_table_ref` on each subnet. The Network stack resolves references within the region, creates associations only for enabled definitions, and consumes legacy local route tables for compatibility. Azure-managed GatewaySubnet and AzureFirewallSubnet keep null bindings in their service declarations. Bastion rejects a default IPv4 route. Existing AVD subnets that move to Spoke 2 need a plan review for replacement and an intentional workload migration.

Recursive fragments preserve the existing logical keys. Regional AVD and Windows 365 fragments merge by region and instance key. Controller fragments merge by controller name. The network DNS catalog is published separately from the pre-existing externally managed runner DNS references.
