<#!
.SYNOPSIS
Collect approved ARM/Graph GET metadata without acquiring credentials itself.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$CatalogPath,
    [Parameter(Mandatory)][string]$ProtectedEvidenceDirectory,
    [Parameter(Mandatory)][string]$ApprovedCollectionId,
    [Parameter(Mandatory)][string]$OperationId,
    [Parameter(Mandatory)][string]$TargetId,
    [Parameter(Mandatory)][string]$SubjectId,
    [Parameter(Mandatory)][string]$AzureScope,
    [Parameter(Mandatory)][hashtable]$Parameters,
    [switch]$SeparateLiveReadOnlyApproval,
    [switch]$Operation35Approval,
    [switch]$Operation36Approval,
    [scriptblock]$Request,
    [string]$PythonInterpreter = 'C:\Program Files\Microsoft SDKs\Azure\CLI2\python.exe'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$catalog = Get-Content -Raw -LiteralPath $CatalogPath | ConvertFrom-Json
if (-not (Test-Path -LiteralPath $ProtectedEvidenceDirectory -PathType Container)) {
    throw 'Existing protected evidence directory is required'
}
if ($ApprovedCollectionId -notmatch '^[A-Za-z0-9_.-]{1,64}$') {
    throw 'Approved collection record is required'
}

if ($OperationId -ceq 'storage_container_blob_inventory') {
    if (-not $Operation36Approval) { throw 'Separate live approval for operation 36 is required' }
    if ($Request -or $Parameters.Count -ne 0 -or $SubjectId -cne 'inventory' -or $AzureScope -cne '/' -or
        @($catalog.targets | Where-Object { $_.id -ceq $TargetId }).Count -ne 1) { throw 'Invalid Blob inventory invocation' }
    & $PythonInterpreter (Join-Path $PSScriptRoot 'azure_blob_inventory.py') --directory $ProtectedEvidenceDirectory --operation-36-approved
    if ($LASTEXITCODE -ne 0) { throw 'Blob inventory failed' }
    return
}

if ($OperationId -ceq 'storage_account_blob_containers' -and -not $Operation35Approval) {
    throw 'Separate live approval for operation 35 is required'
}
if ($OperationId -ceq 'storage_account_blob_containers' -and $Request) {
    throw 'Container discovery must use the validated Python collector'
}
if ($OperationId -ceq 'storage_account_blob_containers') {
    if ($Parameters.Count -ne 2 -or -not $Parameters.ContainsKey('subscriptionId') -or -not $Parameters.ContainsKey('account_scope')) { throw 'Invalid container discovery parameters' }
    if ($SubjectId -ine $Parameters.account_scope -or $AzureScope -ine $Parameters.account_scope -or
        @($catalog.targets | Where-Object { $_.id -ceq $TargetId }).Count -ne 1) { throw 'Container discovery scope or target is invalid' }
    & $PythonInterpreter (Join-Path $PSScriptRoot 'azure_storage_discovery.py') --operation storage_account_blob_containers --subscription $Parameters.subscriptionId --account-id $Parameters.account_scope --export-directory $ProtectedEvidenceDirectory --collection-id $ApprovedCollectionId --operation-35-approved
    if ($LASTEXITCODE -ne 0) { throw 'Container discovery failed' }
    return
}

if ($OperationId -ceq 'subscription_storage_accounts' -and -not $Request) {
    if (-not $SeparateLiveReadOnlyApproval) { throw 'Separate live read-only approval is required' }
    if ($Parameters.Count -ne 1 -or -not $Parameters.ContainsKey('subscriptionId')) { throw 'Invalid discovery parameters' }
    $subscriptionScope = '/subscriptions/' + [string]$Parameters.subscriptionId
    if ($SubjectId -ine $subscriptionScope -or $AzureScope -ine $subscriptionScope -or
        @($catalog.targets | Where-Object { $_.id -ceq $TargetId }).Count -ne 1) {
        throw 'Discovery evidence scope or target is invalid'
    }
    $discovery = Join-Path $PSScriptRoot 'azure_storage_discovery.py'
    & $PythonInterpreter $discovery --subscription $Parameters.subscriptionId --export-directory $ProtectedEvidenceDirectory --collection-id $ApprovedCollectionId
    if ($LASTEXITCODE -ne 0) { throw 'Storage discovery failed' }
    return
}

