# JARVIS OMEGA - Enhanced Voice System

## Overview

The JARVIS OMEGA voice system is a production-ready, multi-engine speech synthesis and recognition platform featuring premium voice profiles, instant personality switching, and studio-quality audio processing.

## Features

### 🎤 **Premium Voice Profiles (20+)**
| Profile | Engine | Quality | Style | Language |
|---------|--------|---------|-------|----------|
| **JARVIS Prime** | ElevenLabs | Premium | Professional | en-US |
| **JARVIS Vision** | ElevenLabs | High | Friendly | en-US |
| **FRIDAY** | ElevenLabs | Premium | Efficient | en-US |
| **E.D.I.T.H.** | ElevenLabs | Premium | Tactical | en-US |
| **Aria (Edge)** | Edge TTS | High | Neutral | en-US |
| **Guy (Edge)** | Edge TTS | High | Neutral | en-US |
| **Jenny (Edge)** | Edge TTS | High | Cheerful | en-US |
| **Davis (Edge)** | Edge TTS | High | Calm | en-US |
| **Libby (Edge UK)** | Edge TTS | High | Professional | en-GB |
| **Ryan (Edge UK)** | Edge TTS | High | Professional | en-GB |
| **Swara (Hindi)** | Edge TTS | High | Neutral | hi-IN |
| **Madhur (Hindi)** | Edge TTS | High | Neutral | hi-IN |
| + 8 more languages | Edge TTS | High | Various | es, fr, de, ja, zh, ar, ru, pt, it, ko |

### 🎭 **Voice Presets (11)**
Instant personality switching:
- **JARVIS Classic** - The iconic professional male voice
- **JARVIS Warm** - Friendly, approachable variant
- **FRIDAY Mode** - Sharp, efficient female assistant
- **Tactical (E.D.I.T.H.)** - Military-grade precision
- **Casual Friendly** - Cheerful, conversational
- **Professional** - Calm, measured for business
- **British Gentleman** - Distinguished UK male
- **Whisper Mode** - Quiet, intimate for late night
- **Energetic** - High energy for motivation
- **Accessibility** - Slow, clear for accessibility
- **Default** - Balanced settings

### 🔧 **Multi-Engine Architecture**
| Engine | Type | Cost | Quality | Features |
|--------|------|------|---------|----------|
| **Edge TTS** | Neural (Cloud) | Free | High | 70+ languages, 100+ voices |
| **ElevenLabs** | Neural (Cloud) | Paid | Premium | Voice cloning, emotional control |
| **OpenAI TTS** | Neural (Cloud) | Paid | High | 6 voices, HD quality |
| **Coqui XTTS** | Neural (Local) | Free* | High | Voice cloning, multilingual |
| **Piper TTS** | Neural (Local) | Free | Good | Fast, lightweight |
| **Vosk** | Traditional (Local) | Free | Basic | Offline, 20+ languages |

*Requires GPU for good performance

### ⚡ **Advanced Audio Processing**
- **Normalization** - Consistent volume levels (-3dB target)
- **Dynamic Compression** - Smooth volume transitions
- **Pitch Shifting** - ±12 semitones (librosa)
- **Time Stretching** - 0.5x to 2.0x speed (librosa)
- **Silence Padding** - Natural speech boundaries
- **Streaming Support** - Real-time chunked audio

### 🎯 **VoiceManager Features**
- **Wake Word Detection** - "Hey Jarvis", double-clap, custom phrases
- **VAD (Voice Activity Detection)** - Silero VAD + energy fallback
- **Barge-in Support** - Interrupt TTS while speaking
- **Full-Duplex Conversation** - Simultaneous listen/speak
- **Multi-language** - Auto-detection + 70+ languages
- **Conversation History** - Turn tracking with latency metrics
- **WebSocket Streaming** - Real-time audio to frontend

## Quick Start

### Installation
```bash
# Minimal (free, high quality)
pip install numpy soundfile librosa pyaudio faster-whisper edge-tts torch torchaudio

# Full (with premium voices)
pip install -r requirements-voice.txt
```

