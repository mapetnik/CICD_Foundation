# CI and CD

## Deployment Controller

`deploy.yml` is the only coordinated deployment entry point. Its Preflight /
Discovery job selects domains from the registry and emits Tenant and Azure
Infrastructure matrices. Foundation and dependent waves retain their registry
dependencies while independent domains run in parallel. Preparation covers
State initialization and resource-group provisioning. The always-run
Deployment Summary reports actual GitHub results, selections, authorization
gates, skip reasons, and aggregate resource counts.

See the [rollout guide](ci-cd-rollout-guide.md) for selection examples and the
PLAN/Approval/APPLY lifecycle.

## Terraform execution baseline

The eight stack roots use Terraform 1.9.5 and one committed dependency
lockfile per root. Initialize with `-lockfile=readonly`. The lockfiles have
authenticated package checksums for Linux AMD64 and Windows AMD64.
The root validation job checks the CLI version before each Terraform command.

`scripts/deployment_contract.py` maps the three tenant stacks to the existing
shared production storage and the five subscription stacks to their existing
test or production storage and state keys. The associated tests compare
the 13 supported bindings with the existing Terraform backend declarations.

`scripts/plan_manifest.py` defines the version 1 manifest for the proposed
saved-plan flow. It validates the plan context, provider selections, backend,
state fingerprints and expiry. Provenance and comparison with the live
execution context belong to the PLAN and APPLY integration.

## Secure PLAN and APPLY contract

The reusable workflows in `.github/workflows/terraform-plan.yml` and
`.github/workflows/terraform-apply.yml` require a protected main run on its
first attempt. APPLY resolves the uniquely named PLAN artifact from the same
workflow run. The encrypted bundle is verified using GitHub archive metadata and
an attestation for the expected reusable signer and run attempt. APPLY
verifies the bundle and execution context before Azure login. It checks
live state fingerprints after login and before backend initialization.
It then applies only the verified saved plan with native locking.

PLAN uses Entra Blob reads and refuses absent, empty, leased or ambiguous
states. It reads the exact target and any active Network dependency before
and after planning. It uses the lock exception for PLAN and drift only.
State content fingerprints are compared independently of lock metadata.
APPLY records the resulting fingerprint and checks convergence for the
requested targets. Follow a targeted rollout with a separate full-stack PLAN.

All participating state writers share the registry-selected environment
concurrency group. TEST queues up to 100 pending jobs; production retains
its configured queue policy. PLAN is read-only and uses `-lock=false`;
APPLY uses the native AzureRM lease. APPLY verifies the saved state and
dependency fingerprints again immediately before the locked operation.
GitHub concurrency covers participating workflows in this repository;
recovery and external writers must be coordinated before cutover.

## Enterprise acceptance

### GitHub Free baseline

The private GitHub Free repository can run the workflow syntax, matrices,
credential-free CI, hosted or self-hosted runner routing, OIDC token requests,
and concurrency controls. OIDC, self-hosted runners, `queue: max` concurrency,
and Azure CLI are not Enterprise-exclusive. They remain subject to their
normal runtime prerequisites: a registered runner where selected, a matching
Entra federated credential and Azure RBAC, and the private-repository Actions
quota.

