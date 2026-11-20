# Language & Provider Selection

Binding decision for all current and future modules/stacks in this
repository. Resolves the Terraform-vs-Graph-vs-script question per
technology layer so it is decided once, not re-litigated per module.

| Technology layer | Primary tool / provider | Scope & rationale |
| --- | --- | --- |
| Azure infrastructure | `hashicorp/azurerm` `~> 4.0` | Standard for resource groups, VNets, Firewalls, Key Vaults, AVD host pools, Azure OpenAI/AI Search resources, and every other ARM-native resource type. |
| Brand-new Azure features | `azure/azapi` `~> 2.0` | Use only where a needed AI Foundry or Windows 365 Azure Network Connection property doesn't yet exist in `azurerm` — avoids unsupported CLI wrappers (`null_resource` + `az rest`) for ARM resources. Not used anywhere in this repository today; added here so the decision is pre-made before it's needed. |
| Entra ID & Conditional Access | `hashicorp/azuread` `~> 3.0` | Stable standard for security groups, service principals, and Conditional Access policies (`modules/sec-conditional-access`). |
| Intune & Windows 365 Graph objects | Microsoft Graph (`az rest` / `null_resource`, JSON `templatefile()`) | No `azurerm_*`/`azuread_*` resource type exists for Intune device-configuration or compliance policies, or for the Windows 365 Cloud PC provisioning policy — `modules/ep-intune-policies` and `modules/mw-w365` push rendered JSON templates directly via Graph. A dedicated Terraform provider (e.g. `microsoft/graph`) should be adopted in place of the `az rest` pattern once it is stable enough for this repository's needs; until then, the existing templates remain the source of truth for these objects. |
| Validation & ops scripts | Bash / PowerShell (`pwsh`) | Exclusively for `bootstrap/*.sh` and post-deployment end-to-end health checks (e.g. `scripts/validate-w365-anc-status.sh`). Never used as a substitute for a Terraform resource that could otherwise exist. |

## Version pinning convention

- Use `~>` (pessimistic constraint) everywhere: allows patch/minor
  provider upgrades automatically (via `terraform init -upgrade` /
  Dependabot) but requires a deliberate PR to adopt a new major version,
  since majors may include breaking changes.
- `required_version` (Terraform core) is pinned to `>= 1.6.0` repo-wide —
  the minimum version with native `terraform test` support, which every
  module's `tests/*.tftest.hcl` depends on.
- Provider major-version bumps (e.g. `azurerm` 3.x → 4.0, `azuread` 2.x →
  3.0) are **breaking-change events**, not routine dependency updates:
  review the provider's own upgrade guide before merging, since resource
  schemas, default behaviors, and required blocks can change between
  majors. Treat a major bump across this repository as its own
  isolated, reviewed change — never bundle it silently with an unrelated
  feature PR.

## Choosing between `azurerm` and `azapi` in practice

Default to `azurerm`. Reach for `azapi` only when a specific, named Azure
API property or resource type is confirmed missing from the current
`azurerm` provider version — check the provider's resource documentation
and changelog first. Don't pre-emptively model AI Foundry or W365
resources in `azapi` "to be safe"; it adds a second provider's mental
model (raw ARM request bodies vs. typed schema) for no benefit until a
real gap is hit.
