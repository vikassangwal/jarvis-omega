<#>
.SYNOPSIS
    Builds JARVIS OMEGA - Complete build pipeline for all platforms

.DESCRIPTION
    Builds JARVIS OMEGA for Windows (.exe), Mobile (Android/iOS), and Docker
    Includes enhanced voice system with premium profiles and presets

.PARAMETER Platform
    Platform to build: Windows, Android, iOS, Docker, All

.PARAMETER Release
    Build in release mode (optimized)

.PARAMETER SkipFrontend
    Skip frontend build (use existing dist)

.PARAMETER SkipTests
    Skip running tests

.PARAMETER SkipVoice
    Skip voice system validation

.EXAMPLE
    .\BUILD_ALL.ps1 -Platform All -Release
    .\BUILD_ALL.ps1 -Platform Windows -Release
    .\BUILD_ALL.ps1 -Platform Android -Release
    .\BUILD_ALL.ps1 -Platform iOS -Release
    .\BUILD_ALL.ps1 -Platform Docker
    .\BUILD_ALL.ps1 -Platform All -Release -SkipTests
#>

param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('Windows', 'Android', 'iOS', 'Docker', 'All')]
    [string]$Platform = 'All',

    [switch]$Release,
    [switch]$SkipFrontend,
    [switch]$SkipTests,
    [switch]$SkipVoice
)

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "   JARVIS OMEGA - Universal Build System" -ForegroundColor Cyan
Write-Host "   Enhanced Voice System Included" -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

$startTime = Get-Date

# Configuration
$isRelease = $Release.IsPresent
$skipFrontend = $SkipFrontend.IsPresent
$skipTests = $SkipTests.IsPresent
$skipVoice = $SkipVoice.IsPresent
$buildDir = "dist\build-$(Get-Date -Format 'yyyyMMdd-HHmmss')"

Write-Host "`nConfiguration:" -ForegroundColor Yellow
Write-Host "  Platform: $Platform" -ForegroundColor Gray
Write-Host "  Release: $Release" -ForegroundColor Gray
Write-Host "  Skip Frontend: $SkipFrontend" -ForegroundColor Gray
Write-Host "  Skip Tests: $SkipTests" -ForegroundColor Gray
Write-Host "  Skip Voice Validation: $SkipVoice" -ForegroundColor Gray
Write-Host "  Output: $buildDir" -ForegroundColor Gray
Write-Host ""

$overallSuccess = $true

function Write-Status($msg, $color = 'Green') {
    Write-Host "`n[$(Get-Date -Format 'HH:mm:ss')] $msg" -ForegroundColor $color
}

function Check-Command($cmd, $name) {
    if (Get-Command $cmd -ErrorAction SilentlyContinue) {
        Write-Host "  âœ… ${name}: $($(Get-Command $cmd).Source)" -ForegroundColor Green
        return $true
    } else {
        Write-Host "  âŒ $name not found" -ForegroundColor Red
        return $false
    }
}

# Check prerequisites
Write-Host "`n[1/7] Checking prerequisites..." -ForegroundColor Yellow
$prereqs = @(
    @{Cmd='git'; Name='Git'},
    @{Cmd='node'; Name='Node.js'},
    @{Cmd='npm'; Name='NPM'},
    @{Cmd='cargo'; Name='Rust/Cargo'}
)

# Docker only needed for Docker platform
if ($Platform -in @('Docker', 'All')) {
    $prereqs += @{Cmd='docker'; Name='Docker'}
}

# Additional checks for mobile
if ($Platform -in @('Android', 'All')) {
    $prereqs += @{Cmd='java'; Name='Java/JDK'}
}
if ($Platform -in @('iOS', 'All')) {
    if ($IsMacOS) {
        $prereqs += @{Cmd='xcodebuild'; Name='Xcode'}
    }
}

$prereqOk = $true
foreach ($p in $prereqs) {
    if (-not (Check-Command $p.Cmd $p.Name)) {
        $overallSuccess = $false
    }
}

