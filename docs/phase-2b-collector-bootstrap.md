# Phase 2B collector bootstrap and configuration resolution

## Result

**BLOCKED - OPERATOR INPUT REQUIRED.** The current subscription assignment
is OPERATOR_CONFIRMED. The read-only approval remains
valid for the existing 33 operations. The repository defines the ten
State bindings and workflow identity references. It contains example
scope values and placeholders. No approved runtime values files, collector
object ID or protected export directory were found. The operator
confirmed the tenant, scope subscription assignment and Tenant Root
Group UUID, as recorded below. There was no authentication or live call.

The starting working tree contained 102 status entries. The existing
staging area, deployment state contracts and prior working-tree changes
were preserved. The collection manifest was unchanged.

## Source resolution

| Field | Classification | Source and configuration path |
| --- | --- | --- |
| Tenant identifier reference | RESOLVED_FROM_REPOSITORY | environments/tenant/00-tenant-global.yaml global.tenant_id and tenant.tenant_id. environments/test/00-global.yaml and environments/prod/00-global.yaml global.tenant_id reference the same __TENANT_ID__ token |
| Tenant ID | RESOLVED FROM OPERATOR AND LOCAL PROFILE | Operator-provided tenant UUID and matching Azure subscription profile entries. The actual scope files are still missing |
| Test and production subscription assignment | OPERATOR_CONFIRMED | environments/{test,prod}/00-global.yaml global.subscription_id references __TEST_SUBSCRIPTION_ID__ or __PROD_SUBSCRIPTION_ID__. The operator confirmed the mapping separately. The placeholders still require approved runtime values |
| Resource group, Storage Account and container | REQUIRES_OPERATOR_INPUT | environments/{test,prod}/00-global.yaml global.state_backend.resource_group_name, storage_account_name and container_name |
| Tenant State storage scope | RESOLVED_FROM_REPOSITORY | scripts/deployment_contract.py binding(scope, stack) maps both tenant roots to prod Storage. scripts/state_security_evidence.py inventory uses that storage scope for coordinates |
| Ten State keys | RESOLVED_FROM_REPOSITORY | scripts/deployment_contract.py binding(scope, stack), confirmed against security/evidence/state-target-inventory.json targets[*].backend.key and security/evidence/azure-collection-manifest.json targets[*].backend.key |
| Network coordination and possible dependencies | RESOLVED_FROM_REPOSITORY | scripts/state_fingerprint.py dependency_keys and scripts/state_security_evidence.py inventory. Platform Ops and AVD can use the same-scope Network key. The catalog records exact network_cohort and state_lock values |
| Active dependencies for runtime collection | REQUIRES_OPERATOR_INPUT | Resolve actual scope values and apply the existing dependency predicates. The repository-only templates show zero active dependencies. That does not certify runtime inactivity |
| PLAN and APPLY Environment and variable references | RESOLVED_FROM_REPOSITORY | .github/workflows/terraform-plan.yml and terraform-apply.yml jobs.execute.environment and jobs.execute.env.EXPECTED_ROLE_CLIENT_ID. tenant and test use their scope names. prod uses prod-plan and prod-apply. ARM_CLIENT_ID_PLAN and ARM_CLIENT_ID_APPLY are references |
| PLAN and APPLY client and Azure object IDs | REQUIRES_OPERATOR_INPUT | Authorized mapping for the Environment variable references above. Azure object IDs cannot be derived from variable names or client IDs |
| Runner Initialize and Destroy references | RESOLVED_FROM_REPOSITORY | .github/workflows/runner-admin.yml jobs.initialize.environment and jobs.destroy.environment plus each jobs.*.steps azure/login client-id. The references are test/prod-runner-initialize/RUNNER_INITIALIZE_CLIENT_ID and test/prod-runner-destroy/RUNNER_DESTROY_CLIENT_ID for Platform Ops |
| Runner Initialize and Destroy Azure IDs | OPTIONAL AND UNRESOLVED | An authoritative client/object map can be included for the two Platform Ops bindings. Its absence does not block initial collection |
| State Recovery and Unlock assignments | NOT_PRESENT | security/evidence/state-target-inventory.json targets[*].identity_references.RECOVERY and UNLOCK are UNKNOWN. No authoritative Azure object-ID assignments were located |
| Collector object ID | REQUIRES_OPERATOR_INPUT | The approval packet must identify the dedicated collector object ID in the confirmed tenant |
| Tenant Root Group | OPERATOR_CONFIRMED | The operator supplied the exact root UUID, recorded below. The collector catalog uses it in tenant_root_group_scope |
| Protected export directory convention | RESOLVED_FROM_REPOSITORY | docs/phase-2b-azure-collection-runbook.md Approved session requires an existing ACL-restricted encrypted local directory outside the repository |
| Exact protected export directory | REQUIRES_OPERATOR_INPUT | No configured approved location was found. No directory was chosen or created |
| Raw export and normalized assessment schema | RESOLVED_FROM_REPOSITORY | security/evidence/azure-required-exports.json raw_page_envelope, coverage_sources and normalized_fields. scripts/state_security_evidence.py validate_export checks the normalized shape |

