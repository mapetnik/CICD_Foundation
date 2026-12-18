# Phase 2B State Integrity Guard

## Scope and gate

The starting tree contained 91 status entries, including four staged
values files and six staged provider lockfiles. The index and existing
work were preserved. No binding, backend key, Terraform stack, AVD image
version, lock group or live setting was changed.

**BLOCKED - AZURE-SIDE CONTROL REQUIRED.** The runtime now requires
recorded approval tied to a specific binding, commit and identity.
The record is a release control. It does not query or certify Azure
authorization. Live execution, Phase 2C and production cutover remain
unauthorized.

## Executable call path

| Stage | Previous path | Guarded path |
| --- | --- | --- |
| PLAN | The reusable PLAN invokes secure_rollout.py with fixed PLAN OIDC. It reads the declared key and Network dependencies, runs backend init with read-only permissions, and saves an unlocked plan. | The same PLAN path produces the encrypted bundle with manifest, saved plan and validated local backend metadata. GitHub attests the encrypted bundle. |
| Caller and approval | The dispatcher passes the Output Artifact ID to reusable APPLY. APPLY waits on its Environment under the declared workflow/job groups. | Same sequence and artifact ID. |
| Pre-login | APPLY invokes verify, which checks the GitHub archive, producer certificate, SLSA schema, exact payload, saved plan and backend metadata. The claims step precedes Azure login. | Verify also requires the exact Azure write-exclusion approval before the claims step can request OIDC. |
| Initial Blob read | After Azure login the apply invocation again verifies the artifact, checks the Azure account and calls snapshot. The initial Blob properties read captures ETag and version ID. A conditional download and second properties read validate the same generation. | Same exact read. Missing, empty, stale, unreadable and leased Blobs fail before the later Terraform operations. The approval must also still be valid. |
| Initialization | initialize creates a new TF_DATA_DIR and runs init -backend=false before installing the verified CLI metadata. A second snapshot is compared after init. | Same backend-free init. The local backend JSON is not an infrastructure state. saved_plan_backend.py verifies both the embedded AzureRM binding and the cached CLI metadata, including authentication flags. |
| Final preflight | After stack-specific checks, snapshot compares target and active Network key fingerprints to the approved generation. | Same comparison, including lineage, serial, byte digest, ETag and optional version ID. The approval is rechecked after the final read. |
| Native Terraform | terraform runs the saved plan with native locking and a five-minute lock timeout. AzureRM can call StateMgr before applying and before checking saved-plan freshness. RemoteClient.Lock gets properties, can create a missing blob, then acquires the native lease and writes lock metadata. Terraform checks lineage and serial against the saved plan before provider changes. | Same native mechanism, with -lock=true -lock-timeout=0s. Lock contention fails immediately and the Python wrapper has no retry or unlock path. |
| Post-APPLY | Check target lineage, serial and dependency fingerprints, then check convergence. | Reject changed bytes at unchanged serial as well. Recheck the observed generation after convergence. On failure stop, retain audit evidence and require a fresh PLAN after authorized investigation or recovery. |