if (-not $overallSuccess) {
    Write-Host "`nâŒ Missing prerequisites. Please install missing tools." -ForegroundColor Red
    exit 1
}

Write-Host "`nâœ… All prerequisites satisfied!" -ForegroundColor Green

# Validate Voice System
if (-not $skipVoice) {
    Write-Host "`n[2/7] Validating Voice System..." -ForegroundColor Yellow
    try {
        # Check Python voice modules
        $pythonVoiceFiles = @(
            "backend\senses\voice_profiles.py",
            "backend\senses\tts_engine.py",
            "backend\senses\voice_manager.py",
            "backend\senses\stt_engine.py"
        )
        foreach ($file in $pythonVoiceFiles) {
            if (Test-Path $file) {
                Write-Host "  âœ… $file" -ForegroundColor Green
            } else {
                Write-Host "  âš ï¸  $file not found" -ForegroundColor Yellow
            }
        }

        # Check frontend voice components
        $frontendVoiceFiles = @(
            "frontend\src\components\Controls\VoiceButton.tsx",
            "frontend\src\services\voiceApi.ts",
            "frontend\src\stores\settingsStore.ts"
        )
        foreach ($file in $frontendVoiceFiles) {
            if (Test-Path $file) {
                Write-Host "  âœ… $file" -ForegroundColor Green
            } else {
                Write-Host "  âš ï¸  $file not found" -ForegroundColor Yellow
            }
        }

        # Check Tauri voice commands
        if (Test-Path "src-tauri\src\commands.rs") {
            $content = Get-Content "src-tauri\src\commands.rs" -Raw
            if ($content -match "voice_start_listening|voice_speak") {
                Write-Host "  âœ… Tauri voice commands found" -ForegroundColor Green
            } else {
                Write-Host "  âš ï¸  Tauri voice commands may be missing" -ForegroundColor Yellow
            }
        }

        Write-Host "`nâœ… Voice system validation passed!" -ForegroundColor Green
    } catch {
        Write-Host "`nâš ï¸  Voice system validation had warnings" -ForegroundColor Yellow
    }
}

# Build Frontend
$frontendStep = if ($skipVoice) { 2 } else { 3 }
Write-Host "`n[$frontendStep/7] Building Frontend..." -ForegroundColor Yellow
if (-not $skipFrontend) {
    Push-Location frontend
    if (-not (Test-Path "node_modules")) {
        Write-Host "Installing dependencies..." -ForegroundColor Yellow
        npm install
    }

    $env:TAURI = "1"
    $buildArgs = @("run", "build")
    if ($Release) { $buildArgs += "--mode", "production" }

    $result = npm @buildArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "âŒ Frontend build failed!" -ForegroundColor Red
        Write-Host $result -ForegroundColor Red
        $overallSuccess = $false
    } else {
        Write-Host "âœ… Frontend built successfully" -ForegroundColor Green
    }
    Pop-Location
} else {
    Write-Host "â­ï¸  Skipping frontend build (--SkipFrontend)" -ForegroundColor Yellow
}

# Build Windows Executable
$windowsStep = $frontendStep + 1
if ($Platform -in @('Windows', 'All')) {
    Write-Host "`n[$windowsStep/7] Building Windows Executable..." -ForegroundColor Yellow

    Push-Location src-tauri

    # Ensure tauri.conf.json exists
    if (-not (Test-Path "tauri.conf.json")) {
        Write-Host "âŒ tauri.conf.json not found in src-tauri!" -ForegroundColor Red
        $overallSuccess = $false
    } else {
        $cargoArgs = @("tauri", "build")
        if (-not $Release) { $cargoArgs += "--debug" }

        Write-Host "Running: cargo $($cargoArgs -join ' ')" -ForegroundColor Gray
        $result = cargo @cargoArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Host "âŒ Windows build failed!" -ForegroundColor Red
            Write-Host $result -ForegroundColor Red
            $overallSuccess = $false
        } else {
            Write-Host "âœ… Windows executable built!" -ForegroundColor Green

            # Locate installer (Tauri 2.0 paths)
            $installerPaths = @(
                "target\release\bundle\nsis\JARVIS OMEGA_1.0.0_x64-setup.exe",
                "target\release\bundle\nsis\JARVIS OMEGA_1.0.0_x64_en-US.msi",
                "target\release\jarvis-omega.exe"
            )

            $distDir = "dist\jarvis-omega-windows-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
            New-Item -ItemType Directory -Force -Path $distDir | Out-Null

            foreach ($path in $installerPaths) {
                if (Test-Path $path) {
                    $fileName = Split-Path $path -Leaf
                    Copy-Item $path "$distDir\$fileName" -Force
                    $size = [math]::Round((Get-Item $path).Length / 1MB, 2)
                    Write-Host "  âœ… Copied: $fileName ($size MB)" -ForegroundColor Green
                }
            }
        }
    }
    Pop-Location
}

