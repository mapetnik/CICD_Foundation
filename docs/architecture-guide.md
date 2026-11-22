# Architecture Guide

This is the canonical description of this repository's structure and the
reasoning behind it. It replaces the former `docs/architecture/`,
`docs/architecture-decisions/` (ADRs), `docs/onboarding.md`, and
`docs/adding-new-projects.md`, consolidating their accepted decisions into
one living document rather than a growing pile of point-in-time ADRs. See
[module-implementation-guide.md](./module-implementation-guide.md) for
module-authoring standards, [ci-cd-guide.md](./ci-cd-guide.md) for the
pipeline design, and [deployment-guide.md](./deployment-guide.md) for the
operational runbook.

## 1. Three layers: bootstrap, modular system, Main switch

The repository is organized into three layers:

1. **`bootstrap/`** — run once per tenant. Creates the three separate OIDC
   app registrations (`tenant`, `test`, `prod` — see
   [security-and-permissions.md](./security-and-permissions.md)), the
   shared Terraform state storage accounts, and the GitHub repository/
   environment configuration. Nothing here is re-run on every deploy.
2. **The modular modular system (`modules/` + `stacks/`)** — every topic
   (network, identity, Intune, AVD/W365, AI, governance) is a fully
   isolated unit with its own Terraform state and, where relevant, its own
   CODEOWNERS entry. See §2–3 below.
3. **The Main switch (`environments/*.yaml`)** — a single file per
   environment with `enabled: true/false` switches controlling which
   modular system pieces are currently live in that tenant/subscription. See §4.

## 2. Tenant vs. platform split

Stacks are split across two scopes, because Entra ID/Graph resources
(Conditional Access, Intune) exist once **per tenant**, while Azure
Resource Manager resources (networking, AVD, AI Foundry) exist once **per
subscription** (`test`, `prod`, and potentially more later):

| Stack | Scope | Config file | Primary provider |
| --- | --- | --- | --- |
| `stacks/00-tenant-identity-sec` | tenant | `environments/tenant.yaml` | `azuread` |
| `stacks/01-tenant-intune-mgmt` | tenant | `environments/tenant.yaml` | Microsoft Graph |
| `stacks/02-platform-core` | per-subscription | `environments/<env>.yaml` | `azurerm` |
| `stacks/03-platform-connectivity` | per-subscription | `environments/<env>.yaml` | `azurerm` |
| `stacks/04-lz-modern-workplace-infra` | per-subscription | `environments/<env>.yaml` | `azurerm` + Graph |
| `stacks/05-lz-data-and-ai` | per-subscription | `environments/<env>.yaml` | `azurerm` |

This is why `deploy-tenant.yml` and `deploy-environment.yml` are separate
CD workflows (see [ci-cd-guide.md](./ci-cd-guide.md)): a `test`/`prod`
deployment should never be able to touch tenant-wide Conditional Access or
Intune policies, and vice versa.

## 3. Module and stack naming

**Modules** (`modules/<name>/`, no numeric prefix — reusable building
blocks, never deployed directly):

| Module | Used by | Responsibility |
| --- | --- | --- |
| `core-naming` | all stacks | CAF-style resource name generation (pure locals, no provider) |
| `core-logging-kv` | `02-platform-core` | Shared Log Analytics workspace + Key Vault |
| `net-hub-boundary` | `03-platform-connectivity`, `04-lz-modern-workplace-infra` | Hub/spoke VNet, subnets, Firewall, peering, forced-tunneling route tables |
| `mw-w365` | `04-lz-modern-workplace-infra` | Windows 365 Cloud PC provisioning (Azure Network Connection, FSLogix storage) |
| `mw-avd` | `04-lz-modern-workplace-infra` | Azure Virtual Desktop host pools, workspaces, application groups, scoped user role assignments |
| `mw-fslogix` | `04-lz-modern-workplace-infra` | Dedicated AVD Azure Files profile share and optional Recovery Services backup |
| `ai-foundry-secure` | `05-lz-data-and-ai` | Azure OpenAI + AI Search behind private endpoints |
| `sec-conditional-access` | `00-tenant-identity-sec` | Entra ID Conditional Access policies |
| `ep-intune-policies` | `01-tenant-intune-mgmt` | Intune policy/update-ring Graph push (JSON `templatefile()`) |
| `gov-policy-guardrails` | `02-platform-core` | Azure Policy definitions/assignments |

**Stacks** (`stacks/<NN-name>/`, each an independently deployable root
module with its own Terraform state — see
[module-implementation-guide.md](./module-implementation-guide.md) for the
standard file layout):