No competing authoritative values were found. None of these fields was
classified CONFLICTING_VALUES in the current repository. Placeholder or
missing values were not treated as conflicts or accepted as actual IDs.
config-values/README.md and .github/actions/inject-scope-values/action.yml
describe deployment inputs and secret references. They supply no resolved
values for this local collection. Terraform provider and remote-state
configuration consumes the merged values and does not create a second
authoritative inventory.

### Exact targets

| Binding | Key | Storage scope |
| --- | --- | --- |
| tenant/00-tenant-identity-sec | 00-tenant-identity-sec.tfstate | prod |
| tenant/01-tenant-intune-mgmt | 01-tenant-intune-mgmt.tfstate | prod |
| test/02-network | greenfield/test/network.tfstate | test |
| test/03-platform-ops | greenfield/test/platform-ops.tfstate | test |
| test/04-avd | greenfield/test/avd.tfstate | test |
| test/05-w365 | greenfield/test/w365.tfstate | test |
| prod/02-network | greenfield/network.tfstate | prod |
| prod/03-platform-ops | greenfield/platform-ops.tfstate | prod |
| prod/04-avd | greenfield/avd.tfstate | prod |
| prod/05-w365 | greenfield/w365.tfstate | prod |

## Operator-provided Azure identifiers

| Item | Exact value | Provenance and validation |
| --- | --- | --- |
| Tenant ID | 0a1d4ffe-7385-494a-868f-2e2e048f3c57 | Operator message and both corresponding entries in the local Azure CLI azureProfile.json. UUID format passed |
| Visual Studio Enterprise Subscription 1 - MPN | 642fc136-9247-4936-b32f-897197eeb1a7 | Operator message and local Azure CLI azureProfile.json under the supplied tenant. UUID format passed. Cached default status does not assign a deployment scope |
| Visual Studio Enterprise Subscription 2 - MPN | 34fa6ea2-e323-4f68-b5d4-2114f4badc12 | Operator message and local Azure CLI azureProfile.json under the supplied tenant. UUID format passed. No deployment scope is assigned |

The repository reference supplied by the operator is
https://github.com/mapetnik/CICD_Foundation. The local Git origin
matches that reference. No GitHub request was made.

The two subscriptions are distinct and both appear under the supplied
tenant in local metadata. The repository declares one test subscription
for the four test keys and one prod subscription for the four prod keys
and both tenant keys. Neither operator-provided subscription is
authoritatively mapped to either scope yet. Resource group, Storage
Account and container remain unresolved for both storage scopes.
No repository or approved local entry identifies the management-group
root authorized for this collection. The tenant UUID does not by itself
establish the approved ancestry-query scope.


