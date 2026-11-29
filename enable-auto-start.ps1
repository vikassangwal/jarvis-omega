<#>
.SYNOPSIS
    Enables auto-start for JARVIS OMEGA on Windows startup

.DESCRIPTION
    Configures JARVIS OMEGA to automatically start when you log into Windows,
    running minimized in the system tray like Iron Man's JARVIS.

.NOTES
    Run as Administrator for best results
#>

param()

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "   JARVIS OMEGA - Auto-Start Setup" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

# Check for Administrator
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host "`n⚠️  Warning: Not running as Administrator." -ForegroundColor Yellow
    Write-Host "   For best results, please run PowerShell as Administrator." -ForegroundColor Yellow
    Write-Host ""
}

# Find JARVIS executable
Write-Host "`n[1/4] Locating JARVIS OMEGA executable..." -ForegroundColor Yellow

$exePath = $null
$possiblePaths = @(
    "$env:LOCALAPPDATA\Programs\JARVIS OMEGA\JARVIS OMEGA.exe"
    "$env:USERPROFILE\AppData\Local\Programs\JARVIS OMEGA\JARVIS OMEGA.exe"
    "C:\Program Files\JARVIS OMEGA\JARVIS OMEGA.exe"
    "C:\Program Files (x86)\JARVIS OMEGA\JARVIS OMEGA.exe"
    (Get-Command "jarvis-omega.exe" -ErrorAction SilentlyContinue).Source
)

foreach ($path in $possiblePaths) {
    if ($path -and (Test-Path $path)) {
        $exePath = $path
        break
    }
}

if (-not $exePath) {
    Write-Host "`nCould not find JARVIS OMEGA executable automatically." -ForegroundColor Yellow
    $exePath = Read-Host "Enter full path to JARVIS OMEGA.exe"
    if (-not (Test-Path $exePath)) {
        Write-Host "❌ File not found: $exePath" -ForegroundColor Red
        exit 1
    }
}

Write-Host "`nFound: $exePath" -ForegroundColor Green

# Add to Windows Registry for auto-start
Write-Host "`n[2/4] Adding to Windows Registry (HKCU\Run)..." -ForegroundColor Yellow

try {
    $regPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
    Set-ItemProperty -Path $regPath -Name "JARVIS OMEGA" -Value "`"$exePath`" --minimized" -Force -ErrorAction Stop
    Write-Host "✅ Registry entry added successfully" -ForegroundColor Green
} catch {
    Write-Host "❌ Failed to write registry: $_" -ForegroundColor Red
    Write-Host "   Trying alternative method..." -ForegroundColor Yellow
    try {
        powershell -Command "Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'JARVIS OMEGA' -Value '`"$exePath`" --minimized'"
        Write-Host "✅ Registry entry added via PowerShell" -ForegroundColor Green
    } catch {
        Write-Host "❌ Failed to set registry: $_" -ForegroundColor Red
    }
}

# Create shortcut in Startup folder as backup
Write-Host "`n[3/4] Creating Startup folder shortcut..." -ForegroundColor Yellow

$startupFolder = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startupFolder "JARVIS OMEGA.lnk"

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $exePath
$shortcut.Arguments = "--minimized"
$shortcut.Description = "JARVIS OMEGA - Autonomous AI Assistant"
$shortcut.WorkingDirectory = (Split-Path $exePath -Parent)
$shortcut.Save()

Write-Host "✅ Startup shortcut created" -ForegroundColor Green

# Verify
Write-Host "`n[4/4] Verifying auto-start configuration..." -ForegroundColor Yellow

$verify = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "JARVIS OMEGA" -ErrorAction SilentlyContinue
if ($verify) {
    Write-Host "✅ Registry entry verified" -ForegroundColor Green
    Write-Host "   Value: $($verify.'JARVIS OMEGA')" -ForegroundColor Gray
} else {
    Write-Host "❌ Registry entry not found!" -ForegroundColor Red
}

if (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk") {
    Write-Host "✅ Startup shortcut verified" -ForegroundColor Green
} else {
    Write-Host "⚠️  Startup shortcut not found (registry method should still work)" -ForegroundColor Yellow
}

Write-Host "`n===========================================" -ForegroundColor Cyan
Write-Host "✅ AUTO-START CONFIGURATION COMPLETE!" -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "JARVIS OMEGA will now automatically start when you log into Windows." -ForegroundColor Cyan
Write-Host "It will start minimized in the system tray - just like Iron Man's JARVIS!" -ForegroundColor Cyan
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. Restart your computer to test auto-start" -ForegroundColor Gray
Write-Host "  2. JARVIS will start minimized in system tray" -ForegroundColor Gray
Write-Host "  3. Press Ctrl+Space to show/hide the window" -ForegroundColor Gray
Write-Host "  4. Say 'Hey Jarvis' or double-clap to activate voice" -ForegroundColor Gray
Write-Host ""
Write-Host "To DISABLE auto-start later, run: .\disable-auto-start.ps1" -ForegroundColor Yellow
Write-Host ""
Write-Host "Press any key to exit..." -ForegroundColor Cyan
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")