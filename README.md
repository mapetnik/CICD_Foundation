# cicd-terraform-blueprint

Enterprise Terraform/Azure monorepo built as a **plug-and-play kit**
(building-block system): a small, unbreakable **tenant/platform core**, a
set of fully isolated **stacks** (one Terraform state each) that can be
switched on or off per environment, and a **Configuration-as-Data** Single
Source of Truth that drives Terraform, CI/CD, and bootstrap scripts alike.

Covers a hub-and-spoke network foundation, Windows 365 and Azure Virtual
Desktop workloads, a Zero Trust identity baseline (Conditional Access +
Intune), a secure Azure AI platform, and policy governance — see
[docs/architecture-guide.md](docs/architecture-guide.md) for the full
design rationale.

## Structure

Three layers, as described in detail in
[docs/architecture-guide.md](docs/architecture-guide.md):

1. **`bootstrap/`** — the one-time motor: three separate Entra ID OIDC
   identities (`tenant`, `test`, `prod`), two Terraform state backends, and
   GitHub repo/environment setup. Run once per tenant.
2. **`modules/` + `stacks/`** — every topic is an isolated,
   independently-stateful **stack**, built from reusable **modules**.
   Tenant-scoped stacks (`00`, `01`) deploy Entra ID/Intune via Microsoft
   Graph; platform/landing-zone stacks (`02`–`05`) deploy Azure resources.
3. **`environments/*.yaml`** — the *Main switch* (main switch): every
   togglable stack reads its `enabled: true/false` flag from here, so new
   stacks can be plugged in later without touching the others.

```
cicd-terraform-blueprint/
├── bootstrap/                              # [LAYER 1] One-time bootstrap (3x OIDC identities + 2x state backends + GitHub setup)
│   ├── bootstrap-all.sh                    # Wrapper: runs the scripts below in sequence
│   ├── setup-azure-backend.sh              # Creates ONE Terraform state storage account (run twice: shared + test)
│   ├── setup-github-oidc.sh                # Per --target {tenant|test|prod}: Entra ID app, OIDC federation, Graph perms or custom RBAC role
│   ├── azure-custom-role.json              # Least-privilege custom RBAC role definition (test/prod identities only)
│   └── setup-github-repo.sh                # gh CLI: repo Variables (x3 identities), tenant/test/prod Environments, branch protection
├── .github/
│   ├── CODEOWNERS                          # Governs who must approve PRs for which stack/module
│   ├── dependabot.yml                      # Automated Terraform provider + GitHub Actions updates
│   └── workflows/
│       ├── ci-pr.yml                       # PR: fmt/lint/validate/terraform test across the whole repo
│       ├── plan-stack.yml                  # PR: advisory per-stack plan + PR comment (never applied)
│       ├── deploy-stack.yml                # Reusable: plan (branch OIDC) -> saved artifact -> apply (environment-gated OIDC)
│       ├── deploy-tenant.yml               # CD: rolls out stacks 00/01 against the 'tenant' identity + environment
│       ├── deploy-environment.yml          # CD: deploys selected test/prod stacks
│       ├── security-scan.yml               # PR/cron: tfsec, tflint, gitleaks secret scanning
│       └── drift-detection.yml             # Nightly: plans enabled stacks and reports drift
├── docs/                                   # Documentation as code (single consolidated reference per topic)
│   ├── architecture-guide.md               # Supermodul logic, tenant/platform split, dependency graph, modular system toggles
│   ├── module-implementation-guide.md      # Standard module layout + required *.tftest.hcl tests
│   ├── language-and-provider-selection.md  # AzureRM vs AzureAD vs AzAPI vs Graph — binding per-domain choice
│   ├── security-and-permissions.md         # The 3-OIDC-identity model, RBAC, Graph permissions, break-glass
│   ├── ci-cd-guide.md                      # Workflow inventory, concurrency, saved-plan-artifact design
│   └── deployment-guide.md                 # Chronological bootstrap -> first deploy -> add-a-stack runbook
├── environments/                           # [LAYER 3] Configuration as Data: Single Source of Truth
│   ├── tenant.yaml                         # Drives stacks 00/01 (Entra ID, Intune) — no Azure subscription
│   ├── test.yaml                           # Drives stacks 02-05 against the test subscription/state backend
│   └── prod.yaml                           # Drives stacks 02-05 against the prod subscription/state backend
├── modules/                                # [LAYER 2] Reusable building blocks (DRY)
│   ├── core-naming/                        # Company-standard resource names (CAF-style)
│   ├── core-logging-kv/                    # Log Analytics workspace + Key Vault
│   ├── net-hub-boundary/                   # Hub VNet, subnets/NSGs, Azure Firewall, forced tunneling
│   ├── mw-w365/                            # Windows 365 Cloud PC Azure-side resources + Azure Network Connection
│   ├── mw-avd/                             # AVD host pools, workspaces, app groups, session hosts
│   ├── ai-foundry-secure/                  # Azure OpenAI + AI Search, private-endpoint-only
│   ├── sec-conditional-access/             # Standard Conditional Access policies (MFA, compliant device)
│   ├── ep-intune-policies/                 # Intune Graph-API policy push (compliance/update-ring/baseline/provisioning)
│   └── gov-policy-guardrails/              # Custom Azure Policy definitions + management-group assignment
├── stacks/                                 # [LAYER 2] Actual deployments (root modules, one state each)
│   ├── 00-tenant-identity-sec/             # [tenant.yaml] Entra ID groups, break-glass, Conditional Access
│   ├── 01-tenant-intune-mgmt/              # [tenant.yaml] Intune baselines, compliance, update rings
│   ├── 02-platform-core/                   # [test/prod.yaml] Logging, Key Vault, policy guardrails — always-on
│   ├── 03-platform-connectivity/           # [test/prod.yaml] Hub VNet, Firewall, DNS, network boundary — togglable
│   ├── 04-lz-modern-workplace-infra/       # [test/prod.yaml] Windows 365 + AVD host pools — togglable
│   └── 05-lz-data-and-ai/                  # [test/prod.yaml] AI Foundry (OpenAI + AI Search) — togglable
├── scripts/                                # Ongoing/ops helper scripts (not one-time bootstrap — see bootstrap/)
│   ├── generate-backend-config.sh          # Renders a -backend-config file from environments/<env>.yaml
│   ├── scaffold.sh                         # Generates an environment or a disabled generic stack
│   ├── validate-w365-graph.sh              # Post-deploy check that CloudPC.ReadWrite.All Graph access works
│   ├── validate-w365-anc-status.sh         # Post-deploy check that the W365 Azure Network Connection is healthy
│   └── validate-intune-policy-conflicts.sh # Tenant check: Intune device configuration conflicts
├── .gitignore                              # Ignores local state, crash logs, keys, and generated backend-config files
├── .tflint.hcl                             # Terraform linter rule set
├── .pre-commit-config.yaml                 # (Optional) local checks before git commit
├── variables.tf                            # Shared variable definitions, copied into each unmigrated stack (see below)
└── README.md                               # This file
```

