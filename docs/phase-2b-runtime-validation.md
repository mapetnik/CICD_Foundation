# Phase 2B runtime security validation

## 1. Gate and scope

Phase 2A was accepted. Phase 2B local implementation and writer
integration passed. Runtime security evidence is **NOT TESTED** and the
overall security gate, production cutover and Phase 2C are **BLOCKED**.
The starting Git status contained 87 entries including the six staged
provider lockfiles and four staged values files. This work preserves that
index, the six roots, all ten regular bindings and every existing key.

## 2. Reviewed components

**IMPLEMENTED.** The review covers state_fingerprint.py, secure_rollout.py,
saved_plan_backend.py, plan_manifest.py, the values and login actions,
the plan/apply reusable workflows, Runner administration and the PR
writer policy. The only additions to CI run the offline fixture validator
and the normal Python test discovery.

## 3. State race and observations

**TESTED_WITH_MOCKS.** After OIDC login and account verification the
runtime reads the exact Blob by name using Entra authentication. It reads
properties, downloads with If-Match, reads properties again, and compares
ETag, optional version ID and byte length. It hashes the raw state bytes
and records lineage, serial and active Network dependencies. Absence,
403, inaccessible Blob, partial reads and non-unlocked or unknown leases
abort without fallback. On APPLY after approval the observation must match
the producer's fingerprint. Runtime comparisons include both ETag and
version ID even when serial, lineage and bytes match. Metadata-only
changes can conservatively require a fresh PLAN.

## 4. Backend initialization

**IMPLEMENTED / TESTED_OFFLINE.** PLAN uses an isolated Terraform data
directory and CLI configuration. It checks the authoritative Blob before
backend init and after init, then checks again after unlocked PLAN.
The PLAN account must be unable to create a Blob or mutate a lease even
if Terraform encounters a deletion at the last instant.