The existing Writer Policy still rejects uncoordinated repository
entry points. It does not control clients outside GitHub.
[Terraform AzureRM StateMgr 1.9.5](https://github.com/hashicorp/terraform/blob/v1.9.5/internal/backend/remote-state/azure/backend_state.go)
[Terraform AzureRM RemoteClient 1.9.5](https://github.com/hashicorp/terraform/blob/v1.9.5/internal/backend/remote-state/azure/client.go)
[Terraform stale-plan checks 1.9.5](https://github.com/hashicorp/terraform/blob/v1.9.5/internal/backend/local/backend_local.go)

## What the prerequisite enforces

The APPLY verification and execution steps consume
STATE_INTEGRITY_APPROVALS from the protected GitHub APPLY Environment.
Provision it at Environment scope only, with no repository or
organization fallback. An independent Azure control owner reviews the
record named by the change ticket, and an independent Environment
reviewer verifies it before allowing the run. The variable is not a
workflow input and is removed from Terraform's subprocess environment.

The secret is a JSON object indexed by the exact stack name. Each
selected record must have exactly these fields.

| Fields | Required value |
| --- | --- |
| approval_id | Approved change record identifier, capital letters/digits/hyphens |
| repository_id, commit_sha, environment | Verified repository ID, exact immutable checkout SHA and actual APPLY Environment |
| scope, stack, apply_client_id | Manifest binding and configured APPLY client UUID |
| backend | Exact manifest AzureRM account, subscription, resource group, container and key |
| dependencies | Object mapping each active dependency stack to its exact verified backend fields, or an empty object |
| controls | All five codes from state_integrity_guard.py set to JSON true after independent effective-access review |
| reviewed_at, expires_at | UTC timestamps, current time in window, maximum 24 hours |

Absent, malformed, expired or mismatched records fail before Azure
login. The check repeats before the final APPLY. An expiry does not
grant permission to reopen writers while a deployment or recovery is
active. Keep the controls effective from authorization through native
lease release, convergence and evidence collection. A ticket assertion
cannot observe an Azure policy change or detect an administrator who
bypasses the reviewed boundary.

## V7 - Explicit nonproduction risk acceptance

The strict record above remains required for production, tenant and automatic
push deployments. An enabled nonproduction scope with self-review permitted
may instead explicitly accept residual State writer risk in a first-attempt
manual APPLY on protected main, for exactly one domain. Set the dispatch input
`accept_nonproduction_state_risk=true` only after reviewing the target and
accepting that external writer exclusion is NOT verified. It defaults to false;
it does not create an approval secret or assert that all five controls passed.
An invalid existing record is rejected rather than replaced by risk acceptance.
Selections that include additional prerequisite domains require strict approval.

The same GitHub environment, OIDC, attestation, encrypted plan, State generation
checks, native lease, concurrency and convergence checks still apply. The test
path additionally reads the exact backend Storage account and active dependency
accounts using the existing PLAN identity before the attested bundle is produced.
Both shared-key and public Blob access must be explicitly disabled. No additional
Azure rights are granted. APPLY retains all final State generation checks, but
does not re-read account settings with the container-scoped APPLY identity.
This limited check does not prove effective external writer exclusion or prevent
subsequent privileged control-plane changes or competing lease operations. Keep external operators and recovery writers inactive during testing.
Do not use the test path for production-bearing State.

V7.1 changes only the explicitly accepted nonproduction convergence PLAN to
`-lock=false` within the existing scope writer queue. Native APPLY still uses
`-lock=true`. The extra convergence lease could itself change Blob metadata
and therefore the ETag and version. Check the entire target and dependency
generation immediately before and after convergence; any difference, active
lease, failed read, or nonempty plan still fails. This check is not independent
writer exclusion: the APPLY identity still has State write access and external
writers must stay inactive. The strict approval path is unchanged, including
its convergence lease and generation check; it may still reject a legitimate
lock metadata change and requires separate resolution before production use.
Never reuse the consumed plan after a failure.

## Remaining race and required Azure controls

Azure exposes conditional headers on Blob operations including Lease
Blob, but Terraform 1.9.5 does not send a captured preflight ETag as a
lease-acquisition condition. A conditional GET only protects that GET.
The stock backend can attempt to create a missing Blob before the
native lease, and native saved-plan freshness checks do not compare our
byte hash, ETag or version ID. Replacing content at the same lineage and
serial after preflight therefore remains a risk if external writes are
possible. A separate lease acquisition would compete with Terraform's
own lease and is outside this contract.
[Azure Lease Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/lease-blob)

Verify effective grants on both the selected key and every active
dependency. Scope ordinary write rights to existing authorized
bindings and identities, prohibit deletion, and exclude all noncoordinated
writers, including direct use of the APPLY principal and other
repositories, workflows, service accounts and runners. Review inherited
assignments, group/PIM activation and operators able to change role or
storage settings. Keep recovery authorization inactive during the
window. Disable shared key and eliminate unreviewed SAS or delegation
paths. Disable lifecycle deletion or external jobs that can mutate the
current blobs during deployment. Prove that control-plane owners cannot
silently reopen data access during the deployment. Versioning and soft
delete aid recovery and evidence. They do not enforce exclusion.
Azure Blob create and overwrite share a DataAction, so a role lacking
delete alone still allows creation if another actor deletes the blob.
Azure ABAC name, source and network restrictions can narrow the writer
set. Tag-based filters alone are not presumed to distinguish native
overwrite from create.
[Azure Put Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/put-blob)
[Azure Blob ABAC actions and attributes](https://learn.microsoft.com/en-us/azure/storage/blobs/storage-auth-abac-attributes)

## Permission matrix

Every effective permission below is **NOT TESTED** in Azure.

| Operation | DataAction or Azure capability | Intended principal | Explicitly excluded |
| --- | --- | --- | --- |
| Read Blob and properties, list for workspace | Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read, scoped listing where needed | PLAN and APPLY for authorized key/dependencies, approved Recovery | Other principals outside reviewed read scope |
| Create/overwrite current Blob or update metadata | Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write | APPLY for the target key and approved recovery during a separate freeze | PLAN, outsiders, and workflow operations that target dependency keys without the coordinated Network role |
| Delete Blob or version | Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete | Time-limited Recovery only in a separate incident | PLAN, APPLY, GitLab, local operators and other writers |
| Restore/promote a previous version | Read source and write destination for version copy, and Microsoft.Storage/storageAccounts/blobServices/containers/write for Undelete Blob when needed | Time-limited Recovery only | PLAN, normal APPLY recovery paths and other principals |
| Acquire, renew, change, release or break lease | Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write authorizes lease verbs | APPLY uses only native acquire/release behavior. Unlock requires separate operation and identity | PLAN and external principals. RBAC does not split break from the shared write grant on the same key |
| Access keys/alternate grants | Account key actions, delegation key action, role assignment/policy changes | Separately governed Azure administrators | Routine PLAN/APPLY and other unreviewed identities |

An approved disposable test must observe unauthorized delete,
overwrite at the same lineage/serial, and lease mutation attempts at
the final-read command boundary. Require denied requests plus exact
native lease behavior and no Blob creation on the approved path.
Stop if any unauthorized operation succeeds. Do not recover, unlock,
or repeat automatically.
The configured APPLY client can be shared across stack bindings in a
scope. Its effective grants are the union of those authorized keys.
A scoped key grant cannot distinguish two runs using the same
principal. Verify that only the guarded reusable workflows can obtain
usable credentials, and that every writer to a dependency participates
in the exact same Network cohort. Require stronger identity separation
where that exclusion cannot be proved.
[Azure Delete Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/fileservices/delete-blob)
[Azure Undelete Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/undelete-blob)
[Azure Copy Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/copy-blob)

## Offline tests and limitations

The State Integrity Guard tests inject faults into the real Python
orchestration and read_fingerprint command boundary. GitHub verification
and native Terraform execution are replaced with controlled doubles.
The tests record initial validation, backend-free init, final read,
native command entry, external attempts and modeled lease mutations.
Post-read native boundary tests model the assumed Azure denial. They
cannot prove that effective Azure permissions supply it.

| Injection point | Backend init reached | Native APPLY reached | Modeled mutation and result |
| --- | --- | --- | --- |
| Invalid/missing/expired approval or unknown backend at entry | No | No | Zero. Blocked before Azure |
| Missing target on first snapshot | No | No | Zero. Blocked at initial Blob read |
| Unreadable or unavailable after init | Backend-free only | No | Zero. Blocked at second snapshot |
| Deleted, recreated, modified bytes/lineage/serial/ETag/version, or active lease at last snapshot | Backend-free only | No | Zero workflow mutations. Blocked at final read |
| Approval expires at last snapshot | Backend-free only | No | Zero. Blocked by the repeated approval check |
| External delete, overwrite and break at native boundary with simulated exclusion | Backend-free only | Yes | External attempts denied in the model. Native acquire/release only |
| External delete after final read with simulated fallback denial | Backend-free only | Yes | External deletion recorded, no native recreation or lease. An explicit simulation exposes this unguardable boundary |
| Lease lost after simulated native acquire | Backend-free only | Yes | Acquisition observed. Runtime fails without retry, convergence or auto-unlock |
| Same-serial changed content after native invocation | Backend-free only | Yes | Change detected at post-apply read. Local failure cannot undo work already performed |


- test_missing_or_wrong_approval_blocks_before_azure_login
- test_missing_before_init_does_not_recreate_state
- test_unreadable_or_unavailable_during_preparation_stops_before_apply
- test_final_validation_detects_all_replaced_generations_and_existing_lease
- test_approval_expiry_at_final_read_prevents_native_apply
- test_native_boundary_models_external_delete_and_overwrite_denial
- test_delete_after_last_read_exposes_native_creation_boundary
- test_lease_loss_stops_without_retry_or_convergence_plan
- test_post_apply_replacement_at_same_serial_stops_convergence_plan
- test_invalid_backend_target_fails_before_initialization

Implementation files are scripts/state_integrity_guard.py,
scripts/secure_rollout.py and the reusable terraform-apply.yml.
Tests were added in tests/test_state_integrity_guard.py and the existing
targeted mocks were updated in test_runtime_validation.py and
test_secure_rollout.py to isolate their stage from the new prerequisite.
The Phase 2B gate links this report.

## Regression results

| Verification | Result |
| --- | --- |
| Python suites | 76 tests under tests and 98 under scripts/tests passed. This includes 10 new State Integrity Guard tests and the existing Phase 2B security tests |
| Terraform 1.9.5 | All six roots passed backend-free init and validate using temporary copies and a local provider mirror. All 49 Terraform mock tests passed |
| Formatting and workflow lint | terraform fmt -check -recursive and actionlint passed. Optional ShellCheck and Pyflakes integrations were unavailable |
| Repository checks | Bash syntax 23/23, 105 environment YAML files, Writer Policy and git diff --check for tracked and new files passed |
| Index integrity | All ten previously staged Git object hashes match the starting index |
| Azure/GitHub/Entra runtime | NOT TESTED. No live execution or changes |

The ten scope/stack bindings, existing backend keys and six stack
directories were untouched by this task. The guarded APPLY path is
ready for separately authorized evidence gathering. Production
remains blocked until effective Azure exclusions and native lease
behavior are proved on the disposable binding.
