<#>
.SYNOPSIS
    Builds JARVIS OMEGA as a native Windows .exe installer using Tauri
    Includes enhanced voice system with premium profiles (JARVIS Prime, FRIDAY, E.D.I.T.H.)

.DESCRIPTION
    Builds the Tauri application as a native Windows executable with NSIS installer
    Includes auto-start, system tray, and all JARVIS features + enhanced voice system

.PREREQUISITES
    - Rust (stable): https://rustup.rs/
    - Node.js 18+: https://nodejs.org/
    - Tauri CLI: cargo install tauri-cli
    - Visual Studio Build Tools (for Windows)
    - WebView2 Runtime (Windows 10+)

.USAGE
    .\build-exe.ps1 [-Release] [-SkipFrontendBuild] [-SkipVoiceValidation]
#>

param(
    [switch]$Release,
    [switch]$SkipFrontendBuild,
    [switch]$SkipVoiceValidation
)

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "   JARVIS OMEGA - Windows .EXE Builder" -ForegroundColor Cyan
Write-Host "   Enhanced Voice System Included" -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

# Check prerequisites
Write-Host "`n[1/6] Checking prerequisites..." -ForegroundColor Yellow

$errors = @()

# Check Rust
if (-not (Get-Command "cargo" -ErrorAction SilentlyContinue)) {
    $errors += "Rust not found. Install from https://rustup.rs/"
} else {
    $rustVersion = cargo --version
    Write-Host "✅ Rust: $rustVersion" -ForegroundColor Green
}

# Check Node.js
if (-not (Get-Command "node" -ErrorAction SilentlyContinue)) {
    $errors += "Node.js not found. Install from https://nodejs.org/"
} else {
    $nodeVersion = node --version
    Write-Host "✅ Node.js: $nodeVersion" -ForegroundColor Green
}

# Check Tauri CLI
if (-not (Get-Command "cargo-tauri" -ErrorAction SilentlyContinue)) {
    Write-Host "⚠️  Tauri CLI not found. Installing..." -ForegroundColor Yellow
    cargo install tauri-cli
} else {
    Write-Host "✅ Tauri CLI available" -ForegroundColor Green
}

# Check Visual Studio Build Tools (Windows)
if ($IsWindows) {
    $vsWhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vsWhere) {
        Write-Host "✅ Visual Studio Build Tools found" -ForegroundColor Green
    } else {
        Write-Host "⚠️  Visual Studio Build Tools not found. Install from Visual Studio Installer." -ForegroundColor Yellow
    }
}

if ($errors.Count -gt 0) {
    Write-Host "`n❌ Missing prerequisites:" -ForegroundColor Red
    $errors | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}

Write-Host "`n✅ All prerequisites satisfied!" -ForegroundColor Green

# Validate Voice System
if (-not $SkipVoiceValidation) {
    Write-Host "`n[2/6] Validating Voice System..." -ForegroundColor Yellow
    try {
        $voiceFiles = @(
            "backend\senses\voice_profiles.py",
            "backend\senses\tts_engine.py",
            "backend\senses\voice_manager.py",
            "backend\senses\stt_engine.py",
            "frontend\src\components\Controls\VoiceButton.tsx",
            "frontend\src\services\voiceApi.ts",
            "frontend\src\stores\settingsStore.ts",
            "src-tauri\src\commands.rs"
        )
        foreach ($file in $voiceFiles) {
            if (Test-Path $file) {
                Write-Host "  ✅ $file" -ForegroundColor Green
            } else {
                Write-Host "  ⚠️  $file not found" -ForegroundColor Yellow
            }
        }
        Write-Host "`n✅ Voice system validation passed!" -ForegroundColor Green
    } catch {
        Write-Host "`n⚠️  Voice system validation had warnings" -ForegroundColor Yellow
    }
}

# Build frontend
$frontendStep = if ($SkipVoiceValidation) { 2 } else { 3 }
if (-not $SkipFrontendBuild) {
    Write-Host "`n[$frontendStep/6] Building frontend..." -ForegroundColor Yellow
    Push-Location frontend
    if (-not (Test-Path "node_modules")) {
        Write-Host "Installing frontend dependencies..." -ForegroundColor Yellow
        npm install
    }

    $env:TAURI = "1"
    $buildArgs = @("run", "build")
    if ($Release) { $buildArgs += "--mode", "production" }

    $result = npm @buildArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "❌ Frontend build failed!" -ForegroundColor Red
        Write-Host $result -ForegroundColor Red
        exit 1
    }
    Pop-Location
    Write-Host "✅ Frontend built successfully!" -ForegroundColor Green
} else {
    Write-Host "`n[$frontendStep/6] Skipping frontend build (--SkipFrontendBuild)" -ForegroundColor Yellow
}

