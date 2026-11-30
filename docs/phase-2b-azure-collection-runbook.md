# Phase 2B read-only Azure collection runbook

## Authorization and target freeze

This package is prepared for review. Execution approval is outstanding
and every live result is UNKNOWN. The checked-in manifest has
execution_authorized=false. The commands under "Approved session" are
instructions for the separately approved operator. This task stopped
before authentication.

Use a dedicated assessment identity with preapproved read-only
visibility. Keep it separate from PLAN, APPLY, Runner, Recovery and
Unlock principals. The approval must identify the tenant, collector
object ID, exact scopes, allowed Graph directory scope, collection
window, evidence location and the operator. It must state whether
tenant-wide management-group, directory or PIM metadata can be read.
Leave anything outside authorization UNKNOWN. Do not activate PIM,
request consent, use a deployment identity, run an OIDC exchange or
change Azure or GitHub configuration as part of collection.

The manifest copies the ten exact bindings and all canonical keys from
state-target-inventory.json. Tenant uses the production Storage
coordinates. Platform Ops and AVD can depend on the corresponding
scope's existing Network key. Resolve the real settings locally with the
same inventory function as deployment preparation. Deduplicate requests
by canonical URI if needed, but attach evidence records to every
affected target and dependency. Do not treat the repository template's
inactive dependencies as proof of live inactivity.

Each current binding lacks authoritative resolved subscription, resource
group, Storage Account and container. The exact PLAN/APPLY client
references are present in the manifest. Runner Initialize and Destroy
references apply to the two Platform Ops rows. Obtain the approved
client IDs from a separately supplied identity mapping, then find the
tenant-specific Service Principal object IDs. Obtain designated Recovery
and Unlock principals from the applicable approved contracts. Do not
substitute the Runner Recovery identity for a Terraform State Recovery
principal. An unconfirmed mapping remains UNKNOWN.

## Offline preflight and schema validation

Run collector preflight from authoritative local scope values and
approved local settings. An explicit JSON mapping is optional. Stop
unless it exits 0. The preflight is offline and checks the
fixed operation catalog without authenticating or preparing a credential.
[Collector configuration fields and resolution report](phase-2b-collector-bootstrap.md)

```powershell
python scripts/azure_collector_preflight.py
if ($LASTEXITCODE -ne 0) { throw 'Collector inputs were not verified offline' }
```

From repository root, before any approved Azure session, check the baseline:

```powershell
$baseline = Get-Content -Raw security/evidence/state-permission-matrix.json | ConvertFrom-Json
python scripts/state_security_evidence.py --check --at $baseline.assessed_at
```

For a separately supplied, authorized local values directory, use
tenant.yaml, test.yaml and prod.yaml with the existing central values
schema. The output directory must be a protected local directory outside
the repository. A repository-only run without cloud evidence exits 2
because permissions remain unresolved. This operation uses only local files.

```powershell
python scripts/state_security_evidence.py --values-dir $ApprovedValuesDirectory --output $ProtectedPreflightDirectory
if ($LASTEXITCODE -ne 2) { throw 'Expected blocked offline inventory' }
```

Review state-target-inventory.json in the protected output directory.
Require all ten keys to equal the manifest and verify no coordinate is
UNKNOWN before collection of that target. Check every active dependency
against the resolved inventory and use its exact ARM container scope.
Freeze the authorized scope list and exact tenant before requests.
Record excluded or unresolved targets rather than substituting sample
values or looking up all resources across tenants.

The required-exports file contains a validator-compatible schema-only
input at validator_input_when_uncollected. Its collected_at is a local
schema-fixture time, not a live collection time. Export that object alone
to a protected local JSON file. With the existing validator, expect exit
2, ten blocked rows and NOT_TESTED live_validation. This is a local
schema check and does not grant approval to collect.

## Read permissions

Every operation in azure-collection-manifest.json has an exact GET URI
template, scope expansion, expected response and read permission. Use
this local command to print the permission table. These are capabilities
to confirm on the approved collector, not new role assignments.

```powershell
$catalog = Get-Content -Raw security/evidence/azure-collection-manifest.json | ConvertFrom-Json
$catalog.operations | Select-Object id, plane, required_read_permission | Format-Table -AutoSize
```

