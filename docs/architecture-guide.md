# Platform architecture

Platform Ops owns shared Gallery publications, Windows VMs, and private AI. AVD resolves versions from the Gallery. Prod includes disabled domain controllers in zones 1 and 2 with separate static addresses. [Foundation deployment order](deployment-guide.md#foundation-deployment-order)

Each subscription environment has four Terraform roots and independent state for Network, AVD, Windows 365, and optional Platform Operations. The tenant roots own Conditional Access and Intune. For the bootstrap, backend keys, and deployment sequence, see the [deployment runbook](deployment-guide.md).

| Root | Responsibilities |
| --- | --- |
| `00-tenant-identity-sec` | Entra emergency access groups and Conditional Access |
| `01-tenant-intune-mgmt` | Intune configuration, compliance and update rings |
| `network` | Regional hub and spoke VNets, subnet NSGs, peerings, optional firewall routing, diagnostics and scoped delete locks |
| `avd` | Host pools, application groups, workspaces, session hosts, optional scaling and FSLogix |
| `w365` | Cloud PC provisioning policies and group assignments via Graph, with optional Azure Files storage |
| `platform-ops` | Optional logging, Key Vault, policy guardrails, Defender pricing, DCRs, Sentinel, Gallery publications, Windows VMs, and private AI |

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

## Hub identity, domain controllers, and routes

The Network root owns optional route tables. Platform Ops owns private Windows
VMs and resolves their hub subnet IDs from Network state. UDRs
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
| Test West Europe | `10.10.0.0/16` | `10.12.0.0/16` | `10.10.5.4` |
| Test North Europe | `10.20.0.0/16` | `10.22.0.0/16` | Reserved identity subnet |
| Prod West Europe | `10.40.0.0/16` | `10.42.0.0/16` | `10.40.5.4`, `10.40.5.5` |
| Prod North Europe | `10.50.0.0/16` | `10.52.0.0/16` | Reserved identity subnet |

Within each hub, `GatewaySubnet` uses third octet 0 with /27, firewall uses 1 with /26, Bastion uses 2 with /26, NVA uses 3 with /27, shared uses 4 with /24, and identity uses 5 with /27. The optional firewall management range starts at host offset 64 in third octet 1 with /26. The network creates the dedicated Bastion subnet with the hub. [Azure Bastion subnet configuration](https://learn.microsoft.com/en-us/azure/bastion/configuration-settings)

Within Spoke 1, workload, storage private endpoints, and shared endpoints use third octets 1, 2, and 3 with /24, /24, and /27 respectively. West Europe also allocates third octet 4 with /24 for runners and third octet 5 with /26 for Functions. Test West Europe's additional `spoke-2` uses `10.13.0.0/16` and retains its AVD and FSLogix references.

Review any existing VNet, peering, subnet, or NIC changes in a plan before rollout. Verify externally managed networks against the proposed address plan with their owners.