APPLY verifies and decrypts the bundle before Azure login. PLAN supplies
Terraform 1.9.5 local CLI backend metadata inside that same attested
encrypted bundle. Both the saved plan and local metadata are checked for
the exact backend coordinates and expected auth flags. APPLY initializes
providers and modules with `init -backend=false` and a new, empty,
private data directory. It writes the verified CLI metadata only after
the command succeeds. This file contains backend settings, not state
contents or credentials. This order matters because Terraform 1.9.5 can
read cached backend configuration during `init -backend=false`. APPLY
does not run a pre-apply Terraform state pull. The exact target and
dependencies are re-read after init and immediately before the native
saved-plan APPLY. Saved plan, local backend metadata, and provider
lockfile are verified without introducing a new state or lock.
[Terraform 1.9.5 init implementation](https://github.com/hashicorp/terraform/blob/v1.9.5/internal/command/init.go#L168-L205)

## 5. PLAN permission matrix

**REQUIRES_SEPARATE_APPROVAL.** Grant only reads exercised by the enabled
resources. Record provider HTTP operation and scope during test A.

| Plane | PLAN permission and purpose | Write |
| --- | --- | --- |
| ARM | Read deployed resource IDs and refresh enabled resources in the scoped groups. The AzureRM aliases and data sources require read on the configured shared DNS and AVD image gallery/version IDs. Include subnet/VNet, VM, AVD, storage, monitor/diagnostics, policy and role-assignment reads only where enabled and evidenced. | None |
| Key Vault | If enabled AVD or Windows configuration retrieves a secret, grant the required Get only on the approved secret, plus ARM metadata reads where required. | None |
| Graph tenant identity | Application Policy.Read.All for Conditional Access refresh and Group.Read.All for break-glass group lookup. | None |
| Graph Intune | DeviceManagementConfiguration.Read.All for msgraph configurationPolicies and relevant refresh calls. Intune template provisioners use write-time Graph calls only. | None |
| Graph W365 | CloudPC.Read.All for provisioning and user settings policy reads. Add Group.Read.All only where group lookup is used and evidenced. | None |
| Blob | OAuth data-plane read of the exact target and active Network dependency. Verify container List permission for AzureRM workspace enumeration separately from blob access. | None |
| Lease / recovery / deployment | No lease mutation, state restore, Azure role assignment or deployment grant. | None |

ARM Reader may be used at the narrow isolated fixture resource read scope
if an explicit action list is unavailable. It grants no Blob data access.
No Contributor role is needed for PLAN. Verify read permissions against
the enabled data sources and scope the grants to those resources.
[Conditional Access permissions](https://learn.microsoft.com/graph/api/conditionalaccessroot-list-policies?view=graph-rest-1.0)
[Intune configuration policy permissions](https://learn.microsoft.com/graph/api/intune-deviceconfigv2-devicemanagementconfigurationpolicy-list)
[Graph application permissions](https://learn.microsoft.com/graph/permissions-reference)

## 6. APPLY permission and identity matrix

**REQUIRES_SEPARATE_APPROVAL.**

| Plane | APPLY permission and purpose |
| --- | --- |
| GitHub and Entra | Fixed Environment role and exact repository, environment and reusable workflow subject. Configure opposite-role client ID independently as DEPLOYMENT_OTHER_ROLE_CLIENT_ID in each Environment. The local claims step rejects equal, missing or malformed client IDs before obtaining a token. Swapping two valid IDs still must fail the Entra subject and live role tests. |
| ARM and Graph | Real AzureRM/Graph providers use APPLY runtime credentials. Grant only configured fixture resource reads and writes, plus authorized deletes for actual managed lifecycle where applicable. Graph ReadWrite consent is optional and must be narrowly matched to isolated endpoints and separately approved. |
| Blob | Read and overwrite/lease on the designated key, with list only as required. Active Network dependencies are read only. Use a scoped custom role without Blob delete, container delete, role assignment, account-key listing or delegation-key grants. Verify whether overwrite requires the same data action as create. |
| Recovery | No separate recovery or administrative grants for routine execution. Azure authorizes Blob lease verbs, including break, with the same Blob write action used by the backend. The regular workflow must never call break or force-unlock. Account for this inherited ability in identity isolation and audit. |

No Terraform CLI config, shared-key, SAS, managed identity, Azure CLI or
provider credential override is accepted for Terraform execution. Azure
CLI is used only for the authenticated account and preflight Blob reads
with `--auth-mode login`. The actual OIDC and provider authentication are
**NOT TESTED**.

## 7. Native lease and remaining race

[Azure Blob lease authorization](https://learn.microsoft.com/rest/api/storageservices/lease-blob)
[Azure Blob delete authorization](https://learn.microsoft.com/en-us/rest/api/storageservices/fileservices/delete-blob)

**TESTED_WITH_MOCKS / NOT_TESTED live.** APPLY passes `-lock=true` and
uses the AzureRM lease without force-unlock or bypass retry. A failed lock,
unknown release, cancellation or post-apply generation error stops the
run. Retain protected incident evidence and recheck the real lease before
resuming with a new PLAN. The bound native lock timeout is part of
Terraform, not an orchestration retry.

The final check and AzureRM StateMgr/lease acquisition are separate
requests. Terraform 1.9.5 can create missing state inside StateMgr, even
in a command other than init. A sufficiently privileged external delete
or replace just after preflight remains possible. Blob write commonly
permits creation as well. A successful local test or native lock does
not prove atomic external-client exclusion. Require effective denial of
delete and unauthorized write, shared key disabled, no broad inherited
grants or SAS bypass, and a freeze of separately authorized recovery and
admin writers. Review storage data-plane logs. Subscription management
locks alone do not constrain Blob data-plane access. Versioning and soft
delete help recovery and forensic comparison but do not stop deletion or
serve as a lock. Do not authorize cutover if the external writer boundary
cannot be proved.
[Terraform 1.9.5 AzureRM StateMgr](https://github.com/hashicorp/terraform/blob/v1.9.5/internal/backend/remote-state/azure/backend_state.go#L93-L135)

## 8. Artifact and claims

**TESTED_WITH_MOCKS.** Record the caller repository name/ID/owner ID,
protected commit, workflow ref/SHA, reusable PLAN ref/SHA, run ID,
attempt 1 and exact artifact ID emitted by PLAN. GitHub API metadata
binds the expected run, repository and commit. Check the archive SHA-256.
Verify the encrypted bundle with `gh attestation verify` scoped to the
repository, exact source digest/ref, reusable signer workflow/digest,
GitHub OIDC issuer and SLSA v1 predicate type. The verified certificate
must supply the immutable repository/owner IDs, run invocation URI,
caller configuration URI/digest and reusable signer URI. The verified
statement must have the expected predicate type and encrypted payload
digest. Predicate claims never substitute for certificate identity.

The signed encrypted bundle binds the manifest bytes, saved plan and
local backend metadata. Validate environment, scope, stack, region,
component, timestamps, Terraform version, lockfile/plan/config hashes,
provider selections, state and backend coordinates before accepting it.
The manifest SHA-256 is logged after verification for audit correlation.
A bad archive, malformed or missing certificate claim, unexpected
schema, altered payload, expired artifact or wrong context aborts before
Azure login.
[GitHub CLI attestation verification](https://cli.github.com/manual/gh_attestation_verify)

## 9-11. Scheduling, approval and Network

**TESTED_WITH_MOCKS / NOT_TESTED live.** The declared order is Network
cohort for Network, Platform Ops and AVD, per-scope/stack job group, then
native AzureRM lease during APPLY. PLAN exits before APPLY approval.
Compare target and active Network state after approval and again before
APPLY. Independent scopes use separate canonical Network keys. Sharing
one Network key across scopes is unsupported by the current binding
contract and fails fixture approval. An external writer is not excluded
by a GitHub group. GitHub queue ordering, pending cancellation,
Environment wait semantics and runner interruption require evidence.

## 12. Privileged Runner migration

**BLOCKED.** Runner Initialize and Destroy remain locally blocked before
authentication and Terraform. Preserve exact scope, pool and Platform Ops
key; require an explicit operation-specific entry, protected Environment,
independent identity and matching FIC. Retain double approval checks,
first-attempt/nonce and journal/replay semantics, exact pool and protected
plan guards, plus audit before and after action. For the eventual state
writer acquire Network cohort, then Platform Ops binding group, then
native AzureRM lease. Verify credential role denied routine use, target
tampering denied, replay denied, lease failure halts, and no state writer
overlaps. Preserve dedicated Drain and Recovery pool operations and their
journal lease. Do not forward generic Terraform commands or use the
normal PLAN/APPLY identities for lifecycle administration. State
recovery and unlock remain separately approved incidents.

## 13. Disposable binding

**IMPLEMENTED offline / REQUIRES_SEPARATE_APPROVAL live.** The only
checked-in runtime target is tests/fixtures/phase-2b-runtime.json, exact
synthetic account phase2bmockstorage, container phase2b-disposable and key
runtime-validation/disposable-only.tfstate. mock-plan and mock-apply are
labels only. Repository runtime-validation.invalid/disposable-ci is
non-routable. The validator rejects any extra field, alternate identity,
unknown target or live mode. It has no Azure or GitHub adapter.

Before any live approval, allocate a disposable repository (protected
main), subscription/resource groups, a separate nonproduction tenant for any
Graph consent, dedicated Storage account and
container, the same isolated key path under that account, two distinct
Entra apps and Environment names runtime-validation-plan and
runtime-validation-apply. Allocate a separate Network test key in the
same dedicated storage only if Group C is approved to exercise real
dependency changes. Record immutable repository/tenant/subscription/
storage IDs, client IDs, FIC subjects, known state generations, allowed
reviewers and change ticket before the first dispatch. Run copies of the
existing reusable workflows in the disposable repository with an
exclusive disposable binding mapping and an isolated runner when needed.
Review the isolated mapping and fail closed if any production tenant,
storage account, key/identity combination or GitHub Environment could be
used. This mapping never enters the regular repository's ten bindings.

## 14-18. Operator runbook after separate approval

**REQUIRES_SEPARATE_APPROVAL** for each group individually. Use separate
tickets, record exactly the disposable identifiers and permitted probes,
and have the reviewer verify them out of band. No automatic transition
from PR CI or the offline validator is available.

| Group | Ordered procedure and evidence | Halt criteria |
| --- | --- | --- |
| A - PLAN | Verify dedicated environment and FIC, confirm az account identity, dispatch PLAN against preseeded disposable state, record authorized GET/HEAD and ARM/Graph reads, then attempt separately approved write and lease probes on a sacrificial blob in the same permission scope. Repeat with missing/unreadable state. Confirm no artifact for failed runs and no state or lease creation. | Any unexpected grant, token, endpoint, state initialization, lease mutation or write |
| B - APPLY | Produce a fresh PLAN artifact, record artifact ID/digest and target/dependency fingerprints, approve APPLY, inspect offline init command, native lease acquire/release and saved plan application. Verify same lineage, valid serial progression, and allowed identity in storage/provider audit. Repeat with a missing blob during approval, changed target/dependency, active lease and interrupted disposable APPLY. Stop rather than break a lease automatically. | Any stale plan executes, apply uses another identity, init writes State, lease scope differs or status is uncertain |
| C - GitHub | Confirm real certificate/manifest claims and exact caller/signing workflow and artifact ID from Group A. Verify protected reviewer and no self-approval. Enqueue PLAN/PLAN and APPLY/APPLY for the same binding, Network/PLAN and Network/APPLY, and independent disposable scopes. Hold approval, change the authorized disposable dependency, release approval and require refusal. Repeat a fresh dispatch and a run-attempt-2 rerun. Cancel one authorized test after lock acquisition and confirm job/Blob ownership and lease outcome separately. | Unknown certificate schema or missing claim, stale acceptance, bypassed review, unsafe overlap or ambiguous cancellation |

Check the exact target in every command and compare audit correlation
using run ID, attempt, artifact ID, Azure principal, storage request ID,
phase timestamp, ETag and version ID. The operator executes the real
reusable workflow only after the matching group is approved. The PR
entry point for the executable local preparation remains
`python scripts/runtime_validation_fixture.py --mode offline` followed by
`python -m unittest discover -s tests -p test_runtime_validation.py`.

After the approval record has been checked by the operator, dispatch
from the isolated copy of the rollout workflow. Set the variables below
from that record. Use the canonical input shape with the isolated
copy's exclusive binding mapping. Record the run ID and artifact ID
before continuing. These commands are for approved live sessions only.

```bash
: "${APPROVED_DISPOSABLE_REPO:?Set from the signed test record}"
: "${APPROVED_DISPOSABLE_REPO_ID:?Set the independent repository ID}"
: "${APPROVED_DISPOSABLE_STACK:?Set the isolated fixture stack selector}"
test "$(gh api "repos/$APPROVED_DISPOSABLE_REPO" --jq .id)" = "$APPROVED_DISPOSABLE_REPO_ID" || exit 2
gh workflow run deploy-rollout.yml --repo "$APPROVED_DISPOSABLE_REPO" --ref main \
  -f scope=test -f stack="$APPROVED_DISPOSABLE_STACK" -f action=plan
gh run list --repo "$APPROVED_DISPOSABLE_REPO" --workflow deploy-rollout.yml \
  --json databaseId,headSha,status,conclusion
```

For Group B, a separately approved new dispatch uses `action=apply`
and waits for its own artifact and reviewer. Use a harmless AzureRM
change in a disposable workload resource group to prove provider
identity independently of the storage audit. Keep the workload group
separate from Storage. For Group C correlate the approved run and
attempt with `gh api repos/<disposable-repo>/actions/runs/<run-id>`
and the exact artifact endpoint. Capture the verified certificate and
run timing without persisting credentials or plaintext State.

For rollback, stop queued runs, disable disposable dispatch/federation
and quarantine the affected key. Do not restore or break a lease to
continue a test. Record the incident and obtain separate recovery
approval if needed. Once evidence is retained and no runner owns a
lease, the approved test owner deletes disposable grants/FICs, artifact
copies and test resources, recording deletion results. Keep regular
workflow settings and production cutover unchanged.

## 19-20. Runtime evidence and remaining risks

**NOT TESTED.** Azure OIDC, actual PLAN read-only rights, APPLY runtime
credentials, native leases, genuine GitHub attestation and Scheduling/
Approval, external Blob deletion and physical Azure race behavior.
The next decision is separate approval of Group A on the recorded
disposable binding. Groups B and C remain separately gated. Production
cutover and Phase 2C remain **BLOCKED**.

## Implementation and local verification record

**TESTED_OFFLINE.** Python unittest discovery passed in both test trees
(66 under tests and 98 under scripts/tests). The 12 runtime tests cover
fixture rejection, Blob generation and read failure, backend-free
initialization and local cache format with Terraform 1.9.5, forbidden
backend metadata and auth inputs, post-approval target/dependency
revalidation, pre-login attestation failure, separate role clients,
PLAN write/lease guards, denied Graph access and the cohort/replay model.
The earlier secure rollout tests also cover actual stale and foreign
saved-plan rejection by Terraform, mock lease failures and the signed
invocation contract. The new attestation cases reject unknown predicate
type and wrong encrypted payload digest.

| Verification | Result |
| --- | --- |
| Six Terraform 1.9.5 roots in temporary copies with the pinned local provider mirror | 49 mock tests passed, with backend-free init and validate on all six |
| terraform fmt -check -recursive, actionlint | Passed. Optional ShellCheck and Pyflakes integrations were unavailable |
| Bash syntax, domain YAML validation and writer policy | 23 shell files, 105 environment YAML files, writer-policy CLI passed |
| Isolated fixture validator and git diff --check | Passed for tracked and new implementation files |

Files changed by this preparation include ci-pr.yml, terraform-plan.yml,
terraform-apply.yml, state_fingerprint.py, secure_rollout.py,
saved_plan_backend.py, runtime_validation_fixture.py,
tests/fixtures/phase-2b-runtime.json, test_runtime_validation.py,
test_secure_rollout.py and the two Phase 2B runtime/gate reports.
The role client variable and new bundle entry are required by the new
contract. Any older bundle must be regenerated with a fresh PLAN.

**NOT TESTED.** No Azure login, OIDC exchange, actual Graph query, cloud
State read, live lease, GitHub attestation, approval or dispatch was
executed. Groups A, B and C still need their separate approvals.
