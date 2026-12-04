<#
.SYNOPSIS
Install or remove the optional lolping-intents bundle for DeepSeek Harness.

.DESCRIPTION
DeepPing works without DeepSeek Harness. This is a compatibility wrapper around
install_offline_plugin.ps1, which copies the bundle into the DSH profile without
running `dsh plugin add` or pnpm. That keeps an unrelated broken dependency in
the profile from blocking the plugin install.

Close DeepPing's DSH host (DeepSeek Harness) before running this script.

.PARAMETER Uninstall
Remove the bundle instead of installing it.

.PARAMETER Tarball
Path to lolping-intents-*.tgz (default: next to this script).

.PARAMETER Profile
DSH profile name (default: desktop; the first profile with package.json is used
when that profile does not exist).

.PARAMETER Force
Install even while DeepSeek Harness is running (not recommended).
#>
[CmdletBinding()]
param(
    [string]$Tarball = "",
    [string]$Profile = "desktop",
    [switch]$Uninstall,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$offline = Join-Path $PSScriptRoot "install_offline_plugin.ps1"
if (-not (Test-Path $offline)) {
    Write-Host "install_offline_plugin.ps1 is missing next to this script." -ForegroundColor Red
    exit 3
}

if (-not $Tarball) {
    $Tarball = Join-Path $PSScriptRoot "lolping-intents-0.1.15.tgz"
}
$bundle = Join-Path $PSScriptRoot "plugin"

$arguments = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", $offline,
    "-Profile", $Profile
)
if ($Uninstall) { $arguments += "-Uninstall" }
if ($Force) { $arguments += "-Force" }
if (Test-Path $bundle) { $arguments += @("-BundleDir", $bundle) }
if (Test-Path $Tarball) { $arguments += @("-Tarball", $Tarball) }

& powershell.exe @arguments
exit $LASTEXITCODE