- Numeric prefixes signal **deploy-order tier**, not strict sequence —
  `deploy-stack.yml` runs within a single stack per invocation, and
  `deploy-tenant.yml`/`deploy-environment.yml` apply their stacks in
  ascending numeric order (`max-parallel: 1`) so a dependency (e.g. the
  hub network) is always applied before anything that reads its remote
  state. This does **not** replace explicit `terraform_remote_state` data
  sources — the prefix only governs CI apply ordering.
- `02-platform-core` merges what used to be two separate stacks
  (foundation logging/Key Vault + policy governance): both concerns are
  cross-cutting prerequisites for other stacks, own no workload-specific
  resources, and splitting them bought no real isolation benefit. Its
  foundation half (Log Analytics + Key Vault, via `core-logging-kv`) has
  **no** toggle — every environment always applies it, since other
  stacks may implicitly depend on it (e.g. diagnostic settings). Its
  governance half (Azure Policy via `gov-policy-guardrails`) keeps its own
  `stacks.governance.enabled` toggle, applied via `count` on just the
  policy resources, not the whole stack.
- `04-lz-modern-workplace-infra` merges Windows 365 and AVD: both are
  "modern workplace" end-user compute workloads that share the same spoke
  network pattern, and splitting them meant duplicating the
  `terraform_remote_state` plumbing. W365 and AVD each keep **independent**
  toggles (`stacks.w365.enabled`, `stacks.avd.enabled`) gating their own
  resource groups/VNets/modules, so either can be switched on without the
  other.

## 4. Configuration as Data: `environments/*.yaml`

Environment-specific values (tenant/subscription IDs, region, naming
tags, break-glass accounts, Intune deferral days, shared state backend
coordinates, and the modular system `enabled` toggles) live in
`environments/{tenant,test,prod}.yaml` rather than being duplicated across
bash scripts, GitHub Actions variables, and every stack's
stack variable files. Workload-specific settings, including subnet CIDRs,
SKU choices, and retention periods, also live in the selected YAML file.
Pass `-var environment=<name>` to select it; there are no stack `.tfvars`
files.

`environment` selects the YAML file; naming and environment tags use
`global.environment`, `global.location_short`, `global.naming.workloads`, and
`global.naming.instances` from
that file. Keep the environment selector and YAML value consistent.
Before deployment, replace `__COMPANY_CODE__`, `__COUNTRY_CODE__`,
`__COST_CENTER__` and `__OWNER__` in each relevant file. Common and
per-stack tags are configured under `global.tags` and `global.stack_tags`, not via a stack
variable. Existing workload codes preserve
the current resource names; changing a code may cause resource replacement.

AVD host pools are configured as a map at `stacks.avd.host_pools`; enabled
entries are deployed with `for_each`. Each entry owns its `host_pool_type`,
`max_sessions`, and optional `budget_limit`. A `null` limit leaves the budget
unconfigured. To enable one, configure the monthly limit, notification
thresholds, and `budget_alert_recipients` list in the same YAML entry.
Budgets in the shared AVD resource group filter on the pool tag key at
`global.naming.avd_host_pool_tag_key`. Azure budgets alert but do not cap
spending. Their start date is derived from a `time_static` value created
with the budget and rounded down to the first of that month.

Each AVD host-pool entry can configure an `application_group_access` list
of Entra group object IDs and role names; assignments are scoped to that
pool's Desktop application group. `stacks.avd.storage` configures the
separate FSLogix Azure Files account/share, identity mode (`AADKERBEROS`,
`ActiveDirectory`, or `AADDS`), share access groups, and optional Recovery
Services backup. Backup `model` selects `snapshot` or `vault-standard`;
the vault and policy/retention settings are read from the same YAML object.
The checked-in test/prod configurations leave storage and backup disabled
and identity/model values unset until deployment-specific prerequisites
are supplied.

Stacks read it via:

```hcl
locals {
  config     = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))
  is_enabled = try(local.config.stacks.<key>.enabled, true)
}
```