## Self-resolution and offline preflight

Run without an external collector JSON:

```powershell
python scripts/azure_collector_preflight.py
```

The preflight first checks the repository's ten bindings and the
approved operation catalog. It reads real canonical scope files from
config-values when present. APPROVED_VALUES_DIRECTORY selects an
explicit approved local directory. CONFIG_VALUES_TENANT_FILE,
CONFIG_VALUES_TEST_FILE and CONFIG_VALUES_PROD_FILE can select the three
files individually. The existing loader rejects empty examples and
unresolved placeholders.

| Local configuration | Required data |
| --- | --- |
| Canonical scope values | Actual tenant and subscription values plus Storage account, resource group and container |
| APPROVED_COLLECTION_ID | Existing collection approval reference |
| APPROVED_TEST_SUBSCRIPTION_ID and APPROVED_PROD_SUBSCRIPTION_ID | Independent approved mapping of each scope to its subscription UUID. Confirm these against actual scope values |
| APPROVED_COLLECTOR_TENANT_ID, APPROVED_COLLECTOR_OBJECT_ID | Approved tenant/object pair for the dedicated collector |
| APPROVED_MANAGEMENT_ROOT_GROUP_ID | Operator-confirmed Tenant Root Group UUID. Preflight requires it to match the approved tenant ID |
| PROTECTED_EVIDENCE_DIRECTORY | Existing absolute encrypted and ACL-restricted path outside Git worktrees |
| APPROVED_TENANT_ARM_CLIENT_ID_PLAN and APPLY variables, APPROVED_TEST_ARM_CLIENT_ID_PLAN and APPLY variables, APPROVED_PROD_PLAN_ARM_CLIENT_ID_PLAN, APPROVED_PROD_APPLY_ARM_CLIENT_ID_APPLY | Approved PLAN/APPLY client IDs. Each base variable also requires its matching _OBJECT_ID variable |
| Optional Runner client/object mappings | The same APPROVED_ prefix and uppercased Environment/variable name. Supply a complete pair for inclusion |
| Optional State Recovery and Unlock object IDs | For example APPROVED_TEST_02_NETWORK_RECOVERY_OBJECT_ID or APPROVED_TEST_02_NETWORK_UNLOCK_OBJECT_ID. Values apply only to the named binding |

The exact missing variables are printed by the preflight without
printing values. PLAN/APPLY client/object pairs and the collector's
tenant/object pair remain mandatory. The collector must match the
resolved tenant and differ from mapped deployment and privileged
object IDs. A missing Runner, Recovery or Unlock mapping does not
block initial read-only collection. Those roles remain UNKNOWN where
the evidence cannot establish them. The approved Graph catalog queries
supplied workflow client IDs and assigned principals. It does not
require all optional roles to be identified before collection.

The legacy --config option can still consume an explicit approved JSON.
It accepts collection_id, collector with tenant_id and object_id,
management_root_group_id, export_directory, identities, subscriptions
with test and prod UUIDs, and exactly one
of values_directory or values_files. values_files maps tenant, test
and prod to absolute filenames. identities maps each binding to PLAN
and APPLY objects with client_id and object_id. Runner Initialize and
Destroy have the same shape when supplied for a Platform Ops binding.
Optional RECOVERY and UNLOCK objects have object_id only. A preexisting
JSON file is not a prerequisite.

Exit 2 identifies missing inputs. Exit 1 indicates a schema, identity,
scope, manifest or path conflict. Exit 0 confirms consistent local
inputs. It does not establish Azure authentication or permissions.

## Local CLI metadata review

The cached Azure subscription profile under the local Azure CLI
configuration contains four subscription entries across three tenants
and a default subscription. Its principal type is user and the metadata
has no explicit user object ID. A default CLI subscription is not an
approved assignment of test, prod or the collector tenant. No cached
tenant or subscription was promoted into the collector configuration.
The Azure CLI settings file exists but supplies no approval binding.
No GitHub CLI config.yml or hosts.yml was present at the checked
configured or standard local paths. No token or credential cache was
opened. Neither CLI was invoked.