### Basic Usage
```python
from senses.tts_engine import get_tts_engine, init_tts_engine

# Initialize
tts = get_tts_engine({"primary_engine": "edge_tts"})
await tts.initialize()

# Simple synthesis
result = await tts.synthesize("Hello, I am JARVIS!", language="en")

# With preset
result = await tts.synthesize(
    "Systems nominal.",
    preset="jarvis_classic"  # Instant JARVIS personality
)

# With specific profile
result = await tts.synthesize_with_profile(
    "Welcome back, sir.",
    "jarvis_prime"  # Premium ElevenLabs JARVIS
)

# Advanced control
result = await tts.synthesize(
    "Custom parameters.",
    voice="edge_aria",
    speed=1.1,
    pitch=1.0,
    volume=0.9,
    stability=0.5,
    similarity_boost=0.75,
)
```

### VoiceManager (Full Pipeline)
```python
from senses.voice_manager import VoiceManager, VoiceConfig, init_voice_manager

config = VoiceConfig(
    default_language="en",
    voice_preset="jarvis_classic",
    voice_profile_id="jarvis_prime",
    tts_speed=0.95,
    tts_pitch=-2.0,
    barge_in_enabled=True,
)

manager = VoiceManager(config)
await manager.initialize()
await manager.start()

# Listen for wake word -> auto-respond
manager.on_transcription(lambda result: print(f"Heard: {result.text}"))

# Speak with enhanced quality
await manager.speak("JARVIS OMEGA online. All systems nominal.")

# Change personality instantly
manager.set_voice_preset("friday_mode")
await manager.speak("FRIDAY protocol activated.")
```

## Frontend Integration

### Voice Settings Panel
The `VoiceSettingsPanel` component provides:
- Visual preset grid (11 presets)
- Detailed profile list with quality badges
- Advanced sliders: speed, pitch, volume, stability, similarity
- Real-time preview
- Wake word & barge-in toggles

```tsx
import { VoiceSettingsPanel } from '@/components/Controls/VoiceButton'

<VoiceSettingsPanel />
```

### VoiceButton States
```tsx
import { VoiceButton } from '@/components/Controls/VoiceButton'

// Shows: Listening (pulse), Speaking (wave), Processing (spinner), Idle
<VoiceButton size="lg" showLabel={true} />
```

## Configuration

### Environment Variables
```env
# STT
OPENAI_API_KEY=sk-...           # OpenAI Whisper API
VOSK_MODEL_PATH=/models/vosk    # Vosk model directory

# TTS
ELEVENLABS_API_KEY=...          # ElevenLabs premium voices
OPENAI_API_KEY=sk-...           # OpenAI TTS
COQUI_TTS_MODEL=xtts_v2         # Coqui model name

# Wake Word
PORCUPINE_ACCESS_KEY=...        # Picovoice Porcupine
```

### VoiceConfig Options
```python
VoiceConfig(
    # Audio
    sample_rate=16000,
    channels=1,
    chunk_size=1024,
    
    # VAD
    vad_threshold=0.5,
    vad_enabled=True,
    
    # Language
    auto_language=True,
    default_language="en",
    
    # Behavior
    barge_in_enabled=True,
    silence_timeout=3.0,
    max_utterance_length=30.0,
    
    # Enhanced TTS
    voice_preset="jarvis_classic",      # Preset name
    voice_profile_id="jarvis_prime",    # Specific profile
    tts_speed=1.0,
    tts_pitch=0.0,
    tts_volume=1.0,
    tts_stability=0.5,           # ElevenLabs
    tts_similarity_boost=0.75,   # ElevenLabs
    tts_style_exaggeration=0.0,  # ElevenLabs
    tts_normalize=True,
    tts_add_padding=True,
    tts_engine="edge_tts",       # Force engine
)
```

## API Reference

### TTS Engine
```python
# Core
tts = get_tts_engine(config)
await tts.initialize()

# Synthesis
result = await tts.synthesize(text, language, voice, preset, **kwargs)
result = await tts.synthesize_with_profile(text, profile_id, **kwargs)

# Streaming
async for chunk in tts.synthesize_streaming(text, language, voice):
    yield chunk

# Voice Management
profiles = tts.get_enhanced_profiles(language="en")
premium = tts.get_premium_profiles()
free = tts.get_free_profiles()
male = tts.get_profiles_by_gender(VoiceGender.MALE)
presets = tts.get_presets()
results = tts.search_voices(query="jarvis", premium_only=True)
```

