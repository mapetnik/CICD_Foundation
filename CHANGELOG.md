# CICD Foundation - Overall Optimization

Author: Sebastian Staszek

## V8 - Deployment orchestration and naming optimization

- Resolve runner routing once in the existing deployment and drift selectors;
  use compact scope/domain matrix keys and single-job reusable PLAN/APPLY
  workflows. Retain dependency waves, State concurrency, workflow paths and
  protected role-specific execution.
- Add short deployment run titles and phase labels. Handle skipped jobs
  without timestamps in the summary.
- Diagnose manifest differences by field name only. Add a separate, optional
  first-attempt protected TEST single-domain dispatch switch for a newer
  GitHub-hosted Ubuntu image build with the same OS and architecture. Default
  parity remains strict; no private, tenant or production exception.
- Align naming guidance for future resources with CAF naming components while
  preserving deployed names, identifiers and State bindings.
- Preserve all Terraform versions, provider locks, encrypted-plan attestation,
  State integrity checks, permissions and approval controls. No new Azure
  resources, repository files or live operations are introduced.

## V7.3 - Workflow naming consolidation

- Use concise CI, CD, Ops and Terraform workflow display names for a clearer
  Actions overview. Keep Dependabot's native display name.
- Preserve workflow paths, triggers, job names and IDs, required check context,
  OIDC bindings, permissions and deployment behavior.
- Verify the repository's existing required checks before merging. No changes
  to branch protection or approval settings are part of this update.

## V7.2 - Workflow presentation and TEST Greenfield authorization handoff

- Use static English matrix phase labels and dynamic scope/domain names in
  executed reusable jobs. Preserve the registry-driven selection and job IDs.
- After protected TEST creation of missing resource groups, verify group
  existence and report authorization-required instead of attempting writes
  without group-scoped delegation. Keep cutover closed until the authorized
  bootstrap continuation and a successful provisioning verification.
- Report intermediate authorization status in the deployment summary; retain
  failure for incomplete groups, failed controls or failed RBAC reconciliation.
- No new repository files, role permissions, State bindings or production
  approval changes. No live operations performed by this update.

## V7.1 - Nonproduction post-APPLY convergence correction

- In the explicitly accepted nonproduction risk path only, omit the second
  lease during convergence and verify the complete State generation before
  and after the check. Native APPLY locking and strict approval paths unchanged.
- Preserve fail-closed handling of drift, active leases, missing State and
  changed content or generation. No new roles, workflows or repository files.
- Strict production convergence remains fail-closed; its lock metadata
  behavior requires separate validation before production use.

## V7 - Security profile and deployment orchestration optimization

- Keep strict State write-exclusion approval for production, tenant and push
  APPLY. Permit explicit, per-dispatch nonproduction risk acceptance for a
  single selected domain on protected main, with a live PLAN-side Storage baseline check.
- Combine independent tenant and workload foundation matrices, retaining the
  tenant-dependent boundary before workload-dependent execution. Six matrix
  jobs replace eight; preparation and summary remain separate.
- Keep existing identity, secret, RBAC, State bindings, runner and attestation
  contracts. No live resources, permissions or production settings changed.
- No new repository files. Existing bootstrap remains the authorization and
  provisioning entry point; no new bootstrap mechanism or approval secret.

## TEST RBAC readiness correction

- Remove unrestricted role assignment write/delete from the shared Operator
  template. Existing TEST role matches the reduced permissions.
- Require explicit continuation approval (`--migrate-legacy-operator`) to
  remove the exact legacy subscription-level APPLY grant after scoped RBAC
  reconciliation. Reject ambiguous or unexpected assignments.
- Preserve existing AIB conditional delegation. AVD, W365 and AI Foundry
  role assignment deployment requires separate restricted delegation before
  activation; this correction targets Network readiness only.
- No live changes performed. Production role definitions are not migrated;
  the shared template change must be reviewed before production cutover.

## V6 - Configuration and dependency selection consolidation (partial)

- Reuse the ordered YAML fragment loader for scope resolution and source
  tracking, preserving strict duplicate detection and runner instance handling.
- Remove the redundant identity mapping between domains and stack names.
- Use the existing strict YAML loader for toolchain version configuration.
- Keep Terraform roots, module addresses, registry bindings, security profiles
  and runner defaults unchanged. No live operations performed.
- Derive tenant fragment routing from the selected stack and configuration scope.
- Include JSON-only Terraform modules in full module discovery.
- Simplify required runner instance argument forwarding without changing gates.
- Normalize trailing blank lines in existing Terraform configuration inputs.
- Reuse one Graph device management API version local across endpoint resources.
- Document the configuration ownership and deployment boundaries in the existing
  architecture guide. Preserve the direct Terraform fixture and fallback paths
  until their parity with resolved JSON can be validated.