The approved scope values files, collection reference, collector
object ID, approved PLAN/APPLY client/object mappings and protected
export location remain unavailable. The operator confirmed the tenant
and root UUIDs separately. No config file was written outside Git,
and no export directory was created.

The preflight uses the same config loader and dependency predicates as
the evidence inventory. It checks exact backend targets and all active
Network dependency links. It rejects missing/example inputs, malformed
identity mappings, a tenant mismatch, reuse of the collector as a
deployment/privileged principal, conflicts between client and object
IDs, and any unknown config fields. It validates the existing export
path, rejects Git worktrees, and writes no files. Its path check guards
against accidental Git inclusion. Encryption and ACL ownership must
still be confirmed by the operator.

The original 33-operation manifest's canonical JSON SHA-256 is
89151375a26c93736b014a2fdce2b669ecc797e70a8348f326f84c1f745eb3f4.
Preflight checks that baseline and pins the full 34-operation catalog to
1672beb1cfd35d0c79233b98561deddd7cc914aea9e3d65cb0353bba70f121ca.
Live subscription Storage discovery requires separate explicit approval.
Even replacing a GET with another GET of the same count is rejected.
Operator JSON cannot supply operations, methods, hosts or URI templates.
No command uses the collector ID to authenticate during preflight.

Proceed with the separate existing collection runbook only after the
inputs are complete and the collector is available in its approved
read-only context. Do not request wider access or change RBAC.
[Approved read-only collection runbook](phase-2b-azure-collection-runbook.md)

## Files and verification

| File | Task change |
| --- | --- |
| scripts/azure_collector_preflight.py | Added offline preflight for the exact approved catalog and operator inputs |
| scripts/state_security_evidence.py | Reuses already resolved scope documents when building the inventory |
| tests/test_azure_collector_preflight.py | Seven tests for the ten-target fixture, active dependencies, missing/malformed/example values, conflicting identities, unsafe export paths and catalog injection |
| docs/phase-2b-collector-bootstrap.md | Source resolution and missing inputs |
| docs/phase-2b-azure-collection-runbook.md | Preflight before collection |

The two Python suites passed 97 and 98 tests, including the seven new
bootstrap tests and the existing Phase 2B security tests. The final
bootstrap-specific rerun also passed. All 49 Terraform 1.9.5 mock tests
passed with backend-free init and validate for all six roots in temporary
copies. Actionlint, Terraform formatting, Bash syntax for 23 files, YAML
validation for 105 environment files, Writer Policy, existing evidence
baseline reproducibility and git diff --check passed. Optional ShellCheck
and Pyflakes integrations were not available.

The manifest file's byte SHA-256 was unchanged at
a838440f8c9bde93e96f1e815e44d071254f0a7b85b4c32b5698848c193da675.
The ten staged objects were preserved. No Azure, Entra, GitHub or
Terraform deployment operation occurred.

## Self-resolution verification

The self-resolution update changed azure_collector_preflight.py,
test_azure_collector_preflight.py and the two collector documents.
The Python suites ran 99 and 98 tests. Two tests requiring a Terraform
binary were skipped by design, and the remaining 195 passed.
The nine bootstrap tests include self-resolution without JSON and
successful initial validation without optional privileged mappings.
The collector object ID check remains mandatory.

The approved 33-GET manifest retained its previous byte SHA-256.
The supplied tenant and subscription UUIDs passed local input-format
validation and match the cached profile evidence. No scope assignment
was inferred and no identifiers were written to tracked examples.
No authentication, token acquisition, cloud request or Terraform
operation was performed during this update.

## Historical subscription-candidate cross-validation

