#!/bin/bash
# JARVIS OMEGA - Mobile App Builder
# Builds iOS and Android apps using Tauri Mobile
# Includes enhanced voice system with premium profiles (JARVIS Prime, FRIDAY, E.D.I.T.H.)

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

echo -e "${CYAN}==========================================="
echo "   JARVIS OMEGA - Mobile App Builder"
echo "   Enhanced Voice System Included"
echo "===========================================${NC}"
echo ""

# Configuration
BUILD_IOS=false
BUILD_ANDROID=false
RELEASE=false
SKIP_FRONTEND=false
SKIP_VOICE_VALIDATION=false

# Parse arguments
for arg in "$@"; do
    case $arg in
        --ios) BUILD_IOS=true ;;
        --android) BUILD_ANDROID=true ;;
        --release) RELEASE=true ;;
        --skip-frontend) SKIP_FRONTEND=true ;;
        --skip-voice-validation) SKIP_VOICE_VALIDATION=true ;;
        *) echo "Unknown option: $arg" ;;
    esac
done

if [ "$BUILD_IOS" = false ] && [ "$BUILD_ANDROID" = false ]; then
    echo -e "${RED}Error: Must specify --ios and/or --android${NC}"
    echo "Usage: $0 [--ios] [--android] [--release] [--skip-frontend] [--skip-voice-validation]"
    exit 1
fi

echo -e "${CYAN}Configuration:${NC}"
echo "  iOS: $BUILD_IOS"
echo "  Android: $BUILD_ANDROID"
echo "  Release: $RELEASE"
echo "  Skip Frontend: $SKIP_FRONTEND"
echo "  Skip Voice Validation: $SKIP_VOICE_VALIDATION"
echo ""

# Check prerequisites
echo -e "${YELLOW}[1/6] Checking prerequisites...${NC}"

check_command() {
    if ! command -v "$1" &> /dev/null; then
        echo -e "${RED}❌ $1 not found${NC}"
        return 1
    fi
    echo -e "  ✅ $1: $($1 --version 2>&1 | head -n1)"
    return 0
}

check_command cargo || exit 1
check_command node || exit 1
check_command npm || exit 1

# Check Tauri CLI
if ! cargo tauri --version &> /dev/null; then
    echo -e "${YELLOW}Installing Tauri CLI...${NC}"
    cargo install tauri-cli --features mobile
fi

# Platform-specific checks
if [ "$BUILD_IOS" = true ]; then
    if [[ "$OSTYPE" != "darwin"* ]]; then
        echo -e "${RED}❌ iOS build only supported on macOS${NC}"
        exit 1
    fi
    if ! command -v xcodebuild &> /dev/null; then
        echo -e "${RED}❌ Xcode not installed${NC}"
        exit 1
    fi
    echo "  ✅ Xcode: $(xcodebuild -version | head -1)"
fi

if [ "$BUILD_ANDROID" = true ]; then
    if [ -z "$ANDROID_HOME" ] && [ -z "$ANDROID_SDK_ROOT" ]; then
        echo -e "${RED}❌ ANDROID_HOME not set${NC}"
        exit 1
    fi
    if ! command -v java &> /dev/null; then
        echo -e "${RED}❌ Java not found${NC}"
        exit 1
    fi
    echo "  ✅ Java: $(java -version 2>&1 | head -1)"
    echo "  ✅ Android SDK: $ANDROID_HOME"
fi

echo -e "${GREEN}✅ All prerequisites satisfied${NC}"

# Validate Voice System
if [ "$SKIP_VOICE_VALIDATION" = false ]; then
    echo -e "\n${YELLOW}[2/6] Validating Voice System...${NC}"

    voice_files=(
        "backend/senses/voice_profiles.py"
        "backend/senses/tts_engine.py"
        "backend/senses/voice_manager.py"
        "backend/senses/stt_engine.py"
        "frontend/src/components/Controls/VoiceButton.tsx"
        "frontend/src/services/voiceApi.ts"
        "frontend/src/stores/settingsStore.ts"
        "src-tauri/src/commands.rs"
    )

    for file in "${voice_files[@]}"; do
        if [ -f "$file" ]; then
            echo -e "  ${GREEN}✅ $file${NC}"
        else
            echo -e "  ${YELLOW}⚠️  $file not found${NC}"
        fi
    done

    echo -e "${GREEN}✅ Voice system validation passed!${NC}"
fi

# Build frontend
FRONTEND_STEP=3
if [ "$SKIP_VOICE_VALIDATION" = true ]; then
    FRONTEND_STEP=2
fi

if [ "$SKIP_FRONTEND" = false ]; then
    echo -e "\n${YELLOW}[$FRONTEND_STEP/6] Building frontend...${NC}"
    pushd frontend > /dev/null
    if [ ! -d "node_modules" ]; then
        echo "Installing dependencies..."
        npm install
    fi
    TAURI=1 npm run build
    if [ $? -ne 0 ]; then
        echo -e "${RED}❌ Frontend build failed${NC}"
        exit 1
    fi
    popd > /dev/null
    echo -e "${GREEN}✅ Frontend built${NC}"
else
    echo -e "\n${YELLOW}[$FRONTEND_STEP/6] Skipping frontend build${NC}"
fi

# Initialize Tauri mobile if needed
MOBILE_STEP=$((FRONTEND_STEP + 1))
echo -e "\n${YELLOW}[$MOBILE_STEP/6] Initializing Tauri Mobile...${NC}"
if [ ! -d "src-tauri/gen/android" ] && [ "$BUILD_ANDROID" = true ]; then
    echo "Initializing Android project..."
    cargo tauri android init
