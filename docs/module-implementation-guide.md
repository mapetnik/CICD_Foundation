# Module Implementation Guide

Standard structure every entry under `modules/` must follow. Use
`modules/core-naming/` as the reference template — it is the first module
brought fully into compliance with this guide, including its
`tests/*.tftest.hcl` suite.

## Required files

| File | Purpose |
| --- | --- |
| `main.tf` | Resource/data-source logic. |
| `variables.tf` | Typed, documented input variables. Every variable must have a `description`; add `validation` blocks for values with real constraints (e.g. length limits, allowed enums). |
| `outputs.tf` | The module's public interface. Every output must have a `description`. Only expose what calling stacks actually need — don't re-export every resource attribute "just in case". |
| `versions.tf` | Pinned `required_version` (Terraform) and `required_providers` (see [language-and-provider-selection.md](./language-and-provider-selection.md) for the version matrix). A module that declares no provider/resource/data blocks of its own (e.g. `core-naming`, which only computes names from `locals`) still gets a `versions.tf` with `required_version` only, for consistency — its absence should never be the reason a contributor isn't sure whether a module was finished. |
| `README.md` | What the module does, its required inputs, the permissions/RBAC it assumes the calling identity already has, and any operational caveats (e.g. non-idempotent Graph calls). |
| `tests/*.tftest.hcl` | Native Terraform tests (`terraform test`, requires Terraform >= 1.6). See below. |

## Writing `tests/*.tftest.hcl`

- Prefer `command = plan` over `command = apply` wherever the module's
  logic can be verified without creating real resources (string
  formatting, conditional `count`/`for_each` expressions, validation
  rules). This keeps the test suite runnable in CI without any cloud
  credentials — see `ci-pr.yml`'s "Terraform Tests" step in
  [ci-cd-guide.md](./ci-cd-guide.md).
- Use `command = apply` only when a test must inspect a computed resource
  attribute Terraform can't resolve at plan time (rare at the module
  level in this repository; more common for stacks).
- One `run` block per behavior being verified, with a descriptive name
  (`run "generates_expected_names"`, not `run "test1"`) and an
  `error_message` on every `assert` block explaining what broke, not just
  what was expected.
- Cover: the "happy path" default inputs, at least one edge case specific
  to that module's logic (e.g. a workload name long enough to force
  truncation in `core-naming`'s `storage_account_safe_name` output), and
  default-value behavior for every optional variable.
- Do not write tests that only restate a hard-coded constant or a
  language/provider default — assert on the module's own computed logic.

## Variable and output naming

- Prefix variables that could otherwise collide across merged stacks with
  a workload tag when the same stack consumes two modules with
  overlapping concepts (see `04-lz-modern-workplace-infra`'s
  `w365_spoke_address_space` / `avd_spoke_address_space`) — this is a
  stack-level concern, not something modules need to anticipate
  themselves, since a module is only ever called once per stack today.
- Output names should describe the resource, not the module
  (`virtual_network_id`, not `vnet_id` or `id`), since callers read them
  as `module.<name>.output` and the output name is the only remaining
  context once destructured via `terraform_remote_state`.

## Provider declarations

Every module's `versions.tf` declares its own `required_providers` block
— do not rely on a stack's root-level provider configuration propagating
implicitly. Pin with `~>` (allow patch/minor upgrades, block majors) per
[language-and-provider-selection.md](./language-and-provider-selection.md).
