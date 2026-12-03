# Phase 2B writer integration and cutover

## Repository baseline

The earlier six-root contract defined ten backend bindings: two tenant,
four test, and four prod. The current registry defines thirteen: three
tenant, five test, and five prod. The repository evidence does not establish
a separate eleven-state invariant. Live state contents remain unverified.

The working tree already contained 81 status entries, including 10 staged
files (four central values files and six provider lockfiles). The
integration was performed on top of those edits, with the index preserved.
The Terraform roots, provider lockfiles, backend contracts and existing
ten bindings are outside this change.

| Binding | Tenant key | Test key | Production key |
| --- | --- | --- | --- |
| identity | identity-identity-sec.tfstate | | |
| endpoint | 01-tenant-intune-mgmt.tfstate | | |
| network | | greenfield/test/network.tfstate | greenfield/network.tfstate |
| platform | | greenfield/test/platform-ops.tfstate | greenfield/platform-ops.tfstate |
| avd | | greenfield/test/avd.tfstate | greenfield/avd.tfstate |
| w365 | | greenfield/test/w365.tfstate | greenfield/w365.tfstate |

Tenant keys use the production backend storage scope. Keys in the inventory
below refer to the exact entries in this table.

## Writer inventory

| Writer and call site | Stack and key(s) | Operation | Local status |
| --- | --- | --- | --- |
| .github/workflows/deploy.yml, sequential Identity and Intune jobs through deploy.yml | 00 and 01, tenant keys | Saved PLAN and APPLY | INTEGRATED |
| .github/workflows/deploy.yml, tier1, platform-ops, avd, w365 through deploy.yml and deploy.yml | 02-05, test/prod keys | Saved PLAN and APPLY for protected main/dispatch, with validated targets | INTEGRATED |
| .github/workflows/deploy.yml, rollout | All ten bindings | Saved PLAN and optional APPLY | INTEGRATED |
| .github/workflows/terraform-plan.yml and terraform-apply.yml, execute through scripts/secure_rollout.py | All ten bindings | Existing state preflight and init, attested plan, validated saved-plan apply | INTEGRATED |
| .github/workflows/deploy.yml, plan | 00 and 01, tenant keys | Read-only preview via secure PLAN | INTEGRATED |
| .github/workflows/drift-detection.yml, drift | Enabled tenant and subscription bindings | Read-only drift via secure PLAN | INTEGRATED |
| .gitlab-ci.yml, previous .rollout/plan/apply deployment jobs | All ten bindings | Previous OIDC init, saved plan and manual apply removed from pipeline | DECOMMISSION_PENDING_APPROVAL, locally BLOCKED |
| .gitlab-ci.yml, hygiene and preflight | Selected values and local roots | Backend-free validation and readiness checks | INTEGRATED as offline checks |
| scripts/run-rollout.sh, command-line entry | All ten bindings | Former shell deployment, now exits with GitHub migration direction | BLOCKED |
| scripts/with-scope-values.sh, scope values handoff | All ten bindings | Fixed entry to secure_rollout.py with matching scope and declared modes | INTEGRATED |
| scripts/deployment_contract.py, terraform passthrough | Local validation targets | Offline command subset with backend-disabled init only | Restricted |
| .github/workflows/runner-admin.yml, initialize, and scripts/runner-initialize.{sh,py} | 03, test/prod keys | Privileged backend init and runner apply | BLOCKED before authentication/init at workflow/shell, before execution at Python CLI |
| .github/workflows/runner-admin.yml, destroy, and scripts/runner-destroy.{sh,py} | 03, test/prod keys | Privileged backend init and guarded runner destroy plan apply | BLOCKED with the same boundaries |
| .github/workflows/runner-admin.yml, operational job through runner-admin.sh and with-runner-admin-audit.sh | Selected runner pool, no Terraform key | Runner drain and recovery/operational controls, separate pool lease | Privileged Ops boundary retained |
| docs/go-live-checklist.md and docs/deployment-guide.md operator procedures | Affected existing key selected and verified per incident | State recovery/import and lock recovery; manual and privileged | Separate incident approval, writer freeze, audit and replan required |
| bootstrap/00-bootstrap-all.sh and scripts/bootstrap-azure-backend.sh | Backend provisioning and identity scope | Bootstrap storage and access provisioning | Privileged bootstrap outside routine deployment |
| External scripts, identities and already deployed GitLab refs | Any key reachable through effective roles | Potential State/Blob and lease operations | Live inventory and revocation pending approval |

