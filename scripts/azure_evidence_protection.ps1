param(
    [Parameter(Mandatory)][string]$Path,
    [switch]$Create
)
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().User
$allowed = @($identity.Value, 'S-1-5-18', 'S-1-5-32-544')
if ($Create) {
    if (Test-Path -LiteralPath $Path) { throw 'Evidence directory already exists' }
    $directory = New-Item -ItemType Directory -Path $Path
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetOwner($identity)
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in $allowed) {
        $principal = New-Object Security.Principal.SecurityIdentifier($sid)
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($principal, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $directory.FullName -AclObject $acl
    & cipher.exe /e $directory.FullName | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'EFS encryption failed' }
}
$item = Get-Item -LiteralPath $Path -Force
if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    -not ($item.Attributes -band [IO.FileAttributes]::Encrypted)) { throw 'Evidence directory must be an EFS-encrypted real directory' }
$acl = Get-Acl -LiteralPath $item.FullName
if (-not $acl.AreAccessRulesProtected) { throw 'Evidence directory ACL must not inherit permissions' }
$owner = (New-Object Security.Principal.NTAccount($acl.Owner)).Translate([Security.Principal.SecurityIdentifier]).Value
if ($owner -ne $identity.Value) { throw 'Evidence directory owner differs from collector user' }
foreach ($rule in $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) {
    if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin $allowed) { throw 'Evidence directory grants access to an unexpected principal' }
}
if (-not @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | Where-Object { $_.IdentityReference.Value -eq $identity.Value -and $_.AccessControlType -eq 'Allow' -and ($_.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -eq [Security.AccessControl.FileSystemRights]::FullControl }).Count) { throw 'Collector user does not have full access' }