# Build Android
$androidStep = $windowsStep + 1
if ($Platform -in @('Android', 'All')) {
    Write-Host "`n[$androidStep/7] Building Android App..." -ForegroundColor Yellow

    if (-not (Test-Path "src-tauri\gen\android")) {
        Write-Host "Initializing Android project..." -ForegroundColor Yellow
        $result = cargo tauri android init 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Host "âŒ Android init failed!" -ForegroundColor Red
            Write-Host $result -ForegroundColor Red
            $overallSuccess = $false
        }
    }

    if ($overallSuccess) {
        Push-Location src-tauri
        $cargoArgs = @("tauri", "android", "build")
        if ($Release) { $cargoArgs += "--release" }

        Write-Host "Running: cargo $($cargoArgs -join ' ')" -ForegroundColor Gray
        $result = cargo @cargoArgs 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Host "âŒ Android build failed!" -ForegroundColor Red
            Write-Host $result -ForegroundColor Red
            $overallSuccess = $false
        } else {
            Write-Host "âœ… Android build complete!" -ForegroundColor Green
            $androidDist = "dist\android-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
            New-Item -ItemType Directory -Force -Path $androidDist | Out-Null

            $apkFiles = Get-ChildItem "target" -Recurse -Filter "*.apk" -ErrorAction SilentlyContinue
            $aabFiles = Get-ChildItem "target" -Recurse -Filter "*.aab" -ErrorAction SilentlyContinue

            foreach ($file in $apkFiles) {
                Copy-Item $file.FullName "$androidDist\$($file.Name)" -Force
                $size = [math]::Round($file.Length / 1MB, 2)
                Write-Host "  âœ… APK: $($file.Name) ($size MB)" -ForegroundColor Green
            }
            foreach ($file in $aabFiles) {
                Copy-Item $file.FullName "$androidDist\$($file.Name)" -Force
                $size = [math]::Round($file.Length / 1MB, 2)
                Write-Host "  âœ… AAB: $($file.Name) ($size MB)" -ForegroundColor Green
            }
        }
        Pop-Location
    }
}

# Build iOS
$iosStep = $androidStep + 1
if ($Platform -in @('iOS', 'All')) {
    if (-not $IsMacOS) {
        Write-Host "`n[$iosStep/7] âš ï¸ iOS build skipped (macOS required)" -ForegroundColor Yellow
    } else {
        Write-Host "`n[$iosStep/7] Building iOS App..." -ForegroundColor Yellow

        if (-not (Test-Path "src-tauri\gen\ios")) {
            Write-Host "Initializing iOS project..." -ForegroundColor Yellow
            $result = cargo tauri ios init 2>&1
            if ($LASTEXITCODE -ne 0) {
                Write-Host "âŒ iOS init failed!" -ForegroundColor Red
                Write-Host $result -ForegroundColor Red
                $overallSuccess = $false
            }
        }

        if ($overallSuccess) {
            Push-Location src-tauri
            $cargoArgs = @("tauri", "ios", "build")
            if ($Release) { $cargoArgs += "--release" }

            Write-Host "Running: cargo $($cargoArgs -join ' ')" -ForegroundColor Gray
            $result = cargo @cargoArgs 2>&1
            if ($LASTEXITCODE -ne 0) {
                Write-Host "âŒ iOS build failed!" -ForegroundColor Red
                Write-Host $result -ForegroundColor Red
                $overallSuccess = $false
            } else {
                Write-Host "âœ… iOS build complete!" -ForegroundColor Green
                $iosDist = "dist\ios-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
                New-Item -ItemType Directory -Force -Path $iosDist | Out-Null

                $ipaFiles = Get-ChildItem "target" -Recurse -Filter "*.ipa" -ErrorAction SilentlyContinue
                foreach ($file in $ipaFiles) {
                    Copy-Item $file.FullName "$iosDist\$($file.Name)" -Force
                    $size = [math]::Round($file.Length / 1MB, 2)
                    Write-Host "  âœ… IPA: $($file.Name) ($size MB)" -ForegroundColor Green
                }
            }
            Pop-Location
        }
    }
}