Domain state-move declarations are generated from a read-only state pull
after preflight, for Network, AVD and W365. The runtime retains the
Platform Ops runner checks, W365 steering and configured Intune validation.
Pull requests use offline validation. Preview and drift report only
status, share the PLAN role and preflight, and emit no deployable plan
artifact. A missing, inaccessible, empty or inconsistent State blocks
init. Drift exit code 2 produces a warning and step summary.

## CI policy

CI runs scripts/state_writer_inventory.py after installing Python
requirements. It parses workflow and composite/GitLab shell fields as
YAML and inspects Python AST for Terraform subprocess and Blob SDK write
patterns. The classified exceptions are the coordinated runtime, the
restricted offline wrapper, privileged runner scripts with explicit exit
guards, and the separate Runner Ops journal lease. An unclassified
mutation endpoint causes a nonzero exit with its path and
UNKNOWN_WRITER. Keep this CI job required for protected branch changes
during the separately approved GitHub configuration stage.

The APPLY preflight blocks already missing state and checks the snapshot
again after init and immediately before apply. Terraform 1.9.5 can
initialize absent state in the AzureRM StateMgr. A writer that deletes
the blob between the preflight and init therefore remains a live
cutover blocker until effective grants exclude that writer. [Terraform 1.9.5 AzureRM backend source](https://github.com/hashicorp/terraform/blob/v1.9.5/internal/backend/remote-state/azure/backend_state.go#L93-L135) Prove PLAN
cannot acquire a lease or initialize state with its own identity, and
freeze any separately authorized delete/restore operators during
deployment.

Static analysis covers recognizable commands and wrappers. Arbitrary
runtime construction, external binaries, and credentials outside this
repository require independent identity controls and audit evidence.
Terraform test jobs use the repository mock fixtures. The temporary
fixture test exercises the same CLI as CI for an unexpected GitHub apply,
Blob upload, lease release, Python state push, backend init and dynamic
Terraform wrapper, and checks the actual repository as a positive case.

## Cutover matrix

| Entry points | Approved identity and lock | Required cutover action and approval | Per-route stop and rollback |
| --- | --- | --- | --- |
| Tenant and standalone preview | Tenant PLAN and APPLY; tenant binding job lock; APPLY native lease; preview PLAN only | GitHub owner validates caller and role scopes, Entra owner verifies grants to the two tenant keys | Halt on incorrect tenant key, role or grant; suspend the tenant route and invalidate its pending plans |
| Domain and drift | Scope PLAN/APPLY, drift PLAN only; cohort for 02/03/04, binding job lock, APPLY native lease | GitHub owner rehearses each tier and drift selection; identity/storage owners confirm scope grants | Halt on overlap, missing prerequisite state, runner mismatch or unauthorized Blob write; suspend the domain route and drift until investigated |
| Granular rollout | Binding's PLAN and APPLY under the same lock rules | GitHub owner verifies input, plan linkage and approval; operator verifies full follow-up plan after targeted rollout | Halt on any selection or provenance mismatch; suspend dispatch and regenerate plans after remediation |
| Former GitLab deploy and local rollout | Retired GitLab/local routine credentials have zero State write or lease rights | GitLab, Entra and storage owners retire deployable refs/trust/grants after review | Halt if old refs remain runnable or old identities retain writes; keep the new route suspended and reconcile the freeze |
| Runner Initialize and Destroy | Privileged environment and operation-specific identity; no authorized write until the approved Ops path joins the 03 cohort | Separate Ops and security approval for coordination, SOD, replay and audit rehearsal | Keep the entry points blocked if safeguards, target scope or shared locks are unproved |
| Runner Drain and Recovery | Runner Ops identity and dedicated pool journal lease, scoped to the selected pool | Ops owner revalidates the existing target, workflow protection and audit | Freeze operations for the affected pool on unexpected target or audit loss |
| State Recovery and Unlock | Incident-only identity; freeze and exclusive authorization on the exact affected key | Incident lead and storage owner approve a targeted restore/unlock with recorded baseline and audit | Stop if ownership, lease or generation is uncertain; inspect protected evidence and invalidate pending plans |
| Bootstrap | Separately approved bootstrap identity limited to provisioning | Azure owner references the existing bootstrap procedure and verifies separation from routine deployment | Stop on unexpected state or grants; restore the last approved access policy |

## Cutover sequence

1. **Local code.** Review the inventory, diff and verification below.
   Preserve all existing state keys and deployment roles. Validate
   workflow nesting and plan provenance before proceeding.
2. **GitHub, repository owner approval.** Require the PR CI gate and
   verify protected-main rules, caller and reusable-workflow OIDC claims,
   environment reviewers, runner group assignment and artifact policy in
   a separately authorized sample run. Prove pending-request scheduling,
   first-attempt policy, production approval and no PLAN/APPLY overlap in
   each shared cohort. Stop if any claim or scheduling rule differs.
   Keep the activation variable disabled through this step.
3. **Azure/Entra, identity and storage owner approval.** Verify dedicated
   PLAN and APPLY identities for tenant, test and prod, the canonical
   federated subjects, PLAN ARM/Graph/Blob reads and denied writes/leases,
   and APPLY deployment and native lease limited to its approved scope and keys. Verify the runtime accesses only the selected binding.
   Independently account for privileged Ops identities and recovery
   grants. Stop if any effective grant or subject is wider than approved.
4. **Retirement, GitLab/repository and identity owner approval.** Pause
   previous routine entry points and drain active or pending work.
   Remove old GitLab deployment jobs on retained deployable refs, retire
   the old OIDC trust and state rights, and revoke routine local writer
   grants. Retain offline validation and redirect requests to
   deploy.yml. Stop if any live legacy writer still has access.
5. **Activation, change owner and security approval.** After all prior
   gates pass, enable the existing cutover switch only within the
   separately authorized change. Rehearse test Network before its
   Platform Ops and AVD dependents, then validate W365 and tenant paths
   before production. PLAN/APPLY acquire the Network cohort for
   Network, Platform Ops and AVD, then the binding job lock. APPLY also
   acquires the native AzureRM lease. Revalidation after any approval
   wait includes target and active Network fingerprints. An intervening
   writer, unverifiable attestation, denied approval, active lease or
   unexpected identity halts the rollout.
6. **Rollback.** Disable the cutover switch, suspend dispatch, drain
   or safely terminate executions, invalidate pending plans and review
   state generation, ETag and lease against audit events. Keep legacy
   federation and local writer access closed. Restore a State version or
   recover an orphaned lock only under the separately approved
   incident-specific contract. Resume using a fresh attested plan after
   the affected key and dependencies are verified.

Runner Initialize and Destroy require independent approval of their
privileged coordination migration before unblocking. Runner Drain and
Recovery retain the existing pool target, independent identity and
audit rules. State Recovery and Unlock require a freeze, exact binding
and state identity, independent approval, audit record and post-incident
fresh plans. No production or live program was executed for this report.

## Local verification and gate

| Check | Result |
| --- | --- |
| Python unittest discovery under tests and scripts/tests | PASSED, 54 and 98 tests respectively |
| Writer-policy CLI on the repository and temporary negative fixtures | PASSED, real policy CLI rejects each temporary uncoordinated writer and accepts the repository |
| Missing and unreadable preview and drift states | PASSED, four mocked failure combinations block backend initialization |
| Terraform 1.9.5 stale and foreign saved-plan fixture | PASSED in the Python suite |
| Offline init, validate and Terraform mock fixtures for all six roots | PASSED, 2 + 2 + 13 + 13 + 9 + 10 = 49 Terraform tests using the existing lockfiles and local mirror |
| terraform fmt -check -recursive | PASSED |
| actionlint | PASSED; optional ShellCheck and Pyflakes integrations were not available |
| Bash syntax, domain YAML validation, CI contract and repository hygiene | PASSED |
| git diff --check HEAD and checks on new/untracked implementation files | PASSED |
| GitHub scheduling, Azure/OIDC/RBAC, real Blob leases, artifact attestation and reviewer gates | NOT TESTED, separate live approval required |

The repository-local writer integration is **PASSED**. Productive
activation is **BLOCKED**. Keep the switch disabled and Phase 2C
unauthorized pending the separately approved live proof and retirement
steps. The staged values and lockfiles were preserved.

The implementation diff changes ci.yml, deploy.yml,
deploy.yml, deploy.yml, deploy.yml, deploy.yml,
drift-detection.yml, deploy.yml, runner-admin.yml, terraform-plan.yml
and terraform-apply.yml. It also changes .gitlab-ci.yml, deployment_contract.py,
run-rollout.sh, runner-initialize.sh and .py, runner-destroy.sh and .py,
with-runner-admin-audit.sh, with-scope-values.sh, secure_rollout.py and
state_writer_inventory.py. Test changes cover test_enterprise_rollout.py,
test_secure_rollout.py, test_state_writer_policy.py, test_live_readiness.py,
test_runner_initialize.py and test_runner_plan_guard.py. The Phase 2B gate
and writer integration reports and the two CI/CD guides describe the new
entry points.