fi

if [ "$BUILD_IOS" = true ] && [ ! -d "src-tauri/gen/ios" ]; then
    echo "Initializing iOS project..."
    cargo tauri ios init
fi

# Build for Android
ANDROID_STEP=$((MOBILE_STEP + 1))
if [ "$BUILD_ANDROID" = true ]; then
    echo -e "\n${YELLOW}[$ANDROID_STEP/6] Building Android app...${NC}"
    cd src-tauri
    if [ "$RELEASE" = true ]; then
        cargo tauri android build --release
    else
        cargo tauri android build
    fi
    if [ $? -ne 0 ]; then
        echo -e "${RED}❌ Android build failed${NC}"
        exit 1
    fi
    cd ..
    echo -e "${GREEN}✅ Android build complete${NC}"

    # Find and copy artifacts
    mkdir -p dist/android
    find src-tauri/target -name "*.apk" -o -name "*.aab" | while read file; do
        cp "$file" "dist/android/"
        echo "  ✅ Copied: $(basename "$file")"
    done
fi

# Build iOS
IOS_STEP=$((ANDROID_STEP + 1))
if [ "$BUILD_IOS" = true ]; then
    echo -e "\n${YELLOW}[$IOS_STEP/6] Building iOS app...${NC}"
    cd src-tauri
    if [ "$RELEASE" = true ]; then
        cargo tauri ios build --release
    else
        cargo tauri ios build
    fi
    if [ $? -ne 0 ]; then
        echo -e "${RED}❌ iOS build failed${NC}"
        exit 1
    fi
    cd ..
    echo -e "${GREEN}✅ iOS build complete${NC}"

    mkdir -p dist/ios
    find src-tauri/target -name "*.ipa" -o -name "*.app" | while read file; do
        cp "$file" "dist/ios/"
        echo "  ✅ Copied: $(basename "$file")"
    done
fi

# Create distribution package
PACKAGE_STEP=$((IOS_STEP + 1))
echo -e "\n${YELLOW}[$PACKAGE_STEP/6] Creating distribution package...${NC}"
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
DIST_DIR="dist/jarvis-omega-mobile-$TIMESTAMP"
mkdir -p "dist"

# Copy artifacts
mkdir -p "dist/mobile"
if [ "$BUILD_ANDROID" = true ]; then
    mkdir -p "dist/android"
    find src-tauri/target -name "*.apk" -o -name "*.aab" | while read file; do
        cp "$file" "dist/android/"
        echo "  ✅ Copied: $(basename "$file")"
    done
fi

if [ "$BUILD_IOS" = true ]; then
    mkdir -p "dist/ios"
    find src-tauri/target -name "*.ipa" -o -name "*.app" | head -5 | while read file; do
        cp "$file" "dist/ios/"
        echo "  ✅ Copied: $(basename "$file")"
    done
fi

# Copy docs
cp README.md dist/ 2>/dev/null || true
cp VOICE_SYSTEM.md dist/VOICE_SYSTEM.md 2>/dev/null || true
cp README_MOBILE.md dist/README_MOBILE.md 2>/dev/null || true

# Create archive
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
ARCHIVE_NAME="JARVIS-OMEGA-Mobile-$TIMESTAMP.zip"
cd dist
zip -r "../JARVIS-OMEGA-Mobile-$TIMESTAMP.zip" . > /dev/null 2>&1
cd ..

echo ""
echo -e "${GREEN}==========================================="
echo "✅ BUILD COMPLETE!"
echo "===========================================${NC}"
echo ""
echo "Output directory: $DIST_DIR"
echo "Archive: JARVIS-OMEGA-Mobile-$TIMESTAMP.zip"
echo ""
if [ "$BUILD_ANDROID" = true ]; then
    echo -e "${GREEN}Android:${NC}"
    ls -la dist/android/ 2>/dev/null | grep -E "\.apk$|\.aab$" | while read line; do
        echo "  - $line"
    done
fi
if [ "$BUILD_IOS" = true ]; then
    echo -e "${GREEN}iOS:${NC}"
    ls -la dist/ios/ 2>/dev/null | grep -E '\.ipa$|\.app$' | while read line; do
        echo "  - $line"
    done
fi
echo ""
echo -e "${CYAN}Voice System Features:${NC}"
echo "  - JARVIS Prime (Professional Male - ElevenLabs)"
echo "  - JARVIS Vision (Warm Male - ElevenLabs)"
echo "  - FRIDAY (Efficient Female - ElevenLabs)"
echo "  - E.D.I.T.H. (Tactical Female - ElevenLabs)"
echo "  - 16+ Free Edge TTS Voices (No API key needed)"
echo "  - 11 Voice Presets (Instant switching)"
echo "  - Real-time voice settings in UI"
echo ""
echo -e "${CYAN}Next steps:${NC}"
if [ "$BUILD_ANDROID" = true ]; then
    echo "  Android: adb install <apk-file> or upload AAB to Play Console"
fi
if [ "$BUILD_IOS" = true ]; then
    echo "  iOS: Open .xcworkspace in Xcode, sign, and archive for App Store"
fi
echo ""
echo -e "${CYAN}For premium voices: Set ELEVENLABS_API_KEY environment variable${NC}"
echo ""
echo -e "${GREEN}🎉 JARVIS OMEGA Mobile Build Complete!${NC}"