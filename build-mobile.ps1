<#>
.SYNOPSIS
    Builds JARVIS OMEGA Mobile App for Android and iOS using Tauri Mobile

.DESCRIPTION
    Builds the Tauri mobile application for Android (APK/AAB) and iOS (IPA)
    Requires Tauri mobile prerequisites

.PREREQUISITES
    - Rust (stable): https://rustup.rs/
    - Node.js 18+: https://nodejs.org/
    - Tauri CLI with mobile: cargo install tauri-cli --features mobile
    - Android Studio + SDK (for Android)
    - Xcode 14+ (for iOS, macOS only)
    - Java 17+ (for Android)
    - Android SDK/NDK

.USAGE
    .\build-mobile.ps1 [-Android] [-iOS] [-Release] [-SkipFrontendBuild]

.EXAMPLE
    .\build-mobile.ps1 -Android -Release
    .\build-mobile.ps1 -iOS -Release (macOS only)
    .\build-mobile.ps1 -Android -iOS -Release
#>

param(
    [switch]$Android,
    [switch]$iOS,
    [switch]$Release,
    [switch]$SkipFrontendBuild
)

if (-not $Android -and -not $iOS) {
    Write-Host "Error: Must specify -Android and/or -iOS" -ForegroundColor Red
    Write-Host "Usage: .\build-mobile.ps1 -Android -Release"
    Write-Host "       .\build-mobile.ps1 -iOS -Release (macOS only)"
    Write-Host "       .\build-mobile.ps1 -Android -iOS -Release"
    exit 1
}

if ($iOS -and $IsLinux -or $IsWindows) {
    Write-Host "❌ iOS build only supported on macOS" -ForegroundColor Red
    exit 1
}

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "   JARVIS OMEGA - Mobile App Builder" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""

# Check prerequisites
Write-Host "`n[1/5] Checking prerequisites..." -ForegroundColor Yellow

$errors = @()

# Check Rust
if (-not (Get-Command "cargo" -ErrorAction SilentlyContinue)) {
    $errors += "Rust not found. Install from https://rustup.rs/"
} else {
    Write-Host "✅ Rust: $(cargo --version)" -ForegroundColor Green
}

# Check Node.js
if (-not (Get-Command "node" -ErrorAction SilentlyContinue)) {
    $errors += "Node.js not found. Install from https://nodejs.org/"
} else {
    Write-Host "✅ Node.js: $(node --version)" -ForegroundColor Green
}

# Check Tauri CLI mobile
if (-not (Get-Command "cargo-tauri" -ErrorAction SilentlyContinue)) {
    Write-Host "⚠️  Tauri CLI not found. Installing..." -ForegroundColor Yellow
    cargo install tauri-cli --features mobile
} else {
    Write-Host "✅ Tauri CLI available" -ForegroundColor Green
}

# Android specific checks
if ($Android) {
    if (-not (Get-Command "java" -ErrorAction SilentlyContinue)) {
        $errors += "Java 17+ not found. Install from https://adoptium.net/"
    } else {
        $javaVersion = java -version 2>&1 | Select-String "version"
        Write-Host "✅ Java: $javaVersion" -ForegroundColor Green
    }

    if (-not $env:ANDROID_HOME -and -not $env:ANDROID_SDK_ROOT) {
        $errors += "ANDROID_HOME not set. Install Android Studio and set ANDROID_HOME"
    } else {
        Write-Host "✅ Android SDK: $($env:ANDROID_HOME -or $env:ANDROID_SDK_ROOT)" -ForegroundColor Green
    }

    # Check Android SDK components
    $sdkManager = "$env:ANDROID_HOME\cmdline-tools\latest\bin\sdkmanager.bat"
    if (-not (Test-Path $sdkManager)) {
        $sdkManager = "$env:ANDROID_SDK_ROOT\cmdline-tools\latest\bin\sdkmanager.bat"
    }
    if (-not (Test-Path $sdkManager)) {
        Write-Host "⚠️  sdkmanager not found. Install Android SDK Command Line Tools." -ForegroundColor Yellow
    }
}

# iOS specific checks
if ($iOS) {
    if (-not $IsMacOS) {
        Write-Host "❌ iOS build only supported on macOS" -ForegroundColor Red
        exit 1
    }

    if (-not (Get-Command "xcodebuild" -ErrorAction SilentlyContinue)) {
        $errors += "Xcode not found. Install from App Store."
    } else {
        $xcodeVersion = xcodebuild -version | Select-Object -First 1
        Write-Host "✅ Xcode: $xcodeVersion" -ForegroundColor Green
    }

    if (-not (Get-Command "xcrun" -ErrorAction SilentlyContinue)) {
        $errors += "Xcode command line tools not installed. Run: xcode-select --install"
    }

    # Check for Apple Developer account
    if (-not (Test-Path "$env:HOME/Library/MobileDevice/Provisioning Profiles")) {
        Write-Host "⚠️  No provisioning profiles found. Configure in Xcode." -ForegroundColor Yellow
    }
}

