# endpoint

Pushes JSON-defined Microsoft Intune configuration to Microsoft Graph via
[modules/endpoint/intune-policies](../../modules/endpoint/intune-policies):

| Template                      | Graph endpoint                                                              | Purpose                                             | Required Graph permission |
| ------------------------------- | -------------------------------------------------------------------------------- | ------------------------------------------------------ | --------------------------- |
| `compliance-w11.json`         | `deviceManagement/deviceCompliancePolicies`                                 | Requires BitLocker, firewall, antivirus - backs the "require compliant device" Conditional Access policy in `identity` | `DeviceManagementConfiguration.ReadWrite.All` |
| `update-ring-w365.json`       | `deviceManagement/deviceConfigurations`                                     | Windows Update for Business ring for Cloud PCs       | `DeviceManagementConfiguration.ReadWrite.All` |
| `security-baseline.json`      | `deviceManagement/groupPolicyConfigurations`                                | OS hardening baseline                                | `DeviceManagementConfiguration.ReadWrite.All` |
| `w365-provisioning.json`      | `deviceManagement/virtualEndpoint/provisioningPolicies`                     | W365 image + domain-join configuration               | `CloudPC.ReadWrite.All` (this is a `virtualEndpoint` resource, governed by the CloudPC permission family, not `DeviceManagementConfiguration.*`) |

The templates are managed as `msgraph_resource` objects. Terraform updates
payload drift and deletes resources through the Graph provider. Assignment
actions track included and excluded group IDs in the stack configuration;
group names are resolved uniquely through AzureAD before assignment.

## Main switch

This stack is skipped entirely (zero resources) when
`scopes/<environment>.yaml`'s `stacks.tenant_intune_mgmt.enabled` is `false`.

## State transition

Previously provisioned policies were created by `null_resource` and did not
record their Graph object IDs. Terraform cannot move that address to an
`msgraph_resource`. Independently reviewed imports of the existing Graph IDs
are required before applying this implementation to a tenant with prior
endpoint-policy State. Do not apply a plan that proposes duplicate Graph
objects.

The saved-plan guard can detect removed legacy State and exact display-name
matches returned by the four configured Graph collections, including paged
results. It cannot detect a renamed existing policy, an object outside those
collections, or a policy whose display name differs from the checked-in
template. Operators must verify and import such tenant-specific objects
before enabling the corresponding template.

## Inputs

`stacks.tenant_intune_mgmt.enabled_templates` in the selected environment
YAML controls the template keys to push. Adjust it to roll out or temporarily
disable a template. `template_assignments` supports group IDs or group
display names for inclusion and exclusion.

## Prerequisites

The service principal used by the CD pipeline needs:

- `DeviceManagementConfiguration.ReadWrite.All` - for the `compliance-w11`,
  `update-ring-w365`, and `security-baseline` templates.
- `CloudPC.ReadWrite.All` - for the `w365-provisioning` template, since
  `deviceManagement/virtualEndpoint/*` is a CloudPC resource, not a
  `deviceManagementConfiguration` one.

Both are granted (admin-consented) by `bootstrap/setup-github-oidc.sh`.

## Post-deploy validation

`scripts/validate-intune-policy-conflicts.sh` checks for tenant-wide
`deviceConfigurationConflictSummary` entries (e.g. this stack's
`update-ring-w365` ring conflicting with another update ring a different
team pushed), and optionally the compliance/configuration state of
specific test device IDs. `deploy.yml` runs it (without test device
IDs) after every apply of this stack.
