<#
.SYNOPSIS
Install the optional lolping-intents bundle into the DeepSeek Harness desktop profile.

.DESCRIPTION
This script is only meaningful when DeepSeek Harness (DSH) is installed.
DeepPing itself runs without DSH; in that case the script prints an explanation
and exits with code 2 without touching anything.

Close DSH before running it: the plugin bundle is loaded at start-up, and an
in-place update is only picked up after a restart.
#>
[CmdletBinding()]
param(
    [string]$Tarball = "",
    [string]$Profile = "desktop"
)

$ErrorActionPreference = "Stop"
$script:exitCode = 0

function Find-DshCli {
    $candidates = @()
    $local = $env:LOCALAPPDATA
    if ($local) {
        $candidates += (Join-Path $local "Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd")
        $candidates += (Join-Path $local "Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.exe")
    }
    $cmd = Get-Command dsh -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

if (-not $Tarball) {
    $Tarball = Join-Path $PSScriptRoot "lolping-intents-0.1.4.tgz"
}
if (-not (Test-Path $Tarball)) {
    Write-Host "Plugin tarball not found next to this script: $Tarball" -ForegroundColor Red
    Write-Host "Download it from the GitHub release page and keep it beside this script."
    exit 3
}

$dsh = Find-DshCli
if (-not $dsh) {
    Write-Host "DeepSeek Harness was not found on this machine." -ForegroundColor Yellow
    Write-Host "DeepPing works without it; the optional plugin only adds DSH follow-up."
    Write-Host "Install DeepSeek Harness first, then run this script again."
    exit 2
}

$running = Get-Process -Name "DeepSeek Harness" -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "DeepSeek Harness is running. Quit it completely (tray menu included) and run again." -ForegroundColor Yellow
    exit 4
}

Write-Host "Installing lolping-intents from $Tarball"
Write-Host "Preparing a profile backup ..."
$homeDir = if ($env:DSH_HOME) { $env:DSH_HOME } else { Join-Path $env:USERPROFILE ".dsh" }
$profileDir = Join-Path $homeDir "profiles\$Profile"
$backupDir = Join-Path $homeDir "backups\lolping-intents"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
foreach ($name in @("package.json", "cordis.patch.yml")) {
    $src = Join-Path $profileDir $name
    if (Test-Path $src) {
        Copy-Item $src (Join-Path $backupDir "$name.bak-$stamp") -Force
    }
}

Write-Host "Running the DSH bundle installer ..."
& $dsh plugin --profile $Profile add $Tarball
if ($LASTEXITCODE -ne 0) {
    Write-Host "The installer failed (exit $LASTEXITCODE). Nothing else was changed." -ForegroundColor Red
    Write-Host "Manual command: $dsh plugin --profile $Profile add `"$Tarball`""
    exit 5
}

$installed = Join-Path $profileDir "node_modules\lolping-intents\package.json"
if (Test-Path $installed) {
    $manifest = Get-Content $installed -Raw | ConvertFrom-Json
    Write-Host "Installed version: $($manifest.version)" -ForegroundColor Green
} else {
    Write-Host "Install command finished but the bundle folder was not found." -ForegroundColor Yellow
    $script:exitCode = 6
}

Write-Host ""
Write-Host "Done. Start DeepSeek Harness again; the bundle loads on start-up." -ForegroundColor Green
Write-Host "Then ping Enemy Missing once: DeepPing should forward the capture to DSH."
exit $script:exitCode