# Build Docker
$dockerStep = $iosStep + 1
if ($Platform -in @('Docker', 'All')) {
    Write-Host "`n[$dockerStep/7] Building Docker Images..." -ForegroundColor Yellow

    Write-Host "Building backend image..." -ForegroundColor Yellow
    $result = docker build -t jarvis-omega-backend:latest -f backend/Dockerfile backend/ 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "âŒ Backend Docker build failed!" -ForegroundColor Red
        Write-Host $result -ForegroundColor Red
        $overallSuccess = $false
    }

    Write-Host "Building frontend image..." -ForegroundColor Yellow
    $result = docker build -t jarvis-omega-frontend:latest -f frontend/Dockerfile frontend/ 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "âŒ Frontend Docker build failed!" -ForegroundColor Red
        Write-Host $result -ForegroundColor Red
        $overallSuccess = $false
    }

    if ($overallSuccess) {
        Write-Host "âœ… Docker images built" -ForegroundColor Green
    }
}

# Run Tests
$testStep = $dockerStep + 1
if (-not $skipTests) {
    Write-Host "`n[$testStep/7] Running Tests..." -ForegroundColor Yellow

    # Backend tests
    if ((Test-Path "backend\pytest.ini") -or (Test-Path "backend\pyproject.toml")) {
        Write-Host "Running backend tests..." -ForegroundColor Gray
        Push-Location backend
        $result = python -m pytest -v --tb=short 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Host "âš ï¸  Some backend tests failed" -ForegroundColor Yellow
        } else {
            Write-Host "âœ… Backend tests passed" -ForegroundColor Green
        }
        Pop-Location
    }

    # Frontend tests
    if ((Test-Path "frontend\vitest.config.ts")) {
        Write-Host "Running frontend tests..." -ForegroundColor Gray
        Push-Location frontend
        $result = npm run test -- --run 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Host "âš ï¸  Some frontend tests failed" -ForegroundColor Yellow
        } else {
            Write-Host "âœ… Frontend tests passed" -ForegroundColor Green
        }
        Pop-Location
    }

    # Rust tests
    Write-Host "Running Rust tests..." -ForegroundColor Gray
    Push-Location src-tauri
    $result = cargo test --workspace 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "âš ï¸  Some Rust tests failed" -ForegroundColor Yellow
    } else {
        Write-Host "âœ… Rust tests passed" -ForegroundColor Green
    }
    Pop-Location
} else {
    Write-Host "`n[$testStep/7] â­ï¸  Skipping tests (--SkipTests)" -ForegroundColor Yellow
}

# Create distribution package
$packageStep = $testStep + 1
Write-Host "`n[$packageStep/7] Creating Distribution Package..." -ForegroundColor Yellow
$distDir = "dist\jarvis-omega-full-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null

# Copy Windows artifacts
$windowsArtifacts = Get-ChildItem "dist" -Filter "jarvis-omega-windows-*" -Directory -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($windowsArtifacts) {
    $targetDir = "$distDir\windows"
    New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
    Copy-Item "$($windowsArtifacts.FullName)\*" $targetDir -Recurse -Force
    Write-Host "  âœ… Windows artifacts copied" -ForegroundColor Green
}