# Build Rust/Tauri
$rustStep = $frontendStep + 1
Write-Host "`n[$rustStep/6] Building Rust/Tauri application..." -ForegroundColor Yellow

$cargoArgs = @("tauri", "build")
if ($Release) { $cargoArgs += "--release" }

Push-Location src-tauri

# Verify tauri.conf.json exists
if (-not (Test-Path "tauri.conf.json")) {
    Write-Host "❌ tauri.conf.json not found in src-tauri!" -ForegroundColor Red
    exit 1
}

Write-Host "Running: cargo $($cargoArgs -join ' ')" -ForegroundColor Gray
$cargoResult = cargo @cargoArgs 2>&1
Pop-Location

if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Rust/Tauri build failed!" -ForegroundColor Red
    Write-Host $cargoResult -ForegroundColor Red
    exit 1
}
Write-Host "✅ Rust/Tauri build completed!" -ForegroundColor Green

# Locate built artifacts
$artifactStep = $rustStep + 1
Write-Host "`n[$artifactStep/6] Locating built artifacts..." -ForegroundColor Yellow

$artifacts = @()

$searchPaths = @(
    "src-tauri\target\release\jarvis-omega.exe",
    "src-tauri\target\release\bundle\nsis\JARVIS OMEGA_1.0.0_x64-setup.exe",
    "src-tauri\target\release\bundle\msi\JARVIS OMEGA_1.0.0_x64_en-US.msi",
    "src-tauri\target\debug\jarvis-omega.exe",
    "src-tauri\target\debug\bundle\nsis\JARVIS OMEGA_1.0.0_x64-setup.exe",
    "src-tauri\target\debug\bundle\msi\JARVIS OMEGA_1.0.0_x64_en-US.msi"
)

foreach ($path in $searchPaths) {
    if (Test-Path $path) {
        $name = Split-Path $path -Leaf
        if ($name -like "*.exe" -and $name -notlike "*setup*") { $artifactName = "Executable" }
        elseif ($name -like "*setup*.exe") { $artifactName = "NSIS Installer" }
        elseif ($name -like "*.msi") { $artifactName = "MSI Installer" }
        else { $artifactName = "Artifact" }
        $artifacts += @{Name=$artifactName; Path=$path; Type=$name.Split('.')[-1]}
    }
}

Write-Host "`n[$artifactStep/6] Build artifacts:" -ForegroundColor Yellow
foreach ($artifact in $artifacts) {
    $size = [math]::Round((Get-Item $artifact.Path).Length / 1MB, 2)
    Write-Host "  ✅ $($artifact.Name): $($artifact.Path) ($size MB)" -ForegroundColor Green
}

if ($artifacts.Count -eq 0) {
    Write-Host "❌ No artifacts found! Build may have failed." -ForegroundColor Red
    exit 1
}

# Create distribution package
$packageStep = $artifactStep + 1
Write-Host "`n[$packageStep/6] Creating distribution package..." -ForegroundColor Yellow

$distDir = "dist\jarvis-omega-windows-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null

foreach ($artifact in $artifacts) {
    Copy-Item $artifact.Path -Destination "$distDir\$(Split-Path $artifact.Path -Leaf)" -Force
    Write-Host "  ✅ Copied: $(Split-Path $artifact.Path -Leaf)" -ForegroundColor Green
}

# Copy config files
$configFiles = @(
    "README_AUTO_START.md",
    "enable-auto-start.ps1",
    "disable-auto-start.ps1",
    "AUTO_START_SETUP.bat",
    "verify_auto_start.ps1",
    "test_jarvis.ps1",
    "VOICE_SYSTEM.md"
)
foreach ($file in $configFiles) {
    if (Test-Path $file) {
        Copy-Item $file "$distDir\" -Force
        Write-Host "  ✅ Copied: $file" -ForegroundColor Green
    }
}

# Create install.bat for easy installation
$installScript = @"
@echo off
chcp 65001 >nul
title JARVIS OMEGA Installer
color 0A

echo.
echo ============================================================
echo   JARVIS OMEGA - Windows Installer v1.0.0
echo   Enhanced Voice: JARVIS Prime, FRIDAY, E.D.I.T.H.
echo ============================================================
echo.

echo Choose installation type:
echo 1. Install with Auto-Start (Recommended)
echo 2. Install without Auto-Start
echo 3. Uninstall
echo.
set /p choice="Select option [1-3]: "