ARM visibility is required at the exact subscription, resource group,
Storage Account, Blob service and container, at the confirmed ancestor
management groups, and for relevant Private Endpoints and DNS zones as
authorized. Role assignment, role definition, deny and Azure PIM
reads must cover all applicable ancestors. A tenant-scope gap matters
even when a resource-scope query returns 200.

Graph permissions include Application.Read.All, GroupMember.Read.All
and, where needed, Member.Read.Hidden and object-type read visibility.
Directory role and PIM queries use RoleManagement.Read.Directory,
RoleAssignmentSchedule.Read.Directory, RoleEligibilitySchedule.Read.Directory
and the two Privileged Schedule Read AzureADGroup permissions specified
in the manifest. The API may also require a compatible preapproved
directory role when called with delegated permission. These scopes can
be tenant-wide. Treat partial or inaccessible results as UNKNOWN.
[Graph group membership and permission model](https://learn.microsoft.com/en-us/graph/api/group-list-members?view=graph-rest-1.0)
[Application federation metadata](https://learn.microsoft.com/en-us/graph/api/federatedidentitycredential-list?view=graph-rest-1.0)
[Graph directory schedule read permissions](https://learn.microsoft.com/en-us/graph/api/rbacapplication-list-roleassignmentscheduleinstances)
[ARM eligibility schedule scope](https://learn.microsoft.com/en-us/rest/api/authorization/role-eligibility-schedule-instances/list-for-scope)

## Approved session

Only after the separate authorization and with an already authorized
collector session, use the following PowerShell helper with the reviewed
catalog. Each call supplies an exact operation ID and placeholder values
from the frozen inventory or verified response links. The helper issues
only catalogued ARM and Graph GET requests. The CLI may obtain or refresh
its own access token during those calls. No token is requested explicitly,
printed or retained by this helper. The approval variables below are
operator-provided records, not substitutes for authorization.

Use `scripts/azure_collection_helper.ps1` as the executable helper below;
the inline definition is retained as its reviewed reference. Use a new ACL-restricted, encrypted evidence directory outside the
repository. The directory must already exist. Raw CLI JSON per page is
protected and separate from redacted validator input. Each stdout export
is stored as UTF-8 text and hashed before indexing. The evidence index
must itself be protected. Do not enable CLI debug, command tracing or
session transcripts.

```powershell
$catalog = Get-Content -Raw security/evidence/azure-collection-manifest.json | ConvertFrom-Json
if (-not $ApprovedCollectionId -or -not (Test-Path -LiteralPath $ProtectedEvidenceDirectory -PathType Container)) {
    throw 'Approved collection record and existing protected directory are required'
}
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Save-ApprovedMetadata {
    param(
        [Parameter(Mandatory)][string]$OperationId,
        [Parameter(Mandatory)][string]$TargetId,
        [Parameter(Mandatory)][string]$SubjectId,
        [Parameter(Mandatory)][string]$AzureScope,
        [Parameter(Mandatory)][hashtable]$Parameters,
        [switch]$SeparateLiveReadOnlyApproval
    )
    $ErrorActionPreference = 'Stop'
    $guidPattern = '[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'
    $resourceName = '[A-Za-z0-9_.()-]+'
    $subscriptionPath = "/subscriptions/$guidPattern"
    $groupPath = "$subscriptionPath/resourceGroups/$resourceName"
    $accountPath = "$groupPath/providers/Microsoft[.]Storage/storageAccounts/[a-z0-9]{3,24}"
    $servicePath = "$accountPath/blobServices/default"
    $containerPath = "$servicePath/containers/[a-z0-9][a-z0-9-]{1,61}[a-z0-9]"
    $managementPath = "/providers/Microsoft[.]Management/managementGroups/$resourceName"
    $scopePath = "(?:$containerPath|$servicePath|$accountPath|$groupPath|$subscriptionPath|$managementPath)"
    $patterns = @{
        subscription_scope = "^$subscriptionPath$"
        resource_group_scope = "^$groupPath$"
        account_scope = "^$accountPath$"
        container_scope = "^$containerPath$"
        tenant_root_group_scope = "^$managementPath$"
        authorization_scope = "^(?:/|$scopePath)$"
        role_definition_id = "^(?:$scopePath)?/providers/Microsoft[.]Authorization/roleDefinitions/$guidPattern$"
        private_endpoint_id = "^$groupPath/providers/Microsoft[.]Network/privateEndpoints/$resourceName$"
        private_dns_zone_id = "^$groupPath/providers/Microsoft[.]Network/privateDnsZones/$resourceName$"
        subscriptionId = "^$guidPattern$"
        storage_account_name = '^[a-z0-9]{3,24}$'
        client_id = "^$guidPattern$"
        application_object_id = "^$guidPattern$"
        principal_id = "^$guidPattern$"
        group_id = "^$guidPattern$"
    }
    $definition = @($catalog.operations | Where-Object { $_.id -ceq $OperationId })
    if ($definition.Count -eq 1 -and $definition[0].requires_separate_live_approval -and -not $SeparateLiveReadOnlyApproval) {
        throw 'Separate live read-only approval is required'
    }
    if ($definition.Count -ne 1 -or $definition[0].method -cne 'GET' -or
        @($catalog.targets | Where-Object { $_.id -ceq $TargetId }).Count -ne 1) {
        throw 'Unknown operation or target'
    }
    if ($ApprovedCollectionId -notmatch '^[A-Za-z0-9_.-]{1,64}$' -or
        $SubjectId -notmatch '^[A-Za-z0-9_./()-]{1,512}$' -or
        $AzureScope -notmatch '^/[A-Za-z0-9_./()-]{0,511}$') {
        throw 'Unrecognized evidence identifiers'
    }
    $template = $definition[0].uri_template
    foreach ($name in $Parameters.Keys) {
        $value = [string]$Parameters[$name]
        if (-not $patterns.ContainsKey($name) -or $value.Length -gt 512 -or
            $value -notmatch $patterns[$name] -or $value -match '(?:^|/)[.]{1,2}(?:/|$)') {
            throw 'Unrecognized request parameter'
        }
        if (-not $template.Contains('{' + $name + '}')) { throw 'Unexpected request parameter' }
        if ($name -eq 'subscriptionId') {
            $sha = [Security.Cryptography.SHA256]::Create()
            try { $digest = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($value.ToLowerInvariant())))).Replace('-', '').ToLowerInvariant() }
            finally { $sha.Dispose() }
            if ($digest -notin @($definition[0].subscription_sha256.psobject.Properties.Value)) { throw 'Subscription is outside the manifest allowlist' }
        }
        if ($name -eq 'authorization_scope' -and $value -eq '/') { $value = '' }
        $template = $template.Replace(('{' + $name + '}'), $value)
    }
    if ($template -match '[{}]') { throw 'Unresolved request scope' }
    $first = [uri]$template
    if ($first.AbsolutePath -match '(?i)(^|/)(listKeys|listAccountSas|listServiceSas|generateUserDelegationKey|blobs|credentials)(/|$)') {
        throw 'Prohibited endpoint'
    }
    $uri = $first
    $seen = New-Object 'System.Collections.Generic.HashSet[string]'
    $page = 0
    while ($uri) {
        $page++
        if ($uri.Scheme -cne 'https' -or -not $uri.IsDefaultPort -or $uri.UserInfo -or $uri.Fragment -or
            $uri.Host -cne $first.Host -or $uri.Host -notin $catalog.allowed_hosts -or
            $uri.AbsolutePath -cne $first.AbsolutePath -or -not $seen.Add($uri.AbsoluteUri)) {
            throw 'Rejected unsafe continuation. Record partial visibility as UNKNOWN'
        }
        $collected = [datetime]::UtcNow.ToString('o')
        try {
            $ErrorActionPreference = 'Continue'
            $stdout = & az rest --method get --uri $uri.AbsoluteUri --output json --only-show-errors 2>$null
            $result = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = 'Stop'
        }
        $entry = @{
            target_id = $TargetId
            subject_id = $SubjectId
            azure_scope = $AzureScope
            source_operation = $OperationId
            collected_at = $collected
            status = 'UNKNOWN'
            provenance = @{
                collection_id = $ApprovedCollectionId
                page = $page
                raw_file = $null
                sha256 = $null
                reason = 'REQUEST_FAILED'
            }
        }
        $response = $null
        if ($result -eq 0) {
            $raw = $stdout -join "`n"
            try {
                $response = $raw | ConvertFrom-Json -ErrorAction Stop
                if ($null -eq $response) { throw 'Empty JSON' }
            } catch {
                $entry.provenance.reason = 'INVALID_RESPONSE'
            }
            if ($null -ne $response) {
                $name = '{0}-{1}-{2}.json' -f $OperationId, $page, ([guid]::NewGuid().ToString('N'))
                $destination = Join-Path $ProtectedEvidenceDirectory $name
                [IO.File]::WriteAllText($destination, $raw, $utf8)
                $entry.provenance.raw_file = $name
                $entry.provenance.sha256 = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
                $entry.provenance.reason = $null
                $entry.status = 'COLLECTED'
            }
        }
        $entry | ConvertTo-Json -Depth 6 -Compress |
            Add-Content -LiteralPath (Join-Path $ProtectedEvidenceDirectory 'evidence-index.jsonl') -Encoding ascii
        if ($entry.status -ne 'COLLECTED') { break }
        $continuation = $response.nextLink
        if (-not $continuation) { $continuation = $response.'@odata.nextLink' }
        if ($continuation) {
            $uri = [uri]$continuation
        } else {
            $uri = $null
        }
    }
}
```

An operation can return valid JSON with the wrong scope or a partial
page. COLLECTED means a response is preserved, not that its contents are
complete or verified. Review IDs, shape, all continuations and relevant
permissions before setting coverage. If a continuation is rejected,
record a sanitized UNKNOWN entry for the affected operation and resource.
For out-of-scope requests, create an OUT_OF_SCOPE entry with null raw
file and digest without issuing the request.

### Order and exact parameter expansion

1. For each resolved target set $target to its canonical binding ID,
   $subscription to /subscriptions/{id}, $resourceGroup to its ARM group
   scope, $account and $container to the exact catalog scope templates.
   Run subscription, resource_group and management_ancestry. Walk
   returned parent relationships from the exact subscription to the
   authorized tenant root. Absence from a partially visible tree is
   UNKNOWN. Use the authorized tenant root for management_ancestry
   rather than enumerating unrelated roots.
2. Run storage_account, blob_service, container, lifecycle, replication
   and endpoint_connections at the catalog's scope. Resolve the
   approved endpoint and DNS IDs, then run the Private Endpoint and
   DNS operations in the catalog. Check account, Blob subresource, zone,
   VNet link, record and connection state together. ARM metadata alone
   does not prove effective runner DNS. A failed lifecycle GET is UNKNOWN
   until evidence confirms the policy is absent.
3. Run role_assignments, deny_assignments, arm_active_pim and
   arm_eligible_pim at each container, Blob service, account, resource
   group, subscription and confirmed ancestor. The catalog's atScope()
   query applies to assignments and schedules as documented. For denies,
   retain only entries whose original scope applies and preserve
   doNotApplyToChildScopes. Deduplicate by ARM assignment ID without
   losing source references. Run role_definition for every referenced
   definition ID and keep Actions, DataActions and both exclusion lists.
4. Match supplied approved client IDs in the correct tenant with
   service_principal_by_client. Resolve other assigned principals with
   service_principal where applicable. For authorized app objects, use
   application, application_owners, service_principal_owners and
   federated_identity. Collect trust metadata only. Recursively enumerate
   relevant groups, including groups in deny exclusions, and cross-check
   members using the expanded group query. Graph v1.0 members can omit
   service principals. Truncation, pagination ambiguity, hidden membership
   or redacted principal type requires groups.complete=false.
5. Run graph_role_definitions, graph_role_assignments, graph_active_pim,
   graph_eligible_pim and group PIM operations for approved directory
   scopes. Map administrator paths by role permissions and scope. Include
   directory elevation, PIM eligibility, app credential management,
   federation, key custody, SAS delegation and relevant automation.
   Keep unverified pathways UNKNOWN. Do not activate roles to inspect
   what an eligible principal would receive.
6. Index and review raw evidence, verify hashes, normalize only allowlisted
   fields and run the offline validator below. Keep a separate redacted
   pointer from each normalized field to its evidence index records.

Run the exact template by passing every placeholder name in Parameters.
The following examples are invocations for steps 1, 2, 3 and 4. The same
argument convention applies to every catalogued operation, including
directory-wide GETs with an empty Parameters table and the already
approved target's ARM scope as evidence context.

```powershell
Save-ApprovedMetadata -OperationId subscription -TargetId $target -SubjectId $subscription -AzureScope $subscription -Parameters @{subscription_scope=$subscription}
Save-ApprovedMetadata -OperationId resource_group -TargetId $target -SubjectId $resourceGroup -AzureScope $resourceGroup -Parameters @{resource_group_scope=$resourceGroup}
Save-ApprovedMetadata -OperationId management_ancestry -TargetId $target -SubjectId $subscription -AzureScope $subscription -Parameters @{tenant_root_group_scope=$approvedTenantRootGroup}
Save-ApprovedMetadata -OperationId storage_account -TargetId $target -SubjectId $account -AzureScope $account -Parameters @{account_scope=$account}
Save-ApprovedMetadata -OperationId blob_service -TargetId $target -SubjectId "$account/blobServices/default" -AzureScope $account -Parameters @{account_scope=$account}
Save-ApprovedMetadata -OperationId container -TargetId $target -SubjectId $container -AzureScope $container -Parameters @{container_scope=$container}
foreach ($scope in $reviewedAuthorizationScopes) {
    foreach ($operation in 'role_assignments','deny_assignments','arm_active_pim','arm_eligible_pim') {
        Save-ApprovedMetadata -OperationId $operation -TargetId $target -SubjectId $scope -AzureScope $scope -Parameters @{authorization_scope=$scope}
    }
}
Save-ApprovedMetadata -OperationId role_definition -TargetId $target -SubjectId $roleDefinitionId -AzureScope $container -Parameters @{role_definition_id=$roleDefinitionId}
Save-ApprovedMetadata -OperationId service_principal_by_client -TargetId $target -SubjectId $approvedClientId -AzureScope $container -Parameters @{client_id=$approvedClientId}
Save-ApprovedMetadata -OperationId group_members -TargetId $target -SubjectId $groupObjectId -AzureScope $container -Parameters @{group_id=$groupObjectId}
```

[ARM inherited role queries](https://learn.microsoft.com/en-us/rest/api/authorization/roleassignments/listforscope)
[ARM deny queries](https://learn.microsoft.com/en-us/rest/api/authorization/deny-assignments/list-for-scope)
[ARM management-group read actions](https://learn.microsoft.com/en-us/azure/role-based-access-control/permissions/management-and-governance)
[Management-group ancestry](https://learn.microsoft.com/en-us/rest/api/managementgroups/management-groups/get-descendants?view=rest-managementgroups-2020-05-01)
[Graph group member omission and workaround](https://learn.microsoft.com/en-us/graph/known-issues)

## Normalization and unresolved paths

- Keep ARM and Graph raw pages and the timestamped evidence index in the
  protected directory. Hash validation and collection scope review precede
  normalization. Use collection ID as normalized source_id and end time
  as collected_at. Never place raw bodies, descriptions, credentials,
  raw Graph objects, URLs containing continuation tokens or any
  State content in normalized inputs or reports.
- Copy target backend fields only when the exact live resource IDs match
  approved local values. Use the local key as evidence context. No Blob
  key is ever read over the network. Normalize principal and role IDs,
  preserve assignment scopes, mark conditional assignments and inactive
  eligible assignments conditional=true, and expand matched deny rows.
  Build direct group membership maps annotated with completeness.
- Derive all external_paths from azure-required-exports.json. Use null
  when missing, incomplete or not safely resolvable. ARM container GET
  describes management metadata. Stored access policies require a
  separate data-plane ACL source or supplied independently verified
  redacted evidence, so this runbook leaves the field UNKNOWN. Shared
  Key and account/service SAS authorization posture can be assessed
  from allowSharedKeyAccess. An omitted property with verified API
  semantics and visibility must be distinguished from missing evidence.
  Ad hoc user-delegation SAS are not exhaustively enumerable. Collect
  delegation authorization paths, then leave historical token exposure
  UNKNOWN unless independently proved excluded.
- Treat POSIX ACLs, local-user access details, effective DNS on runners,
  incomplete membership and any off-scope tenant/root admin paths as
  residual evidence. No data-plane, credentials, write or Lease probe is
  part of this collection. Terraform runtime behavior remains NOT_TESTED.
- Set coverage false for a partial or unavailable scope, missing page,
  unknown group membership or uncaptured privileged path. Keep an
  approved method and owner for each remaining item. Do not use empty
  results to infer a policy, membership or role is absent without
  independently verified visibility.

[ARM Blob container management API](https://learn.microsoft.com/en-us/rest/api/storagerp/blob-containers/get)
[Stored access policy data-plane API, excluded from this collection](https://learn.microsoft.com/en-us/rest/api/storageservices/get-container-acl)
[Shared Key and SAS authorization behavior](https://learn.microsoft.com/en-us/azure/storage/common/shared-key-authorization-prevent)

Validate only the normalized object with the existing tool.

```powershell
python scripts/state_security_evidence.py --export $ProtectedRedactedExport --values-dir $ApprovedValuesDirectory --output $ProtectedAssessmentDirectory
switch ($LASTEXITCODE) {
    0 { 'Offline reviewable. Live permissions are not validated.' }
    2 { 'Blocked. Remediate visibility or review the outstanding paths.' }
    default { throw 'Invalid evidence or validator error' }
}
```

At preparation all ten targets remain blocked. Missing evidence includes
the exact live subscription/group/account/container mapping, actual
enabled dependency set, designated workflow and Recovery/Unlock
principal mappings, complete ARM authorization and Graph visibility,
privileged administrator pathways, and all storage posture results
referenced in the required-exports file. ARM/Graph collection cannot
by itself clear every storage data-plane or runtime uncertainty. No
State Integrity Guard approval, Phase 2C authorization or production
cutover follows from this package.

## Preparation verification

The catalog matches all ten canonical bindings and contains 34
ARM/Graph GET templates, comprising the original 33 and a subscription
Storage discovery template that requires separate approval. All posture and coverage
sources were cross-checked against the existing validator schema.
The schema-only export was evaluated locally and returned the expected
exit 2, ten blocked targets and NOT_TESTED live validation. The
checked-in baseline check also passed. All PowerShell blocks parsed
locally, and a stubbed CLI exercised raw export, SHA-256 attribution
and UNKNOWN after a failed read. No Azure CLI binary, cloud
authentication, token acquisition or live service call was used.

## Subscription Storage discovery

The original 33 GET definitions and all ten bindings remain pinned.
The 34th definition, `subscription_storage_accounts`, requires separate
explicit live approval. `scripts/azure_collection_helper.ps1` reads the
operation and subscription allowlist only from the manifest, and rejects
this operation unless `-SeparateLiveReadOnlyApproval` is supplied.

The helper saves each returned page through the protected evidence index
and returns projections containing the actual account name, resource group,
resource ID and location. The existing discovery module provides the
offline validation coverage for the bounded continuation contract.

Only the operator-confirmed TEST and PROD subscriptions can use the GET
below. Supply the operator-confirmed subscription UUID at runtime. The
catalog pins the SHA-256 allowlist; discovery does not accept a Storage
account or resource group name as input. The required read action is
`Microsoft.Storage/storageAccounts/read`.

```text
GET https://management.azure.com/subscriptions/{subscriptionId}/providers/Microsoft.Storage/storageAccounts?api-version=2023-05-01
```

The next request can use only an immediately preceding response's `nextLink`.
It must retain the HTTPS host, exact subscription and resource path, and
API version. Its only additional parameter can be a single `$skiptoken`.
Repeated decoded cursors, redirects and out-of-scope responses fail closed.
Save only the returned projected evidence in the approved protected export
location. Each page records its subscription, ordinal, projected accounts,
operation ID, UTC time and SHA-256 of the canonical projection before adding
the hash. Exact resource checks have their own operation ID, time and hash.

Inventory establishes account existence. Feed the returned actual account
and resource-group metadata into the existing preflight-approved backend
tuple, then run the original exact `storage_account` and `container`
operations for that matched tuple. Confirmation requires successful exact
reads; discovery evidence alone does not close any RBAC coverage finding.
