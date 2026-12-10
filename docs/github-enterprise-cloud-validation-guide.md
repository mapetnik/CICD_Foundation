# GitHub Enterprise Cloud integration and validation guide

This is the single authoritative integration, validation and acceptance runbook
for GitHub Enterprise Cloud. It supplements the implementation evidence in
[the CI/CD guide](ci-cd-guide.md); it does not replace the deployment
runbooks or authorize a live operation.

## Scope and release gate

Run the tests in order against a disposable, nonproduction binding first.
Reuse a test case only for the repository, revision, identities, state keys and
scopes named in its approved change record. A pass in local mocks, GitHub Free,
another repository or another Azure subscription is not equivalent evidence.

Production operations are forbidden until every mandatory test is `LIVE
VALIDATED`. A `FAILED` case, an unknown result, a changed target, or evidence
from the wrong revision keeps the release blocked.

Registry scope selection is the single source of truth: eight canonical roots
(`identity`, `security`, `endpoint`, `network`, `platform`, `services`, `avd`,
`w365`) and 13 immutable backend bindings. Scope resolution and validation load
configuration deterministically in this order:
`scopes/global.yaml` -> `scopes/<environment>/env.yaml` -> domain fragments ->
operator values.

Use these status values only:

| Status | Meaning |
| --- | --- |
| `NOT IMPLEMENTED` | The production path is absent or intentionally blocked. |
| `IMPLEMENTED` | The fail-closed code or configuration exists, but runtime proof is outstanding. |
| `LOCALLY VALIDATED` | The named offline test or static check passed on the recorded revision. |
| `ENTERPRISE VALIDATION PENDING` | Proof requires Enterprise GitHub, preview capability, live GitHub identities, or authorized Azure runtime. |
| `LIVE VALIDATED` | An authorized run proved the expected positive and negative behavior for the recorded binding and revision. |
| `FAILED` | The test ran and did not satisfy its acceptance criterion, or a stop condition occurred. |

Distinguish the three causes of pending validation:

- **License limitation:** unavailable in the private GitHub Free repository;
  an Enterprise Cloud repository and organization are required.
- **Preview dependency:** the platform capability is preview-only, unavailable
  by default, or not stable enough to be assumed from an API or CLI response.
- **Missing Azure runtime evidence:** the repository implementation is tested
  offline, but Azure permissions, OIDC exchange, Blob behavior, resource
  behavior or audit records have not been observed live.

## Phase 4 - private GitHub Free baseline (validated 2026-12-08)

This section separates a GitHub subscription gate from an Azure or local-runtime
gate. It does not authorize a deployment and does not relax any control in this
runbook. The current repository is private and on GitHub Free.

| Capability | Current implementation status | GitHub plan dependency | Activation prerequisites and required configuration | Acceptance criterion |
| --- | --- | --- | --- | --- |
| Enterprise organization and repository integration | `IMPLEMENTED`, `ENTERPRISE VALIDATION PENDING`; GHE-001 | Enterprise Cloud destination account and approved target organization | Enterprise/organization owners approve transfer; inventory redirects, IDs, SSO, Actions settings, scopes, secrets and variables; preserve history | Repository is in the approved Enterprise organization, immutable IDs/history reconcile, post-transfer access works, and the Enterprise audit log records the transfer |
| Governance, rulesets and branch protection | `IMPLEMENTED`; GHE-002 pending | Rulesets support private repositories on Pro, Team or Enterprise Cloud; Free support is limited to public repositories | Repository Admin configures the managed ruleset for `ci-success`, pull requests, CODEOWNERS, linear history, deletion/force-push denial and bounded bypass; reconcile inherited Enterprise policy | Read-back matches policy; direct, unchecked, force and delete attempts and missing CODEOWNER review are denied |
| Protected Environments and required reviewers | `IMPLEMENTED`; GHE-003 pending | Private Environments require Pro, Team or Enterprise. On Free, Pro or Team, reviewer protection is available only for public repositories; this private design requires Enterprise Cloud | Create exact PLAN, APPLY and privileged-runner Environments; independent reviewers, self-review prevention, disabled administrator bypass and trusted deployment branches; scope secrets/variables to each Environment | APPLY remains `waiting` for exact run/SHA approval; credentials are unavailable beforehand; self-review, wrong branch and stale attempts fail |
| Artifact attestations and saved-plan provenance | `IMPLEMENTED`; GHE-007/GHE-008 pending | Private-repository artifact attestations require Enterprise Cloud | Enable `id-token: write`; attest the protected reusable PLAN bundle; bind its digest, repository, workflow/SHA, artifact ID, manifest, plan and state/dependency fingerprints; verify before APPLY | `gh attestation verify` succeeds for one exact bundle and signer; changed artifact, producer, SHA, manifest or digest is rejected |
| OIDC trust and identity separation | `IMPLEMENTED`, with confirmed legacy-FIC/immutable-subject mismatch | OIDC is available without Enterprise; protected Environment activation is Enterprise-dependent | Use exact immutable subject, separate FIC/client/object IDs for PLAN, APPLY, RG provisioner and privileged roles, and exact repository/Environment/workflow binding | Expected positive exchange succeeds; swapped role, fork, branch, Environment, workflow or subject fails before credential use |
| Runner groups and access restrictions | `IMPLEMENTED`/guarded; GHE-013/GHE-014 pending | Organization runner groups are broadly available; enterprise-level groups and organization/workflow restrictions are Enterprise controls when centrally governed | Create approved private admin/workload groups; restrict repositories and reusable workflows; assign group/labels; preserve private egress, image provenance, least privilege and concurrency | An approved workflow reaches the intended group; other repositories/workflows and public jobs are denied; wrong group, image or network path blocks |
| Actions permissions, secrets and variables | `IMPLEMENTED`; GHE-012 pending | Actions and repository secrets/variables are available on Free; private Environment secrets require a paid plan, and target policy inheritance requires Enterprise | Apply approved action/workflow allowlists and minimum `GITHUB_TOKEN`; restrict runner registration and workflow approval; store IDs/plan key at intended Environment scope; keep installation secrets out of Git | Effective policy matches the allowlist; scoped secrets are unavailable outside the exact Environment; unauthorized actions, fork jobs and token escalation fail |
| Audit and compliance | `IMPLEMENTED` evidence contracts; activation pending | Organization audit is owner-controlled; aggregated Enterprise audit and cross-organization policy evidence require Enterprise Cloud | Retain/export evidence for transfer, policies, Environments, OIDC/FIC, Actions, runners, attestations, RBAC and State operations; correlate actor, run, SHA, attempt, Environment and target | Independently reviewed evidence traces every activation and denied negative test through its verified result within the approved retention window |

