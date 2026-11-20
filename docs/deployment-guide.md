# Deployment Guide

Chronological runbook from a brand-new tenant to an ongoing, add-a-stack
workflow. See [architecture-guide.md](./architecture-guide.md) for the
*why* behind each layer, and
[security-and-permissions.md](./security-and-permissions.md) for the OIDC
identity/permission model referenced below.

## 1. Prerequisites

- [Terraform](https://developer.hashicorp.com/terraform/downloads) >= 1.6.0
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), logged in via `az login`
- [GitHub CLI](https://cli.github.com/), logged in via `gh auth login`
- [yq](https://github.com/mikefarah/yq#install) — reads `environments/*.yaml` locally (preinstalled in CI)
- [TFLint](https://github.com/terraform-linters/tflint) / [tfsec](https://github.com/aquasecurity/tfsec) (optional locally — enforced in CI)
- [pre-commit](https://pre-commit.com/) (optional but recommended — runs `terraform fmt`, `terraform validate`, `tflint`, `tfsec` before every commit)

## 2. Run the bootstrap (one-time, per tenant)

Someone with Owner (or User Access Administrator + Contributor) rights on
each subscription, Application Administrator in Entra ID, and admin
rights on the GitHub repository edits `bootstrap/bootstrap.yaml` (GitHub
org/repo, the three subscriptions' IDs, prod reviewers, state-backend
names), then runs:

```bash
./bootstrap/bootstrap-all.sh
```

This provisions, for **each** of the three targets (`tenant`, `test`,
`prod`):

- The shared Terraform state storage account (`tenant`/`test` get their
  own, separate from `prod`'s — see `environments/*.yaml`'s `state:`
  section).
- A separate Entra ID App Registration with OIDC federated credentials
  (default branch, pull requests, and that target's GitHub Environment —
  see [security-and-permissions.md](./security-and-permissions.md)).
- For `test`/`prod` only: the custom least-privilege Azure RBAC role
  (`bootstrap/azure-custom-role.json`) assigned at subscription scope.
- For `tenant` only: the Microsoft Graph application permissions listed in
  [security-and-permissions.md](./security-and-permissions.md), granted
  with admin consent.
- The GitHub repository Variables (`AZURE_TENANT_CLIENT_ID`,
  `AZURE_TEST_CLIENT_ID`, `AZURE_PROD_CLIENT_ID`, and matching
  `_TENANT_ID`/`_SUBSCRIPTION_ID` variables), the `tenant`/`test`/`prod`
  GitHub Environments (`prod` requires the reviewer(s) from
  `bootstrap.yaml`, restricted to `main`), and branch protection on `main`.

Each underlying script can also be run individually with its own flags
(`--target tenant|test|prod`) — see each script's header comment.

## 3. Enable the stacks you want live

In `environments/tenant.yaml` and/or `environments/{test,prod}.yaml`'s
`stacks:` section, set `enabled: true` for every stack you want deployed
on the next push to `main`. `stacks/02-platform-core`'s foundation half
has no toggle; it always deploys. Day-1 rollouts commonly start with just
`stacks/02-platform-core` + `stacks/01-tenant-intune-mgmt` enabled, adding
the rest later — see [architecture-guide.md](./architecture-guide.md) for
the full modular system rationale.

## 4. Work on a stack

```bash
./scripts/generate-backend-config.sh prod
cd stacks/03-platform-connectivity
terraform init -backend-config=../../environments/prod.backend.hcl
terraform plan -var environment=prod
```

Open a pull request. `ci-pr.yml` runs formatting/lint/validate/tests;
`plan-stack.yml` posts a plan as a PR comment for review; `security-scan.yml`
runs tfsec/secret scanning. Once merged, `deploy-tenant.yml` or
`deploy-environment.yml` (whichever path filter matches) re-plans and
applies for real — see [ci-cd-guide.md](./ci-cd-guide.md).

## 5. Adding a new stack

1. Pick the next unused numeric prefix within the right scope tier (see
   [architecture-guide.md](./architecture-guide.md#3-module-and-stack-naming)),
   e.g. `06-<short-name>` for a new per-subscription stack.
2. Scaffold the standard files (`backend.tf`, `providers.tf`, `main.tf`,
   `variables.tf`, `terraform.tfvars`, `outputs.tf`) — copy an existing
   stack with a similar networking pattern as a starting point.
3. Add the Main switch block to `main.tf` (unless the stack should
   always deploy, like `02-platform-core`'s foundation half):
   ```hcl
   locals {
     config     = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))
     is_enabled = try(local.config.stacks.<your_key>.enabled, true)
   }
   ```
   then `count = local.is_enabled ? 1 : 0` on every resource/module block,
   `[0]`-indexed cross-references, and null-safe outputs.
4. Add a matching `<your_key>: enabled: true/false` entry under `stacks:`
   in every relevant `environments/*.yaml` file.
5. Set a unique `key = "<NN-name>.tfstate"` in `backend.tf`.
6. Reuse an existing `modules/` building block before writing a new
   resource from scratch; extract a new module if the pattern will be
   reused by more than one stack.
7. Decide the networking pattern per
   [architecture-guide.md §5](./architecture-guide.md#5-hub-and-spoke-networking):
   own spoke VNet (VM footprint), hub shared-services subnet (PaaS-only),
   or no VNet considerations (azuread/Graph-only).
8. If the stack needs an output from another stack, read it via
   `terraform_remote_state` pointed at that stack's state `key` — never
   hard-code a value another stack's Terraform already computed.
9. Add an entry to `.github/CODEOWNERS` for the new stack's path.
10. If the stack calls Microsoft Graph or needs new Azure resource types,
    extend `bootstrap/setup-github-oidc.sh`'s Graph permissions or
    `bootstrap/azure-custom-role.json`'s RBAC actions, then re-run
    `bootstrap/setup-github-oidc.sh --target <tenant|test|prod>`.
11. No CI/CD workflow changes are needed — `ci-pr.yml`, `plan-stack.yml`,
    `deploy-tenant.yml`, and `deploy-environment.yml` all detect changed
    stacks dynamically from `git diff`, provided the new stack's path
    falls under an existing workflow's path filter (tenant-scoped vs.
    per-subscription — add the new path to the relevant workflow's
    `paths:` list if it introduces a genuinely new top-level path).

## 6. State recovery

If a stack's Terraform state is suspected corrupted or out of sync with
Azure:

1. Run `drift-detection.yml` manually (`workflow_dispatch`) against the
   affected stack to confirm the scope of the drift before touching
   anything.
2. For a single resource out of sync, prefer `terraform apply` (to
   reconcile forward) or a targeted `terraform state rm` +
   `terraform import` (to re-adopt a resource Terraform lost track of)
   over editing the state file directly.
3. The state storage account has blob versioning and soft-delete enabled
   (set up by `bootstrap/setup-azure-backend.sh`) — a previous version of
   the `.tfstate` blob can be restored from there as a last resort.
4. Never run `terraform apply` locally against `prod`'s state outside the
   pipeline's `prod` GitHub Environment gate, even during an incident —
   use `workflow_dispatch` on `deploy-stack.yml`'s apply job if a manual
   re-apply is genuinely needed, so the change still goes through the
   reviewer approval gate and is captured in the Actions run log.

## 7. CI/CD runners

All workflows default to GitHub-hosted `ubuntu-latest` runners. If a
pipeline must reach a privately-networked resource unreachable from
GitHub's public runners, provision
[self-hosted runners](https://docs.github.com/actions/hosting-your-own-runners)
in a dedicated management VNet peered to the hub, and point the relevant
job(s) at `runs-on: [self-hosted, azure]` instead — none of today's
workflows need this, since all current Azure resources are reachable over
their public management-plane endpoints.
