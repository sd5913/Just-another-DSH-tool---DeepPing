<#
.SYNOPSIS
Install or remove the lolping-intents bundle without pnpm or the dsh CLI.

.DESCRIPTION
The normal `dsh plugin add <tarball>` route runs a full profile resolve. If any
unrelated profile dependency is unavailable (for example a 404 from a private
registry), that command aborts before it installs this bundle. This script
installs the bundle directly into the profile's node_modules, records the
tarball path in package.json, and adds the bundle entry. It needs no network and
no DSH installation path. Close DeepSeek Harness first.

.PARAMETER BundleDir
Unpacked bundle directory (contains index.js and cordis.patch.yml).

.PARAMETER Tarball
Optional plugin tarball; used to unpack BundleDir when needed and cached for the
profile's file: dependency.

.PARAMETER Profile
DSH profile name; defaults to desktop. If that profile does not exist, the first
profile with a package.json is used.

.PARAMETER Uninstall
Remove the bundle from the profile instead of installing it.

.PARAMETER Force
Install even while DeepSeek Harness is running (not recommended).
#>
[CmdletBinding()]
param(
    [string]$BundleDir = "",
    [string]$Tarball = "",
    [string]$Profile = "desktop",
    [switch]$Uninstall,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

function Get-DshHome {
    if ($env:DSH_HOME) { return $env:DSH_HOME }
    return Join-Path $env:USERPROFILE ".dsh"
}

function Find-ProfileDir([string]$Root, [string]$Name) {
    $profiles = Join-Path $Root "profiles"
    $candidate = Join-Path $profiles $Name
    if (Test-Path (Join-Path $candidate "package.json")) { return $candidate }
    if (Test-Path $profiles) {
        foreach ($dir in Get-ChildItem $profiles -Directory) {
            if (Test-Path (Join-Path $dir.FullName "package.json")) { return $dir.FullName }
        }
    }
    return $null
}

function Write-Manifest([string]$Path, $Manifest) {
    $json = $Manifest | ConvertTo-Json -Depth 20
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $json + "`r`n", $utf8)
}

$dshHome = Get-DshHome
$profileDir = Find-ProfileDir $dshHome $Profile
if (-not $profileDir) {
    Write-Host "No DSH profile with package.json found under $dshHome." -ForegroundColor Yellow
    Write-Host "Install/start DeepSeek Harness once, then run this script again."
    exit 2
}

if (-not $Force) {
    $running = Get-Process -Name "DeepSeek Harness" -ErrorAction SilentlyContinue
    if ($running) {
        Write-Host "DeepSeek Harness is running. Quit it completely and run again." -ForegroundColor Yellow
        Write-Host "The plugin files must not be replaced while DSH has them loaded."
        exit 4
    }
}

$manifestPath = Join-Path $profileDir "package.json"
$backupDir = Join-Path $dshHome "backups\lolping-intents"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
Copy-Item $manifestPath (Join-Path $backupDir "package.json.bak-$stamp") -Force

if ($Uninstall) {
    $target = Join-Path $profileDir "node_modules\lolping-intents"
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
    $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
    if ($manifest.dependencies -and $manifest.dependencies.PSObject.Properties["lolping-intents"]) {
        $manifest.dependencies.PSObject.Properties.Remove("lolping-intents")
    }
    if ($manifest.dsh -and $manifest.dsh.profile -and $manifest.dsh.profile.bundles) {
        $manifest.dsh.profile.bundles = @(
            $manifest.dsh.profile.bundles | Where-Object { $_ -ne "lolping-intents" }
        )
    }
    Write-Manifest $manifestPath $manifest
    Write-Host "lolping-intents removed from $profileDir." -ForegroundColor Green
    exit 0
}

if (-not $BundleDir) {
    $BundleDir = Join-Path $PSScriptRoot "plugin"
}
$tempDir = $null
try {
    if (-not (Test-Path (Join-Path $BundleDir "index.js")) -and $Tarball) {
        $tempDir = Join-Path $env:TEMP ("lolping-intents-" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $tempDir | Out-Null
        & tar.exe -xzf $Tarball -C $tempDir
        if ($LASTEXITCODE -ne 0) { throw "could not unpack $Tarball" }
        $BundleDir = Join-Path $tempDir "package"
    }
    if (-not (Test-Path (Join-Path $BundleDir "index.js"))) {
        Write-Host "Bundle files not found: $BundleDir" -ForegroundColor Red
        exit 3
    }

    $target = Join-Path $profileDir "node_modules\lolping-intents"
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
    New-Item -ItemType Directory -Path $target -Force | Out-Null
    Copy-Item (Join-Path $BundleDir "*") $target -Recurse -Force

    $cacheDir = Join-Path $dshHome "plugin-packages"
    New-Item -ItemType Directory -Path $cacheDir -Force | Out-Null
    $cacheTarball = $null
    if ($Tarball -and (Test-Path $Tarball)) {
        $cacheTarball = Join-Path $cacheDir (Split-Path $Tarball -Leaf)
        if ([IO.Path]::GetFullPath($Tarball) -ne [IO.Path]::GetFullPath($cacheTarball)) {
            Copy-Item $Tarball $cacheTarball -Force
        }
    } elseif (Test-Path (Join-Path $PSScriptRoot "lolping-intents-0.1.14.tgz")) {
        $source = Join-Path $PSScriptRoot "lolping-intents-0.1.14.tgz"
        $cacheTarball = Join-Path $cacheDir (Split-Path $source -Leaf)
        if ([IO.Path]::GetFullPath($source) -ne [IO.Path]::GetFullPath($cacheTarball)) {
            Copy-Item $source $cacheTarball -Force
        }
    }

    $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
    if (-not $manifest.dependencies) {
        $manifest | Add-Member -MemberType NoteProperty -Name dependencies -Value ([pscustomobject]@{})
    }
    if ($cacheTarball) {
        $manifest.dependencies | Add-Member -MemberType NoteProperty -Name "lolping-intents" -Value ("file:" + ($cacheTarball -replace "\\", "/")) -Force
    } elseif (-not $manifest.dependencies.PSObject.Properties["lolping-intents"]) {
        $manifest.dependencies | Add-Member -MemberType NoteProperty -Name "lolping-intents" -Value "file:plugin-packages/lolping-intents.tgz" -Force
    }
    if (-not $manifest.dsh) {
        $manifest | Add-Member -MemberType NoteProperty -Name dsh -Value ([pscustomobject]@{})
    }
    if (-not $manifest.dsh.profile) {
        $manifest.dsh | Add-Member -MemberType NoteProperty -Name profile -Value ([pscustomobject]@{})
    }
    if (-not $manifest.dsh.profile.bundles) {
        $manifest.dsh.profile | Add-Member -MemberType NoteProperty -Name bundles -Value @()
    }
    $bundles = @($manifest.dsh.profile.bundles)
    if ($bundles -notcontains "lolping-intents") { $bundles += "lolping-intents" }
    $manifest.dsh.profile.bundles = $bundles
    Write-Manifest $manifestPath $manifest

    Write-Host "Installed lolping-intents into $profileDir" -ForegroundColor Green
    Write-Host "Profile dependency: $($manifest.dependencies.'lolping-intents')"
    Write-Host "Start DeepSeek Harness again so the bundle loads." -ForegroundColor Green
    exit 0
} finally {
    if ($tempDir -and (Test-Path $tempDir)) { Remove-Item $tempDir -Recurse -Force -ErrorAction SilentlyContinue }
}