### Voice Profiles
```python
from senses.voice_profiles import (
    get_voice_profile,
    get_voices_for_language,
    get_voice_preset,
    list_voice_presets,
    list_all_voices,
    VoiceGender, VoiceStyle, VoiceQuality,
    JARVIS_PREMIUM_VOICES,
    VOICE_PRESETS,
)

# Get profile
profile = get_voice_profile("jarvis_prime")

# Language filtering
hindi_voices = get_voices_for_language("hi")

# Presets
jarvis_preset = get_voice_preset("jarvis_classic")
all_presets = list_voice_presets()

# Enums
VoiceGender.MALE | FEMALE | NEUTRAL
VoiceStyle.NEUTRAL | CHEERFUL | CALM | PROFESSIONAL | FRIENDLY | SERIOUS | WHISPER | ENERGETIC
VoiceQuality.STANDARD | HIGH | PREMIUM | ULTRA
```

### Voice Manager
```python
manager = VoiceManager(config)
await manager.initialize()
await manager.start()

# Callbacks
manager.on_transcription(callback)
manager.on_tts_complete(callback)
manager.on_wake(callback)

# Speak
await manager.speak(text, language, voice, interrupt, preset, **kwargs)
await manager.speak_with_profile(text, profile_id, interrupt, **kwargs)

# Preset/Profile management
manager.set_voice_preset("friday_mode")
manager.set_voice_profile("jarvis_prime")
presets = manager.get_available_presets()
profiles = manager.get_available_profiles("en")
results = manager.search_profiles(gender=VoiceGender.FEMALE, style=VoiceStyle.PROFESSIONAL)

# Status
status = manager.get_status()
history = manager.get_conversation_history()

# Cleanup
await manager.stop()
```

## Quality Comparison

### Free Tier (Edge TTS) ✅
- **Cost**: $0
- **Latency**: ~200-500ms
- **Quality**: High (neural)
- **Voices**: 100+ across 70+ languages
- **Best for**: Development, personal use, multilingual

### Premium Tier (ElevenLabs) 💎
- **Cost**: $5-330/month
- **Latency**: ~100-300ms
- **Quality**: Studio (indistinguishable from human)
- **Voices**: 30+ base + unlimited clones
- **Features**: Emotional control, voice cloning, projects
- **Best for**: Production, branding, accessibility

### Local Tier (Coqui/Piper) 🏠
- **Cost**: Hardware only
- **Latency**: ~500-2000ms (GPU/CPU)
- **Quality**: Good to High
- **Privacy**: 100% offline
- **Best for**: Privacy-sensitive, offline, embedded

## Demo

```bash
cd backend/senses
python voice_demo.py
```

Output shows:
- All 20+ voice profiles
- 11 presets with details
- Multi-language support
- Synthesis with different profiles
- VoiceManager integration

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
                    VOICE MANAGER
├─────────────────────────────────────────────────────────────┤
  Wake Word → VAD → STT → LLM → TTS → Audio Output
       │         │      │      │      │
       ▼         ▼      ▼      ▼      ▼
  Porcupine  Silero  Faster-  Ollama  Edge TTS
  /Clap      VAD     Whisper  /OpenAI ElevenLabs
                         API     Coqui
└─────────────────────────────────────────────────────────────┘
```

## Performance Targets

| Metric | Target | Notes |
|--------|--------|-------|
| Wake Word Latency | <50ms | Porcupine/Clap |
| VAD Latency | <10ms | Silero VAD |
| STT Latency | <500ms | Faster-Whisper large-v3 |
| LLM Latency | <1000ms | Local Ollama |
| TTS Latency | <300ms | Edge TTS streaming |
| **End-to-End** | **<2s** | Human-like conversation |

## Troubleshooting

### No Audio Output
```bash
# Check audio devices
python -c "import pyaudio; p=pyaudio.PyAudio(); print([p.get_device_info_by_index(i) for i in range(p.get_device_count())])"

# Linux: install portaudio
sudo apt-get install portaudio19-dev

# Windows: use pipwin
pip install pipwin && pipwin install pyaudio
```

### ElevenLabs Not Working
- Verify API key in env: `ELEVENLABS_API_KEY`
- Check account has characters remaining
- Voice IDs must match your account

### Slow Synthesis
- Use Edge TTS for speed (free, fast)
- Enable streaming: `synthesize_streaming()`
- Reduce model size: `faster-whisper` medium vs large-v3

### Import Errors
```bash
# Core dependencies
pip install numpy soundfile librosa pyaudio

# STT
pip install faster-whisper

# TTS
pip install edge-tts elevenlabs openai

# VAD
pip install torch torchaudio
```

## License

MIT License - Voice profiles use Microsoft Edge TTS (free) and ElevenLabs (requires license).