The deployment path intentionally remains blocked on the current private
repository. Environment secrets require Pro, Team or Enterprise Cloud, while
Environment variables require Pro or Team for private repositories and are
included with Enterprise Cloud. Private-repository branch protection is
available from Pro; required reviewers, wait timers and custom deployment
protection rules for private repositories require Enterprise Cloud. GitHub
Free also cannot generate artifact attestations for a private repository.
Enterprise-only acceptance additionally covers the target
organization transfer, Enterprise audit evidence, policy inheritance and
organization-wide governance. The detailed evidence and current local
limitations are recorded in the [Enterprise validation guide](github-enterprise-cloud-validation-guide.md#phase-4---private-github-free-baseline-validated-2026-12-08).

Phase 5B on 2026-12-09 established a validated development baseline: the
actual hosted CI run passed, all eight Terraform roots passed local
`validate`/`test`, complete security scanning passed, and the initial
TEST target is `westeurope.hub-1` on the Network root. The repository is
not deployment-ready. The current TEST federated credentials use legacy
subjects while GitHub requires immutable subjects, the deployment identities
have no effective RBAC, and independent provisioner/backend-protection
evidence and protected Environments remain outstanding. The exact read-only
findings and Phase 7 boundary are recorded in
[Phase 5B - GitHub Free development-baseline feasibility](github-enterprise-cloud-validation-guide.md#phase-5b---github-free-development-baseline-feasibility).

The complete chronological integration and release procedure is defined in
the [GitHub Enterprise Cloud integration and validation
guide](github-enterprise-cloud-validation-guide.md). Every new implementation
phase must record otherwise-unexecutable live tests there. Production
operations remain gated until all mandatory cases are `LIVE VALIDATED`.

The target platform is GitHub Enterprise Cloud. Repository, owner, tenant,
subscription, identity and environment values come from the registry and
operator values. Configure valid enterprise CODEOWNERS before requiring
code-owner review. The optional `--configure-governance` operation in
`bootstrap/03-setup-github-repo.sh` configures branch protection and an
active ruleset requiring pull requests, code-owner review, the `ci-success`
status, linear history and protection against force pushes and deletion.
It refuses an existing conflicting managed ruleset. Run this operation only
with explicit authorization for repository-wide settings.

| Acceptance state | Meaning |
| --- | --- |
| `IMPLEMENTED` | The repository contains the intended path and fail-closed controls. |
| `LOCALLY VALIDATED` | A named offline check passed against the current revision. |
| `ENTERPRISE VALIDATION PENDING` | The control requires an Enterprise repository or live Azure and GitHub identities. |
| `LIVE VALIDATED` | An authorized live run recorded the actual result for the specified revision and scope. |

The private development repository is not an Enterprise acceptance target.
Keep production cutover disabled. After explicitly authorizing a dedicated
TEST run, the enterprise operator verifies branch protection, rulesets,
Environment reviewers, identity trust and scoped RBAC, then enables only the
TEST cutover gate for that run. Verify the OIDC exchange, state read and lease
permissions, artifact attestation and queue behavior. Confirm that a changed
state or dependency rejects APPLY, including changes while approval is
pending. Exercise a controlled saved plan and verify the actual lease and
post-apply fingerprint. Production cutover requires separate approval after
its independent Environment and identity controls are verified. No local
test substitutes for these live checks. Image build and privileged runner
lifecycle paths remain blocked until their implementations and approvals exist.

Keep `SECURE_TERRAFORM_CUTOVER_READY` unset until the relevant live checks
are approved. Routine callers now use the coordinated workflows.
GitLab and local rollout writes are blocked in the repository checkout.
Before activation verify role
client IDs, exact OIDC subjects, expected repository IDs, environment
approval, matched plan encryption keys and attestation support. Private
runner scopes also require a verified `PRIVATE_RUNNER_IMAGE`.
Validate the actual cohort exclusion and pending approval behavior in
GitHub. The local workflow checks cover the declared groups and guard order.

The live capability tests need separate approval on a dedicated test
binding. PLAN needs Graph and ARM read rights as applicable and Blob read
on its exact target and active dependencies. Verify a denied Blob write
and lease operation on a disposable test blob. APPLY needs the intended
Graph and ARM deployment permissions and native lease and write access to
the designated test state. Verify the saved plan uses its runtime
credentials, aborting on unexpected identity, state, lease or scope. The
test binding must contain no production state or workload.

| Workflow | Purpose |
| --- | --- |
| `ci.yml` | Change selection, configuration/format/secret preflight, parallel Python/Terraform/module validation, infrastructure scanning, and the aggregate `ci-success` quality gate |

The CI process separates controller, preflight, technical, security, and
summary ownership. Manual and scheduled runs select every independently
locked module; pull requests select changed modules and their dependents.
The retained `ci-success` job is the stable branch-protection context and
reports skipped module matrices with the controller's selection reason.
| `deploy.yml` | Deployment Controller with registry-derived Tenant and Infrastructure matrix waves |
| `terraform-plan.yml` | Protected saved PLAN execution primitive |
| `terraform-apply.yml` | Protected saved-plan APPLY execution primitive |
| `terraform-provision.yml` | Independently approved State initialization and Resource Group provisioning |
| `image-build.yml` | Protected image-build identity boundary; fails closed until a build implementation is approved |
| `drift-detection.yml` | Scheduled read-only drift plans for enabled tenant, test, and prod stacks |
| `runner-admin.yml` | Protected runner lifecycle administration |

A YAML change selects the affected domains, including instances being removed
or disabled. The resolver reads module references, tenant fragments, workload
configuration, the domain registry, and configured State dependencies.
Foundation and dependent domains are placed into the native matrix waves
defined by that registry. Targeted dispatches do not invent additional
dependencies beyond the registry.

Pull requests run credential-free validation and mocked Terraform tests.
Production PLAN produces an attested saved plan from protected main. After
review in the matching protected Environment, APPLY validates that artifact
and uses it with backend locking.

Technical versions and immutable action references are synchronized from
`scopes/global.yaml` by `scripts/deployment_contract.py sync-versions`.
Dependabot proposes provider, action, and Python manifest updates; the normal
version check blocks a proposal until the central policy, local declarations,
lockfiles, and requirement manifests agree. Action references remain
immutable SHAs. Provider locks and saved-plan compatibility remain reviewed
local artifacts rather than generated aliases.

See the [deployment runbook](deployment-guide.md) for workflow inputs, authentication, approval gates, and operations.


## Nightly drift detection

The workflow runs at 03:00 UTC and accepts manual dispatch from protected
main. It enumerates enabled roots through the tenant and domain matrix
tools. Each matrix row invokes the reusable PLAN in drift mode using
`ARM_CLIENT_ID_PLAN` and the canonical PLAN OIDC subject for its scope.
Independent registry scopes can run concurrently; each reused PLAN remains
serialized by its State writer concurrency group. Production uses `prod-plan`.
The deployment cutover gate applies here, too. The previous drift-specific
identities are retirement candidates in
the separately approved cutover.

PLAN checks that the exact state blob and active Network dependencies
are readable before backend init. Drift mode passes
`-detailed-exitcode -lock=false` and publishes no saved plan artifact.
Exit code 2 adds a warning and summary. Other nonzero results fail the
job. Drift coverage follows provider refresh behavior. Review Intune
write-time provisioners and W365 assignment actions separately through
the approved operations paths.
[Phase 2B writer integration](phase-2b-writer-integration.md)

Before Wave 1, run `bash scripts/verify-live-readiness.sh` to check local tool versions and unresolved placeholders. Deployment jobs run the scope values gate and validate merged configuration before Terraform. See the [deployment runbook](deployment-guide.md) for scope selection and the rollout sequence.