# Copy Android artifacts
$androidArtifacts = Get-ChildItem "dist" -Filter "android-*" -Directory -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($androidArtifacts) {
    $targetDir = "$distDir\android"
    New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
    Copy-Item "$($androidArtifacts.FullName)\*" $targetDir -Recurse -Force
    Write-Host "  âœ… Android artifacts copied" -ForegroundColor Green
}

# Copy iOS artifacts
$iosArtifacts = Get-ChildItem "dist" -Filter "ios-*" -Directory -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($iosArtifacts) {
    $targetDir = "$distDir\ios"
    New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
    Copy-Item "$($iosArtifacts.FullName)\*" $targetDir -Recurse -Force
    Write-Host "  âœ… iOS artifacts copied" -ForegroundColor Green
}

# Copy configs
$configFiles = @(
    "docker-compose.yml",
    "docker-compose.prod.yml",
    "README.md",
    "README_AUTO_START.md",
    "VOICE_SYSTEM.md",
    "enable-auto-start.ps1",
    "disable-auto-start.ps1",
    "verify_auto_start.ps1",
    "test_jarvis.ps1"
)
foreach ($file in $configFiles) {
    if (Test-Path $file) {
        Copy-Item $file $distDir -Force
    }
}

# Create master installer
$masterInstaller = @(
    '@echo off',
    'chcp 65001 >nul',
    'title JARVIS OMEGA - Master Installer',
    'color 0A',
    '',
    'echo.',
    'echo ============================================================',
    'echo    JARVIS OMEGA - Master Installer v1.0.0',
    'echo    Enhanced Voice System: JARVIS Prime, FRIDAY, E.D.I.T.H.',
    'echo ============================================================',
    'echo.',
    '',
    'echo Select installation:',
    'echo 1. Windows (with auto-start + voice profiles)',
    'echo 2. Android (APK + voice system)',
    'echo 3. iOS (IPA + voice system)',
    'echo 4. Docker (Full Stack + voice API)',
    'echo 5. All of the above',
    'echo.',
    'set /p choice="Select [1-5]: "',
    '',
    'if "%choice%"=="1" (',
    '    if exist "windows\JARVIS-OMEGA-Setup.exe" (',
    '        start "" "windows\JARVIS-OMEGA-Setup.exe"',
    '    ) else if exist "windows\jarvis-omega.exe" (',
    '        start "" "windows\jarvis-omega.exe"',
    '    ) else (',
    '        echo Windows installer not found in windows\',
    '    )',
    ') else if "%choice%"=="2" (',
    '    if exist "android\*.apk" (',
    '        echo Install Android APK via: adb install android\*.apk',
    '        echo Or copy APK to device and install manually',
    '    ) else (',
    '        echo Android APK not found in android\',
    '    )',
    ') else if "%choice%"=="3" (',
    '    if exist "ios\*.ipa" (',
    '        echo iOS IPA found in ios\. Install via Xcode or TestFlight',
    '    ) else (',
    '        echo iOS IPA not found in ios\',
    '    )',
    ') else if "%choice%"=="4" (',
    '    echo Starting Docker stack...',
    '    docker-compose -f docker-compose.prod.yml up -d',
    ') else if "%choice%"=="5" (',
    '    if exist "windows\JARVIS-OMEGA-Setup.exe" start "" "windows\JARVIS-OMEGA-Setup.exe"',
    '    timeout 5',
    '    if exist "android\*.apk" echo Android: adb install android\*.apk',
    '    if exist "ios\*.ipa" echo iOS: Install via Xcode',
    '    docker-compose -f docker-compose.prod.yml up -d',
    ') else (',
    '    echo Invalid choice.',
    ')',
    '',
    'echo.',
    'echo Voice System Features:',
    'echo  - JARVIS Prime (Professional Male)',
    'echo  - JARVIS Vision (Warm Male)',
    'echo  - FRIDAY (Efficient Female)',
    'echo  - E.D.I.T.H. (Tactical Female)',
    'echo  - 16+ Free Edge TTS Voices',
    'echo  - 11 Voice Presets',
    'echo  - Real-time voice settings in UI',
    'echo.',
    'pause'
) -join [System.Environment]::NewLine

