# Platform architecture

Platform Ops owns shared Gallery publications; Services owns Windows VMs and
private AI; AVD resolves versions through Platform State. Prod includes
disabled domain controllers in zones 1 and 2 with separate static addresses.
[Foundation deployment order](deployment-guide.md#foundation-deployment-order)

Each subscription environment has five roots: Network, Platform, Services,
AVD, and W365. The tenant has Identity, Security, and Endpoint. Each root keeps
an independent State binding. See the [deployment runbook](deployment-guide.md).

```mermaid
flowchart LR
    G[Global standards] --> R[Registry]
    S[Scope templates] --> L[Selection and resolver]
    V[Installation values] --> L
    R --> L
    L --> P1[PLAN wave 1]
    P1 --> A1[Approval / APPLY wave 1]
    A1 --> P2[PLAN wave 2]
    P2 --> A2[Approval / APPLY wave 2]
    A2 --> M[Deployment summary]
```

| Root | Responsibilities |
| --- | --- |
| `identity` | Hybrid identity and PIM-for-Groups configuration |
| `security` | Conditional Access, emergency access and directory-role PIM |
| `endpoint` | Intune configuration, compliance and update rings |
| `network` | Regional hub and spoke VNets, subnet NSGs, peerings, optional firewall routing, diagnostics and scoped delete locks |
| `avd` | Host pools, application groups, workspaces, session hosts, optional scaling and FSLogix |
| `w365` | Cloud PC provisioning policies and group assignments via Graph, with optional Azure Files storage |
| `platform` | Logging, policy guardrails, Defender pricing, DCRs, Sentinel and managed Gallery |
| `services` | Private Windows VMs, runner infrastructure and private AI |

The YAML region key drives regional ARM placement and the naming short code. Each domain owns its own Azure resource groups. Windows 365 Graph policies are tenant resources, and their optional Azure storage is scoped to a regional resource group.

Network outputs expose subnet IDs for AVD FSLogix through environment-specific remote state. Keep the network state available and remove dependent endpoints before retiring subnets. Windows 365 can use an existing Azure network connection referenced in its Graph policy configuration.

Independent roots keep Terraform plans and state bounded by environment and domain. Regional keys isolate identically named instances within each state. The runbook describes same-region and explicitly qualified cross-region references.

### Optional hub network services

The hub owns four independently selectable services. Azure Firewall applies
HTTPS FQDN policy and optional Premium TLS inspection. NAT Gateway provides
outbound SNAT for selected subnets. An NVA provides vendor-managed transit
and can use an internal load balancer for HA. A route-based VPN gateway
provides S2S and optional certificate-based P2S connectivity. These services
stay within the Network Terraform root.

Azure Firewall requires `AzureFirewallSubnet` of /26 or larger. Basic also
requires `AzureFirewallManagementSubnet` of /26 or larger. VPN requires
`GatewaySubnet` of /27 or larger in this repository. NAT uses existing
workload subnets. An NVA uses a dedicated IPv4 subnet of /28 or larger.
All four services default to disabled and allocate no resources. Once enabled,
gateway hours, public IPs, data processing, NVA compute and any Marketplace
licences can contribute to charges.
[Firewall design and subnet requirements](https://learn.microsoft.com/en-us/azure/networking/design-guide/azure-firewall)
[VPN gateway SKUs](https://learn.microsoft.com/en-us/azure/vpn-gateway/about-gateway-skus)

## Cloud PC policy steering and host baseline

| Persona | Provisioning policy per region | User settings per region |
| --- | --- | --- |
| Standard | `policy-standard`, SSO, Autopatch, standard license group, local admin disabled | `usersetting-standard`, self-service reset and restore, 12-hour snapshots |
| Privileged | `policy-privileged`, SSO, dedicated image and license tier, explicitly authorized local admin | `usersetting-privileged`, self-service reset and restore, 6-hour snapshots |

Test and production define both personas in West Europe and North Europe.
Each user belongs to at most one provisioning policy and one user-settings
policy in the shared tenant. The two policies must agree on persona, region
and environment. Target groups are mutually exclusive by membership,
including nested Entra groups. The tenant Intune state owns assignments of
the named Settings Catalog profiles and existing overrides. Each W365 state owns its regional Cloud PC
policies. Existing policy instances and outputs retain their addresses.

## Spoke identity, domain controllers, and routes

The Network root owns optional route tables. Platform Ops owns private Windows
VMs and resolves their managed spoke or hub subnet IDs from Network state. UDRs
attach to local subnet keys and coexist with the existing network model.
Each subnet has one route-table owner, including appliance routing.

The `dc-01` templates reserve private IPs in the West Europe identity
subnets of test and prod. The module provisions a Gen2 Windows Server host
with a static NIC, Trusted Launch, host encryption and an uncached LUN 0
for NTDS and SYSVOL. VM creation and AD DS promotion are separate change
steps. The AD domain and DSRM reference describe the promotion inputs.
Test shutdown is enabled in the dormant template. Leave shutdown disabled
for production domain controllers and verify DNS and replication resiliency
before enabling an identity workload.

## Environment address plan

| Scope and region | Hub | Spoke 1 | Domain controllers |
| --- | --- | --- | --- |
| Test West Europe | `10.10.0.0/23` | `10.10.2.0/24` | `10.10.2.4` |
| Test North Europe | `10.100.0.0/23` | `10.100.2.0/24` | None |
| Prod West Europe | `10.10.0.0/23` | `10.10.2.0/24` | `10.10.2.4`, `10.10.2.5` |
| Prod North Europe | `10.100.0.0/23` | `10.100.2.0/24` | None |

Each environment uses the same topology in separate subscriptions. Use `10.10` in West Europe and `10.100` in North Europe. A regional hub uses `0.0/23`, the identity spoke uses `2.0/24`, and the application spoke uses `4.0/24` after the regional octets. West Europe reserves `10.10.6.0/24` for a future spoke. Keep test and prod disconnected at Layer 3 when they reuse address space.

| Role | Subnet offsets after the regional octets |
| --- | --- |
| Hub | Gateway `0.0/27`, frontend `0.32/27`, application `0.96/27`, backend `0.128/27`, NVA `0.160/27`, Firewall `0.192/26`, shared `1.0/25`, Bastion `1.192/26` |
| Identity spoke | Identity `2.0/27`, frontend `2.32/27`, application `2.96/27`, backend `2.128/27`, endpoints `2.160/27`, runners `2.192/27`, storage endpoints `2.224/27` |
| Application spoke | Frontend `4.32/27`, AVD hosts `4.64/27`, application `4.96/27`, backend `4.128/27`, FSLogix `4.160/27`, storage endpoints `4.224/27` |

West Europe also retains the delegated Functions subnet at `10.10.2.64/27`. The AVD host subnet keeps the existing `*-snet-workload` key. Azure-managed gateway, Firewall, and NVA subnet ranges live in the edge declarations that create them.

Each spoke defines a disabled drop-default table and a disabled gateway transit table for its frontend. The gateway routes list the exact five destination prefixes, including the reserve for Spoke 3. Enable a route table only when the intended VPN gateway and peering are ready. Runner HTTPS over GitHub hostnames uses the existing FQDN egress policy. NSG rules cover the address and service-tag boundaries.

Central Private Link DNS links existing zones to enabled managed hubs and spokes and declared external runner VNets with auto-registration disabled. Set the owning resource group (`__PROD_CENTRAL_DNS_RESOURCE_GROUP__`) and resolve the owning subscription before enabling it. The platform reference uses `__PROD_SUBSCRIPTION_ID__`. The connectivity reference uses `network.connectivity.subscription_id`. Endpoint zone groups register service-specific records against the central zones. See the [read-only inventory and cutover checklist](go-live-checklist.md#production-dns-cutover-and-avd-egress). [Private DNS virtual network links](https://learn.microsoft.com/en-us/azure/dns/private-dns-virtual-network-links)

AVD session hosts on `route-no-internet` require approved Firewall, NVA, or proxy egress with effective routes for `WindowsVirtualDesktop`, `AzureMonitor`, KMS activation, and Entra ID. Review the session-host NSG and test connectivity along the approved path before enabling the drop-default route. [AVD required endpoints](https://learn.microsoft.com/en-us/azure/virtual-desktop/required-fqdn-endpoint)

Review any existing VNet, peering, subnet, or NIC changes in a plan before rollout. Verify externally managed networks against the proposed address plan with their owners.

The NVA templates list Marketplace publisher, offer, and SKU examples. Keep the three values from one image together and copy them into the corresponding plan fields when the image requires a purchase plan. Confirm the SKU and terms for the intended region before enabling the NVA. [Fortinet Azure Marketplace image lookup](https://docs.fortinet.com/document/fortigate-public-cloud/8.0.0/azure-administration-guide/553016/terraform-examples-and-modules) [Palo Alto Azure Marketplace offers](https://docs.paloaltonetworks.com/vm-series/deployment/public-cloud/set-up-the-vm-series-firewall-on-azure/vm-series-firewall-templates-on-azure)

## Role-based network configuration

In test and prod, `network/network.yaml` defines shared defaults and external references. `egress-profiles.yaml` carries destination allowlists and private DNS suffixes. Network fragments follow `component/region/instance`: `hubs/<region>/hub-01/{vnet,nsg,routing,edge}.yaml` and `spokes/<region>/vnet-0x/{vnet,nsg,routing}.yaml`.

The Network stack loads fragments in lexical order. Preflight merges the complete environment before resolving subnet NSG and route table references, so a VNet fragment can refer to definitions in a later file or another folder in the same region.

Spoke 1 owns the identity subnet, regional identity NSG, and drop-default route definition. Platform Ops keeps the compute definitions and reads the managed subnet ID from Network state. Test `dc-01` uses `10.10.2.4`. Prod `dc-01` and `dc-02` use `10.10.2.4` in zone 1 and `10.10.2.5` in zone 2. Azure Firewall and NVA are alternative appliances within a hub. Bastion, regional NSGs, routes, NAT, VPN, and appliances are opt-in.
