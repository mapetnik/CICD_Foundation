# Phase 2B Azure RBAC and Storage evidence

## Result and inventory

The repository-only assessment is **BLOCKED**. No target can be
security-validated from local configuration. At entry Git reported
94 status entries. The ten staged objects were preserved. This work
uses no Azure, GitHub or Entra client, credential, token or State Blob.

| Scope/stack | Backend key | Storage scope | Network cohort | Potential dependency |
| --- | --- | --- | --- | --- |
| tenant/00-tenant-identity-sec | 00-tenant-identity-sec.tfstate | prod | none | none |
| tenant/01-tenant-intune-mgmt | 01-tenant-intune-mgmt.tfstate | prod | none | none |
| test/02-network | greenfield/test/network.tfstate | test | test | none |
| test/03-platform-ops | greenfield/test/platform-ops.tfstate | test | test | test/02-network |
| test/04-avd | greenfield/test/avd.tfstate | test | test | test/02-network |
| test/05-w365 | greenfield/test/w365.tfstate | test | none | none |
| prod/02-network | greenfield/network.tfstate | prod | prod | none |
| prod/03-platform-ops | greenfield/platform-ops.tfstate | prod | prod | prod/02-network |
| prod/04-avd | greenfield/avd.tfstate | prod | prod | prod/02-network |
| prod/05-w365 | greenfield/w365.tfstate | prod | none | none |

Subscription ID, resource group, Storage Account and container are
**UNKNOWN** on every repository-only row. The deployment templates
contain placeholders and no central runtime values were used. The
checked-in enabled settings activate no remote-state dependency.
The inventory lists the potential Network references separately.
For a live assessment, resolve the actual deployment values and
re-evaluate the same dependency predicates used by the deployment.
The original coordinates, keys and lock groups are derived from the
existing deployment contract and state fingerprint module.

## Principal and permission evidence

| Responsibility | Local identity reference | Effective Azure object ID |
| --- | --- | --- |
| Tenant PLAN / APPLY | tenant/ARM_CLIENT_ID_PLAN and tenant/ARM_CLIENT_ID_APPLY | UNKNOWN |
| Test PLAN / APPLY | test/ARM_CLIENT_ID_PLAN and test/ARM_CLIENT_ID_APPLY | UNKNOWN |
| Production PLAN / APPLY | prod-plan/ARM_CLIENT_ID_PLAN and prod-apply/ARM_CLIENT_ID_APPLY | UNKNOWN |
| Runner Initialize / Destroy | test/prod runner-initialize and runner-destroy Environments, RUNNER_INITIALIZE_CLIENT_ID and RUNNER_DESTROY_CLIENT_ID | UNKNOWN |
| State Recovery / State Unlock | Separate privileged operations. No authoritative Azure object IDs in the repository | UNKNOWN |
| Storage, subscription, resource-group administrators and other direct or inherited principals | Independent Azure and Entra inventory required | UNKNOWN |

GitHub client ID references are not Azure service principal object
IDs. Obtain the tenant-specific client-to-object mapping and verify
the identity type and federated trust separately. Blob read, create,
overwrite, delete, version restore, each lease verb, and every
Storage configuration permission are **UNKNOWN** for all targets
and unresolved principals. The JSON matrix's unresolved-principal
profile enumerates the common UNKNOWN results without repeating
the same operation list per row. It has no Azure collection time.

## Local assessment tool

Run from the repository root. The first command verifies the checked-in
baseline. The second evaluates a separately collected redacted export
against explicit local deployment values and writes to a protected
local output directory. The script never contacts Azure.

```powershell
python scripts/state_security_evidence.py --check --at 2026-11-26T15:47:48Z
python scripts/state_security_evidence.py --export <redacted-json> --values-dir <local-values-dir> --output <protected-output>
```

Use the regular central values format with tenant.yaml, test.yaml and
prod.yaml in the explicit values directory. The repository-only mode
loads source templates and ignores ambient values-file variables and
private values files. Reports contain only allowlisted target coordinates,
identity and role references, action names, assessments and timestamps.
Do not put resolved environment reports or input exports into source
control. Exit 2 means the assessment found blockers. Exit 1 means
invalid input or baseline drift. The offline CI check succeeds only
when the checked-in repository-only evidence matches regeneration.
An OFFLINE_REVIEWABLE result can support review. It cannot establish
live enforcement or authorize cutover.

The normalized export schema is intentionally narrow. Unknown evidence
fields are rejected. All times are ISO 8601 UTC. Use JSON booleans and
null for unknown facts.

