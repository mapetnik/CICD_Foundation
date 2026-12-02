# core-governance

Provisions subscription/management-group-scoped governance guardrails on
top of the custom-policy support already in
[`gov-policy-guardrails`](/modules/gov-policy-guardrails/README.md):

- Assignments of Azure's **built-in** policy definitions - "Allowed
  locations" and "Allowed virtual machine size SKUs" - resolved by
  `display_name` via `data "azurerm_policy_definition"` rather than
  hardcoded GUIDs, so the assignment always targets whichever definition
  version Azure currently publishes.
- Microsoft Defender for Cloud (CSPM) pricing tiers, via
  `azurerm_security_center_subscription_pricing`. This resource is
  **subscription-scoped** (not management-group-scoped like the policy
  assignments above), since Defender for Cloud pricing is configured per
  subscription.

## Why a module

Keeps built-in guardrails and Defender for Cloud as an independent,
YAML-driven governance concern, following
[docs/module-implementation-guide.md](/docs/module-implementation-guide.md).

## YAML schema

Configured under `stacks.governance` in `environments/<environment>.yaml`,
consumed by `stacks/02-platform-core`:

```yaml
stacks:
  governance:
    # ... existing custom-policy guardrails block (gov-policy-guardrails) ...
    builtin_guardrails:
      enabled: true
      allowed_locations:
        - "westeurope"
        - "northeurope"
      allowed_vm_skus:
        - "Standard_D2s_v5"
        - "Standard_D4s_v5"
    defender_for_cloud:
      enabled: true
      plans:
        VirtualMachines: "Standard"
        KeyVaults: "Standard"
        StorageAccounts: "Standard"
```

- `builtin_guardrails.enabled` - main switch; skipped entirely when
  `false` or when the block is absent.
- `builtin_guardrails.allowed_locations` / `allowed_vm_skus` - each is
  independently optional; an empty list skips that specific assignment
  even while `builtin_guardrails.enabled` is `true`.
- `defender_for_cloud.plans` - map of
  `azurerm_security_center_subscription_pricing` `resource_type` to tier
  (`"Free"` or `"Standard"`), applied at subscription scope.

## Inputs / Outputs

See [variables.tf](./variables.tf) and [outputs.tf](./outputs.tf).

## Consumers

- `stacks/02-platform-core` - instantiates this module as
  `module.governance_extras`, gated by
  `stacks.governance.builtin_guardrails`/`defender_for_cloud`.