- Share recursive configuration merging between fragment loading and domain
  inspection while preserving strict duplicates and typed conflict checks.
- Recognize only the privileged bootstrap's literal ARM policy exemption
  requests as non-State operations; retain rejection of unknown State writers.
- Align version drift tests with the strict loader and regenerate the existing
  placeholder inventory from the current sources.
- Complete local regression with Python 3.12: 334 passed, 2 skipped,
  zero failures and zero errors.
- Successfully initialize, validate and test all eight Terraform roots
  using Terraform 1.9.5 and existing provider lockfiles.
- Preserve all thirteen State bindings and existing security boundaries.
- Full Python/HCL configuration parity and live Azure deployment
  validation remain pending.

## V5 - Inherited deployment profiles and runner defaults

- Resolve the manual selection preset once from the existing registry.
  The new auto mode inherits the shared default or a scope-specific profile.
  An explicit dispatch preset overrides that selection for one execution.
  Workflow matrices use the resolved scope/domain map and report the effective
  profiles. Existing scopes retain the configured selection by default.
- Keep profile selection separate from resource enabled flags, GitHub plan
  entitlements, authorization, security profiles and mandatory private runner
  routing. Push reconciliation, drift and State/group preparation retain the
  full binding inventory; no profile change implicitly retires resources.
- Move common runner operation defaults from duplicate TEST and Terraform
  declarations to shared tenant YAML. Terraform, configuration validation and
  readiness merge shared, scope and instance settings in that order. Existing
  PROD values and security-based capacity ceilings remain unchanged.
- Validation: 26 focused matrix/runner/workflow tests passed, five local preflight
  selection cases passed and TEST/PROD runner configuration predicates passed.
  Python, Bash, YAML and diff checks passed. Terraform and python-hcl2 are
  unavailable here; full version/HCL validation remains pending. No license
  discovery, remote execution, State or Azure modification was performed.
- Integration: overlay the V5 changed files onto V4 only.

## V4 - Private VMSS runner lifecycle and routing

- Use the selected workload region and existing region-code mapping to route
  PLAN and APPLY to active private pools. Reject missing regional pools rather
  than falling back to hosted runners. Keep all-region selection deterministic.
- Reserve a verified ARM instance at challenge time under the existing pool
  lease when its registration does not yet exist. JIT issuance still requires
  signed IMDS attestation, a current admission generation and durable binding.
- Retire never-issued reservations after a configurable timeout (default 15
  minutes, 1-120 allowed), or during drain. Reconcile confirmed deletion rows
  without runner IDs; check every known matching GitHub job before deleting
  a registered VM. Preserve log, lease, instance identity and ETag checks.
- Reuse in-memory GitHub App installation tokens until near expiration;
  invalidate on HTTP 401 without replaying mutating requests.
- No changes to State keys, Terraform resource addresses, PROD configuration,
  RBAC, network access or GitHub approval rules. Unknown JIT outcomes,
  incomplete attestation, unproven job completion and unverified orphan
  instances remain fail-closed. No live runner or Terraform validation.
- Validation: 33 targeted local runner tests passed; Python and shell syntax,
  YAML parsing and diff checks passed.
- Integration: overlay the V4 changed files onto V3 only. Review on the local
  optimization branch; do not activate deployment workflows.

## V3 - Bootstrap and initialization sequence

- Resolve backend-only coordinates from registered scope and shared YAML,
  without requiring resource-domain templates. The main bootstrap also uses
  this context for tenant naming and repository settings.
- Pin backend management requests to the resolved subscription. Create
  missing containers through the native ARM storage resource provider
  (`az storage container-rm`); skip existing containers, check privacy, and
  reject accounts that permit anonymous Blob access or shared keys. Keep
  network restrictions and existing State bindings unchanged.
- Reuse the already validated repository identity and immutable OIDC subject
  response. Remove an unreachable second subject-discovery branch and align
  the RBAC administrator workflow name with the provisioning workflow.
- Configure backend, workflow identities, State roles and workload group RBAC
  before optional Image Builder work. Missing AIB groups or identities are
  reported as pending; never reconcile or delete delegation based on an
  incomplete identity inventory.
- Keep the existing protected State initialization and runner write
  interlocks. No new resource ownership, role grants, State migration,
  private endpoint deployment or alternate runner is introduced.