| Top-level field | Input |
| --- | --- |
| source_id, collected_at | Redacted source reference and collection time |
| coverage | Boolean flags assignments, ancestry, denies, groups, privileged_paths. Set a flag true only for complete visibility across every supplied scope. Partial pagination, unavailable API, missing PIM visibility or unknown tenant membership means false |
| targets | Object keyed by canonical scope/stack, containing backend with five exact fields (subscription ID, resource group, account, container, key), management_groups containing exact ancestor ARM scopes, identities mapping responsibilities to lowercase Azure object IDs external_paths as described below, and indirect_principals mapping object IDs to principal_type and paths |
| role_definitions | Object keyed by role UUID. Each entry has name and permissions. Every permission block contains arrays actions, notActions, dataActions and notDataActions |
| assignments | Array of rows with principal_id, principal_type, exact scope, role_id and conditional. Set conditional true for ABAC and inactive eligible assignments. These do not prove current access |
| deny_assignments | Array with principal_id, principal_type, scope, permissions, exclude_ids and do_not_apply_to_children. Expand each deny subject into one row. Use AllPrincipals and the all-zero UUID for system-wide denies |
| groups | Object keyed by group object ID. Entries contain complete and members, an object mapping each directly visible member's lowercase ID to principal type. Nested groups are resolved transitively |

Indirect paths use APP_CREDENTIALS, FEDERATION_MANAGEMENT,
DIRECTORY_ELEVATION, PIM_ELIGIBLE, SYSTEM_AUTOMATION, SAS_DELEGATION
or KEY_CUSTODY. List all identified holders, including holders without
an Azure role assignment. An unresolved indirect access path blocks
the target.