if ($errors.Count -gt 0) {
    Write-Host "`n❌ Missing prerequisites:" -ForegroundColor Red
    $errors | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}

Write-Host "`n✅ All prerequisites satisfied!" -ForegroundColor Green

# Build frontend
if (-not $SkipFrontendBuild) {
    Write-Host "`n[2/5] Building frontend..." -ForegroundColor Yellow
    Push-Location frontend
    if (-not (Test-Path "node_modules")) {
        Write-Host "Installing frontend dependencies..." -ForegroundColor Yellow
        npm install
    }

    $buildCmd = "npm run build"
    if ($Release) { $buildCmd += " --mode production" }

    $result = npm run build 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "❌ Frontend build failed!" -ForegroundColor Red
        Write-Host $result -ForegroundColor Red
        exit 1
    }
    Pop-Location
    Write-Host "✅ Frontend built successfully!" -ForegroundColor Green
} else {
    Write-Host "`n[2/5] Skipping frontend build (--SkipFrontendBuild)" -ForegroundColor Yellow
}

# Initialize Tauri mobile if needed
Write-Host "`n[3/5] Initializing Tauri Mobile..." -ForegroundColor Yellow

if (-not (Test-Path "src-tauri\tauri.conf.json")) {
    Write-Host "❌ Not a Tauri project. Run from project root." -ForegroundColor Red
    exit 1
}

# Check if mobile already initialized
if (-not (Test-Path "src-tauri\gen\android") -and $Android) {
    Write-Host "Initializing Android project..." -ForegroundColor Yellow
    cargo tauri android init 2>&1 | Out-Host
}

if ($iOS -and -not (Test-Path "src-tauri\gen\ios")) {
    Write-Host "Initializing iOS project..." -ForegroundColor Yellow
    cargo tauri ios init 2>&1 | Out-Host
}

Write-Host "✅ Tauri mobile initialized!" -ForegroundColor Green

# Build for Android
if ($Android) {
    Write-Host "`n[4/5] Building Android app..." -ForegroundColor Yellow

    $cargoArgs = @("tauri", "android", "build")
    if ($Release) { $cargoArgs += "--release" }

    Push-Location src-tauri
    $result = cargo $cargoArgs 2>&1
    Pop-Location

    if ($LASTEXITCODE -ne 0) {
        Write-Host "❌ Android build failed!" -ForegroundColor Red
        Write-Host $result -ForegroundColor Red
        exit 1
    }

    Write-Host "✅ Android build completed!" -ForegroundColor Green

    # Locate APK/AAB
    $apkPaths = @()
    if ($Release) {
        $apkPaths += Get-ChildItem "target\release\apk" -Filter "*.apk" -Recurse -ErrorAction SilentlyContinue
        $apkPaths += Get-ChildItem "target\release\bundle" -Filter "*.aab" -Recurse -ErrorAction SilentlyContinue
    } else {
        $apkPaths += Get-ChildItem "target\debug\apk" -Filter "*.apk" -Recurse -ErrorAction SilentlyContinue
        $apkPaths += Get-ChildItem "target\debug\bundle" -Filter "*.aab" -Recurse -ErrorAction SilentlyContinue
    }

    foreach ($apk in $apkPaths) {
        $size = [math]::Round($apk.Length / 1MB, 2)
        Write-Host "  ✅ $($apk.Name): $($apk.FullName) ($size MB)" -ForegroundColor Green
    }
}

# Build for iOS
if ($iOS) {
    Write-Host "`n[4/5] Building iOS app..." -ForegroundColor Yellow

    $cargoArgs = @("tauri", "ios", "build")
    if ($Release) { $cargoArgs += "--release" }

    Push-Location src-tauri
    $result = cargo $cargoArgs 2>&1
    Pop-Location

    if ($LASTEXITCODE -ne 0) {
        Write-Host "❌ iOS build failed!" -ForegroundColor Red
        Write-Host $result -ForegroundColor Red
        exit 1
    }

    Write-Host "✅ iOS build completed!" -ForegroundColor Green

    # Locate IPA
    $ipaPaths = Get-ChildItem "target\release\ios" -Filter "*.ipa" -Recurse -ErrorAction SilentlyContinue
    if (-not $Release) {
        $ipaPaths += Get-ChildItem "target\debug\ios" -Filter "*.ipa" -Recurse -ErrorAction SilentlyContinue
    }

    foreach ($ipa in $ipaPaths) {
        $size = [math]::Round($ipa.Length / 1MB, 2)
        Write-Host "  ✅ $($ipa.Name): $($ipa.FullName) ($size MB)" -ForegroundColor Green
    }
}