The official feature boundaries are documented by GitHub for
[environments](https://docs.github.com/en/actions/reference/environments),
[artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations),
[rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets),
[runner groups](https://docs.github.com/en/actions/hosting-your-own-runners/managing-self-hosted-runners/managing-access-to-self-hosted-runners-using-groups),
[OIDC subjects](https://docs.github.com/en/actions/reference/security/oidc),
[Actions policies](https://docs.github.com/en/enterprise-cloud@latest/organizations/managing-organization-settings/disabling-or-limiting-github-actions-for-your-organization),
[secrets and variables](https://docs.github.com/en/actions/security-guides/using-secrets-in-github-actions),
[concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency),
[organization audit logs](https://docs.github.com/en/enterprise-cloud@latest/github/setting-up-and-managing-organizations-and-teams/reviewing-the-audit-log-for-your-organization),
[Enterprise audit logs](https://docs.github.com/en/enterprise-cloud@latest/admin/monitoring-activity-in-your-enterprise/reviewing-audit-logs-for-your-enterprise),
and [Actions billing and runner use](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

### Phase 4 historical result

- Static inspection confirms workflow structure, scope/matrix contracts, the
  centralized Terraform version declaration (`1.9.5`), all eight registered
  roots, deployment selection, and the OIDC/runner/concurrency and bootstrap
  contracts. `tests.test_deployment_contract` passed all 11 tests, including
  binding, root-key, version, lockfile and manifest checks. Live controls
  remain fail-closed where evidence is needed.
- Phase 5B superseded the workstation limitation: the real CI run, all eight
  Terraform roots and the complete local suites passed. Keep this as a Phase 4
  snapshot rather than a current blocker.
- Phase 4 performed no GitHub or Azure deployment/runtime operation.

## Phase 5B - GitHub Free development-baseline feasibility

Validated on 2026-12-09 against commit
`59d0fe064ef38d40386c34bc7ebdbc2a4a8dae8b`. This section records a
development baseline only. It does not authorize a deployment and does not
relax the protected PLAN/APPLY path.

### Executed and verified

- The real GitHub Actions CI run completed successfully:
  <https://github.com/mapetnik/CICD_Foundation/actions/runs/48287705732>.
  `tfsec`, `detect-changes`, `secret-scan`, `yaml-validation`,
  `fmt-and-lint`, `domain-roots` and `ci-success` passed.
  `validate-modules` was correctly skipped by the change matrix.
- The full local Python suites passed with the functional Bash executable
  selected explicitly: 106 `scripts/tests` tests and 201 repository tests
  passed, with three expected skips.
- Terraform 1.9.5 initialized, validated and tested all eight roots. The
  57 stack-level tests passed, including the Services root.
- Full Terraform security scanning with Trivy parsed all eight roots,
  including the Services root and its valid `removed` blocks, with zero
  findings. The full-history Gitleaks scan passed under Gitleaks 8.30.1.
- TEST Network resolves only to `westeurope.hub-1` on `stacks/network`,
  using `greenfield/test/network.tfstate`. All optional workload, AIB,
  Compute Gallery, runner, AVD, W365 and AI resources remain disabled.
- The deployment contract remains eight canonical Terraform roots, 13
  immutable State bindings and centralized Terraform/provider/configuration
  versions. The only installation-specific completed values are held in the
  ignored local `values/test.yaml`.
- The TEST Storage backend exists, permits authenticated container metadata
  listing to the current authorized operator, reports the `tfstate` container
  unlocked and available, and has the expected `CanNotDelete` resource lock.
  This proves only the current operator's read path; it does not prove PLAN,
  APPLY or provisioner access.

### Validated TEST baseline

- The TEST backend resource group, `Standard_ZRS` Storage Account, `tfstate`
  container, 30-day blob and container retention, versioning, shared-key
  denial and `CanNotDelete` lock are reconciled.
- The backend deny policy uses `Default` enforcement, has no exclusions or
  exemptions, and targets the exact TEST backend resource group.
- PLAN has container-scoped Blob read access. APPLY and RG provisioner have the
  exact reviewed State-writer access; RG provisioner additionally has only
  resource-group read/write at the TEST subscription.
- Each TEST application has one exact immutable OIDC federated credential.
  Its claims bind the immutable repository and owner IDs, Environment,
  workflow and `main`; obsolete legacy credentials were removed after
  confirming they cannot match the emitted subject.
- TEST `test`, `test-rg-provisioner` and `test-image-build` Environments and
  required variables/secrets are reconciled. They remain intentionally
  unprotected while the repository is on GitHub Free.
- Resource-group provisioning and Network PLAN select GitHub-hosted runners.
  Private runners remain only for workloads that require private connectivity
  or dedicated administrative isolation.
- Nonproduction bootstrap validates live policy, RBAC and OIDC state directly.
  The 13-binding collector remains a separate approved security assessment.
- Identity and Endpoint configuration is structurally ready. Tenant Security
  remains blocked because no two designated emergency-access accounts were
  discoverable; ordinary administrators and service accounts were not
  substituted.
- Platform, Services, AVD and W365 activation is entirely declarative and
  disabled by existing `enabled` switches. Disabled paths do not require
  licenses, VM SKUs, resource groups, Graph assignments or Azure cost-bearing
  resources. Activation requires only the existing scope fragments and their
  referenced values. Internally managed Entra groups and Compute Gallery images
  are resolved dynamically from their configured names or Terraform outputs.
  Populate explicit object/resource IDs only for external dependencies that
  Terraform does not own.

### Outstanding actions and phase boundary

Phase 7 remains blocked until all of the following are completed through the
existing controls:

1. Transfer the private repository to an eligible GitHub organization and
   enable protected `main` with the required status check.
2. Use at least a plan supporting protected private branches and Environments.
   Enterprise Cloud remains required for independent required reviewers,
   artifact attestations and the accepted
   governance/audit model.
3. Designate two existing emergency-access accounts and populate the two
   `__TENANT_BREAK_GLASS_*_UPN__` tenant values before Security deployment.
4. Resolve or create only the external identity and licensing prerequisites:
   two existing emergency-access UPNs, active Intune/AVD/W365 licenses, and
   approved external assignment group IDs. Internally managed groups and Gallery
   images continue to use name/output resolution and do not need duplicate IDs.
5. Execute the canonical secured Network PLAN, review its exact `test/network`
   state binding and attested saved-plan output, then run the independently
   approved APPLY.
6. Apply Platform after Network, then Services after Platform and Network.
   Apply AVD after Network and the required image/identity prerequisites; apply
   W365 after its tenant Endpoint and identity prerequisites. Each stage must
   use its existing protected workflow, PLAN artifact and post-apply State
   integrity checks.
7. Verify saved-plan
   provenance, exact Environment OIDC, state/dependency fingerprints, native
   lease behavior, and post-apply state integrity. No unprotected substitute
   is permitted.
8. Network connectivity, runner registration and egress, and AIB identity,
   Gallery, image and runtime prerequisites are validated in their separately
   authorized phases. All remain disabled for the current baseline.

GitHub Free provides hosted CI, workflow dispatch for credential-free
validation, OIDC token issuance and ordinary repository operations. It cannot
enforce protected private branches or the required independent Environment
reviewers. Therefore Network provisioning and PLAN remain deferred until the
repository and subscription prerequisites are activated.

### Subsequent Enterprise validation phases

| Phase | Scope and required inputs | Exit dependency |
| --- | --- | --- |
| Security Assurance | Validate GHE-001 through GHE-006: transferred Enterprise ownership, governed rulesets, protected Environments/reviewers, exact OIDC exchange, least-privilege Azure/Blob/Graph RBAC, and write-exclusion protection | Independently reviewed GitHub, Entra, Azure, Storage and audit evidence proves positive access and every denied negative path |
| Authorization | Use the declarative security profile. Nonproduction validates the authenticated operator, selected coordinates, live policy, RBAC and OIDC; production retains independent approval and comprehensive evidence | Native live TEST checks pass without widening scope; production independent approval remains mandatory |
| Deployment Validation | Execute GHE-007 through GHE-019 in order: attested saved plan, stale/dependency refusal, native lease, writer coordination, bootstrap, runner/image controls, Network runtime, drift and targeted-to-full reconciliation | One exact protected TEST revision completes all mandatory live tests with no bypass, unexpected replacement/delete, uncertain lease or unresolved writer |
| Production Readiness | Review GHE-020 and every mandatory status as `LIVE VALIDATED`; production identities/Environments/RBAC, governance, rollback, capacity, ownership and audit evidence must match the release commit | Independent four-eyes release approval; no pending/failed gate; `SECURE_TERRAFORM_CUTOVER_READY` remains unset until the approved activation |

### OIDC subject compatibility gate

GitHub states that repositories created after 2026-07-15, and repositories
renamed or transferred after that date, use immutable OIDC subjects that embed
the owner and repository IDs. The default bootstrap path constructs the legacy
`repo:OWNER/REPOSITORY:...` form. Before running either OIDC bootstrap script,
the operator must read the repository OIDC customization and select the
immutable-subject path (including matching Entra FICs), or establish that the
repository remains on the legacy format. This is a required compatibility
correction for a post-cutoff repository or transfer; it must not be worked
around by weakening subject matching. See GitHub's [OIDC reference](https://docs.github.com/en/actions/reference/security/oidc).

## Non-negotiable execution rules

1. Every run requires a change ticket, named operator, named independent
   approver, exact target binding, immutable commit SHA and a fixed test window.
2. Use the `test` scope and a disposable backend/workload first. Never point a
   validation command at production state by substitution.
3. Commands below that can mutate GitHub or Azure are templates. Execute one
   only after the matching authorization explicitly names that operation,
   principal, scope and revision.
4. Do not print credentials, decrypted plan contents, raw state, secret
   values or private keys. Retain IDs, digests, request IDs, UTC timestamps
   and redacted audit records in the approved change record.
5. Stop on an unexpected identity, subject, repository, environment, scope,
   state key, dependency, lease, permission, resource or artifact. Do not
   retry by widening access, disabling a guard, forcing a lock or bypassing an
   approval.
6. Do not use `terraform force-unlock`, Blob lease-break operations or state
   restore as ordinary test cleanup. They require the separate recovery test
   and an independently approved incident owner.
7. After a run, revoke temporary FICs/RBAC, remove disposable workflows and
   repositories, delete disposable artifacts and resources, and record that
   cleanup completed. Preserve audit evidence according to the change record.

## Baseline preparation (all tests)

Record these values before test GHE-001:

```bash
set -euo pipefail
: "${VALIDATION_REPO:?owner/repository}"
: "${VALIDATION_REPO_ID:?immutable GitHub repository ID}"
: "${VALIDATION_COMMIT:?immutable 40-character SHA}"
: "${TEST_SUBSCRIPTION_ID:?disposable/nonproduction subscription}"
: "${TENANT_ID:?test tenant}"
: "${STATE_ACCOUNT:?disposable storage account}"
: "${STATE_RESOURCE_GROUP:?disposable storage resource group}"
: "${STATE_CONTAINER:?disposable container}"
: "${CHANGE_ID:?approved change record}"

git rev-parse --verify "$VALIDATION_COMMIT^{commit}"
test "$(gh api "repos/$VALIDATION_REPO" --jq .id)" = "$VALIDATION_REPO_ID"
gh api "repos/$VALIDATION_REPO" --jq \
  '{full_name, id, owner_id: .owner.id, default_branch, private, visibility}'
az account show --query \
  '{tenantId:tenantId,subscriptionId:id,subscription:user.name}' -o json
```

Expected baseline: the repository ID and commit are exact, Azure points to the
approved nonproduction tenant/subscription, and every selected backend and
workload scope is disposable. A mismatch aborts the entire run.

Run and retain the local baseline before live work:

```bash
python scripts/runtime_validation_fixture.py --mode offline
python -m unittest discover -s tests -p 'test_*.py'
python -m unittest discover -s scripts/tests -p 'test_*.py'
bash scripts/check-go-live-readiness.sh --scope test --stage all
terraform fmt -check -recursive
git diff --check
```

## Mandatory chronological validation

### Phase 1 - GitHub Enterprise organization and repository

#### GHE-001 - Enterprise onboarding and repository transfer

**Component:** Enterprise Cloud organization, destination repository, transfer
automation and ownership metadata.  
**Status:** `ENTERPRISE VALIDATION PENDING`.

**Reason not validated:** The current private development repository is on
GitHub Free and is not an Enterprise acceptance target. Repository transfer,
Enterprise policy inheritance and SAML/SSO implications cannot be proved
locally.

**Prerequisites and permissions:** An isolated Enterprise Cloud organization;
Organization Owner or explicitly delegated repository-transfer permission;
read access to the Enterprise audit log; approved destination owner; completed
repository inventory; no production Actions secrets in the source.

```bash
gh api "repos/$VALIDATION_REPO" --jq \
  '{id,node_id,full_name,owner,default_branch,visibility,archived}'
gh api "enterprises/$ENTERPRISE_SLUG" \
  --jq '{slug,legal_name,enterprise_id:.id}'
gh api "orgs/$TARGET_ORG" --jq '{login,id,plan}'

# Mutation: execute only in the transfer-approved change window.
gh api --method POST "repos/$VALIDATION_REPO/transfer" \
  -f new_owner="$TARGET_ORG"
```

**Expected:** Transfer changes owner without changing the repository ID or
history; Actions, scopes, variables, secrets and workflow permissions are
reviewed after transfer; the old route no longer accepts dispatch. Enterprise
audit logs identify actor, source and destination.

**Negative tests:** An unapproved actor and an actor lacking transfer scope are
denied. Transfer to an unapproved organization is not attempted.

**Stop and cleanup:** Stop on ownership, visibility, SSO or repository-ID
surprise. Do not continue into OIDC work. If the approved destination proves
wrong, transfer back only through a separately approved rollback; then
reconcile all redirects, webhooks and identity subjects.

**Acceptance:** Enterprise audit proof, exact post-transfer repository
metadata and an independently verified successful local access review.

#### GHE-002 - Branch protection, rulesets and required status checks

**Component:** Default branch, managed ruleset, `ci-success`, CODEOWNERS,
linear history, deletion and force-push protection.  
**Status:** `ENTERPRISE VALIDATION PENDING` (private GitHub Free license
limitation). Repository-level branch protection and rulesets can also be
validated on GitHub Pro or Team; Enterprise Cloud is required here only for
the target Enterprise governance, inherited policy and audit acceptance.

**Prerequisites and permissions:** A private repository on GitHub Pro, Team or
Enterprise Cloud; repository Admin; approved CODEOWNERS identities; and change
authorization for repository-wide governance. The Enterprise acceptance run
additionally requires the transferred Enterprise repository and Enterprise
ruleset rights as applicable.

```bash
gh api "repos/$VALIDATION_REPO/branches/$DEFAULT_BRANCH/protection"
gh api "repos/$VALIDATION_REPO/rulesets"

# The following is a mutating governance operation.
# It must be the explicitly authorized bootstrap invocation.
bash bootstrap/03-setup-github-repo.sh \
  -o "$TARGET_ORG" -r "$TARGET_REPOSITORY" --configure-governance
```

**Expected:** The managed ruleset is active, requires pull requests, code-owner
review, `ci-success`, linear history and protection from force push and deletion.
An existing conflicting managed ruleset causes a refusal.

**Negative tests:** Push directly to the default branch; push without
`ci-success`; submit a required-path change without CODEOWNER approval; force
push; and attempt branch deletion. Every attempt is rejected. Bypass is denied
to actors not explicitly approved.

**Stop and cleanup:** Any conflict, wildcard bypass, missing status, or broad
administrator bypass is `FAILED`. Restore only the last approved governance
snapshot, with repository-owner approval.

**Acceptance:** Read-back proves the ruleset and branch protection, all listed
negative attempts were denied, and the CI status name maps to the protected
run.

#### GHE-003 - Environment protection and deployment approvals

**Component:** `test-plan`, `test-apply` or scope equivalents, `prod-plan`,
`prod-apply`, privileged runner scopes and reviewer boundaries.  
**Status:** `ENTERPRISE VALIDATION PENDING` (license limitation and live GitHub
approval semantics).

**Prerequisites and permissions:** Repository Admin; distinct submitter and
reviewer identities; prevention of self-review; disabled administrator bypass;
trusted-branch restrictions; disposable TEST workflow.

```bash
for env in test-plan test-apply prod-plan prod-apply \
  test-runner-initialize test-runner-destroy; do
  gh api "repos/$VALIDATION_REPO/environments/$env"
done

gh workflow run deploy.yml --repo "$VALIDATION_REPO" --ref "$VALIDATION_COMMIT" \
  -f scope=test -f stack=network -f region=all -f component=all -f action=apply
gh run list --repo "$VALIDATION_REPO" --workflow deploy.yml --limit 5
```

**Expected:** A reviewer-controlled Environment enters `waiting`; no job obtains
Azure credentials before approval; PLAN may complete and APPLY waits for its
own approval. Reviewer, run, SHA, environment and attempt are exact.

**Negative tests:** Self-approval, approval from an untrusted account, an
unprotected branch, approval after target state changes, and rerunning at
attempt 2 under the old approval. All are rejected.

**Stop and cleanup:** Cancel queued/running disposable runs. Revoke any
temporary federation and invalidate all artifacts from the failed attempt.
Never turn this test into a production approval.

**Acceptance:** Audit history proves reviewer separation, no credential
acquisition before approval, and refusal of every negative case.

### Phase 2 - workload identity and access isolation

#### GHE-004 - OIDC subjects and workflow binding

**Component:** Flexible federated identity credentials, `repo`, `environment`
and `job_workflow_ref` subject claims, reusable workflow SHA and branch.  
**Status:** `IMPLEMENTED` / `ENTERPRISE VALIDATION PENDING` (live GitHub OIDC).

**Prerequisites and permissions:** Entra Application Administrator/approved
identity owner; permission to list FICs; two distinct application client IDs
for PLAN and APPLY; exact repository and Environment IDs; GitHub owner.

```bash
gh api "repos/$VALIDATION_REPO/actions/oidc/customization/sub"
az ad app federated-credential list --id "$AZURE_PLAN_APP_ID" -o json
az ad app federated-credential list --id "$AZURE_APPLY_APP_ID" -o json
az ad app show --id "$AZURE_PLAN_APP_ID" --query '{appId:appId,objectId:id}'
az ad app show --id "$AZURE_APPLY_APP_ID" --query '{appId:appId,objectId:id}'
```

Dispatch one approved PLAN and one approved APPLY on the test binding. Record
the OIDC `sub` claims from GitHub and the correlated Entra sign-in event.

**Expected:** Claims include the exact repository, protected Environment and
reusable workflow reference. PLAN and APPLY client IDs differ. Azure accepts
only the matching subject; a swapped or malformed `job_workflow_ref` fails.

**Negative tests:** Opposite-role client ID, repository fork, wrong branch,
wrong Environment, direct caller workflow, older workflow SHA and equal PLAN/
APPLY client IDs are refused before any protected operation.

**Stop and cleanup:** Disable the disposable FIC immediately on mismatch.
Cancel the run and retain the token-signing correlation only; never retain the
token.

**Acceptance:** Both positive exchanges and all negative exchanges are shown in
GitHub and Entra audit/sign-in evidence with exact subjects and IDs.

#### GHE-005 - Azure RBAC and PLAN/APPLY identity separation

**Component:** ARM, Graph, Key Vault, Blob data plane and managed-identity
grants for `PLAN` and `APPLY`.  
**Status:** `IMPLEMENTED` / `ENTERPRISE VALIDATION PENDING` (missing Azure
runtime evidence).

**Prerequisites and permissions:** Dedicated PLAN/APPLY apps; Storage Data Plane
Role owner; Entra Graph consent reviewer; Azure Reader with `Microsoft.Authorization`
read; isolated fixture resource group, container and Graph test endpoints.

```bash
az role assignment list --all \
  --assignee "$AZURE_PLAN_OBJECT_ID" \
  --query '[].{role:roleDefinitionName,scope:scope}' -o table
az role assignment list --all \
  --assignee "$AZURE_APPLY_OBJECT_ID" \
  --query '[].{role:roleDefinitionName,scope:scope}' -o table

# Run only as the approved PLAN principal.
az storage blob show --auth-mode login --account-name "$STATE_ACCOUNT" \
  --container-name "$STATE_CONTAINER" --name "$TEST_STATE_KEY" -o json
```

**Expected:** PLAN has only evidenced reads and no Blob write, lease,
delete, restore, role-assignment or deployment permission. APPLY has only the
approved disposable deployment scope and native target-state write/lease.
Dependencies are read-only. No inherited group, PIM or account key widens the
scope.

**Negative tests:** PLAN attempts one metadata write, one lease mutation and
one deployment write to sacrificial test objects. APPLY attempts a dependency
write, role assignment, state deletion and out-of-scope resource write. All are
denied. Use known existing disposable targets so NotFound cannot be mistaken
for authorization failure.

**Stop and cleanup:** Stop on any successful negative operation, remove the
unexpected assignment/elevation and invalidate all pending plans.

**Acceptance:** Effective, inherited and active-PIM permissions are inventoried;
expected operations succeed; every forbidden operation is explicitly denied.

#### GHE-006 - State write exclusion approval and protected Environment secret

**Component:** `STATE_INTEGRITY_APPROVALS`, external writer exclusion and
24-hour approval binding.  
**Status:** `IMPLEMENTED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** Independent Azure control owner and GitHub
Environment reviewer; exact repository ID, commit, Environment, backend and
active dependencies; proof that shared key/SAS and recovery writers are
disabled.

```bash
python scripts/runtime_validation_fixture.py --mode offline
gh api "repos/$VALIDATION_REPO/environments/test-apply" \
  --jq '{name,protection_rules,deployment_branch_policy}'
```

Trigger the isolated APPLY with a valid record. Repeat with one field at a
time missing, altered, expired, assigned to the wrong commit, or containing
an unknown backend.

**Expected:** A valid record is consumed without entering Terraform's
subprocess environment. Invalid records fail before Azure login and before
backend initialization. The check is repeated after final snapshot.

**Negative tests:** Repository/organization fallback secret, malformed JSON,
expired approval, wrong client ID/backend/dependency, unknown stack and
approval from a different commit are refused.

**Stop and cleanup:** Disable disposable dispatch; preserve the failing
approval identifier without its secret content; regenerate a new PLAN after a
corrected independent review.

**Acceptance:** The signed change record matches every selected approval field
and all negative cases halt at the documented pre-login boundary.

### Phase 3 - saved PLAN provenance and state integrity

#### GHE-007 - Artifact attestation and reusable-workflow provenance

**Component:** encrypted plan bundle, GitHub archive metadata, SLSA predicate,
attestation certificate, signer workflow and exact artifact ID.  
**Status:** `LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING` (Enterprise
workflow and genuine GitHub attestation required).

**Prerequisites and permissions:** GitHub Actions attestations available;
`gh attestation` support; PLAN generated by the protected reusable workflow;
artifact and run read permission.

```bash
gh api "repos/$VALIDATION_REPO/actions/artifacts/$PLAN_ARTIFACT_ID"
gh api "repos/$VALIDATION_REPO/actions/runs/$PLAN_RUN_ID/artifacts"
gh attestation verify "$ENCRYPTED_BUNDLE_PATH" \
  --repo "$VALIDATION_REPO" \
  --signer-workflow "$EXPECTED_SIGNER_WORKFLOW" \
  --digest "sha256:$BUNDLE_SHA256"
```

**Expected:** The verified certificate, not merely predicate JSON, binds the
repository/owner IDs, run invocation, caller workflow digest, reusable signer,
GitHub OIDC issuer and encrypted payload digest. Manifest, saved plan, lockfile,
backend metadata and state fingerprints validate.

**Negative tests:** Alter one archive byte; use a wrong artifact/run, another
repository, another signer SHA, wrong SLSA predicate, altered manifest,
expired artifact, rerun attempt 2 or a producer-supplied forged predicate.
APPLY refuses all before Azure login.

**Stop and cleanup:** Quarantine and delete the invalid artifact after retaining
only its digest, run and artifact IDs. Produce a new PLAN.

**Acceptance:** A genuine attestation verifies for one exact bundle, all
negative mutations fail, and APPLY never logs raw plan/state material.

#### GHE-008 - Saved-plan, dependency fingerprints and stale refusal

**Component:** Manifest, plan hash, backend coordinates, provider lockfile,
target state and Network dependency fingerprints.  
**Status:** `LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** Disposable preseeded target and dependency
states; approved PLAN/APPLY artifacts; read access to both exact Blob keys.

```bash
python scripts/secure_rollout.py verify \
  --scope test --stack "$APPROVED_STACK" \
  --artifact-id "$PLAN_ARTIFACT_ID" \
  --plan-sha256 "$PLAN_SHA256"
```

Approve APPLY, then independently perform an authorized harmless change to the
disposable target; repeat separately for the active Network dependency.

**Expected:** Target and dependency ETag, optional version ID, byte length,
SHA-256, lineage and serial are compared after approval, after init and
immediately before native APPLY. A changed generation rejects the saved plan.

**Negative tests:** Same-serial byte change, recreated Blob, missing Blob,
empty Blob, leased Blob, wrong backend, wrong dependency, altered plan and
expired manifest are rejected.

**Stop and cleanup:** Invalidate the artifact, cancel queued runs and issue a
fresh PLAN after the authorized test state has been independently reconciled.

**Acceptance:** No stale, foreign or ambiguous plan reaches Terraform; valid
unchanged plan proceeds.

#### GHE-009 - Native Blob leases and final-read race

**Component:** Terraform 1.9.5 AzureRM backend StateMgr, native lease,
write/create behavior and exclusion of external writers.  
**Status:** `LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING` (missing
Azure runtime proof).

**Prerequisites and permissions:** GHE-005 and GHE-006 passed; a disposable
existing state Blob; Storage Logs enabled; no unauthorized SAS/shared key;
APPLY identity alone has approved target-key write/lease.

Run an approved harmless APPLY that acquires and releases the native lease.
In a separately approved test actor, attempt a delete, overwrite and lease
mutation at the same key. Verify the actual Terraform command includes
`-lock=true -lock-timeout=0s`.

```bash
az storage blob show --auth-mode login --account-name "$STATE_ACCOUNT" \
  --container-name "$STATE_CONTAINER" --name "$TEST_STATE_KEY" \
  --query '{etag:properties.etag,lease:properties.lease.status,version:versionId}'
az monitor activity-log list \
  --resource-id "$STATE_BLOB_RESOURCE_ID" \
  --offset 1h -o json
```

**Expected:** Native lease is held by the approved APPLY only; state lineage and
serial progress; unrelated actors cannot delete, recreate, overwrite or break
the lease. An active lease, lost lease or uncertain release aborts without
automatic unlock.

**Negative tests:** Lock contention, interrupted APPLY after acquisition,
missing Blob after final read, external same-serial replacement and lease
loss. Each unsafe case either fails before native APPLY or leaves the run
failed/uncertain for incident handling; it never auto-unlocks or retries.

**Stop and cleanup:** Freeze writers. If lease ownership is uncertain, open the
recovery path; do not break the lease in this test. Reconcile Blob generation
before issuing a new plan.

**Acceptance:** Audit logs identify the exact principal/request IDs for
acquire/release, post-state serial, all denied external actions and no native
state creation.

### Phase 4 - GitHub scheduling and writer coordination

#### GHE-010 - Concurrency, queues and state-writer coordination

**Component:** Network cohort, per-scope/state job group, Environment wait,
queue limit, cancellation and cross-workflow coordination.  
**Status:** `LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** Two disposable bindings sharing a Network
dependency, one independent binding, a protected Enterprise test repository,
Actions queue permission and observers for GitHub and Storage audit.

Use approved dispatches to enqueue:

1. two PLAN runs for the same binding;
2. two APPLY runs awaiting the same approval;
3. Network PLAN/APPLY and dependent PLAN/APPLY;
4. two independent disposable scopes.

```bash
gh run list --repo "$VALIDATION_REPO" --workflow deploy.yml \
  --json databaseId,name,status,conclusion,event,headSha,createdAt
gh api "repos/$VALIDATION_REPO/actions/runs/$RUN_ID" \
  --jq '{id,run_attempt,status,conclusion,referenced_workflows}'
```

**Expected:** Same-state/cohort work is serialized. PLAN exits before APPLY
approval, approval does not hold a stale state generation, independent scopes
can proceed, TEST queue behavior matches policy, and no Network writer overlaps
dependent APPLY.

**Negative tests:** Cancel one waiting and one lease-holding run; rerun after
attempt 2; change dependency while approval is pending; submit the old
GitLab/local entry point. The workflow refuses unsafe overlap or stale input.

**Stop and cleanup:** Stop dispatch, cancel queued disposable runs and wait for
GitHub jobs and any Blob owner to report a definite state. Quarantine
uncertain leases.

**Acceptance:** Timestamped GitHub and Storage evidence proves all expected
serialization/exclusion and clean release after each cancellation.

#### GHE-011 - Legacy writer retirement and external writer exclusion

**Component:** GitLab/local rollout, retired OIDC trust, direct identities,
external binaries and emergency writers.  
**Status:** `IMPLEMENTED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** Owners of GitLab, GitHub, Entra, Azure RBAC
and Storage; full writer inventory; approved freeze and rollback.

```bash
python scripts/state_writer_inventory.py
git grep -nE 'terraform (apply|destroy|state (push|rm|mv))|force-unlock'
az role assignment list --all --scope "$STATE_CONTAINER_RESOURCE_ID" -o json
az storage account keys list --account-name "$STATE_ACCOUNT" \
  --resource-group "$STATE_RESOURCE_GROUP" \
  --query '[].permissions' -o json
```

**Expected:** Routine old GitLab/local entry points cannot write; old
federation and State rights are absent; only inventoried recovery/bootstrap
writers remain under separate controls.

**Negative tests:** Attempt one approved canary operation through each retired
route. Every operation exits before authentication or mutation. An old
identity's Blob/lease request is denied.

**Stop and cleanup:** Keep the new route disabled if any writer cannot be
accounted for. Revoke the test-only legacy right and reconcile audit records.

**Acceptance:** Writer-policy inventory, effective-role review and audit logs
leave zero unowned routine writers.

### Phase 5 - bootstrap and automated Environment onboarding

#### GHE-012 - Bootstrap separation and automated Environment onboarding

**Component:** backend provisioning, OIDC apps/FICs, Graph consent, RBAC,
GitHub Environments and protected configuration.  
**Status:** `LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** Separate bootstrap administrator; test
subscription; isolated tenant for Graph proof or approved application
consent; GitHub organization/repository owner; Key Vault and Storage owners.
Routine PLAN/APPLY identities may not perform bootstrap.

Follow the exact order below in an authorized disposable installation:

```bash
bash scripts/check-go-live-readiness.sh --scope test --stage all --require-values
bash scripts/bootstrap-azure-backend.sh test
bash bootstrap/01-setup-azure-backend.sh test
bash bootstrap/02-setup-github-oidc.sh \
  --target test -o "$TARGET_ORG" -r "$TARGET_REPOSITORY" \
  -s "$TEST_SUBSCRIPTION_ID"
bash bootstrap/03-setup-github-repo.sh \
  -o "$TARGET_ORG" -r "$TARGET_REPOSITORY"
```

Then run the orchestrator's read-only preflight and validate it refuses to
repair PROD during TEST bootstrap:

```bash
bash bootstrap/00-bootstrap-all.sh --target test --dry-run
```

**Expected:** Backend uses authenticated TLS, shared key/public Blob access
off, versioning and retention on. Distinct PLAN/APPLY identities and exact
Environment FICs are created. Required Environments, variables, secrets and
reviewers are configured without production repair.

**Negative tests:** Missing PROD trust during TEST bootstrap, existing
conflicting governance, unresolved placeholders, reused PLAN/APPLY client ID,
wrong subscription, missing Graph consent and insufficient role scope cause
early refusal.

**Stop and cleanup:** Preserve existing partial resources and identifiers;
never recreate over conflict. Remove only resources created by the recorded
run, revoke temporary bootstrap RBAC/FICs and record the result.

**Acceptance:** A clean disposable onboarding completes reproducibly in the
documented order; repeat run is idempotent/read-only outside its approved
scope.

### Phase 6 - private VMSS runner lifecycle and privileged operations

#### GHE-013 - Private VMSS runner canary and lifecycle

**Component:** private Uniform VMSS, ephemeral instance cleanup, private
network path, GitHub App/webhook, IMDS attestation and telemetry.  
**Status:** `NOT IMPLEMENTED` for privileged Initialize/Destroy coordination;
`LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING` for runner guards. No
production use is permitted.

**Prerequisites and permissions:** Phase 3B approval; isolated test VMSS;
approved private runner Gallery image; dedicated runner resource group,
journal, lease, DCR, Key Vault and GitHub App; Initialize identity and
separate runtime Control/Reaper identities; no production credentials.

Use the exact snapshot helper and ordered canary in
[the runner canary runbook](runner-canary.md):

```bash
: "${RUNNER_TEST_VMSS_ID:?isolated test VMSS resource ID}"
snapshot_runner_pool
# Start five disposable jobs, release one at a time, and snapshot after each.
```

**Expected:** Capacity and surviving instances converge 5 -> 4 -> 3 -> 2 -> 1
-> 0, surviving VM IDs do not change, no replacements appear, Terraform plans
at stable counts show no capacity change, and both GitHub and Azure report an
empty pool.

**Negative tests:** Modified/stale/replayed IMDS challenge, valid document
from another VM, unauthorized parent VMSS/RG deletion, Reaper capacity write,
role-assignment write, duplicate completion and listener-cleanup failure.
All fail or are idempotently ignored; alarms fire.

**Stop and cleanup:** Close admission, drain, retain the external journal, do
not destroy the pool while ownership is ambiguous, and revoke only the
test-specific grants after all instances are reconciled.

**Acceptance:** Runner canary evidence proves exact instance cleanup, network
isolation, identity denial matrix, alerting, audit correlation and zero
survivors.

#### GHE-014 - Runner Initialize, Destroy and kill switch

**Component:** protected Initialize/Destroy workflows, saved-plan guard,
temporary destroy identity, drain/replay journal and emergency kill switch.  
**Status:** `NOT IMPLEMENTED` (privileged migration remains blocked).

**Prerequisites and permissions:** GHE-013 passed; independent Operations and
Security approval; `test-runner-initialize`/`test-runner-destroy`
reviewers; operation-specific FICs; signed plan hash; dedicated audit and pool
lease. Production is excluded from the first pass.

```bash
# Expected during the NOT IMPLEMENTED phase:
gh workflow run runner-admin.yml --repo "$VALIDATION_REPO" --ref main \
  -f operation=initialize
```

**Expected now:** Initialize and Destroy fail closed before OIDC and Terraform.
Once implemented, the approved sequence is drain -> saved PLAN -> reviewer ->
cohort lock -> Platform Ops lock -> native lease -> initialized/destroyed
journal. The kill switch closes admission without deleting resources and is
usable independently of routine APPLY.

**Negative tests:** Direct CLI initialize/destroy, replay of an old plan hash,
target tampering, self-approval, missing audit, wrong pool, same pool with
active lease and routine PLAN/APPLY identity use. All are refused.

**Stop and cleanup:** For every failure retain the journal, park the webhook
if destroy began, freeze the pool and use a separately approved recovery
route. Revoke short-lived provisioning/destroy roles immediately after the
window.

**Acceptance:** This case is not accepted while status is `NOT IMPLEMENTED`.
When implemented, a disposable initialize-drain-kill-destroy cycle must pass
and the production equivalent remains gated separately.

#### GHE-015 - Privileged state operations and recovery

**Component:** state restore/import/move, force-unlock replacement, runner
recovery, role assignment, lock removal and incident audit.  
**Status:** `IMPLEMENTED` as guarded paths / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** Exact affected backend key and current Blob
generation; Incident Lead and Storage Owner; writer freeze; independent
recovery identity; approved known-good version; no active queue.

```bash
az storage blob list --auth-mode login --account-name "$STATE_ACCOUNT" \
  --container-name "$STATE_CONTAINER" --prefix "$TEST_STATE_KEY" \
  --include v -o json
terraform plan -lock=false -refresh-only
```

Perform recovery only against a disposable state with an induced, reversible
failure. Record current ETag/version/serial and the approved restore source.
After restore, run a fresh full PLAN and do not reuse any previous artifact.

**Expected:** Ordinary workflows cannot restore, unlock, move state, remove a
lock, assign a role or delete a resource group. The incident path requires an
exact key/version and leaves an immutable audit trail. A restored binding
replans cleanly before apply.

**Negative tests:** Wrong key, wrong version, active writer, missing freeze,
expired incident approval, mismatched lineage or attempt to reuse the prior
saved plan are blocked.

**Stop and cleanup:** On uncertainty, keep the key frozen and escalate. Never
break a lease to make the test pass. Remove temporary recovery permissions and
invalidate all pre-incident plans.

**Acceptance:** The incident record reconstructs who, what, when, target and
result; state and audit are consistent; fresh PLAN is required.

### Phase 7 - image supply chain

#### GHE-016 - Azure Image Builder and runner/workload image provenance

**Component:** Azure Image Builder, managed image build, source pin, runner
bootstrap package and image publication workflow.  
**Status:** `NOT IMPLEMENTED` (protected workflow currently fails closed) /
`ENTERPRISE VALIDATION PENDING` for approved implementation.

**Prerequisites and permissions:** Approved build implementation; dedicated
Image Builder identity; gallery resource scope; approved Marketplace terms and
source image; private network/DNS; artifact/signature verification and image
definition; preview capability confirmation where applicable.

```bash
gh workflow run image-build.yml --repo "$VALIDATION_REPO" --ref main \
  -f scope=test
```

**Expected now:** The workflow refuses to build before Azure login. Once
implemented, one disposable build produces an immutable managed image digest,
metadata, source coordinates and publication target; a failed customization
leaves no Gallery version; secrets do not enter the image.

**Negative tests:** Unpinned source, unknown signer, failed checksum, wrong
definition, stale base image, public egress where private is required, and
unauthorized production Gallery target. All are refused.

**Stop and cleanup:** Cancel the build, delete any unreferenced managed image
under an approved cleanup, revoke build grants and quarantine failed
artifacts. Do not publish a partial version.

**Acceptance:** Closed while `NOT IMPLEMENTED`. Later acceptance requires an
end-to-end reproducible build and independently verified provenance.

#### GHE-017 - Compute Gallery ownership, publication and consumption

**Component:** Platform Ops ownership of Gallery definitions/versions, AVD
consumer, runner consumer, replication and image freshness.  
**Status:** `LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** Disposable/test or approved production
Gallery; Platform Ops APPLY rights; AVD reader rights; gallery administrator;
the source managed image has passed GHE-016; no ownership ambiguity in state.

```bash
az sig image-version show --subscription "$TEST_SUBSCRIPTION_ID" \
  --resource-group "$GALLERY_RESOURCE_GROUP" \
  --gallery-name "$GALLERY_NAME" \
  --gallery-image-definition "$IMAGE_DEFINITION" \
  --gallery-image-version "$IMAGE_VERSION" \
  --expand ReplicationStatus -o json
terraform state list 'azurerm_shared_image_version.published'
```

**Expected:** Every shared version is owned by Platform Ops state, replicas are
available in approved regions, AVD and runner consume the exact pinned ARM ID,
and Terraform plans show no replacement or deletion.

**Negative tests:** Stale `image_published_at`, unavailable region replica,
missing reader, conflicting legacy AVD state ownership, wrong version and
attempted AVD deletion of a shared version. All block activation.

**Stop and cleanup:** Freeze AVD and Platform Ops writers, back up both state
blobs, and follow the approved state-only ownership migration. Never remove
`prevent_destroy` to make the test pass.

**Acceptance:** Both state inventories contain the correct single owner;
Gallery status and consumer plans match the approved version and regions.

### Phase 8 - end-to-end deployment and go-live

#### GHE-018 - Full isolated TEST end-to-end deployment

**Component:** all six stacks, bootstrap, Network, Platform Ops, Gallery,
runner, AVD and W365 in the disposable test topology.  
**Status:** `IMPLEMENTED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** GHE-001 through GHE-017 mandatory cases pass;
resolved TEST values; regional quota/capacity; protected Environments;
approved plan/apply identities; budget controls and network/Graph owners.

Execute the repository order:

```bash
for stage in 00 01 02 03 04 05; do
  bash scripts/check-go-live-readiness.sh --scope "$([ "$stage" \< 02 ] && printf tenant || printf test)" \
    --stage "$stage" --require-values
done

gh workflow run deploy.yml --repo "$VALIDATION_REPO" --ref "$VALIDATION_COMMIT" \
  -f scope=tenant -f stack=identity -f region=all -f component=all -f action=apply
gh workflow run deploy.yml --repo "$VALIDATION_REPO" --ref "$VALIDATION_COMMIT" \
  -f scope=tenant -f stack=endpoint -f region=all -f component=all -f action=apply
for stack in network platform avd w365; do
  gh workflow run deploy.yml --repo "$VALIDATION_REPO" --ref "$VALIDATION_COMMIT" \
    -f scope=test -f stack="$stack" -f region=all -f component=all -f action=apply
done
```

After every stage: require saved-plan provenance, an approval for APPLY, a
successful lease, post-apply fingerprint and convergence. After all stages,
verify DNS/private endpoints, Graph/Intune assignments, Gallery versions,
runner behavior, AVD pilot login/FSLogix, W365 pilot licensing/provisioning,
monitoring and budget evidence.

**Negative tests:** Fail one approval, change each state/dependency during its
approval window, use wrong identity/region/image, introduce unexpected delete
or replacement, disconnect private DNS and exceed quota. Each unsafe case
halts at the relevant guard.

**Stop and cleanup:** Stop dispatch after the first unexpected change, freeze
state writers, retain audit/provenance and follow the per-stack rollback plan.
Do not cascade later stacks. Disable optional test resources and delete
disposable resources only after no state/lease is uncertain.

**Acceptance:** Every stack completes from one protected revision with exact
provenance, no guard bypass, no unexpected replacement/delete and successful
functional smoke tests.

#### GHE-019 - Drift, targeted rollout and targeted-to-full reconciliation

**Component:** nightly drift, targeted component apply and mandatory follow-up
full plan.  
**Status:** `LOCALLY VALIDATED` / `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** GHE-018 baseline; drift identity with PLAN
read only; protected main; one harmless approved target change.

```bash
gh workflow run drift-detection.yml --repo "$VALIDATION_REPO" --ref main
gh workflow run deploy.yml --repo "$VALIDATION_REPO" --ref "$VALIDATION_COMMIT" \
  -f scope=test -f stack=avd \
  -f region=westeurope -f component=hostpools.westeurope.pool-finance \
  -f action=plan
```

After applying the approved targeted plan, run the same stack with region and
component set to `all`.

**Expected:** Drift produces status only and no deployable artifact; exit code 2
reports drift without applying. Target selection is exact. The full follow-up
plan reveals and reconciles omitted dependencies without stale state.

**Negative tests:** Invalid/disabled component, ambiguous bare key, wrong
scope, production selection from a test record and skipped full reconciliation
are refused or leave cutover blocked.

**Acceptance:** Drift and targeting produce the expected no-write/read-only
evidence, and full reconciliation has been reviewed before any next change.

#### GHE-020 - Production cutover release gate

**Component:** Enterprise repository governance, test evidence, production
Environment, identities, RBAC, state, runner/image controls and operator
readiness.  
**Status:** `ENTERPRISE VALIDATION PENDING`.

**Prerequisites and permissions:** GHE-001 through GHE-019 are `LIVE VALIDATED`
except cases explicitly marked nonproduction-only; no `FAILED` case; production
change owner, Security, GitHub owner, Azure owner and workload owners approve
the same commit.

```bash
bash scripts/check-go-live-readiness.sh --scope prod --stage all --require-values
bash scripts/check-go-live-readiness.sh --scope prod --stage all --live-azure
git rev-parse HEAD
gh api "repos/$VALIDATION_REPO/actions/runs" \
  -f status=in_progress -f per_page=100 \
  --jq '.workflow_runs[] | {id,workflow_id,head_sha,status}'
```

**Expected:** `SECURE_TERRAFORM_CUTOVER_READY` is still unset during approval.
No unresolved placeholder, active queue, writer, lease, stale artifact,
unapproved identity or failed mandatory test exists. Production enabling occurs
only in the approved change, after the final exact-revision review.

**Negative tests:** Any failed/pending mandatory case, active old writer,
production secret exposed outside its protected Environment, self-approval,
wrong commit, or unresolved state ownership blocks activation.

**Stop and cleanup:** Disable production dispatch immediately on any mismatch,
leave legacy and new writes frozen, and keep the cutover variable unset.
Restart only from the acceptance review with a fresh PLAN.

**Acceptance:** Four-eyes release record lists all test IDs and evidence
references, all mandatory tests are `LIVE VALIDATED`, exact commit is protected,
and cutover is explicitly approved. No other criterion authorizes production.

## Validation status register

Update this table in the same commit or change record that establishes new
evidence. Never replace a failing result with a pending result.

| Test ID | Initial status | Live evidence / change record | Owner |
| --- | --- | --- | --- |
| GHE-001 | `ENTERPRISE VALIDATION PENDING` | Not yet available | GitHub Enterprise owner |
| GHE-002 | `ENTERPRISE VALIDATION PENDING` | Not yet available | Repository owner |
| GHE-003 | `ENTERPRISE VALIDATION PENDING` | Not yet available | GitHub Actions owner |
| GHE-004 | `ENTERPRISE VALIDATION PENDING` | Not yet available | Entra owner |
| GHE-005 | `ENTERPRISE VALIDATION PENDING` | Not yet available | Azure RBAC/Storage owner |
| GHE-006 | `ENTERPRISE VALIDATION PENDING` | Not yet available | Change/Storage control owner |
| GHE-007 | `ENTERPRISE VALIDATION PENDING` | Offline mocks only | GitHub security owner |
| GHE-008 | `ENTERPRISE VALIDATION PENDING` | Offline mocks only | Terraform owner |
| GHE-009 | `ENTERPRISE VALIDATION PENDING` | Offline lease model only | Storage owner |
| GHE-010 | `ENTERPRISE VALIDATION PENDING` | Offline scheduler model only | GitHub Actions owner |
| GHE-011 | `ENTERPRISE VALIDATION PENDING` | Local inventory passes | Platform security owner |
| GHE-012 | `ENTERPRISE VALIDATION PENDING` | Local bootstrap checks pass | Bootstrap owner |
| GHE-013 | `ENTERPRISE VALIDATION PENDING` | Local guard tests pass | Runner Operations |
| GHE-014 | `NOT IMPLEMENTED` | Initialize/Destroy intentionally blocked | Runner Operations/Security |
| GHE-015 | `ENTERPRISE VALIDATION PENDING` | Local guard tests pass | Incident/Storage owner |
| GHE-016 | `NOT IMPLEMENTED` | Image build intentionally blocked | Image Engineering |
| GHE-017 | `ENTERPRISE VALIDATION PENDING` | Local state/config tests pass | Platform Ops owner |
| GHE-018 | `ENTERPRISE VALIDATION PENDING` | No live six-stack run | Change owner |
| GHE-019 | `ENTERPRISE VALIDATION PENDING` | No live drift/target run | Deployment owner |
| GHE-020 | `ENTERPRISE VALIDATION PENDING` | Production remains blocked | Release authority |

## Maintenance obligation

When any future implementation phase introduces a control or behavior that
cannot be exercised locally, add its test case to this file before declaring
that phase complete. The entry must include all seven required elements: test
ID/component, missing-validation reason, prerequisites/permissions/target,
reproducible steps and commands, expected and negative results, stop/cleanup,
and status/acceptance criterion. Do not create parallel evidence files, audit
frameworks or duplicate validation guides.