The evaluator compares Azure Actions and DataActions in the appropriate
plane, including wildcards and each permission block's exclusions.
A NotAction subtracts from its own role grant. It is not an explicit
deny across roles. Explicit denies are applied to matching principals,
scope and operations before a grant is reported. Unresolved deny
exclusions, malformed scope ancestry, incomplete groups and conditional
assignments can make outcomes UNKNOWN. Scoped RBAC denials remain
separate from authorization via SAS, Shared Key or anonymous access.
An INFERRED result is computed from evidence and never marked PROVEN.
Azure supports the same Blob write action for all five lease verbs.
Read properties, metadata and versions use Blob read. Promotion of a
prior version requires a source read and destination write, while
undelete requires container write.
[Azure Blob authorization and operations](https://learn.microsoft.com/en-us/rest/api/storageservices/authorize-with-azure-active-directory)
[Azure lease operations](https://learn.microsoft.com/en-us/rest/api/storageservices/lease-blob)
[Azure deny assignments](https://learn.microsoft.com/en-us/azure/role-based-access-control/deny-assignments)

## External access paths

Set external_paths with all of the following keys. An unobservable
path stays null and blocks assessment. A configured bypass or open
reachability is flagged even if no matching principal can be resolved.
None of these paths is confirmed to exist on any actual target.

| Evidence keys | Required source and interpretation |
| --- | --- |
| shared_key, account_sas, service_sas | Account allowSharedKeyAccess, including Azure's default when unset. Disabling Shared Key prevents account and service SAS authorization. Record access-path facts only |
| user_delegation_sas | Delegation-key role grants, authorization window and transfer controls. Existing ad hoc SAS is not exhaustively enumerable. Set null unless access exclusion is evidenced |
| stored_access_policy | Redacted Container ACL inspection or equivalent independently supplied policy inventory. Record presence only |
| public_container | Effective anonymous access from the combination of account AllowBlobPublicAccess and container public access |
| public_network_access, default_allow, trusted_service_exception | Account firewall default action, public network state and bypass configuration. Collect allowlists and authorized endpoints separately. Network access does not grant Blob RBAC |
| private_endpoint, private_dns | Private Endpoint connection approval, expected Storage account, Blob subresource and authorized DNS resolution for each runner. Unknown connectivity or DNS remains a blocker |
| hierarchical_namespace, local_users_sftp, nfs, object_replication_state_writes | Collect HNS/POSIX ACL, local users, SFTP/NFS and inbound replication posture. Flag enabled paths for independent review. |
| lifecycle_can_mutate_state, soft_delete, versioning | Account lifecycle configuration, retention, Blob service versioning and soft-delete settings. Retention features do not prove write exclusion |

No key values, SAS strings, credentials, signed URLs, tokens, raw
Policy bodies, State contents or plaintext export blobs belong in
these reports. RBAC capability to list or regenerate keys, mint SAS,
change firewall settings, alter policies, delete the account/container,
or grant roles is evaluated independently from current posture.
[Shared Key authorization and SAS compatibility](https://learn.microsoft.com/en-us/azure/storage/common/shared-key-authorization-prevent)
[Storage provider operation definitions](https://learn.microsoft.com/en-us/azure/role-based-access-control/permissions/storage)
[Storage built-in role actions](https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/storage)

## Separately authorized collection handoff

1. Obtain approved exact local runtime values and record the immutable
   subscription, resource, tenant and GitHub Environment mapping. Resolve
   Azure object IDs for PLAN, APPLY, Recovery, Unlock, Runner Initialize
   and Runner Destroy. Record separately who can manage their app credentials,
   federation and PIM eligibility. Require distinct IDs for privileged and
   routine paths. Review whether a common APPLY principal is also the
   coordinated Network writer.
2. Export Azure authorization metadata for the management-group ancestry,
   subscription, resource group, account, Blob service and exact container.
   Collect direct and inherited role and deny assignments with scope,
   exclusions and conditions. Export each referenced built-in and custom role
   definition, all pages, and transitive membership with visibility limits.
   Collect eligible and activated roles and administrative elevation paths.
3. Collect account and Blob service properties, container metadata and
   redacted stored-access-policy presence. Separately account for Shared
   Key default, proof of SAS exclusion, network defaults, explicit rules,
   Private Endpoint and DNS, trusted-service exceptions, and lifecycle
   policy. These are metadata checks. Never invoke listKeys, SAS generation,
   lease calls, production State reads or any mutation for this assessment.
4. Normalize the evidence with sources, times and scope, then evaluate
   offline. Review PLAN read-only policy, APPLY native lease and storage
   administrative exclusions, Recovery/Unlock separation and approval,
   Runner identity separation, and same-cohort dependency writers.
   Shared Blob write authorization means an Unlock role may also be able
   to overwrite State. Verify operational isolation, exact lock-ID
   authorization and audit independently.
5. Read-only evidence must establish the effective authorization boundary.
   Real denied write/lease probes require their own authorization on a
   disposable binding. Do not populate the State Integrity Guard approval
   from repository-only or synthetic results.

The matrix lists required ARM read actions and directory visibility.
If exact data cannot be collected in the approved assessment scope,
leave it UNKNOWN. Phase 2C and production cutover remain blocked.

## Implementation and local regression evidence

| File | Change |
| --- | --- |
| scripts/state_security_evidence.py | Canonical inventory and fail-closed evaluator for normalized local exports |
| security/evidence/state-target-inventory.json | Repository-only baseline with all ten keys |
| security/evidence/state-permission-matrix.json | Repository-only per-target/principal outcomes and missing visibility |
| tests/test_state_security_evidence.py | Fourteen deterministic synthetic tests listed below |
| .github/workflows/ci-pr.yml | Reproducible evidence and synthetic assessment checks without Azure access |
| docs/phase-2b-azure-security-evidence.md | Evidence interpretation, input contract, required read-only handoff and actual results |

The two Python suites passed 90 and 98 tests, including all existing
Phase 2B security tests and the following assessment tests. The final
assessment-specific rerun also passed all 14.

- test_canonical_inventory_has_ten_bindings
- test_direct_assignment_uses_custom_actions
- test_inherited_assignment_includes_management_group
- test_nested_group_assignment_resolves_principal
- test_wildcard_data_actions_and_not_data_actions
- test_deny_assignment_takes_precedence
- test_conditional_assignment_is_unknown
- test_shared_key_sas_and_public_access_are_blockers
- test_external_admin_and_apply_admin_are_flagged
- test_unknown_group_membership_and_scope_fail_closed
- test_dependency_assessment_includes_consumer_identity
- test_recovery_and_apply_must_be_separate
- test_incomplete_visibility_is_never_effective_denial
- test_export_with_secret_or_wrong_target_is_rejected_or_blocked

Terraform 1.9.5 passed backend-free init, validate and all 49 tests for
the six stacks using temporary copies and the local provider mirror.
Terraform format, actionlint, Bash syntax for 23 files, the 105-file
YAML validation, writer policy, baseline reproducibility and
git diff --check passed. Optional ShellCheck and Pyflakes integrations
were unavailable. All ten staged object hashes match the starting
index. No stack, binding, backend key, Network lock order, Azure
resource or live configuration was changed.

Provider deployment permissions must be reviewed separately against
the enabled resources. The State permission matrix does not establish
ARM or Microsoft Graph application permissions for arbitrary workloads.
Use the existing runtime validation permission matrices for that phase.
[Phase 2B runtime validation](phase-2b-runtime-validation.md)
