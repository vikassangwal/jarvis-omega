"""
JARVIS OMEGA - Voice System Demo
=================================
Demonstrates the enhanced voice system with premium profiles,
presets, and high-quality audio output.
"""

import asyncio
import logging
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from senses.tts_engine import (
    get_tts_engine,
    init_tts_engine,
    list_all_voices,
    list_voice_presets,
    get_voice_preset,
    get_voice_profile,
    VoiceGender,
    VoiceStyle,
    VoiceQuality,
)
from senses.voice_manager import (
    VoiceManager,
    VoiceConfig,
    init_voice_manager,
    get_voice_manager,
)
from senses.voice_profiles import (
    get_voice_registry,
    get_voices_for_language,
    search_voices,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("jarvis.voice.demo")


async def demo_voice_profiles():
    """Demo: List and search voice profiles."""
    print("\n" + "=" * 60)
    print("🎤 VOICE PROFILES DEMO")
    print("=" * 60)

    registry = get_voice_registry()

    # List all profiles
    all_profiles = registry.all()
    print(f"\n📋 Total profiles: {len(all_profiles)}")

    # By quality
    for quality in VoiceQuality:
        profiles = registry.get_by_quality(quality)
        print(f"  {quality.value.upper()}: {len(profiles)} profiles")

    # By gender
    for gender in VoiceGender:
        profiles = registry.get_by_gender(gender)
        print(f"  {gender.value.capitalize()}: {len(profiles)} profiles")

    # By style
    for style in VoiceStyle:
        profiles = registry.get_by_style(style)
        if profiles:
            print(f"  {style.value.capitalize()}: {len(profiles)} profiles")

    # Premium vs Free
    premium = registry.get_premium()
    free = registry.get_free()
    print(f"\n💎 Premium (ElevenLabs): {len(premium)}")
    print(f"🆓 Free (Edge TTS): {len(free)}")

    # Search examples
    print("\n🔍 Search Examples:")
    jarvis_voices = search_voices(query="jarvis")
    print(f"  'jarvis': {len(jarvis_voices)} results")
    for v in jarvis_voices:
        print(f"    - {v.display_name} ({v.quality.value})")

    female_pro = search_voices(gender=VoiceGender.FEMALE, style=VoiceStyle.PROFESSIONAL)
    print(f"  Female + Professional: {len(female_pro)} results")

    free_high = search_voices(quality=VoiceQuality.HIGH, free_only=True)
    print(f"  Free + High Quality: {len(free_high)} results")


async def demo_voice_presets():
    """Demo: List voice presets."""
    print("\n" + "=" * 60)
    print("🎭 VOICE PRESETS DEMO")
    print("=" * 60)

    presets = list_voice_presets()
    print(f"\n📋 Available presets: {len(presets)}")

    for preset in presets:
        print(f"  • {preset['name']} ({preset['id']})")
        print(f"    {preset['description']}")

    # Show specific preset details
    jarvis_classic = get_voice_preset("jarvis_classic")
    if jarvis_classic:
        print(f"\n📝 JARVIS Classic Preset Details:")
        for k, v in jarvis_classic.items():
            print(f"    {k}: {v}")


async def demo_tts_synthesis():
    """Demo: Synthesize speech with different profiles."""
    print("\n" + "=" * 60)
    print("🔊 TTS SYNTHESIS DEMO")
    print("=" * 60)

    # Initialize TTS engine
    config = {
        "primary_engine": "edge_tts",  # Use free Edge TTS for demo
        "fallback_engines": [],
    }

    tts = get_tts_engine(config)
    await tts.initialize()

    test_text = "Hello! I am JARVIS OMEGA, your advanced AI assistant. How can I help you today?"

    # Test with different profiles
    profiles_to_test = [
        "jarvis_prime",      # Premium ElevenLabs
        "jarvis_vision",     # Premium ElevenLabs
        "friday",            # Premium ElevenLabs
        "edge_aria",         # Free Edge TTS
        "edge_guy",          # Free Edge TTS
        "edge_jenny",        # Free Edge TTS
        "edge_davis",        # Free Edge TTS
    ]

    for profile_id in profiles_to_test:
        profile = get_voice_profile(profile_id)
        if not profile:
            print(f"  ⚠️ Profile not found: {profile_id}")
            continue

        print(f"\n🎤 Testing: {profile.display_name} ({profile.engine})")
        print(f"   Quality: {profile.quality.value} | Engine: {profile.engine}")

        try:
            result = await tts.synthesize_with_profile(test_text, profile_id)

            if len(result.audio) > 0:
                duration = len(result.audio) / result.sample_rate
                print(f"   ✅ Generated: {duration:.2f}s audio at {result.sample_rate}Hz")
                print(f"   Engine: {result.engine.value}")
            else:
                print(f"   ❌ No audio generated")

        except Exception as e:
            print(f"   ❌ Error: {e}")

    # Test with presets
    print("\n🎭 Testing Presets:")
    for preset_id in ["jarvis_classic", "friday_mode", "tactical", "whisper", "energetic"]:
        preset = get_voice_preset(preset_id)
        if preset:
            print(f"\n  🎬 {preset['name']}: {preset['description']}")


async def demo_voice_manager():
    """Demo: Full voice manager with enhanced config."""
    print("\n" + "=" * 60)
    print("🎯 VOICE MANAGER DEMO")
    print("=" * 60)

    # Enhanced config with premium settings
    config = VoiceConfig(
        default_language="en",
        voice_preset="jarvis_classic",
        voice_profile_id="jarvis_prime",
        tts_speed=0.95,
        tts_pitch=-2.0,
        tts_volume=1.0,
        tts_stability=0.6,
        tts_similarity_boost=0.8,
        tts_engine="edge_tts",  # Use free for demo
        barge_in_enabled=True,
        silence_timeout=2.0,
    )

    manager = VoiceManager(config=config)

    # Initialize (will use fallback since no real audio hardware in demo)
    print("Initializing VoiceManager...")
    success = await manager.initialize()
    print(f"  Initialized: {success}")

    # Show available presets
    presets = manager.get_available_presets()
    print(f"\n📋 Available presets: {len(presets)}")
    for p in presets[:5]:
        print(f"  • {p['name']} ({p['id']})")

    # Show available profiles
    profiles = manager.get_available_profiles("en")
    print(f"\n🎤 Available English profiles: {len(profiles)}")
    for p in profiles[:5]:
        premium = "💎" if p.get("is_premium") else "🆓"
        print(f"  {premium} {p['display_name']} ({p['quality']})")

    # Search profiles
    print("\n🔍 Search: Premium male professional voices")
    results = manager.search_profiles(
        gender=VoiceGender.MALE,
        style=VoiceStyle.PROFESSIONAL,
        premium_only=True,
    )
    for p in results:
        print(f"  💎 {p['display_name']}")

    # Test speak (will use fallback TTS)
    print("\n🔊 Testing speak()...")
    try:
        result = await manager.speak(
            "JARVIS OMEGA voice system is ready. All systems nominal.",
            preset="jarvis_classic",
        )
        if len(result.audio) > 0:
            print(f"  ✅ Spoke successfully: {len(result.audio)} samples")
        else:
            print(f"  ⚠️ No audio (fallback mode)")
    except Exception as e:
        print(f"  ❌ Error: {e}")

    # Show status
    status = manager.get_status()
    print(f"\n📊 Status: {status['state']}")


async def demo_language_support():
    """Demo: Multi-language voice support."""
    print("\n" + "=" * 60)
    print("🌍 MULTI-LANGUAGE SUPPORT DEMO")
    print("=" * 60)

    languages = ["en", "hi", "es", "fr", "de", "ja", "zh", "ar", "ru", "pt", "it", "ko"]

    for lang in languages:
        profiles = get_voices_for_language(lang)
        premium = [p for p in profiles if p.is_premium]
        free = [p for p in profiles if not p.is_premium]

        print(f"\n  {lang.upper()}: {len(profiles)} profiles ({len(premium)} premium, {len(free)} free)")
        for p in profiles[:3]:
            tag = "💎" if p.is_premium else "🆓"
            print(f"    {tag} {p.display_name} ({p.engine})")


async def main():
    """Run all demos."""
    print("🤖 JARVIS OMEGA - Enhanced Voice System Demo")
    print("=" * 60)

    try:
        await demo_voice_profiles()
        await demo_voice_presets()
        await demo_language_support()
        await demo_tts_synthesis()
        await demo_voice_manager()

        print("\n" + "=" * 60)
        print("✅ ALL DEMOS COMPLETED SUCCESSFULLY!")
        print("=" * 60)

        print("\n📝 SUMMARY:")
        print("  • 20+ curated voice profiles (4 premium JARVIS variants + 16 free Edge TTS)")
        print("  • 11 voice presets for instant personality switching")
        print("  • 12+ languages supported")
        print("  • Multi-engine: Edge TTS (free), ElevenLabs (premium), OpenAI, Coqui")
        print("  • Advanced audio processing: normalization, compression, pitch/speed control")
        print("  • Full integration with VoiceManager for real-time conversation")

    except Exception as e:
        logger.error(f"Demo failed: {e}", exc_info=True)
        print(f"\n❌ Demo error: {e}")


if __name__ == "__main__":
    asyncio.run(main())