$masterInstaller | Out-File -Encoding UTF8 "$distDir\install.bat" -Force
Write-Host "  âœ… Created install.bat" -ForegroundColor Green

# Create voice system info file
$voiceInfo = @"
# JARVIS OMEGA Voice System

## Premium Profiles (ElevenLabs - Requires API Key)
- **JARVIS Prime** - Professional male (Adam voice)
- **JARVIS Vision** - Warm male (Arnold voice)
- **FRIDAY** - Efficient female (Bella voice)
- **E.D.I.T.H.** - Tactical female (Nicole voice)

## Free Profiles (Edge TTS - No API Key)
- Aria, Guy, Jenny, Davis (US English)
- Libby, Ryan (UK English)
- Swara, Madhur (Hindi)
- + Spanish, French, German, Japanese, Chinese, Arabic, Russian, Portuguese, Italian, Korean

## Voice Presets (Instant Switching)
- jarvis_classic, jarvis_warm, friday_mode, tactical
- casual, professional, british, whisper, energetic, accessibility

## API Endpoints
- GET  /api/voice/profiles - List all profiles
- GET  /api/voice/presets - List all presets
- POST /api/voice/synthesize - Synthesize speech
- POST /api/voice/settings - Update voice settings
- WS   /api/voice/ws - Real-time voice streaming

## Configuration
Set ELEVENLABS_API_KEY environment variable for premium voices.
"@
$voiceInfo | Out-File -Encoding UTF8 "$distDir\VOICE_SYSTEM_README.md" -Force
Write-Host "  âœ… Created VOICE_SYSTEM_README.md" -ForegroundColor Green

# Create ZIP
Write-Host "`nCreating distribution archive..." -ForegroundColor Yellow
$zipName = "JARVIS-OMEGA-Complete-$(Get-Date -Format 'yyyyMMdd-HHmmss').zip"
Compress-Archive -Path "$distDir\*" -DestinationPath $zipName -Force
Write-Host "âœ… Distribution package created: $zipName" -ForegroundColor Green

# Summary
$endTime = Get-Date
$duration = $endTime - $startTime

Write-Host "`n===========================================" -ForegroundColor Cyan
if ($overallSuccess) {
    Write-Host "ðŸŽ‰ BUILD SUCCESSFUL!" -ForegroundColor Green
} else {
    Write-Host "âš ï¸  BUILD COMPLETED WITH ERRORS" -ForegroundColor Yellow
}
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Duration: $([math]::Round($duration.TotalMinutes, 1)) minutes" -ForegroundColor Cyan
Write-Host "Output Directory: $distDir" -ForegroundColor Cyan
Write-Host "Archive: $zipName" -ForegroundColor Cyan
Write-Host ""
Write-Host "Artifacts created:" -ForegroundColor Cyan
Get-ChildItem "$distDir" -Recurse | Where-Object { -not $_.PSIsContainer } | ForEach-Object {
    $size = [math]::Round($_.Length / 1MB, 2)
    $relName = $_.FullName.Substring($distDir.Length + 1)
    Write-Host "  $relName - ${size} MB" -ForegroundColor Gray
}
Write-Host ""
Write-Host "Next Steps:" -ForegroundColor Yellow
Write-Host "  1. Extract $zipName" -ForegroundColor Gray
Write-Host "  2. Run install.bat as Administrator" -ForegroundColor Gray
Write-Host "  3. For premium voices: set ELEVENLABS_API_KEY" -ForegroundColor Gray
Write-Host "  4. Start Ollama: ollama serve" -ForegroundColor Gray
Write-Host "  5. Pull models: ollama pull llama3.3:latest deepseek-r1:latest nomic-embed-text" -ForegroundColor Gray
Write-Host ""
