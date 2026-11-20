# sec-conditional-access

Company-standard Zero Trust Conditional Access baseline, built on the
`azuread` provider:

- **CA001 - Require MFA for all users**: requires MFA for every user,
  every cloud app, every client type.
- **CA002 - Require compliant device for cloud apps**: requires the
  signing-in device to be marked compliant (by Intune, see
  `stacks/01-tenant-intune-mgmt`).

Both policies exclude a **break-glass group** by object ID — this is a
hard requirement, not an optional nicety: Conditional Access policies can
lock out every admin account if misconfigured, and Microsoft's documented
mitigation is one or more emergency-access accounts, excluded from every
CA policy, with monitored sign-ins.

## Rollout safety

New/changed policies default to `policy_state =
"enabledForReportingButNotEnforced"` (report-only). Promote to `"enabled"`
only after reviewing sign-in logs / what-if reports for unexpected
impact. Never set `policy_state = "enabled"` for a first-time rollout.

## Usage

```hcl
module "conditional_access" {
  source = "../../modules/sec-conditional-access"

  break_glass_group_object_ids = [data.azuread_group.break_glass.object_id]
  policy_state                 = "enabledForReportingButNotEnforced"
}
```

## Inputs

See [variables.tf](./variables.tf): `break_glass_group_object_ids`,
`policy_state`, `included_applications`, `enable_require_mfa`,
`enable_require_compliant_device`.

## Outputs

| Name                                | Description                                            |
| -------------------------------------- | -------------------------------------------------------- |
| require_mfa_policy_id               | Object ID of the MFA policy, or null if disabled        |
| require_compliant_device_policy_id  | Object ID of the compliant-device policy, or null       |