**BLOCKED - SUBSCRIPTION MAPPING UNRESOLVED.** The two candidate UUIDs
are valid, distinct and consistent with the operator-supplied tenant and
the two entries in cached Azure CLI subscription metadata. The cache
does not assign application scopes. The candidates were located only
as provenance in this report. Neither environment variable aliases
nor the GitHub repository origin define their scope. No approved local
tenant.yaml, test.yaml or prod.yaml exists at the canonical or
configured paths.

| Scope | Confirmed subscription | Authoritative binding path |
| --- | --- | --- |
| test | UNKNOWN | environments/test/00-global.yaml global.subscription_id references config-values/test.yaml values.__TEST_SUBSCRIPTION_ID__ |
| prod | UNKNOWN | environments/prod/00-global.yaml global.subscription_id references config-values/prod.yaml values.__PROD_SUBSCRIPTION_ID__ |
| tenant | Uses prod Storage by contract. Actual subscription UNKNOWN | scripts/deployment_contract.py binding and scripts/state_security_evidence.py inventory resolve coordinates from the prod scope |

For each scope the resource group, Storage account and container are
under environments/{test,prod}/00-global.yaml global.state_backend.
The approved local values files provide the actual values for those
placeholders. Stack backend declarations pin key and auth parameters.
Resolved coordinates are supplied by scripts/secure_rollout.py context,
which follows the same storage-scope mapping as the inventory.
No approved resolved Storage coordinates were found. A copied example
does not supply authoritative coordinates.

The ten exact IDs and keys listed above match the evidence inventory
and the pinned collector catalog. Test owns four bindings. Prod owns
four subscription bindings and both tenant Storage bindings. The
Network cohort and state locks match the existing declarations.
The templates activate no remote-state dependencies. Runtime scope
values are needed to confirm active dependencies. The known candidate
dependencies are the matching Network key for Platform Ops and AVD
in each subscription scope, as calculated by dependency_keys in
scripts/state_fingerprint.py.

PLAN and APPLY use the documented Environment variable references.
No approved Azure client/object mapping was found. Local metadata
does not provide the missing collector object ID, approved
management-group root or protected evidence directory.

Preflight independently compares the approved subscription UUID for
each scope with the corresponding runtime scope document. It rejects
swaps, duplicates, conflicting or missing subscriptions, and the same
Storage account name across test and prod. It confirms the exact
subscription and key on every resolved backend. A synthetic passing
case asserts the full coordinates of all ten bindings and their
unchanged identity references. Separate regressions cover a wrong
tenant with matching subscriptions, swapped values, duplicate and
conflicting subscriptions and identical Storage accounts. No candidate
UUID was written into a deployment configuration or example.

### Subscription regression results

The two Python suites passed 105 and 98 tests, totaling 203.
This includes the 15 collector bootstrap tests and all existing
Phase 2B security tests. The live-value preflight returned exit 2
as expected because approved inputs are still missing.

All 49 Terraform 1.9.5 mock tests passed across the six roots
using backend-free temporary copies and the local provider mirror.
Actionlint, Terraform formatting, Bash syntax for 23 shell files,
YAML validation for 105 environment files, Writer Policy, the
repository-only evidence check and git diff --check passed.

The task changed scripts/azure_collector_preflight.py,
tests/test_azure_collector_preflight.py and this report. The six
stack directories, all ten keys and the approved 33-GET manifest
were untouched. Existing staged objects were preserved. No
authentication, token acquisition, ARM or Graph request or cloud
mutation occurred.

## Operator-confirmed subscription assignment

The source is the operator's explicit Phase 2B assignment in this
conversation. Classification: **OPERATOR_CONFIRMED**. The assignment
was not independently discovered from repository values or the local
Azure CLI profile. The earlier candidate assessment above preserves
the evidence available before that confirmation.

| Input | Confirmed value |
| --- | --- |
| Tenant | 0a1d4ffe-7385-494a-868f-2e2e048f3c57 |
| TEST subscription | 34fa6ea2-e323-4f68-b5d4-2114f4badc12 |
| PROD subscription | 642fc136-9247-4936-b32f-897197eeb1a7 |

