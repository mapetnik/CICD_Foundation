# gov-policy-guardrails

Creates custom Azure Policy definitions from plain JSON policy-rule files
and assigns them to a management group, so guardrails apply consistently
across every subscription underneath it.

Keeping the policy rule body as a standalone JSON file (read via `file()`)
rather than inlining it as HCL keeps the rule reviewable/diffable the same
way the Intune JSON templates in `stacks/01-tenant-intune-mgmt` are — by people
who think in Azure Policy JSON, not HCL.

## Usage

```hcl
module "guardrails" {
  source = "../../modules/gov-policy-guardrails"

  management_group_id = data.azurerm_management_group.landing_zone.id
  enforce              = true

  policy_definitions = {
    "deny-public-endpoints" = {
      display_name     = "Deny Public Endpoints for AI and Storage"
      description      = "Denies public IPs and requires publicNetworkAccess=Disabled on AI/Storage resources."
      category         = "Network Security"
      mode             = "All"
      policy_rule_file = "${path.module}/policies/deny-public-endpoints.json"
    }
  }
}
```

## Inputs

See [variables.tf](./variables.tf): `management_group_id`, `enforce`,
`policy_definitions` (map of definition name -> display_name,
description, category, mode, policy_rule_file, parameters_file,
assignment_parameters_file).

## Outputs

| Name                   | Description                                      |
| ------------------------ | --------------------------------------------------- |
| policy_definition_ids  | Map of policy name -> policy definition resource ID |
| policy_assignment_ids  | Map of policy name -> policy assignment resource ID |