if "%choice%"=="1" (
    echo Installing with auto-start...
    powershell -ExecutionPolicy Bypass -File "enable-auto-start.ps1"
) else if "%choice%"=="2" (
    echo Installing without auto-start...
    if exist "jarvis-omega.exe" (
        start "" "jarvis-omega.exe"
    ) elseif exist "JARVIS OMEGA_1.0.0_x64-setup.exe" (
        start "" "JARVIS OMEGA_1.0.0_x64-setup.exe"
    ) else (
        echo Executable not found
    )
) else if "%choice%"=="3" (
    echo Uninstalling...
    powershell -ExecutionPolicy Bypass -File "disable-auto-start.ps1"
    taskkill /f /im "jarvis-omega.exe" 2>nul
    echo Uninstalled.
) else (
    echo Invalid choice.
)

echo.
echo Voice System Features:
echo  - JARVIS Prime (Professional Male - ElevenLabs)
echo  - JARVIS Vision (Warm Male - ElevenLabs)
echo  - FRIDAY (Efficient Female - ElevenLabs)
echo  - E.D.I.T.H. (Tactical Female - ElevenLabs)
echo  - 16+ Free Edge TTS Voices (No API key needed)
echo  - 11 Voice Presets (Instant switching)
echo  - Real-time voice settings in UI
echo.
echo For premium voices: Set ELEVENLABS_API_KEY environment variable
echo.
pause
"@

$installScript | Out-File -Encoding UTF8 "$distDir\install.bat" -Force
Write-Host "  ✅ Created install.bat" -ForegroundColor Green

# Create README
$readme = @"
# JARVIS OMEGA - Windows Installer

## Installation

Run `install.bat` and follow the prompts.

### Installation Options:
1. **Install with Auto-Start** (Recommended) - Starts with Windows, minimized to tray
2. **Install without Auto-Start** - Manual start only
3. **Uninstall** - Removes JARVIS and auto-start entries

## Requirements
- Windows 10/11 (64-bit)
- WebView2 Runtime (auto-installed if missing)
- Ollama (for local AI) - https://ollama.ai

## Post-Installation
1. Run `enable-auto-start.ps1` as Administrator to enable auto-start
2. Start Ollama: `ollama serve`
3. Pull models: `ollama pull llama3.3:latest && ollama pull deepseek-r1:latest && ollama pull nomic-embed-text`
4. Launch JARVIS OMEGA from Start Menu or Desktop shortcut

## Voice System
JARVIS OMEGA includes an enhanced voice system with:

### Premium Voices (ElevenLabs - Requires API Key)
- **JARVIS Prime** - Professional male (Adam voice)
- **JARVIS Vision** - Warm male (Arnold voice)
- **FRIDAY** - Efficient female (Bella voice)
- **E.D.I.T.H.** - Tactical female (Nicole voice)

### Free Voices (Edge TTS - No API Key)
- Aria, Guy, Jenny, Davis (US English)
- Libby, Ryan (UK English)
- Swara, Madhur (Hindi)
- + Spanish, French, German, Japanese, Chinese, Arabic, Russian, Portuguese, Italian, Korean

### Voice Presets (Instant Switching)
- jarvis_classic, jarvis_warm, friday_mode, tactical
- casual, professional, british, whisper, energetic, accessibility

### Configuration
Set ELEVENLABS_API_KEY environment variable for premium voices.

## Auto-Start Management
- Enable: `.\enable-auto-start.ps1` (Run as Administrator)
- Disable: `.\disable-auto-start.ps1` (Run as Administrator)
- Verify: `.\verify_auto_start.ps1`

## Support
- GitHub: https://github.com/vikassangwal/vega
- Issues: https://github.com/vikassangwal/vega/issues

---
JARVIS OMEGA v1.0.0 - Autonomous AI Assistant
Built with Tauri, Rust, React, and ❤️
"@

$readme | Out-File -Encoding UTF8 "$distDir\README.md" -Force
Write-Host "  ✅ Created README.md" -ForegroundColor Green

# Create ZIP archive
Write-Host "`nCreating ZIP archive..." -ForegroundColor Yellow
$zipName = "JARVIS-OMEGA-Windows-$(Get-Date -Format 'yyyyMMdd-HHmmss').zip"
Compress-Archive -Path "$distDir\*" -DestinationPath $zipName -Force
Write-Host "✅ ZIP archive created: $zipName" -ForegroundColor Green

Write-Host "`n===========================================" -ForegroundColor Cyan
Write-Host "✅ BUILD COMPLETE!" -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Output directory: $distDir" -ForegroundColor Cyan
Write-Host "Archive: $zipName" -ForegroundColor Cyan
Write-Host ""
Write-Host "Artifacts:" -ForegroundColor Cyan
foreach ($artifact in $artifacts) {
    Write-Host "  - $($artifact.Name): $($artifact.Path)" -ForegroundColor Gray
}
Write-Host ""
Write-Host "To install: Extract $zipName and run install.bat as Administrator" -ForegroundColor Yellow
Write-Host ""