| Binding | Exact existing backend key | Uses confirmed subscription |
| --- | --- | --- |
| tenant/00-tenant-identity-sec | 00-tenant-identity-sec.tfstate | PROD |
| tenant/01-tenant-intune-mgmt | 01-tenant-intune-mgmt.tfstate | PROD |
| test/02-network | greenfield/test/network.tfstate | TEST |
| test/03-platform-ops | greenfield/test/platform-ops.tfstate | TEST |
| test/04-avd | greenfield/test/avd.tfstate | TEST |
| test/05-w365 | greenfield/test/w365.tfstate | TEST |
| prod/02-network | greenfield/network.tfstate | PROD |
| prod/03-platform-ops | greenfield/platform-ops.tfstate | PROD |
| prod/04-avd | greenfield/avd.tfstate | PROD |
| prod/05-w365 | greenfield/w365.tfstate | PROD |

All ten rows match the existing inventory, canonical binding function,
and pinned 33-GET catalog. This validates subscription routing and key
integrity. No actual resource group, Storage Account or container
was supplied. The full backend and active runtime Network dependencies
remain unverified without approved scope files.

No existing approved non-Git assignment file or configured approved
directory was found. The IDs were supplied only to the local preflight
process as APPROVED_COLLECTOR_TENANT_ID, APPROVED_TEST_SUBSCRIPTION_ID
and APPROVED_PROD_SUBSCRIPTION_ID. Nothing was persisted to local
configuration or tracked examples. The full preflight returned exit 2
because the remaining operator inputs were absent.

Still required are the approved tenant.yaml, test.yaml and prod.yaml
files, including the two Storage coordinate sets, the collection
reference, the collector object ID,
PLAN/APPLY client and object UUID pairs, and the existing protected
export directory. Privileged Runner, Recovery and Unlock mappings
remain optional for initial read-only collection.

The Python regressions discovered 203 tests. 201 passed and the
two tests that require a Terraform binary were skipped. No Terraform
suite or Terraform command was run. Actionlint, Writer Policy,
environment YAML validation, Bash syntax, the offline evidence
baseline check and git diff --check passed. No authentication, token
acquisition, ARM or Graph request or cloud mutation occurred.

## Operator-confirmed Tenant Root Group

| Field | Value | Provenance |
| --- | --- | --- |
| Tenant ID | 0a1d4ffe-7385-494a-868f-2e2e048f3c57 | OPERATOR_CONFIRMED |
| Management Group display name | Tenant Root Group | OPERATOR_CONFIRMED |
| Management Group root ID | 0a1d4ffe-7385-494a-868f-2e2e048f3c57 | OPERATOR_CONFIRMED |

The operator supplied all three values in this conversation. The UUIDs
match after case normalization. The display name is context only.
The ancestry operation in azure-collection-manifest.json uses
scope_templates.tenant_root_group_scope, with the confirmed UUID as its
root ID. Child management groups cannot be passed as the tenant root. The offline
preflight and synthetic fixtures enforce the tenant/root match. This
checks the supplied values without verifying Azure access or ancestry.
The existing 33-GET catalog was left unchanged.

Still missing are the approved tenant.yaml, test.yaml and prod.yaml
files with resolved Storage coordinates and dependency configuration,
the collection reference, the collector object ID, the approved
PLAN/APPLY client and object UUID pairs, and the existing protected
export directory. Runner, Recovery and Unlock identity mappings
remain optional for initial collection.

Verification for this update passed locally. The full Python suite ran
205 tests, including 17 collector preflight tests. The collector
preflight with the confirmed root and subscription mapping still
returned exit 2 for missing inputs. The manifest hash and staged files
were preserved. No authentication, ARM or Graph request, or cloud
change occurred.

## Offline Storage coordinate discovery, 2026-11-30

