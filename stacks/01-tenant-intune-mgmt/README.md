# 01-tenant-intune-mgmt

Pushes JSON-defined Microsoft Intune configuration to Microsoft Graph via
[modules/ep-intune-policies](/modules/ep-intune-policies):

| Template                      | Graph endpoint                                                              | Purpose                                             | Required Graph permission |
| ------------------------------- | -------------------------------------------------------------------------------- | ------------------------------------------------------ | --------------------------- |
| `compliance-w11.json`         | `deviceManagement/deviceCompliancePolicies`                                 | Requires BitLocker, firewall, antivirus — backs the "require compliant device" Conditional Access policy in `00-tenant-identity-sec` | `DeviceManagementConfiguration.ReadWrite.All` |
| `update-ring-w365.json`       | `deviceManagement/deviceConfigurations`                                     | Windows Update for Business ring for Cloud PCs       | `DeviceManagementConfiguration.ReadWrite.All` |
| `security-baseline.json`      | `deviceManagement/groupPolicyConfigurations`                                | OS hardening baseline                                | `DeviceManagementConfiguration.ReadWrite.All` |
| `w365-provisioning.json`      | `deviceManagement/virtualEndpoint/provisioningPolicies`                     | W365 image + domain-join configuration               | `CloudPC.ReadWrite.All` (this is a `virtualEndpoint` resource, governed by the CloudPC permission family, not `DeviceManagementConfiguration.*`) |

There is no `azurerm_*` (or stable `azuread_*`) Terraform resource for
these `deviceManagement/*` object types, so — following the same pattern
used for the Windows 365 Azure Network Connection in
`modules/mw-w365` — each is pushed via `az rest` from a
`null_resource`/`local-exec` provisioner, re-triggered whenever the
template file's content hash changes.

## Main switch

This stack is skipped entirely (zero resources) when
`environments/<environment>.yaml`'s `stacks.tenant_intune_mgmt.enabled` is `false`.

## Important: not idempotent upserts

Each `null_resource` issues a Graph **POST** (create), not a PATCH/upsert.
Re-applying after editing a template creates a **new** object rather than
updating the existing one. Before merging a change to any file under
`modules/ep-intune-policies/templates/`, check the `terraform plan` diff
and the Intune portal, and manually delete/retire the superseded object
if necessary. This is a known limitation of the `null_resource` + CLI
approach — if this becomes painful, consider the Microsoft-maintained
`microsoft/terraform-provider-m365` (or similar) provider as a native
alternative in the future.

## Inputs

`enabled_templates` (see [variables.tf](./variables.tf)) — the set of
template keys to push; defaults to all four. Useful for rolling a new
template out gradually, or temporarily disabling one.

## Prerequisites

The service principal used by the CD pipeline needs:

- `DeviceManagementConfiguration.ReadWrite.All` — for the `compliance-w11`,
  `update-ring-w365`, and `security-baseline` templates.
- `CloudPC.ReadWrite.All` — for the `w365-provisioning` template, since
  `deviceManagement/virtualEndpoint/*` is a CloudPC resource, not a
  `deviceManagementConfiguration` one.

Both are granted (admin-consented) by `bootstrap/setup-github-oidc.sh`.

## Post-deploy validation

`scripts/validate-intune-policy-conflicts.sh` checks for tenant-wide
`deviceConfigurationConflictSummary` entries (e.g. this stack's
`update-ring-w365` ring conflicting with another update ring a different
team pushed), and optionally the compliance/configuration state of
specific test device IDs. `deploy-tenant.yml` runs it (without test device
IDs) after every apply of this stack.