## Getting started

See [docs/deployment-guide.md](docs/deployment-guide.md) for the full
runbook. In short:

1. **Edit `environments/tenant.yaml`, `test.yaml` and `prod.yaml`**:
   configure tenant/subscription IDs, `global.state` and
   `global.bootstrap` (GitHub settings live in tenant.yaml). The tenant
   and prod `global.state` entries must match. Then run the bootstrap:

   ```bash
   ./bootstrap/bootstrap-all.sh
   ```

   This creates **two** Terraform state storage accounts (shared, used by
   `tenant`+`prod`; a separate one for `test`), **three** separate Entra ID
   App Registrations/OIDC identities (`tenant`, `test`, `prod` — see
   [docs/security-and-permissions.md](docs/security-and-permissions.md) for
   why they're never combined), and the matching GitHub repo Variables,
   Environments, and branch protection. Each script in `bootstrap/` can
   also be run individually with its own CLI flags — see each script's
   header comment.

2. **Adjust [.github/CODEOWNERS](.github/CODEOWNERS)** with your real team handles.

3. **Review the generated GitHub variables** and environment protections.

4. **Enable the stacks you want live** in each `environments/*.yaml`'s
   `stacks:` section (`enabled: true`/`false` — see
   [docs/architecture-guide.md](docs/architecture-guide.md)).
   `02-platform-core` has no toggle; it always deploys.

5. **Add or modify stacks** under `stacks/`, each with its own `backend.tf`
   (partial config, `use_oidc = true` + `key` only) pointing at a unique
   key in the appropriate state backend, and referencing shared logic from
   `modules/`. See
   [docs/module-implementation-guide.md](docs/module-implementation-guide.md)
   for the required module layout and `*.tftest.hcl` tests.

## Workflows

- **`ci-pr.yml`**: on every pull request, runs `terraform fmt -check`,
  `tflint`, `terraform validate`, and `terraform test` across every
  module/stack that changed.
- **`plan-stack.yml`**: on every pull request, generates an advisory
  per-stack `terraform plan` and posts it as a PR comment. This plan is
  **never** applied — see
  [docs/ci-cd-guide.md](docs/ci-cd-guide.md) for why the actual deploy
  always re-plans fresh at merge time instead of reusing it.
- **`deploy-stack.yml`** (reusable `workflow_call`): the core plan→apply
  engine. Its `plan` job authenticates with the target's branch-scoped OIDC
  credential (no Environment gate), runs `terraform plan -out=tfplan`, and
  uploads `tfplan` as a build artifact. Its `apply` job (`needs: plan`) is
  gated by the target's GitHub Environment, downloads the **exact same**
  artifact, and runs `terraform apply tfplan` — guaranteeing the plan that
  was reviewed is byte-identical to what gets applied.
- **`deploy-tenant.yml`** and **`deploy-environment.yml`**: on push to `main`,
  compute targets from changed stacks, local Terraform module calls, and
  enabled entries in each environment YAML. Production waits for selected
  test deployments and still requires GitHub Environment approval.
- **`security-scan.yml`**: on pull request and on a nightly cron, runs
  `tfsec`, `tflint`, and a `gitleaks` secret scan.
- **`drift-detection.yml`**: nightly (plus `workflow_dispatch`), runs
  `terraform plan -detailed-exitcode` against enabled stacks without
  applying anything. If a stack reports drift (or `plan` itself
  fails), it opens (or comments on an existing) GitHub issue labeled
  `drift-detection`.

See [docs/ci-cd-guide.md](docs/ci-cd-guide.md) for the full workflow
inventory, concurrency groups, and the saved-plan-artifact design
rationale (flagged there as an interpretation of the blueprint's
requirements, not something verified against a live GitHub Actions run).

## Security model

Three separate OIDC identities — `tenant`, `test`, `prod` — rather than one
shared service principal:

| Identity | Scope | Azure RBAC | Microsoft Graph |
| --- | --- | --- | --- |
| `tenant` | Entra ID / Intune only | None | `Policy.ReadWrite.ConditionalAccess`, `DeviceManagementConfiguration.ReadWrite.All`, `Group.Read.All`, `CloudPC.ReadWrite.All` |
| `test` | Test subscription only | Custom role (`bootstrap/azure-custom-role.json`) | None |
| `prod` | Prod subscription only | Custom role (`bootstrap/azure-custom-role.json`) | None |

The `prod` GitHub Environment requires manual reviewer approval
(configured by `bootstrap/setup-github-repo.sh`); `tenant`/`test` do not.
See [docs/security-and-permissions.md](docs/security-and-permissions.md)
for the full rationale, including the open question about whether the
`CloudPC.*` vs `DeviceManagementConfiguration.*` Graph permission families
need re-verification against current Microsoft Learn/Entra documentation
before a real tenant bootstrap.

## Configuration as Data

`environments/tenant.yaml`, `environments/test.yaml`, and
`environments/prod.yaml` are the Single Source of Truth for cross-cutting
values (tenant/subscription IDs, region, naming cost-center/owner tags,
break-glass accounts, Intune update-ring deferral days, state backend
coordinates, and the per-stack `enabled` Main switch toggles) — see
[docs/architecture-guide.md](docs/architecture-guide.md). Every stack
reads `environments/<environment>.yaml` via `yamldecode(file(...))` in a
`locals` block instead of declaring `location`/`location_short` variables.
The `environment` input selects the file; resource names and environment
tags use its `global.environment` value. Replace `{{COMPANY_CODE}}`,
`{{COUNTRY_CODE}}`, `{{COST_CENTER}}` and `{{OWNER}}` in the YAML files
before deployment. The
`global.naming.workloads` entries provide workload name components; changing them
can rename or replace existing resources, as can changes to
`global.naming.instances`, so review the Terraform plan.
Configure common and per-stack tags in `global.tags` and `global.stack_tags`;
the stack-level `tags` and `instance` inputs have been removed. Set
`global.naming.fslogix_storage_account_name` per environment to a globally unique
name; the previous stack input has been removed. The AI stack also receives
the centrally configured cost-center and owner tags.
Because a Terraform `backend` block
can't contain variables or function calls, the state backend
account/container is instead supplied at `terraform init` time via
`-backend-config=<generated-file>`, produced by:

```bash
./scripts/generate-backend-config.sh prod
terraform init -backend-config=../../environments/prod.backend.hcl
```

The cloud-backed plan, deployment, and drift workflows run this automatically
for every selected stack.

All stack inputs, including CIDRs, subnet layouts, SKU choices, retention,
and tenant policy settings, live in the environment YAML. The only Terraform
stack input is `environment`, which selects that file. Pass it explicitly,
for example `terraform plan -var environment=prod`. Migrate any previously
customized `.tfvars` values to the corresponding YAML fields before applying.

## Scaffolding

The templates in `templates/` use `{{PLACEHOLDER}}` tokens. With Bash and
mikefarah/yq v4 installed, generate an environment or a disabled generic
resource-group stack:

```bash
./scripts/scaffold.sh environment qa company de westeurope weu 1234 team TENANT_ID SUBSCRIPTION_ID STATE_RG STATE_ACCOUNT STATE_CONTAINER
./scripts/scaffold.sh stack 06 example app 001 test prod
./scripts/scaffold.sh module example
```

The generated environment starts with an empty `stacks` map; add the settings
required by any existing stacks before using it. Stack scaffolding adds a
disabled configuration to each named environment and never overwrites an
existing stack or environment. Set `enabled: true` in a `tenant`, `test`, or
`prod` YAML to enroll the generated root in automation; no workflow edits are
needed. Fully disabled roots are skipped, not destroyed.
Changes to multiple YAML files are not transactional: if installation
fails, inspect the reported stack and environment files before retrying.

## Shared variables

[variables.tf](./variables.tf) at the repository root holds common variable
definition (`environment`). Each stack **copies** the
relevant definitions into its own `variables.tf` rather than referencing
the root file directly — Terraform root modules cannot `source` variable
declarations from outside their own directory — so treat the root file as
the canonical reference to copy from, and keep per-stack copies in sync
when the shared shape changes. See
[docs/module-implementation-guide.md](docs/module-implementation-guide.md)
for the convention this implies when scaffolding a new stack.

## Continuous testing

Beyond the CI plan/CD apply gates, three scripts validate the *running*
tenant/subscription state, independent of whether Terraform itself
succeeded:

| Script | Checks | Run by |
| --- | --- | --- |
| `validate-w365-graph.sh` | Graph `CloudPC.ReadWrite.All` read access via the provisioning policies list | `deploy-environment.yml`, after `04-lz-modern-workplace-infra` |
| `validate-w365-anc-status.sh` | The W365 Azure Network Connection's `healthCheckStatus` is `passed`, not `failed`/`warning` | `deploy-environment.yml`, after `04-lz-modern-workplace-infra` (non-blocking) |
| `validate-intune-policy-conflicts.sh` | Tenant-wide `deviceConfigurationConflictSummary`, plus optional per-device compliance/configuration state | `deploy-tenant.yml`, after `01-tenant-intune-mgmt` |

For the ANC check, pass the display name, set `ANC_DISPLAY_NAME`, or set
`ENVIRONMENT` to derive it from the corresponding YAML file using `yq`.

`drift-detection.yml` is the fourth leg: a nightly `terraform plan` across
every stack, independent of any of the above.

## Documentation

- [docs/architecture-guide.md](docs/architecture-guide.md) — tenant/platform
  split, module/stack naming rationale, Configuration-as-Data pattern, hub-
  spoke networking, Zero Trust design, state isolation.
- [docs/module-implementation-guide.md](docs/module-implementation-guide.md) —
  standard module layout and required `*.tftest.hcl` tests.
- [docs/language-and-provider-selection.md](docs/language-and-provider-selection.md) —
  the binding AzureRM / AzureAD / AzAPI / Microsoft Graph decision matrix.
- [docs/security-and-permissions.md](docs/security-and-permissions.md) — the
  3-OIDC-identity model, RBAC, Graph permissions, break-glass accounts.
- [docs/ci-cd-guide.md](docs/ci-cd-guide.md) — workflow inventory, concurrency,
  saved-plan-artifact design.
- [docs/deployment-guide.md](docs/deployment-guide.md) — chronological
  bootstrap → first deploy → add-a-stack runbook, plus state-recovery notes.