Actual TEST and PROD backend coordinates remain UNKNOWN. The two
subscription assignments remain OPERATOR_CONFIRMED. The historical TEST
candidate exceeds Azure's 24-character Storage Account name limit, so it
is invalid and must never be used as an account name. Live discovery
reports only account names returned by ARM.

| Storage scope | Resource group | Storage Account | Container | Exact source | Confidence |
| --- | --- | --- | --- | --- | --- |
| TEST | rg-tfstate-shared-test | sttfstatecicdfoundationtest | tfstate | 72a911d:environments/test/00-global.yaml lines 15-17, global.state_backend | High confidence in historical configuration. Current assignment unverified |
| PROD | rg-tfstate-shared | sttfstatecicdfoundation | tfstate | 72a911d:environments/prod/00-global.yaml lines 15-17, global.state_backend | High confidence in historical configuration. Current assignment unverified |

Both historical files have a subscription placeholder at line 6.
Neither tuple establishes a connection to the currently confirmed
subscription UUIDs or confirms that the resources still exist.
Commit ca885e8 replaced both coordinate sets with placeholders at
lines 16-18 of the same scope files. The current templates still
use placeholders for all three fields.

| Source inspected | Observation and confidence |
| --- | --- |
| stacks/00-tenant-identity-sec/backend.tf and stacks/01-tenant-intune-mgmt/backend.tf plus main.tf of Network, Platform Ops, AVD and W365 | Each root declares a partial AzureRM backend. Exact keys are unchanged. The roots supply no authoritative account, group or container |
| stacks/03-platform-ops/github-runners.tf lines 20-26 and stacks/04-avd/fslogix.tf lines 15-21 | Remote Network references use resolved backend settings. Separate FSLogix workload references in AVD and W365 are not State Storage |
| scripts/generate-backend-config.sh lines 38-48 and scripts/secure_rollout.py lines 121-125 | Resolve global.state_backend plus subscription from the authorized scope values. Tenant uses the PROD scope |
| bootstrap/01-setup-azure-backend.sh and scripts/bootstrap-azure-backend.sh lines 37-39 | Provisioning entry and values-based lookups, no verified current coordinates |
| config-values/{tenant,test,prod}.yaml, environments/{tenant,test,prod}.backend.hcl, six stack-local backend metadata cache paths | No resolved source file or CLI backend metadata cache found. Only scope examples are present and no scope-values or Terraform data-directory override was configured |
| Local Azure CLI azureProfile.json, subscriptions entries for both confirmed UUIDs | Both entries match the confirmed tenant. The cached subscription metadata contains no Resource Group, Storage Account or container fields |
| docs/deployment-guide.md lines 72 and 228-229, PLAN/APPLY workflows and scope-value injection | Describe the scope-based backend and value input references. These sources do not expose actual settings |

The pinned collector inventory and existing backend contract confirm
all ten exact keys listed above. Four keys use TEST subscription
34fa6ea2-e323-4f68-b5d4-2114f4badc12. Four production keys and both
tenant keys use PROD subscription 642fc136-9247-4936-b32f-897197eeb1a7.
The historical tuples were not written into runtime configuration or
used to execute any collection.

For each confirmed subscription the remaining Storage inputs are
global.state_backend.resource_group_name,
global.state_backend.storage_account_name and
global.state_backend.container_name. They cannot be established from
the currently available offline evidence. Approved current local
values or deployment evidence tying each tuple to its confirmed
subscription would allow verification without API access.

Offline regression discovered 205 Python tests. 203 passed and the
two tests requiring execution of a Terraform binary were skipped.
Standalone Terraform mock tests were not invoked because preparation
or execution would require Terraform init, plan or apply operations.
Actionlint, validation of 105 environment YAML files, Bash syntax
for 23 scripts, Writer Policy, the evidence baseline and git diff
checks passed. No authentication, ARM or Graph request, or Terraform
command ran. The approved manifest SHA-256 and exact ten-key
inventory were unchanged.