# Create distribution package
Write-Host "`n[5/5] Creating distribution package..." -ForegroundColor Yellow

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$distDir = "dist\jarvis-omega-mobile-$timestamp"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null

# Copy Android artifacts
if ($Android) {
    $androidDist = "$distDir\android"
    New-Item -ItemType Directory -Force -Path $androidDist | Out-Null

    if ($Release) {
        Get-ChildItem "src-tauri\target\release\apk" -Recurse -Filter "*.apk" | Copy-Item -Destination $androidDist -Force
        Get-ChildItem "src-tauri\target\release\bundle" -Recurse -Filter "*.aab" | Copy-Item -Destination $androidDist -Force
    } else {
        Get-ChildItem "src-tauri\target\debug\apk" -Recurse -Filter "*.apk" | Copy-Item -Destination $androidDist -Force
        Get-ChildItem "src-tauri\target\debug\bundle" -Recurse -Filter "*.aab" | Copy-Item -Destination $androidDist -Force
    }
    Write-Host "  ✅ Android artifacts copied" -ForegroundColor Green
}

# Copy iOS artifacts
if ($iOS) {
    $iosDist = "$distDir\ios"
    New-Item -ItemType Directory -Force -Path $iosDist | Out-Null

    if ($Release) {
        Get-ChildItem "src-tauri\target\release\ios" -Recurse -Filter "*.ipa" | Copy-Item -Destination $iosDist -Force
    } else {
        Get-ChildItem "src-tauri\target\debug\ios" -Recurse -Filter "*.ipa" | Copy-Item -Destination $iosDist -Force
    }
    Write-Host "  ✅ iOS artifacts copied" -ForegroundColor Green
}

# Copy common files
Copy-Item "README_AUTO_START.md" "$distDir\" -Force -ErrorAction SilentlyContinue
Copy-Item "README.md" "$distDir\" -Force -ErrorAction SilentlyContinue

# Create mobile-specific README
$mobileReadme = @"
# JARVIS OMEGA Mobile App

## Android Installation
1. Enable 'Install from Unknown Sources' in Android Settings
2. Install the APK: `adb install jarvis-omega.apk`
   Or transfer AAB to device and install via file manager

## iOS Installation
1. Open `.xcworkspace` in Xcode
2. Select your development team in Signing & Capabilities
3. Build and run on device/simulator
4. For App Store: Product > Archive > Distribute App

## Features
- Full JARVIS OMEGA functionality on mobile
- Voice commands with wake word detection
- Offline-first with local Ollama sync
- System monitoring (battery, storage, network)
- Voice commands for device control
- Background sync when app is closed

## Permissions Required
- Microphone (voice commands)
- Camera (vision features)
- Location (context awareness)
- Notifications (proactive alerts)
- Background execution (always-on listening)

## Build Commands
```bash
# Android Debug
cargo tauri android build

# Android Release
cargo tauri android build --release

# iOS Debug (macOS only)
cargo tauri ios build

# iOS Release (macOS only)
cargo tauri ios build --release
```

## Troubleshooting
- **Android build fails**: Check ANDROID_HOME, Java 17, NDK version
- **iOS build fails**: Check Xcode version, provisioning profiles
- **White screen**: Check frontend build, CSP headers
- **Audio not working**: Check microphone permissions

"@

$mobileReadme | Out-File -Encoding UTF8 "$distDir\README_MOBILE.md" -Force
Write-Host "  ✅ Created README_MOBILE.md" -ForegroundColor Green

Write-Host "`n===========================================" -ForegroundColor Cyan
Write-Host "✅ MOBILE BUILD COMPLETE!" -ForegroundColor Green
Write-Host "===========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Output directory: $distDir" -ForegroundColor Cyan
Write-Host ""
if ($Android) {
    Write-Host "Android artifacts:" -ForegroundColor Cyan
    Get-ChildItem "$distDir\android" -Recurse | ForEach-Object { Write-Host "  - $($_.Name) ($([math]::Round($_.Length/1MB, 2)) MB)" }
}
if ($iOS) {
    Write-Host "iOS artifacts:" -ForegroundColor Cyan
    Get-ChildItem "$distDir\ios" -Recurse | ForEach-Object { Write-Host "  - $($_.Name) ($([math]::Round($_.Length/1MB, 2)) MB)" }
}
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  Android: adb install <apk-path> or upload AAB to Play Console" -ForegroundColor Gray
Write-Host "  iOS: Open .xcworkspace in Xcode, sign, and archive" -ForegroundColor Gray
Write-Host ""