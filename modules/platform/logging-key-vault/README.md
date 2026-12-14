# logging-key-vault

Central Log Analytics workspace and a shared Key Vault, the always-on
platform prerequisites consumed by `stacks/02-platform-core`.

## Why a module (and not inline resources)

Prior to the v3 restructure, these two resources lived inline in
`stacks/02-platform-core/main.tf`. Every other topic in the repo is
composed from a `modules/*` building block, so this module is a
lift-and-shift of that same logic into the standard shape (`main.tf`,
`variables.tf`, `outputs.tf`, `versions.tf`, `tests/`) described in
[docs/module-implementation-guide.md](/docs/module-implementation-guide.md).
No resource arguments changed.

## Inputs / Outputs

See [variables.tf](./variables.tf) and [outputs.tf](./outputs.tf).

## Consumers

- `stacks/02-platform-core` - the only current caller. Other stacks read
  `log_analytics_workspace_id` via `terraform_remote_state` (e.g.
  `stacks/04-lz-modern-workplace-infra`'s AVD host pool diagnostic
  setting), not by calling this module a second time.
