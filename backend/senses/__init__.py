"""
JARVIS OMEGA - Senses Module
=============================
Voice, vision, and sensory processing.
"""

from .voice_engine import VoiceEngine, VoiceEngineConfig, create_voice_engine
from .vision_engine import VisionEngine, VisionEngineConfig, create_vision_engine
from .voice_manager import VoiceManager, VoiceConfig, get_voice_manager, init_voice_manager
from .tts_engine import (
    get_tts_engine,
    init_tts_engine,
    list_all_voices,
    list_voice_presets,
    get_voice_preset,
    get_voice_profile,
    get_voices_for_language,
    VoiceGender,
    VoiceStyle,
    VoiceQuality,
)
from .stt_engine import get_stt_engine, init_stt_engine
from .wake_word import WakeWordDetector, WakeWordConfig

__all__ = [
    "VoiceEngine",
    "VoiceEngineConfig",
    "create_voice_engine",
    "VisionEngine",
    "VisionEngineConfig",
    "create_vision_engine",
    "VoiceManager",
    "VoiceConfig",
    "get_voice_manager",
    "init_voice_manager",
    "get_tts_engine",
    "init_tts_engine",
    "list_all_voices",
    "list_voice_presets",
    "get_voice_preset",
    "get_voice_profile",
    "get_voices_for_language",
    "VoiceGender",
    "VoiceStyle",
    "VoiceQuality",
    "get_stt_engine",
    "init_stt_engine",
    "WakeWordDetector",
    "WakeWordConfig",
]