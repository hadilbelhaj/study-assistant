# Run interactively on Windows. Never pass the app password as an argument.
[CmdletBinding()]
param([switch]$Rotate, [switch]$Activate)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$template = Join-Path $root 'docker-compose.smtp.yml'
$override = Join-Path $root 'docker-compose.override.yml'
if (-not $env:LOCALAPPDATA -or -not [IO.Path]::IsPathRooted($env:LOCALAPPDATA)) {
    throw 'Use a Windows account with a local application data directory.'
}
$directory = Join-Path $env:LOCALAPPDATA 'RagStudyAssistant\smtp'
$file = Join-Path $directory 'gmail.json'
if (Test-Path -LiteralPath $override) {
    if ((Get-FileHash -LiteralPath $override).Hash -ne (Get-FileHash -LiteralPath $template).Hash) {
        throw 'Existing Docker Compose override differs. Nothing was changed.'
    }
}
if ((Test-Path -LiteralPath $file) -and -not $Rotate) {
    throw 'Gmail credentials already exist. Use -Rotate only to replace them.'
}

# Restrict the dedicated directory before writing any credentials.
foreach ($path in @((Split-Path -Parent $directory), $directory, $file)) {
    if ((Test-Path -LiteralPath $path) -and
        ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Refusing to store credentials through a link or junction.'
    }
}
$folder = [IO.Directory]::CreateDirectory($directory)
$user = [Security.Principal.WindowsIdentity]::GetCurrent().User
$acl = [Security.AccessControl.DirectorySecurity]::new()
$acl.SetAccessRuleProtection($true, $false)
$acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
    $user, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow'
))
if ($PSVersionTable.PSVersion.Major -ge 6) {
    [IO.FileSystemAclExtensions]::SetAccessControl($folder, $acl)
} else {
    $folder.SetAccessControl($acl)
}
$actual = Get-Acl -LiteralPath $directory
$rules = $actual.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
if (-not $actual.AreAccessRulesProtected -or $rules.Count -ne 1 -or
    $rules[0].IdentityReference.Value -ne $user.Value) {
    throw 'Could not restrict the credentials directory to this Windows account.'
}
if (Test-Path -LiteralPath $file) {
    $fileAcl = Get-Acl -LiteralPath $file
    $fileRules = $fileAcl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
    if ($fileRules.Count -ne 1 -or $fileRules[0].IdentityReference.Value -ne $user.Value) {
        throw 'Check existing credential file permissions before replacing the app password.'
    }
}

$sender = (Read-Host 'Gmail sender address').Trim()
if ($sender -notmatch '^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$') {
    throw 'Enter a single email address.'
}
$temp = $null
$secret = Read-Host 'Gmail app password (hidden)' -AsSecureString
try {
    $password = [PSCredential]::new($sender, $secret).GetNetworkCredential().Password -replace '\s', ''
    if ($password -cnotmatch '^[a-zA-Z0-9]{16}$') {
        throw 'Expected a 16-character Google app password. No credentials were saved.'
    }
    $json = @{ username = $sender; password = $password } | ConvertTo-Json -Compress
    $temp = Join-Path $directory ([IO.Path]::GetRandomFileName())
    [IO.File]::WriteAllText($temp, $json, [Text.UTF8Encoding]::new($false))
    if ($Rotate -and (Test-Path -LiteralPath $file)) {
        # PowerShell converts $null to an empty string for .NET string parameters.
        [IO.File]::Replace($temp, $file, [System.Management.Automation.Language.NullString]::Value)
    } else {
        [IO.File]::Move($temp, $file)
    }
} finally {
    $secret.Dispose()
    $password = $json = $null
    if ($temp -and (Test-Path -LiteralPath $temp)) { Remove-Item -LiteralPath $temp }
}

if (-not (Test-Path -LiteralPath $override)) {
    [IO.File]::Copy($template, $override)
}
Write-Host 'Gmail credentials saved locally.'
if ($Activate) {
    Push-Location -LiteralPath $root
    try {
        docker compose config --quiet
        if ($LASTEXITCODE -ne 0) { throw 'Compose validation failed.' }
        docker compose up -d --no-build --no-deps --pull never --force-recreate --wait --wait-timeout 180 api
        if ($LASTEXITCODE -ne 0) { throw 'Could not recreate the API. Check Docker Desktop.' }
        # Verify the mount without reading, printing or transmitting credentials.
        @'
import os
from pathlib import Path

path = Path("/run/secrets/gmail_smtp")
mounted_ro = any(
    fields[4] == str(path) and "ro" in fields[5].split(",")
    for fields in map(str.split, Path("/proc/self/mountinfo").read_text().splitlines())
)
if not (mounted_ro and os.getenv("SMTP_CREDENTIALS_FILE") == str(path)
        and path.is_file() and path.stat().st_size and os.access(path, os.R_OK)):
    raise SystemExit("Missing or unreadable read-only SMTP mount.")
print("SMTP secret mounted read-only. Gmail delivery has not been tested.")
'@ | docker compose exec -T api python -B -
        if ($LASTEXITCODE -ne 0) { throw 'Credential mount check failed.' }
    } finally {
        Pop-Location
    }
} else {
    Write-Host 'Recreate the API to mount the credentials.'
}
