<#
.SYNOPSIS
Remove DeepPing's Windows integration and, optionally, its local data.

.DESCRIPTION
DeepPing is portable: there is no MSI/registry "Programs and Features" entry.
This script removes the per-user pieces that a folder delete would leave behind:

* stops a running DeepPing (lolping.exe) process;
* removes the "Start with Windows" Run entry;
* optionally deletes %APPDATA%\lolping-desktop (settings, ping history, captures).

Delete the application folder itself afterwards. The optional DSH plugin is
removed separately with: install_dsh_plugin.ps1 -Uninstall

.PARAMETER RemoveData
Also delete %APPDATA%\lolping-desktop without asking.

.PARAMETER Yes
Do not ask for confirmation when removing the data directory.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File uninstall_deepping.ps1
#>
[CmdletBinding()]
param(
    [switch]$RemoveData,
    [switch]$Yes
)

$ErrorActionPreference = "Stop"
$RunKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$RunValue = "lolping"
$DataDir = Join-Path $env:APPDATA "lolping-desktop"

Write-Host "DeepPing uninstall helper" -ForegroundColor Cyan

$processes = Get-Process -Name "lolping", "DeepPing" -ErrorAction SilentlyContinue
if ($processes) {
    Write-Host "Stopping DeepPing ..."
    $processes | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 400
} else {
    Write-Host "DeepPing is not running."
}

try {
    $entry = Get-ItemProperty -Path $RunKey -Name $RunValue -ErrorAction SilentlyContinue
    if ($entry) {
        Remove-ItemProperty -Path $RunKey -Name $RunValue -Force
        Write-Host "Removed the 'Start with Windows' entry." -ForegroundColor Green
    } else {
        Write-Host "No 'Start with Windows' entry was present."
    }
} catch {
    Write-Host "Could not update the startup registry key: $($_.Exception.Message)" -ForegroundColor Yellow
    Write-Host "Remove the 'lolping' entry manually via Settings > Apps > Startup."
}

if ($RemoveData) {
    $delete = $true
} elseif ($Yes) {
    $delete = $false
} else {
    $answer = Read-Host "Delete local settings, ping history and captures in `"$DataDir`"? [y/N]"
    $delete = $answer -match "^(y|yes)$"
}

if ($delete) {
    if (Test-Path $DataDir) {
        Remove-Item $DataDir -Recurse -Force
        Write-Host "Deleted $DataDir" -ForegroundColor Green
    } else {
        Write-Host "Nothing to delete at $DataDir"
    }
} elseif (Test-Path $DataDir) {
    Write-Host "Kept $DataDir (contains settings, ping history and captures)."
}

Write-Host ""
Write-Host "Remaining manual step:" -ForegroundColor Yellow
Write-Host "  Delete the DeepPing folder (the one containing lolping.exe)."
Write-Host "  A script cannot delete the folder it is running from."
Write-Host ""
Write-Host "Optional DSH plugin (separate): close DSH, then run" -ForegroundColor Yellow
Write-Host "  install_dsh_plugin.ps1 -Uninstall"
exit 0
