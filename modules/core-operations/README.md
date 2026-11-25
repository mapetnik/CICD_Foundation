# core-operations

Provisions SecOps and observability building blocks for the central Log
Analytics workspace created in `stacks/02-platform-core`:

- `azurerm_monitor_data_collection_rule` resources, one per YAML-defined
  entry, controlling exactly which Windows Event Log channels and
  performance counters are ingested from associated VMs (e.g. AVD session
  hosts) into the central Log Analytics workspace. Associating a DCR with
  specific VMs (`azurerm_monitor_data_collection_rule_association`) is
  left to the consuming stack, since the target VMs typically live in a
  different stack than the Log Analytics workspace.
- `azurerm_sentinel_log_analytics_workspace_onboarding`, onboarding
  Microsoft Sentinel onto the same workspace behind a single YAML toggle.

## Why a module

Keeps data-ingestion policy and Sentinel onboarding as an independent,
YAML-driven operations concern, following
[docs/module-implementation-guide.md](/docs/module-implementation-guide.md).

## YAML schema

Configured under `stacks.operations` in `environments/<environment>.yaml`,
consumed by `stacks/02-platform-core`:

```yaml
stacks:
  operations:
    data_collection_rules:
      avd-events:
        description: "Windows Event Log and perf counters from AVD session hosts."
        windows_event_log_queries:
          - "Application!*[System[(Level=1 or Level=2 or Level=3)]]"
          - "System!*[System[(Level=1 or Level=2 or Level=3)]]"
        performance_counters:
          sampling_frequency_seconds: 60
          counter_specifiers:
            - "\\Processor Information(_Total)\\% Processor Time"
            - "\\Memory\\Available Bytes"
    sentinel:
      enabled: true
```

- `data_collection_rules` - map keyed by a stable short name (e.g.
  `avd-events`), referenced elsewhere via
  `stacks.avd.data_collection_rule_key`; every key becomes one
  `azurerm_monitor_data_collection_rule`. Each entry requires at least one
  `windows_event_log_queries` entry or a `performance_counters` block.
- `sentinel.enabled` - main switch for Sentinel onboarding; skipped when
  `false` or when the `stacks.operations` block is absent.

## Inputs / Outputs

See [variables.tf](./variables.tf) and [outputs.tf](./outputs.tf).

## Consumers

- `stacks/02-platform-core` - instantiates this module as
  `module.operations` and exposes `data_collection_rule_ids` for
  cross-stack consumption.
- `stacks/04-lz-modern-workplace-infra` - resolves
  `stacks.avd.data_collection_rule_key` against
  `data_collection_rule_ids` (via `terraform_remote_state`) and associates
  the resulting DCR with every AVD session host across all host pools.