- Validation: 10 targeted mocked backend, authorization and AIB tests passed;
  shell and Python syntax and Git diff checks passed. Azure/GitHub and
  Terraform were not executed. Private backend reachability and a fully
  authorized runner bootstrap remain external prerequisites. Full workload
  configuration is still required by the authorization continuation.

## V2 - Configuration and deployment selection

- Consolidate workload and tenant/CI selection in the existing Python resolver.
  Keep the legacy shell entry point as a five-line compatibility launcher.
- Resolve workload scopes, bindings, wave membership and environment names
  from the existing registry; preserve registry order within each wave.
- Reuse the same Terraform local-module graph for tenant and workload change
  detection, including shared modules outside the consuming domain directory.
  Retain conservative domain-directory routing, shared-image ownership and
  explicit domain prerequisites.
- Read committed YAML with the existing strict loader, cache scope snapshots,
  validate the configuration alias and fail on invalid requests.
- Route deployment and drift workflows directly to the consolidated resolver.
  Explicit domain selection does not automatically apply prerequisite roots:
  the existing final dispatch filter and authorization gates remain unchanged.
- Validation: 18 targeted workload matrix tests passed, including a shared
  Terraform JSON module, plus seven V1/V2 matrix comparisons (same membership
  and metadata; order now follows the registry). Python and workflow shell
  syntax checks and diff checks passed.
- Limits: the local environment has no Terraform or python-hcl2 installation.
  The HCL module graph in the real repository and live runner/bootstrap,
  RBAC, plan/apply and private connectivity were not verified in this revision.
  CI retains its existing pinned python-hcl2 dependency. No Azure operations,
  remote Git changes, State changes or deployments were performed.
- Integration: overlay only the V2 changed files onto the V1 tree. Review on
  a local branch. Do not push directly to main solely to validate this delta:
  the existing deployment workflow can apply on a push to main.

## V1 Status

Offline implementation revision against the supplied CICD_Foundation.zip.
This is a consolidated, locally checked improvement, not a live-qualified
release or a completed zero-touch bootstrap. No Azure or GitHub operations,
State writes, deployment, remote commits or pushes were performed.

## Implemented

- Registry: retain every original State binding, scope and dependency.
  Add optional deployment selection presets and a private-runner domain
  policy. Preserve the mandatory private routing for AVD and W365.
- Configuration: share the runner fragment normalization between committed
  Git snapshots and scope resolution. Use the selected repository root and
  registered configuration aliases. Keep strict duplicate/placeholder checks.
- Bootstrap: use the same scoped operator role name for creation, lookup,
  conditional RBAC grant and runtime reconciliation. Create missing reviewed
  definitions only through the privileged bootstrap; runtime only resolves
  the reviewed definition. Remove the unreachable legacy shared-app path
  that assigned Operator on the entire subscription.
- RBAC: consolidate exact assignment readback and role definition matching.
  Add a narrowly defined, scope-named metadata verification reader role for
  the existing RBAC administrator. It grants subscription-level read of
  policy definitions/assignments/exemptions, locks, role definitions,
  assignments and resource groups only. It has no mutation or data actions.
  Conditional role assignment writes remain group-scoped. This metadata
  grant is an additional permission and requires review before live use.
- Terraform provisioning: honor a provisioner-supplied pending inventory.
  Plan and apply each resource-group root in registry dependency order,
  retaining saved-plan checks and native locks. This avoids invalidating
  previously generated downstream plans when upstream State changes. A
  later root failure may leave earlier authorized group creation completed;
  continuation is idempotent, not transactional. Accept the current keyed
  runner group address instead of the retired count address.
- Terraform integration: consume exact registry binding keys for remote
  State readers; resolve configuration directory aliases for workload roots.
  Do not move addresses or alter ownership of existing resources.
- VMSS: consume the existing runner VM size setting (default and approved
  value remain Standard_D4ds_v5). Preserve zero initial capacity, ephemeral
  OS disk, trusted launch, private NIC, pinned Gallery version, locks and
  runtime-controlled instance counts. Existing disabled pools stay disabled.
  Consolidate PLAN/APPLY runner selection into the existing routing script;
  resolve only the requested scope when selecting a runner. Private domains
  never fall back to hosted execution when no active pool exists.
- Workflows: preserve reusable PLAN/APPLY workflows, OIDC paths, permissions
  and protected environment boundaries. Derive wave membership from the
  registry, use scope/domain job names, and display actual job results.
  Stop dependent planning on failed selected predecessor phases. Summary
  fails if a required preparation or selected execution job did not succeed.
  Explicit scope selection no longer enumerates unrelated scopes for
  manual all-stack discovery.
