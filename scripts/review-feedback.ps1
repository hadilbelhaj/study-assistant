# Generate a private snapshot outside the repository and open it in the default browser.
[CmdletBinding()]
param([switch]$NoOpen)

$ErrorActionPreference = 'Stop'
if (-not $env:LOCALAPPDATA) { throw 'Windows LocalAppData is required.' }

Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $report = docker compose exec -T api python -B -m rag_study_assistant.feedback --html
    if ($LASTEXITCODE -ne 0 -or $report[0] -ne '<!doctype html>') {
        throw 'Could not generate feedback. Check the API container and database.'
    }
} finally {
    Pop-Location
}

$directory = Join-Path $env:LOCALAPPDATA 'RagStudyAssistant'
[void][IO.Directory]::CreateDirectory($directory)
$file = Join-Path $directory 'feedback.html'
foreach ($item in @($directory, $file)) {
    if ((Test-Path -LiteralPath $item) -and
        ((Get-Item -LiteralPath $item -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Refusing to write through a link or junction.'
    }
}
[IO.File]::WriteAllLines($file, [string[]]$report, [Text.UTF8Encoding]::new($false))
Write-Host "Private feedback snapshot saved to $file"
Write-Host 'Delete it after review. It can contain sensitive questions and comments.'
if (-not $NoOpen) { Start-Process -FilePath $file }
