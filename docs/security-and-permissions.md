# Security & Permissions

## Three separate OIDC identities

CI/CD authenticates to Azure/Entra ID via GitHub OIDC federated
credentials — no client secrets are ever stored. Instead of one
Entra ID App Registration shared by every pipeline, this repository
provisions **three separate app registrations**, one per deploy target:

| Identity | Drives | GitHub Environment | Can reach |
| --- | --- | --- | --- |
| `tenant` | `deploy-tenant.yml` (`stacks/00-tenant-identity-sec`, `stacks/01-tenant-intune-mgmt`) | `tenant` | Entra ID / Microsoft Graph only — tenant-wide Conditional Access and Intune. No Azure RBAC role assignment at all. |
| `test` | `deploy-environment.yml -var environment=test` (`stacks/02-platform-core` .. `05-lz-data-and-ai`) | `test` | Azure RBAC on the **test** subscription only (custom role, see below). |
| `prod` | `deploy-environment.yml -var environment=prod` (same stacks, prod subscription) | `prod` | Azure RBAC on the **prod** subscription only. |

This is a maximal application of least-privilege: the `test` identity's
federated credential and RBAC role assignment physically cannot reach the
`prod` subscription or tenant-wide Conditional Access resources, even if a
workflow file were compromised or misconfigured — there is no shared
credential to leak or scope to escalate. Each identity is created by
`bootstrap/setup-github-oidc.sh --target {tenant,test,prod}` and
federated to its own GitHub Environment's `environment:` claim, so a
workflow job can only assume an identity if it's actually running under
that job's declared `environment:`.

GitHub repository/environment variables follow the pattern
`AZURE_<TARGET>_CLIENT_ID` / `AZURE_<TARGET>_TENANT_ID` /
`AZURE_<TARGET>_SUBSCRIPTION_ID` (e.g. `AZURE_PROD_CLIENT_ID`); the
`tenant` identity has no subscription variable, since it never targets
Azure Resource Manager. See `environments/*.yaml` for the bootstrap
configuration used before `bootstrap-all.sh` provisions them.

## Custom least-privilege Azure RBAC role

The `test`/`prod` service principals use a custom RBAC role
(`bootstrap/azure-custom-role.json`), not a built-in role, combining:

- `*/read` (read everything, equivalent to `Reader` — needed for
  `terraform plan`/`validate` across resource types the pipeline doesn't
  otherwise manage).
- Targeted write/delete actions for exactly the resource types this
  repository's stacks/modules create: resource groups, networking
  (VNet/subnet/NSG/Firewall/route tables/peering/private endpoints/
  private DNS), storage accounts, Log Analytics, diagnostic settings, Key
  Vault, Azure Virtual Desktop (including session host VMs/NICs/disks),
  and Azure OpenAI/AI Search.
- `Microsoft.Authorization/roleAssignments/write` and `/delete`, required
  by `modules/mw-w365`'s FSLogix share RBAC grant and the optional AVD
  FSLogix/application-group assignments — flagged in the role
  definition's own comments as a sensitive permission warranting extra
  review, since it technically allows granting other role assignments
  too (not currently restricted to specific role definition IDs; revisit
  via Azure Policy or a narrower split role if this surface grows).

Built-in `Reader` + `Network Contributor` was rejected: insufficient for
resource groups, storage, Log Analytics, Key Vault, AVD, or role
assignments, so pipelines would fail outside pure networking changes.
Built-in `Contributor` was rejected: it works, but grants far more than
this repository's Terraform ever exercises (databases, compute, etc.),
violating least privilege.

**Management-group scope exception**: `stacks/02-platform-core`'s
policy-guardrails half creates management-group-scoped policy
definitions/assignments. The custom role's `AssignableScopes` only covers
each subscription, so the `Microsoft.Authorization/policyDefinitions`/
`policyAssignments` actions in the role have no effect until the same
role (or a narrower dedicated one) is **also** assigned at the target
management group — a deliberate, manual, one-time step, since
management-group-level role assignment typically requires a
higher-privileged identity than whatever runs `bootstrap-all.sh`. It is
documented here, not scripted.

## Microsoft Graph application permissions

`stacks/00-tenant-identity-sec` and `stacks/01-tenant-intune-mgmt` (via
the `tenant` identity) need the following Graph application permissions,
granted with admin consent by `bootstrap/setup-github-oidc.sh`:

- `Policy.ReadWrite.ConditionalAccess`
- `DeviceManagementConfiguration.ReadWrite.All`
- `Group.Read.All` (to resolve the break-glass group by display name)
- `CloudPC.ReadWrite.All` (Windows 365 provisioning policy objects, pushed
  from `stacks/04-lz-modern-workplace-infra` but owned by the `test`/`prod`
  identities, not `tenant` — Windows 365 Cloud PC objects are
  subscription-scoped, unlike Conditional Access/Intune device
  configuration). Verify the exact permission family against current
  Microsoft Learn/Entra documentation before granting — Graph permission
  names for Windows 365/Cloud PC endpoints have changed between API
  versions, and `DeviceManagementConfiguration.*` does **not** cover
  `deviceManagement/virtualEndpoint/*` endpoints.

## Break-glass accounts

Both Conditional Access policies in `modules/sec-conditional-access`
exclude a break-glass Entra ID group (looked up by display name, not
created by Terraform — membership is sensitive and managed out-of-band).
This is Microsoft's documented mitigation against a misconfigured
Conditional Access policy locking out every administrator. The group's
display name is set via
`stacks/00-tenant-identity-sec`'s `break_glass_group_display_name`
variable; the accounts that should belong to it are listed (for operator
reference, not Terraform management) under `environments/tenant.yaml`'s
`security.break_glass_accounts`.

## Rollout safety for Conditional Access

Every policy in `modules/sec-conditional-access` defaults to
`policy_state = "enabledForReportingButNotEnforced"` (report-only).
Promotion to `"enabled"` is a deliberate, reviewed change made only after
checking Entra ID sign-in logs for unexpected impact — never the default
for a first-time rollout of a new or edited policy.
