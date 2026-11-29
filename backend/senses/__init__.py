"""
JARVIS OMEGA - Senses Package
==============================
Multimodal perception: Voice, Vision, Screen, Gestures, Health.
"""

from .wake_word import (
    WakeWordEngine,
    ClapDetector,
    PhraseDetector,
    WakeEvent,
    WakeSource,
    get_wake_word_engine,
    init_wake_word_engine,
    shutdown_wake_word_engine,
)

from .stt_engine import (
    STTEngine,
    FasterWhisperEngine,
    OpenAIWhisperEngine,
    VoskEngine,
    TranscriptionResult,
    StreamingTranscription,
    STTEngineType,
    get_stt_engine,
    init_stt_engine,
    shutdown_stt_engine,
)

from .tts_engine import (
    TTSEngine,
    EdgeTTSEngine,
    CoquiTTSEngine,
    ElevenLabsEngine,
    OpenAITTSEngine,
    TTSResult,
    VoiceProfile,
    TTSEngineType,
    VoiceGender,
    VoiceStyle,
    VoiceQuality,
    EnhancedVoiceProfile,
    apply_audio_effects,
    normalize_audio,
    apply_compression,
    add_silence_padding,
    get_tts_engine,
    init_tts_engine,
    shutdown_tts_engine,
    get_voice_profile,
    get_voices_for_language,
    get_voice_preset,
    list_voice_presets,
    list_all_voices,
)

from .voice_profiles import (
    VoiceGender as VPVoiceGender,
    VoiceStyle as VPVoiceStyle,
    VoiceQuality as VPVoiceQuality,
    VoiceProfile as VPVoiceProfile,
    JARVIS_PREMIUM_VOICES,
    VOICE_PRESETS,
    LANGUAGE_DEFAULTS,
    VoiceRegistry,
    get_voice_registry,
)

from .voice_manager import (
    VoiceManager,
    VoiceConfig,
    VoiceState,
    ConversationTurn,
    VADProcessor,
    get_voice_manager,
    init_voice_manager,
    shutdown_voice_manager,
)

from .vision_engine import (
    VisionEngine,
    YOLODetector,
    FaceRecognizer,
    GestureRecognizer,
    OCREngine,
    DetectedObject,
    FaceDetection,
    GestureDetection,
    VisionResult,
    VisionMode,
    get_vision_engine,
    init_vision_engine,
    shutdown_vision_engine,
)

from .screen_reader import (
    ScreenReader,
    ScreenCapturer,
    ScreenOCR,
    UIParser,
    ScreenCapture,
    ScreenRegion,
    TextRegion,
    UIElement,
    CaptureSource,
    get_screen_reader,
    init_screen_reader,
    shutdown_screen_reader,
)

from .gesture_engine import (
    GestureEngine,
    HandGestureRecognizer,
    BodyPoseRecognizer,
    GestureEvent,
    HandLandmarks,
    BodyLandmarks,
    GestureCategory,
    Handedness,
    get_gesture_engine,
    init_gesture_engine,
    shutdown_gesture_engine,
)

__all__ = [
    # Wake Word
    "WakeWordEngine",
    "ClapDetector",
    "PhraseDetector",
    "WakeEvent",
    "WakeSource",
    "get_wake_word_engine",
    "init_wake_word_engine",
    "shutdown_wake_word_engine",

    # STT
    "STTEngine",
    "FasterWhisperEngine",
    "OpenAIWhisperEngine",
    "VoskEngine",
    "TranscriptionResult",
    "StreamingTranscription",
    "STTEngineType",
    "get_stt_engine",
    "init_stt_engine",
    "shutdown_stt_engine",

    # TTS
    "TTSEngine",
    "EdgeTTSEngine",
    "CoquiTTSEngine",
    "ElevenLabsEngine",
    "OpenAITTSEngine",
    "TTSResult",
    "VoiceProfile",
    "TTSEngineType",
    "VoiceGender",
    "VoiceStyle",
    "VoiceQuality",
    "EnhancedVoiceProfile",
    "apply_audio_effects",
    "normalize_audio",
    "apply_compression",
    "add_silence_padding",
    "get_tts_engine",
    "init_tts_engine",
    "shutdown_tts_engine",
    "get_voice_profile",
    "get_voices_for_language",
    "get_voice_preset",
    "list_voice_presets",
    "list_all_voices",

    # Voice Profiles (Enhanced)
    "VPVoiceGender",
    "VPVoiceStyle",
    "VPVoiceQuality",
    "VPVoiceProfile",
    "JARVIS_PREMIUM_VOICES",
    "VOICE_PRESETS",
    "LANGUAGE_DEFAULTS",
    "VoiceRegistry",
    "get_voice_registry",

    # Voice Manager
    "VoiceManager",
    "VoiceConfig",
    "VoiceState",
    "ConversationTurn",
    "VADProcessor",
    "get_voice_manager",
    "init_voice_manager",
    "shutdown_voice_manager",

    # Vision
    "VisionEngine",
    "YOLODetector",
    "FaceRecognizer",
    "GestureRecognizer",
    "OCREngine",
    "DetectedObject",
    "FaceDetection",
    "GestureDetection",
    "VisionResult",
    "VisionMode",
    "get_vision_engine",
    "init_vision_engine",
    "shutdown_vision_engine",

    # Screen Reader
    "ScreenReader",
    "ScreenCapturer",
    "ScreenOCR",
    "UIParser",
    "ScreenCapture",
    "ScreenRegion",
    "TextRegion",
    "UIElement",
    "CaptureSource",
    "get_screen_reader",
    "init_screen_reader",
    "shutdown_screen_reader",

    # Gesture
    "GestureEngine",
    "HandGestureRecognizer",
    "BodyPoseRecognizer",
    "GestureEvent",
    "HandLandmarks",
    "BodyLandmarks",
    "GestureCategory",
    "Handedness",
    "get_gesture_engine",
    "init_gesture_engine",
    "shutdown_gesture_engine",
]