function Get-Sha256([string]$Value) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($Value))).Replace('-', '')).ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Invoke-ApprovedMetadata {
    $definition = @($catalog.operations | Where-Object { $_.id -ceq $OperationId })
    if ($definition.Count -ne 1 -or $definition[0].method -cne 'GET' -or
        @($catalog.targets | Where-Object { $_.id -ceq $TargetId }).Count -ne 1) {
        throw 'Unknown operation or target'
    }
    $definition = $definition[0]
    $requiresSeparateApproval = $null -ne $definition.PSObject.Properties['requires_separate_live_approval'] -and
        $definition.requires_separate_live_approval
    if ($requiresSeparateApproval -and -not $SeparateLiveReadOnlyApproval) {
        throw 'Separate live read-only approval is required'
    }
    $guid = '[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'
    $resourceName = '[A-Za-z0-9_.()-]+'
    $subscriptionPath = "/subscriptions/$guid"
    $groupPath = "$subscriptionPath/resourceGroups/$resourceName"
    $accountPath = "$groupPath/providers/Microsoft[.]Storage/storageAccounts/[a-z0-9]{3,24}"
    $armId = "^/(?:subscriptions/$guid(?:/resourceGroups/$resourceName)?|providers/[^? ]+)(?:/[^? ]+)*$"
    $patterns = @{
        subscription_scope = "^$subscriptionPath$"
        resource_group_scope = "^$groupPath$"
        tenant_root_group_scope = "^/providers/Microsoft[.]Management/managementGroups/[A-Za-z0-9_.-]{1,90}$"
        account_scope = "^$accountPath$"
        container_scope = "^$accountPath/blobServices/default/containers/[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$"
        private_endpoint_id = $armId
        private_dns_zone_id = $armId
        authorization_scope = $armId
        role_definition_id = $armId
        storage_account_name = "^[a-z0-9]{3,24}$"
        client_id = "^$guid$"
        principal_id = "^$guid$"
        application_object_id = "^$guid$"
        group_id = "^$guid$"
        subscriptionId = "^$guid$"
    }
    if ($SubjectId -notmatch '^[A-Za-z0-9_./()-]{1,512}$' -or $AzureScope -notmatch '^/[A-Za-z0-9_./()-]{0,511}$') {
        throw 'Unrecognized evidence identifiers'
    }
    $template = [string]$definition.uri_template
    foreach ($name in $Parameters.Keys) {
        $value = [string]$Parameters[$name]
        if (-not $patterns.ContainsKey($name) -or $value.Length -gt 512 -or $value -notmatch $patterns[$name] -or
            -not $template.Contains('{' + $name + '}')) { throw 'Unrecognized request parameter' }
        if ($name -ceq 'subscriptionId') {
            $digest = Get-Sha256 $value.ToLowerInvariant()
            if ($digest -notin @($definition.subscription_sha256.psobject.Properties.Value)) { throw 'Subscription is outside the manifest allowlist' }
        }
        $template = $template.Replace(('{' + $name + '}'), $value)
    }
    if ($template -match '[{}]') { throw 'Unresolved request scope' }
    $first = [uri]$template
    $seen = New-Object 'System.Collections.Generic.HashSet[string]'
    $utf8 = New-Object Text.UTF8Encoding($false)
    $page = 0
    $uri = $first
    $accounts = @()
    while ($null -ne $uri) {
        $page++
        if ($uri.Scheme -cne 'https' -or -not $uri.IsDefaultPort -or $uri.UserInfo -or $uri.Fragment -or
            $uri.Host -cne $first.Host -or $uri.Host -notin @($catalog.allowed_hosts) -or
            $uri.AbsolutePath -cne $first.AbsolutePath -or -not $seen.Add($uri.AbsoluteUri)) { throw 'Rejected unsafe continuation' }
        if ($Request) { $raw = & $Request $uri.AbsoluteUri } else { throw 'Live transport is unavailable: redirect and response validation are required' }
        try { $response = $raw | ConvertFrom-Json -ErrorAction Stop } catch { throw 'Invalid response' }
        $name = '{0}-{1}-{2}.json' -f $OperationId, $page, ([guid]::NewGuid().ToString('N'))
        $destination = Join-Path $ProtectedEvidenceDirectory $name
        [IO.File]::WriteAllText($destination, $raw, $utf8)
        $entry = @{ target_id=$TargetId; subject_id=$SubjectId; azure_scope=$AzureScope; source_operation=$OperationId; collected_at=[datetime]::UtcNow.ToString('o'); status='COLLECTED'; provenance=@{ collection_id=$ApprovedCollectionId; page=$page; raw_file=$name; sha256=(Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant(); reason=$null } }
        $entry | ConvertTo-Json -Depth 6 -Compress | Add-Content -LiteralPath (Join-Path $ProtectedEvidenceDirectory 'evidence-index.jsonl') -Encoding ascii
        if ($OperationId -ceq 'subscription_storage_accounts') {
            foreach ($row in @($response.value)) {
                if ($row.id -notmatch "(?i)^/subscriptions/$($Parameters.subscriptionId)/resourceGroups/([A-Za-z0-9_.()-]{1,90})/providers/Microsoft[.]Storage/storageAccounts/([a-z0-9]{3,24})$") { throw 'Storage inventory contains an invalid account projection' }
                $resourceGroup, $accountName = $Matches[1], $Matches[2]
                if ($row.name -cne $accountName -or $row.type -cne 'Microsoft.Storage/storageAccounts' -or $row.location -notmatch '^[A-Za-z0-9]{1,64}$') { throw 'Storage inventory contains an invalid account projection' }
                $accounts += [pscustomobject]@{ resource_group=$resourceGroup; account_name=$accountName; resource_id=$row.id; location=$row.location }
            }
        }
        $continuationProperty = $response.PSObject.Properties['nextLink']
        $continuation = if ($null -eq $continuationProperty) { $null } else { $continuationProperty.Value }
        if ($null -eq $continuation) {
            $continuationProperty = $response.PSObject.Properties['@odata.nextLink']
            $continuation = if ($null -eq $continuationProperty) { $null } else { $continuationProperty.Value }
        }
        if ($null -eq $continuation) { break }
        if ($OperationId -ceq 'subscription_storage_accounts') {
            $candidate = [uri]$continuation
            $query = [Web.HttpUtility]::ParseQueryString($candidate.Query)
            if ($candidate.Scheme -cne 'https' -or $candidate.Host -cne 'management.azure.com' -or $candidate.AbsolutePath -cne $first.AbsolutePath -or
                @($query.AllKeys).Count -ne 2 -or $null -eq $query['api-version'] -or $query['api-version'] -cne '2023-05-01' -or -not $query['$skiptoken']) { throw 'Rejected unsafe Storage continuation' }
        }
        $uri = [uri]$continuation
    }
    return $accounts
}

Invoke-ApprovedMetadata
