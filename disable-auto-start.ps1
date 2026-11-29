<#>
.SYNOPSIS
    Disables auto-start for JARVIS OMEGA on Windows startup

.DESCRIPTION
    Removes JARVIS OMEGA from Windows startup registry and startup folder

.NOTES
    Run as Administrator for best results
#>

param()

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "   JARVIS OMEGA - Disable Auto-Start" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

# Check for Administrator
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host "`n⚠️  Warning: Not running as Administrator." -ForegroundColor Yellow
    Write-Host "   For best results, please run PowerShell as Administrator." -ForegroundColor Yellow
    Write-Host ""
}

# Remove from Windows Registry
Write-Host "`n[1/3] Removing from Windows Registry..." -ForegroundColor Yellow

try {
    $regPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
    Remove-ItemProperty -Path $regPath -Name "JARVIS OMEGA" -ErrorAction Stop
    Write-Host "✅ Registry entry removed" -ForegroundColor Green
} catch {
    Write-Host "⚠️  Registry entry not found or already removed" -ForegroundColor Yellow
}

# Remove Startup folder shortcut
Write-Host "`n[2/3] Removing Startup folder shortcut..." -ForegroundColor Yellow

$shortcutPath = Join-Path [Environment]::GetFolderPath('Startup') "JARVIS OMEGA.lnk"

if (Test-Path $shortcutPath) {
    Remove-Item $shortcutPath -Force -ErrorAction SilentlyContinue
    Write-Host "✅ Startup shortcut removed" -ForegroundColor Green
} else {
    Write-Host "⚠️  Startup shortcut not found" -ForegroundColor Yellow
}

# Verify removal
Write-Host "`n[3/3] Verifying removal..." -ForegroundColor Yellow

$verify = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "JARVIS OMEGA" -ErrorAction SilentlyContinue
if (-not $verify) {
    Write-Host "✅ Registry entry removed" -ForegroundColor Green
} else {
    Write-Host "❌ Registry entry still exists!" -ForegroundColor Red
}

if (-not (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk")) {
    Write-Host "✅ Startup shortcut removed" -ForegroundColor Green
} else {
    Write-Host "❌ Startup shortcut still exists!" -ForegroundColor Red
}

Write-Host "`n===========================================" -ForegroundColor Cyan
Write-Host "✅ AUTO-START DISABLED SUCCESSFULLY!" -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "JARVIS OMEGA will no longer start automatically on Windows login." -ForegroundColor Cyan
Write-Host "To re-enable, run: .\enable-auto-start.ps1" -ForegroundColor Yellow
Write-Host ""
Write-Host "Press any key to exit..." -ForegroundColor Cyan
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")