Some existing Terraform roots default their internal feature switches to
`true` on missing keys. That does not enroll them in automation: each YAML
entry must explicitly declare `enabled` and `stack` (the root directory name
under `stacks/`). If multiple entries point at one root, any enabled entry
selects that root. See the [CI/CD guide](./ci-cd-guide.md#stackmodule-change-detection)
for selection and decommissioning behavior.

**Why not in `backend.tf` directly?** A `terraform { backend "azurerm" {
} }` block only accepts literal values — it cannot call `yamldecode()` or
reference `var.*`/`local.*`. So each stack's `backend.tf` keeps only the
literal `key` and `use_oidc = true`; the account/container/resource group
are supplied at `terraform init` time via `scripts/generate-backend-config.sh
<environment>` generating a `-backend-config=<file>.hcl`. A
`data "terraform_remote_state"` block's `config` argument is a normal
argument (not the backend block itself), so it CAN reference
`local.config.global.state.*` directly — see `04-lz-modern-workplace-infra/main.tf`.

Bash scripts read the same files with `yq` (preinstalled on GitHub-hosted
`ubuntu-latest` runners). Intune JSON templates consume YAML values via
Terraform's `templatefile()`, rendered before being POSTed to Microsoft
Graph (see `01-tenant-intune-mgmt`).

## 5. Hub-and-spoke networking

`stacks/03-platform-connectivity` owns the **hub**: a VNet with an
`AzureFirewallSubnet`, Azure Firewall, a shared-services subnet (for PaaS
private endpoints), and a gateway subnet reservation, via
`modules/net-hub-boundary` with `enable_firewall = true`.

Each workload with its own VM/compute footprint
(`04-lz-modern-workplace-infra`'s W365 and AVD halves) creates its own
**spoke VNet** via the same module, with `enable_firewall = false`,
peers bidirectionally to the hub, and adds a forced-tunneling route table
(`0.0.0.0/0 -> VirtualAppliance(<hub firewall private IP>)`) read from
`data.terraform_remote_state.network.outputs.firewall_private_ip`.

PaaS-only workloads with no VM footprint (`05-lz-data-and-ai`) skip the
spoke VNet entirely, placing private endpoints directly into the hub's
`snet-shared-services` subnet.

```
                      ┌──────────────────────────────┐
                      │ 03-platform-connectivity      │
                      │  (hub)                        │
                      │  AzureFirewallSubnet           │
                      │  Azure Firewall                │
                      │  snet-shared-services  <───────┼── private endpoints from 05-lz-data-and-ai
                      │  snet-gateway                  │
                      └───────────┬─────────┬──────────┘
                       peering ↕│          │↕ peering
                 ┌──────────────┘          └───────────────┐
        ┌────────┴─────────┐                      ┌─────────┴──────────┐
        │ 04-lz-modern-      │                      │ 04-lz-modern-       │
        │ workplace-infra    │                      │ workplace-infra     │
        │ (W365 spoke)        │                      │ (AVD spoke)          │
        └────────────────────┘                      └─────────────────────┘
```

Every spoke's address space must be planned up front to avoid overlap
with the hub or other spokes — no automation currently enforces this;
track allocations in `environments/*.yaml`'s comments until a dedicated
IPAM need arises. If `03-platform-connectivity` is `enabled: false` while
a dependent spoke stack stays enabled, that spoke's remote-state reads
resolve to `null` and its resources fail to plan — expected modular system
behavior (enable prerequisites first), not a bug.

## 6. Zero Trust: Conditional Access + Intune

`stacks/00-tenant-identity-sec` (via `modules/sec-conditional-access`)
and `stacks/01-tenant-intune-mgmt` (via `modules/ep-intune-policies`,
Graph-only — no `azurerm_*`/`azuread_*` resource type exists for these
objects) work together: Conditional Access requires MFA and a compliant
device; Intune policies (BitLocker/firewall/antivirus compliance, update
rings, security baselines) are what make a device eligible to be marked
compliant in the first place.

Both Conditional Access policies exclude a **break-glass group** (looked
up by display name, membership managed out-of-band — not created by this
repo) — Microsoft's documented mitigation against a misconfigured policy
locking out every administrator. Every policy defaults to
`policy_state = "enabledForReportingButNotEnforced"`; promotion to
`"enabled"` is a deliberate, reviewed change after checking Entra ID
sign-in logs for impact.

## 7. State isolation

Every stack has its own `backend.tf` pointing at a shared `azurerm`
storage account/container with a unique `key` (e.g.
`02-platform-core.tfstate`, `04-lz-modern-workplace-infra.tfstate`).
Cross-stack data flows explicitly via `terraform_remote_state`, never a
combined state file. This keeps `terraform apply` blast radius to a
single stack per run, lets stacks plan/apply in parallel except where a
remote-state read forces ordering, and lets CI/CD detect changed stacks
from `git diff` and act only on those.

A single state storage account per stack was considered and rejected:
unnecessary operational overhead (more backend infrastructure to
bootstrap/secure) for no real isolation benefit over blob-level key
separation.
