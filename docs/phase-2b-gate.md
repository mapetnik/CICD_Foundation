# Phase 2B gate evidence

Local writer integration is **PASSED**. Productive activation is **BLOCKED** pending separately authorized runtime
verification. Keep the cutover switch disabled. The local implementation,
writer inventory, and cutover runbook are in
[Phase 2B writer integration](phase-2b-writer-integration.md).

## Baseline and closure

| Requirement | Existing evidence | Local change or remaining gap |
| --- | --- | --- |
| Read-only state inspection | Conditional Blob reads, lease status and raw-state SHA-256 in state_fingerprint.py | Record available version IDs and check them across each read. ETag and version ID are distinct from the byte digest. Effective Azure permissions are NOT TESTED. |
| Active Network dependencies | Configuration predicates match the two Network data sources in Platform Ops and AVD | Byte-level regression covers Network content changes at the same serial. Scheduler behavior in GitHub is NOT TESTED. |
| Producer provenance | Artifact metadata and digest, signed bundle, manifest and plan hash | Compare immutable IDs, invocation, caller and reusable signer in the verified certificate. A producer-provided predicate cannot satisfy these checks. Record manifest and plan digests after validation. Actual GitHub certificate and API responses are NOT TESTED. |
| Apply identity and lock | The apply job resolves a fixed OIDC role and checks state before init | Inspect the saved plan's embedded backend and require runtime OIDC credentials. Reject backend credential fields. Pass the native lock flag explicitly. Azure role enforcement and lease acquisition are NOT TESTED. |
| Writer coordination | New reusable workflows declare a shared Network cohort and a per-state job group | Tenant, domain, and granular deployment use the coordinated workflows. CI checks YAML shell steps, scripts and Python AST against the classified mutation endpoints. Effective external permissions require separate verification. |

The audit also covers the existing login and values actions, the PR
validation workflow, the secure rollout tests, and the CI and CD guide.
The Terraform 1.9.5 plan reader is version-specific. It requires an
AzureRM backend in the default workspace with only the expected backend
coordinates and the two Entra authentication flags as non-null settings.

## Lock order and cutover

1. Acquire the subscription Network cohort for Network, Platform Ops and
   AVD, then the scope and stack job group. Apply takes the native lease
   after verifying the artifact and re-reading the target and dependencies.
2. PLAN releases its locks at completion. There is no cross-run reservation
   for an approved artifact. Approval waiting must be tested in GitHub.
   Reacquire both groups and revalidate the fingerprints before APPLY.
   Changed Network or target contents require a new plan.
3. Keep both groups through the apply process. Error or cancellation
   releases job scheduling locks when GitHub terminates the job. A Blob
   lease can survive interruption. An uncertain lease, writer, or state
   blocks the next execution. There is no automatic unlock or retry.
4. Validate the migrated Network writers and dependent PLAN and APPLY first.
   Runner Initialize and Destroy are locally blocked pending privileged coordination. Freeze legacy
   dispatch and drain pending requests during the separately approved
   switch. Close old identity and job routes before enabling the new
   route. Detect unrecognized writers with repository inventory checks,
   effective role review and Azure audit evidence. Keep approved incident
   recovery and credential-free bootstrap and diagnostics separate.

The local scheduling model exercises exclusion, approval-gap staleness
and release after interruption. It does not model the GitHub scheduler
or protect against an external writer. The activation gate stays BLOCKED
until those guarantees are separately demonstrated.

## Separately approved runtime evidence

| Target | Identity and permission | Expected evidence and stop condition |
| --- | --- | --- |
| Disposable test state and Network dependency | PLAN with read-only ARM, applicable Microsoft Graph read and Blob Reader | Read and plan succeed. Blob write and lease acquisition are denied. Stop if either is permitted. |
| Same isolated binding | APPLY with deployment rights and native target Blob write and lease | Saved plan authenticates with APPLY credentials and acquires the lease. Wrong backend, lost lease or changed content blocks. Stop on any write outside the binding. |
| Protected test repository run | Expected PLAN producer and APPLY approval, real GitHub artifacts and attestations | Verify certificate and API binding, runner identity and pending approval behavior. Stop on missing claims, approval bypass, or any overlap between a Network writer and dependent apply. |
| Writer cutover | Owners of GitHub, Entra federation and backend RBAC | Verify old writers are absent or denied and recovery uses its approved boundary. Stop and keep the switch disabled if any writer cannot be accounted for. |

## Runtime validation preparation

The local Runtime Validation contract blocks backend-active init under
the APPLY identity, checks Blob generation before execution, and
strengthens the attestation and OIDC identity checks. The disposable
fixture and PR checks run offline. See the isolated fixture, three
independent authorization groups and evidence steps.
[Phase 2B runtime validation](phase-2b-runtime-validation.md)

Azure runtime behavior, attestation and scheduling remain **NOT TESTED**.
The production gate and Phase 2C stay **BLOCKED**.

## State Integrity Guard

APPLY requires an Environment-owned, expiring Azure write-exclusion
approval for the exact binding, commit, role and active dependencies.
Missing or invalid approval blocks execution before Azure login.
The stock backend cannot bind native lease acquisition to the saved
preflight ETag and can attempt to create a missing Blob. Effective
Azure writer exclusion and the joint lease tests are **NOT TESTED**.
The overall gate remains **BLOCKED**.
[State Integrity Guard evidence](phase-2b-state-integrity.md)
