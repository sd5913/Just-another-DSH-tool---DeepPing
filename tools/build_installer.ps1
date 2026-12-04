<#
.SYNOPSIS
Build the single-file DeepPing installer from the release zip and plugin tarball.

.DESCRIPTION
Stages the unpacked application (using tar.exe so files get a normal integrity
level, not the Low label produced by some sandboxed unzip paths), embeds the
optional DSH plugin tarball, and compiles DeepPing-Setup-<version>.exe with Inno
Setup. The resulting installer is per-user and needs no administrator rights.

.PARAMETER Version
DeepPing version to package; defaults to 0.5.11.

.PARAMETER PluginVersion
DSH plugin version to embed; defaults to 0.1.14.

.PARAMETER Clean
Remove the staging directory before building.
#>
[CmdletBinding()]
param(
    [string]$Version = "0.5.15",
    [string]$PluginVersion = "0.1.14",
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$release = Join-Path $repo "release"
$stage = Join-Path $repo "build\installer\stage"
$zip = Join-Path $release "DeepPing-$Version-win64.zip"
$tarball = Join-Path $release "lolping-intents-$PluginVersion.tgz"
$setup = Join-Path $release "DeepPing-Setup-$Version.exe"

if (-not (Test-Path $zip)) { throw "missing release zip: $zip" }
if (-not (Test-Path $tarball)) { throw "missing plugin tarball: $tarball" }

$isccPath = $null
$isccCommand = Get-Command iscc.exe -ErrorAction SilentlyContinue
if ($isccCommand) { $isccPath = $isccCommand.Source }
if (-not $isccPath) {
    foreach ($candidate in @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )) {
        if (Test-Path $candidate) { $isccPath = $candidate; break }
    }
}
if (-not $isccPath) { throw "Inno Setup 6 compiler (ISCC.exe) was not found." }

if ($Clean -and (Test-Path $stage)) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null

# Extract with tar.exe instead of Expand-Archive: System32's tar creates files
# with the normal integrity level, which is required for the packaged app to
# write %APPDATA% when it runs from a sandboxed build shell.
& tar.exe -xf $zip -C $stage
if ($LASTEXITCODE -ne 0) { throw "tar.exe failed to extract $zip" }

Copy-Item $tarball (Join-Path $stage "lolping-intents-$PluginVersion.tgz") -Force
Copy-Item (Join-Path $repo "tools\install_dsh_plugin.ps1") (Join-Path $stage "install_dsh_plugin.ps1") -Force
Copy-Item (Join-Path $repo "tools\install_offline_plugin.ps1") (Join-Path $stage "install_offline_plugin.ps1") -Force

# Stage the unpacked bundle too: the installer copies these files straight into
# the DSH profile, without invoking pnpm (a broken unrelated profile dependency
# must not be able to block this plugin).
$pluginStage = Join-Path $stage "plugin"
if (Test-Path $pluginStage) { Remove-Item $pluginStage -Recurse -Force }
$pluginTemp = Join-Path $stage "plugin-unpack"
New-Item -ItemType Directory -Path $pluginTemp -Force | Out-Null
& tar.exe -xzf $tarball -C $pluginTemp
if ($LASTEXITCODE -ne 0) { throw "tar.exe failed to extract $tarball" }
Move-Item (Join-Path $pluginTemp "package") $pluginStage
Remove-Item $pluginTemp -Recurse -Force

$exe = Join-Path $stage "DeepPing\DeepPing.exe"
if (-not (Test-Path $exe)) { throw "staged app is missing DeepPing.exe" }

$arguments = @(
    "/DMyAppVersion=$Version",
    "/DMyPluginVersion=$PluginVersion",
    (Join-Path $repo "tools\installer\DeepPing.iss")
)
& $isccPath @arguments
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }
if (-not (Test-Path $setup)) { throw "installer was not produced: $setup" }

$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLowerInvariant()
$size = (Get-Item $setup).Length
Write-Host ""
Write-Host "installer: $setup"
Write-Host "size     : $([math]::Round($size / 1MB, 1)) MB"
Write-Host "sha256   : $hash"
