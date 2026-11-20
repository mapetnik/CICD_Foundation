# CI/CD Guide

## Workflow inventory

| File | Trigger | Purpose |
| --- | --- | --- |
| `ci-pr.yml` | `pull_request` | Format check, TFLint, `terraform validate`, and `terraform test` (native tests, `command = plan` only — no Azure credentials needed) for every changed module/stack. |
| `plan-stack.yml` | `pull_request` | For every changed stack, runs `terraform plan` and posts the plan as a PR comment for human review. Independent of CD — see "Saved plan artifacts" below. |
| `deploy-stack.yml` | `workflow_call` (reusable) | The shared plan→apply engine every CD workflow calls once per stack. |
| `deploy-tenant.yml` | `push` to `main` (paths: `stacks/00-tenant-identity-sec/**`, `stacks/01-tenant-intune-mgmt/**`, `environments/tenant.yaml`, relevant `modules/**`) | Deploys the tenant-scoped stacks via the `tenant` OIDC identity. |
| `deploy-environment.yml` | `push` to `main` (paths: `stacks/02-platform-core/**` .. `stacks/05-lz-data-and-ai/**`, `environments/{test,prod}.yaml`, relevant `modules/**`) | Deploys the per-subscription stacks to `test`, then `prod`, via their respective OIDC identities. |
| `drift-detection.yml` | nightly `schedule` + `workflow_dispatch` | `terraform plan -detailed-exitcode` against every stack's already-applied state; opens/updates a tracking issue on drift. |
| `security-scan.yml` | `pull_request` + nightly `schedule` | tfsec, TFLint, and secret scanning (gitleaks), independent of whether any stack actually changed. |

`.github/dependabot.yml` keeps Terraform provider versions and GitHub
Actions pinned-action SHAs current via automated PRs (see
[language-and-provider-selection.md](./language-and-provider-selection.md)
for why provider major-version bumps still need manual review even when
proposed by Dependabot).

## Saved plan artifacts — design decision

`deploy-stack.yml` runs **two sequential jobs in the same workflow run**
(triggered by the push to `main`, not reused across runs):

1. **`plan`** — authenticates via the branch-scoped OIDC federated
   credential (no `environment:` gate), runs `terraform plan -out=tfplan`,
   and uploads the binary `tfplan` as a build artifact.
2. **`apply`** (`needs: plan`, gated by `environment: <tenant|test|prod>`
   — `prod` requires manual reviewer approval per its GitHub Environment
   protection rule) — downloads that exact artifact and runs
   `terraform apply tfplan`.

This guarantees the plan that gets a human's (for `prod`) or an
automated gate's (for `tenant`/`test`) approval is **byte-identical** to
what is actually applied — no race condition between "what a reviewer
saw" and "what ran," and no risk of a stale plan silently drifting from a
newer `main` commit, since the plan and apply jobs run against the exact
same commit in the exact same workflow run.

`plan-stack.yml`'s PR-stage plan is deliberately **not** the same
artifact consumed by `deploy-stack.yml`: a PR plan is computed against the
PR's HEAD commit before merge, while `main` may have moved by the time
the merge actually lands (other PRs merged first, `environments/*.yaml`
changed, etc.). Treating the PR-stage plan as advisory-only and always
re-planning fresh at the start of the actual deploy run avoids relying on
a plan that may no longer reflect the real pre-apply state. This is an
inferred interpretation of "saved plan artifacts" for this repository, not
a hard Terraform/GitHub Actions requirement — revisit if a stricter
PR-plan-is-binding guarantee is ever needed (it would require re-running
`plan-stack.yml`'s plan at the exact merge commit immediately before
merge, e.g. via a merge queue).

## Stack/module change detection

Every workflow that needs to know "which stacks changed" uses the same
pattern: `git diff --name-only <base>...<head> | grep -E '^stacks/' | cut
-d/ -f1-2 | sort -u`, turned into a JSON array for a matrix `strategy`.
`ci-pr.yml` additionally detects changed `modules/<name>` directories the
same way, to run `terraform test` only where it's needed.

## Concurrency

Every CD workflow sets a `concurrency` group keyed on the stack path (and,
for `deploy-environment.yml`, the target environment too), so two
overlapping runs can never `terraform apply` the same stack/environment
pair at once — a second push while a deploy is in flight queues behind
it (`cancel-in-progress: false`; an in-flight `apply` must never be
cancelled mid-run).

## Backend initialization

`deploy-stack.yml` always uses the partial-backend-config +
`scripts/generate-backend-config.sh <environment>` pattern described in
[architecture-guide.md](./architecture-guide.md#4-configuration-as-data-environmentsyaml)
— every stack in this repository has been migrated to it, so there is no
longer a need to detect/branch on a legacy fully-literal `backend.tf`
pattern in CI (unlike the pre-v3 workflows this replaces).

## Post-deploy validation hooks

`deploy-stack.yml` runs an optional `validation_script` input (a path
under `scripts/`) after a successful apply, used today by:

- `scripts/validate-w365-graph.sh` and
  `scripts/validate-w365-anc-status.sh` (non-blocking — a fresh Azure
  Network Connection can report `pending`/`running` for several minutes)
  after `stacks/04-lz-modern-workplace-infra`.
- `scripts/validate-intune-policy-conflicts.sh` after
  `stacks/01-tenant-intune-mgmt`.