- Formatting: canonical LF text in the archive and patch, with a small
  .gitattributes policy for cross-platform execution. Changed source is
  English ASCII. No new Python/Shell framework or extra test files.

## Deployment selection

The workflow dispatch interface now offers `profile`. The presets in
`scopes/registry.yml` are an explicit initial design choice, not claims about
GitHub subscription capabilities or Azure pricing:

| Preset | Permitted domain selection |
| --- | --- |
| configured | Existing enabled configuration; default |
| free | network, platform, services |
| standard | free plus avd, w365 |
| enterprise | standard plus identity, security, endpoint |

These presets filter selected domains for PLAN/APPLY. They do not change
YAML enabled flags, grant access, change security profiles or activate
optional resources. An explicit selected stack must belong to the preset
and the selected scope. The tenant scope must still be selected to deploy
tenant domains. A free preset is not a guarantee of zero Azure cost or
compatibility with GitHub Free. License-specific controls require separate
verification. Use the existing per-scope YAML fragments and protected values
file; no new parallel configuration hierarchy is introduced.

The native Actions graph keeps two registry dependency tiers and four
matrix lanes (tenant/workload PLAN/APPLY). Unused jobs can still be displayed
as skipped; the job graph is not fully dynamic. Selecting a specific stack
still assumes its separately managed prerequisites are ready.

## Validation

- Compared all 13 registry State bindings, original scope entries,
  dependencies, domains and empty-branch contracts against the archive;
  unchanged.
- Changed Python parsed, YAML loaded and changed Shell plus inline workflow
  shell checked with bash -n. Changed source decoded as ASCII.
- 36 targeted existing unit tests passed across workload RBAC and adapter,
  provisioning, pending group mapping/plan, greenfield backend resolution,
  OIDC idempotency and scope values. Cloud commands in these tests were
  mocked. Test fixtures now represent the scoped Azure role response.
- Local TEST discovery for all four selection presets chose only the
  enabled network domain. Explicit network selection resolved only TEST.
  Hosted network runner resolved; disabled private AVD runner correctly
  failed closed. No live workflow was dispatched.
- Terraform CLI and python-hcl2 were unavailable. No provider validation,
  Terraform plan, full CI test suite or real Azure authorization verification
  was performed. The deployment-contract test module could not be imported
  because python-hcl2 was missing. Do not treat this as a release approval.

## Remaining integration boundaries

1. The repository intentionally blocks privileged runner initialization and
   destruction in the workflow, Shell and Python entry points pending
   coordinated privileged State migration. These gates remain. Removing
   them without the required security design would reduce existing
   guarantees. A private admin execution context, DNS and Blob private
   connectivity, GitHub App installation/secret references, Gallery image,
   and approved monitoring/journal/lease configuration still have to exist
   or be established via the authorized Bootstrap. No credentials were
   invented and no private backend was opened.
2. The RBAC administrator has conditional writes at existing groups only.
   New groups cannot grant that administrator its own role. The privileged
   bootstrap continuation must establish scoped admin grants before runtime
   reconciliation can complete for newly created groups. No subscription-
   wide role-assignment write permission was added. Existing unsuffixed
   Operator definitions, legacy/inherited assignments and condition
   migrations were not automatically deleted or migrated.
3. Production evidence gates, the reviewed TEST exception, identity
   separation, backend policy and locks, State integrity, and runner
   authorization remain as supplied. The scope-specific metadata reader is
   a proposed minimal bootstrap addition, not a verified live grant.
4. Existing resource group provisioning may require Platform outputs
   before Services groups can be planned. The broader initial private
   backend/runner dependency and full greenfield execution path are not
   proven solved. Full registry-driven registration of additional domain
   types, all feature/profile capabilities, and the complete removal of
   unnecessary historical audit/evidence code are not completed.
5. The supplied archive has no original Git history or real protected
   values. There is no live proof of TEST, PROD, or enterprise support.
   No PROD scope configuration files were changed; shared implementation
   affects future deployments and therefore needs normal review before use.

## Integration

The patch is a unified Git diff against the supplied revision with text
normalized to LF. Check it against the exact local source revision first:

    git apply --check --ignore-space-change framework-changes.patch

If it applies cleanly, inspect and apply it:

    git apply --ignore-space-change framework-changes.patch

Do not overwrite a newer checkout, local values, .terraform, State or .git.
If the check fails, stop and compare with the supplied ZIP. The archive is
a standalone copy without Git metadata or generated files. Neither file
starts a deployment automatically, but pushing changes to the existing main
branch can trigger its existing automation. Review in a separate branch
first.
