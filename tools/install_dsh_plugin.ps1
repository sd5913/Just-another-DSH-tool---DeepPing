<#
.SYNOPSIS
Install or remove the optional lolping-intents bundle for DeepSeek Harness.

.DESCRIPTION
DeepPing works without DeepSeek Harness; this script only manages the optional
plugin. It refuses to run when DSH is missing and explains why. Close DSH before
installing or removing the bundle: it is loaded at start-up.

.PARAMETER Uninstall
Remove the bundle from the desktop profile instead of installing it.

.PARAMETER Tarball
Path to lolping-intents-*.tgz (default: next to this script).

.PARAMETER Profile
DSH profile name (default: desktop).
#>
[CmdletBinding()]
param(
    [string]$Tarball = "",
    [string]$Profile = "desktop",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

function Find-DshCli {
    $cmd = Get-Command dsh -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $local = $env:LOCALAPPDATA
    if ($local) {
        foreach ($rel in @(
            "Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd",
            "Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.exe"
        )) {
            $candidate = Join-Path $local $rel
            if (Test-Path $candidate) { return $candidate }
        }
    }
    return $null
}

$dsh = Find-DshCli
if (-not $dsh) {
    Write-Host "DeepSeek Harness was not found on this machine." -ForegroundColor Yellow
    Write-Host "DeepPing works without it; the optional plugin only adds DSH follow-up."
    if ($Uninstall) {
        Write-Host "Nothing to uninstall."
        exit 0
    }
    Write-Host "Install DeepSeek Harness first, then run this script again."
    exit 2
}

$running = Get-Process -Name "DeepSeek Harness" -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "DeepSeek Harness is running. Quit it completely (tray menu included) and run again." -ForegroundColor Yellow
    exit 4
}

$homeDir = if ($env:DSH_HOME) { $env:DSH_HOME } else { Join-Path $env:USERPROFILE ".dsh" }
$profileDir = Join-Path $homeDir "profiles\$Profile"
$manifestPath = Join-Path $profileDir "package.json"
$backupDir = Join-Path $homeDir "backups\lolping-intents"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
if (Test-Path $manifestPath) {
    Copy-Item $manifestPath (Join-Path $backupDir "package.json.bak-$stamp") -Force
}

if ($Uninstall) {
    Write-Host "Removing lolping-intents from profile '$Profile' ..."
    & $dsh plugin --profile $Profile remove lolping-intents
    if ($LASTEXITCODE -ne 0) {
        Write-Host "The DSH remove command failed (exit $LASTEXITCODE)." -ForegroundColor Red
        Write-Host "Manual command: $dsh plugin --profile $Profile remove lolping-intents"
        exit 5
    }

    # The bundle list may keep a stale entry; drop it after pnpm removed the package.
    if (Test-Path $manifestPath) {
        try {
            $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
            if ($manifest.dsh -and $manifest.dsh.profile -and $manifest.dsh.profile.bundles) {
                $bundles = @($manifest.dsh.profile.bundles | Where-Object { $_ -ne "lolping-intents" })
                $manifest.dsh.profile.bundles = $bundles
                $manifest | ConvertTo-Json -Depth 12 | Set-Content $manifestPath -Encoding UTF8
            }
        } catch {
            Write-Host "Could not clean dsh.profile.bundles: $($_.Exception.Message)" -ForegroundColor Yellow
            Write-Host "Open $manifestPath and remove the 'lolping-intents' bundle entry manually."
        }
    }
    Write-Host "lolping-intents uninstalled." -ForegroundColor Green
    Write-Host "Start DeepSeek Harness again; DeepPing will keep working without the plugin."
    exit 0
}

if (-not $Tarball) {
    $Tarball = Join-Path $PSScriptRoot "lolping-intents-0.1.14.tgz"
}
if (-not (Test-Path $Tarball)) {
    Write-Host "Plugin tarball not found next to this script: $Tarball" -ForegroundColor Red
    Write-Host "Download it from the GitHub release page and keep it beside this script."
    exit 3
}

Write-Host "Installing lolping-intents from $Tarball"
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
}

Write-Host ""
Write-Host "Done. Start DeepSeek Harness again; the bundle loads on start-up." -ForegroundColor Green
Write-Host "Then ping Enemy Missing once: DeepPing should forward the capture to DSH."
exit 0
