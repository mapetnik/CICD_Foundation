# Platform architecture

Each subscription environment has four Terraform roots and independent state for Network, AVD, Windows 365, and optional Platform Operations. The tenant roots own Conditional Access and Intune. For the bootstrap, backend keys, and deployment sequence, see the [deployment runbook](deployment-guide.md).

| Root | Responsibilities |
| --- | --- |
| `00-tenant-identity-sec` | Entra emergency access groups and Conditional Access |
| `01-tenant-intune-mgmt` | Intune configuration, compliance and update rings |
| `network` | Regional hub and spoke VNets, subnet NSGs, peerings, optional firewall routing, diagnostics and scoped delete locks |
| `avd` | Host pools, application groups, workspaces, session hosts, optional scaling and FSLogix |
| `w365` | Cloud PC provisioning policies and group assignments via Graph, with optional Azure Files storage |
| `platform-ops` | Optional logging, Key Vault, policy guardrails, Defender pricing, DCRs, Sentinel, and private AI |

The YAML region key drives regional ARM placement and the naming short code. Each domain owns its own Azure resource groups. Windows 365 Graph policies are tenant resources, and their optional Azure storage is scoped to a regional resource group.

Network outputs expose subnet IDs for AVD FSLogix through environment-specific remote state. Keep the network state available and remove dependent endpoints before retiring subnets. Windows 365 can use an existing Azure network connection referenced in its Graph policy configuration.

Independent roots keep Terraform plans and state bounded by environment and domain. Regional keys isolate identically named instances within each state. The runbook describes same-region and explicitly qualified cross-region references.
