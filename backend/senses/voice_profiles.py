"""
JARVIS OMEGA - Voice Profiles & Quality Enhancement
====================================================
Premium voice profiles with natural-sounding configurations,
emotional expression, and language-specific optimizations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
import json


class VoiceGender(Enum):
    MALE = "male"
    FEMALE = "female"
    NEUTRAL = "neutral"


class VoiceStyle(Enum):
    NEUTRAL = "neutral"
    CHEERFUL = "cheerful"
    CALM = "calm"
    PROFESSIONAL = "professional"
    FRIENDLY = "friendly"
    SERIOUS = "serious"
    WHISPER = "whisper"
    ENERGETIC = "energetic"


class VoiceQuality(Enum):
    STANDARD = "standard"      # Edge TTS
    HIGH = "high"              # OpenAI TTS / ElevenLabs
    PREMIUM = "premium"        # ElevenLabs v2 / Custom cloned
    ULTRA = "ultra"            # Custom trained / Studio quality


@dataclass
class VoiceProfile:
    """Enhanced voice profile with quality settings."""
    # Identity
    voice_id: str
    name: str
    display_name: str
    description: str = ""

    # Language & Locale
    language: str = "en"
    locale: str = "en-US"

    # Voice Characteristics
    gender: VoiceGender = VoiceGender.NEUTRAL
    style: VoiceStyle = VoiceStyle.NEUTRAL
    quality: VoiceQuality = VoiceQuality.STANDARD

    # Audio Parameters
    sample_rate: int = 24000
    speed: float = 1.0
    pitch: float = 0.0  # -20 to +20 semitones
    volume: float = 1.0

    # Advanced Settings
    stability: float = 0.5       # 0-1 (ElevenLabs)
    similarity_boost: float = 0.75  # 0-1 (ElevenLabs)
    style_exaggeration: float = 0.0  # 0-1 (ElevenLabs)
    use_speaker_boost: bool = True

    # Engine Specific
    engine: str = "edge_tts"
    engine_voice_id: str = ""

    # Metadata
    is_premium: bool = False
    is_cloned: bool = False
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "voice_id": self.voice_id,
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "language": self.language,
            "locale": self.locale,
            "gender": self.gender.value,
            "style": self.style.value,
            "quality": self.quality.value,
            "sample_rate": self.sample_rate,
            "speed": self.speed,
            "pitch": self.pitch,
            "volume": self.volume,
            "stability": self.stability,
            "similarity_boost": self.similarity_boost,
            "style_exaggeration": self.style_exaggeration,
            "use_speaker_boost": self.use_speaker_boost,
            "engine": self.engine,
            "engine_voice_id": self.engine_voice_id,
            "is_premium": self.is_premium,
            "is_cloned": self.is_cloned,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "VoiceProfile":
        return cls(
            voice_id=data["voice_id"],
            name=data["name"],
            display_name=data["display_name"],
            description=data["description"],
            language=data["language"],
            locale=data["locale"],
            gender=VoiceGender(data.get("gender", "neutral")),
            style=VoiceStyle(data.get("style", "neutral")),
            quality=VoiceQuality(data.get("quality", "standard")),
            sample_rate=data.get("sample_rate", 24000),
            speed=data.get("speed", 1.0),
            pitch=data.get("pitch", 0.0),
            volume=data.get("volume", 1.0),
            stability=data.get("stability", 0.5),
            similarity_boost=data.get("similarity_boost", 0.75),
            style_exaggeration=data.get("style_exaggeration", 0.0),
            use_speaker_boost=data.get("use_speaker_boost", True),
            engine=data.get("engine", "edge_tts"),
            engine_voice_id=data.get("engine_voice_id", ""),
            is_premium=data.get("is_premium", False),
            is_cloned=data.get("is_cloned", False),
            tags=data.get("tags", []),
        )


# =============================================================================
# PREMIUM VOICE PROFILES - Curated for JARVIS
# =============================================================================

JARVIS_PREMIUM_VOICES = {
    # --- ENGLISH (US) ---
    "jarvis_prime": VoiceProfile(
        voice_id="jarvis_prime",
        name="JARVIS Prime",
        display_name="JARVIS Prime (Male, Professional)",
        description="The iconic JARVIS voice - professional, calm, authoritative",
        language="en",
        locale="en-US",
        gender=VoiceGender.MALE,
        style=VoiceStyle.PROFESSIONAL,
        quality=VoiceQuality.PREMIUM,
        sample_rate=24000,
        speed=0.95,
        pitch=-2.0,
        volume=1.0,
        stability=0.6,
        similarity_boost=0.8,
        style_exaggeration=0.1,
        engine="elevenlabs",
        engine_voice_id="pNInz6obpgDQGcFmaJgB",  # Adam - deep, professional
        is_premium=True,
        tags=["jarvis", "iconic", "professional", "male"],
    ),

    "jarvis_vision": VoiceProfile(
        voice_id="jarvis_vision",
        name="JARVIS Vision",
        display_name="JARVIS Vision (Male, Warm)",
        description="Warm, approachable JARVIS variant for daily use",
        language="en",
        locale="en-US",
        gender=VoiceGender.MALE,
        style=VoiceStyle.FRIENDLY,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=1.0,
        pitch=-1.0,
        volume=1.0,
        stability=0.5,
        similarity_boost=0.75,
        engine="elevenlabs",
        engine_voice_id="VR6AewLTigWG4xSOukaG",  # Arnold - warm, friendly
        is_premium=True,
        tags=["jarvis", "friendly", "warm", "male"],
    ),

    "friday": VoiceProfile(
        voice_id="friday",
        name="FRIDAY",
        display_name="FRIDAY (Female, Efficient)",
        description="FRIDAY - Tony Stark's second AI, efficient and sharp",
        language="en",
        locale="en-US",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.PROFESSIONAL,
        quality=VoiceQuality.PREMIUM,
        sample_rate=24000,
        speed=1.05,
        pitch=1.0,
        volume=1.0,
        stability=0.55,
        similarity_boost=0.78,
        engine="elevenlabs",
        engine_voice_id="EXAVITQu4vr4xnSDxMaL",  # Bella - professional female
        is_premium=True,
        tags=["friday", "female", "efficient", "sharp"],
    ),

    "edith": VoiceProfile(
        voice_id="edith",
        name="E.D.I.T.H.",
        display_name="E.D.I.T.H. (Female, Tactical)",
        description="Tactical, precise, military-grade assistant voice",
        language="en",
        locale="en-US",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.SERIOUS,
        quality=VoiceQuality.PREMIUM,
        sample_rate=24000,
        speed=1.0,
        pitch=0.0,
        volume=1.0,
        stability=0.7,
        similarity_boost=0.85,
        engine="elevenlabs",
        engine_voice_id="MF3mGyEYCl7XYWbV9V6O",  # Nicole - serious, clear
        is_premium=True,
        tags=["edith", "tactical", "military", "precise"],
    ),

    # --- EDGE TTS HIGH QUALITY (FREE) ---
    "edge_aria": VoiceProfile(
        voice_id="edge_aria",
        name="Aria (Edge)",
        display_name="Aria - Natural Female (Free)",
        description="Microsoft's best neural female voice - natural and expressive",
        language="en",
        locale="en-US",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=1.0,
        pitch=0.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="en-US-AriaNeural",
        tags=["free", "natural", "female", "microsoft"],
    ),

    "edge_guy": VoiceProfile(
        voice_id="edge_guy",
        name="Guy (Edge)",
        display_name="Guy - Natural Male (Free)",
        description="Microsoft's best neural male voice - clear and professional",
        language="en",
        locale="en-US",
        gender=VoiceGender.MALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=1.0,
        pitch=0.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="en-US-GuyNeural",
        tags=["free", "natural", "male", "microsoft"],
    ),

    "edge_jenny": VoiceProfile(
        voice_id="edge_jenny",
        name="Jenny (Edge)",
        display_name="Jenny - Cheerful Female (Free)",
        description="Bright, cheerful voice for casual interactions",
        language="en",
        locale="en-US",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.CHEERFUL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=1.05,
        pitch=2.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="en-US-JennyNeural",
        tags=["free", "cheerful", "female", "casual"],
    ),

    "edge_davis": VoiceProfile(
        voice_id="edge_davis",
        name="Davis (Edge)",
        display_name="Davis - Calm Male (Free)",
        description="Calm, measured male voice for professional use",
        language="en",
        locale="en-US",
        gender=VoiceGender.MALE,
        style=VoiceStyle.CALM,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=0.95,
        pitch=-1.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="en-US-DavisNeural",
        tags=["free", "calm", "male", "professional"],
    ),

    # --- BRITISH ENGLISH ---
    "edge_libby": VoiceProfile(
        voice_id="edge_libby",
        name="Libby (Edge UK)",
        display_name="Libby - British Female (Free)",
        description="Elegant British female voice",
        language="en",
        locale="en-GB",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.PROFESSIONAL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=0.98,
        pitch=0.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="en-GB-LibbyNeural",
        tags=["free", "british", "female", "elegant"],
    ),

    "edge_ryan": VoiceProfile(
        voice_id="edge_ryan",
        name="Ryan (Edge UK)",
        display_name="Ryan - British Male (Free)",
        description="Distinguished British male voice",
        language="en",
        locale="en-GB",
        gender=VoiceGender.MALE,
        style=VoiceStyle.PROFESSIONAL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=0.98,
        pitch=-1.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="en-GB-RyanNeural",
        tags=["free", "british", "male", "distinguished"],
    ),

    # --- HINDI ---
    "edge_swara": VoiceProfile(
        voice_id="edge_swara",
        name="Swara (Hindi)",
        display_name="Swara - Hindi Female (Free)",
        description="Natural Hindi female voice",
        language="hi",
        locale="hi-IN",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=1.0,
        pitch=0.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="hi-IN-SwaraNeural",
        tags=["free", "hindi", "female", "india"],
    ),

    "edge_madhur": VoiceProfile(
        voice_id="edge_madhur",
        name="Madhur (Hindi)",
        display_name="Madhur - Hindi Male (Free)",
        description="Natural Hindi male voice",
        language="hi",
        locale="hi-IN",
        gender=VoiceGender.MALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=1.0,
        pitch=0.0,
        volume=1.0,
        engine="edge_tts",
        engine_voice_id="hi-IN-MadhurNeural",
        tags=["free", "hindi", "male", "india"],
    ),

    # --- SPANISH ---
    "edge_elvira": VoiceProfile(
        voice_id="edge_elvira",
        name="Elvira (Spanish)",
        display_name="Elvira - Spanish Female (Free)",
        language="es",
        locale="es-ES",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        engine="edge_tts",
        engine_voice_id="es-ES-ElviraNeural",
        tags=["free", "spanish", "female"],
    ),

    # --- FRENCH ---
    "edge_denise": VoiceProfile(
        voice_id="edge_denise",
        name="Denise (French)",
        display_name="Denise - French Female (Free)",
        language="fr",
        locale="fr-FR",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        engine="edge_tts",
        engine_voice_id="fr-FR-DeniseNeural",
        tags=["free", "french", "female"],
    ),

    # --- GERMAN ---
    "edge_katja": VoiceProfile(
        voice_id="edge_katja",
        name="Katja (German)",
        display_name="Katja - German Female (Free)",
        language="de",
        locale="de-DE",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        engine="edge_tts",
        engine_voice_id="de-DE-KatjaNeural",
        tags=["free", "german", "female"],
    ),

    # --- JAPANESE ---
    "edge_nanami": VoiceProfile(
        voice_id="edge_nanami",
        name="Nanami (Japanese)",
        display_name="Nanami - Japanese Female (Free)",
        language="ja",
        locale="ja-JP",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        engine="edge_tts",
        engine_voice_id="ja-JP-NanamiNeural",
        tags=["free", "japanese", "female"],
    ),

    # --- CHINESE ---
    "edge_xiaoxiao": VoiceProfile(
        voice_id="edge_xiaoxiao",
        name="Xiaoxiao (Chinese)",
        display_name="Xiaoxiao - Chinese Female (Free)",
        language="zh",
        locale="zh-CN",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.NEUTRAL,
        quality=VoiceQuality.HIGH,
        engine="edge_tts",
        engine_voice_id="zh-CN-XiaoxiaoNeural",
        tags=["free", "chinese", "female"],
    ),
}


# =============================================================================
# VOICE PRESETS - Quick configurations for different scenarios
# =============================================================================

VOICE_PRESETS = {
    "default": {
        "name": "Default (Balanced)",
        "description": "Balanced settings for general use",
        "voice_id": "edge_aria",
        "speed": 1.0,
        "pitch": 0.0,
        "volume": 1.0,
    },

    "jarvis_classic": {
        "name": "JARVIS Classic",
        "description": "The classic JARVIS experience - professional male voice",
        "voice_id": "jarvis_prime",
        "speed": 0.95,
        "pitch": -2.0,
        "volume": 1.0,
        "stability": 0.6,
        "similarity_boost": 0.8,
    },

    "jarvis_warm": {
        "name": "JARVIS Warm",
        "description": "Friendly, approachable JARVIS variant",
        "voice_id": "jarvis_vision",
        "speed": 1.0,
        "pitch": -1.0,
        "volume": 1.0,
        "stability": 0.5,
        "similarity_boost": 0.75,
    },

    "friday_mode": {
        "name": "FRIDAY Mode",
        "description": "Sharp, efficient female assistant",
        "voice_id": "friday",
        "speed": 1.05,
        "pitch": 1.0,
        "volume": 1.0,
        "stability": 0.55,
        "similarity_boost": 0.78,
    },

    "tactical": {
        "name": "Tactical (E.D.I.T.H.)",
        "description": "Military-grade precision voice",
        "voice_id": "edith",
        "speed": 1.0,
        "pitch": 0.0,
        "volume": 1.0,
        "stability": 0.7,
        "similarity_boost": 0.85,
    },

    "casual": {
        "name": "Casual Friendly",
        "description": "Cheerful, conversational tone",
        "voice_id": "edge_jenny",
        "speed": 1.05,
        "pitch": 2.0,
        "volume": 1.0,
    },

    "professional": {
        "name": "Professional",
        "description": "Calm, measured for business use",
        "voice_id": "edge_davis",
        "speed": 0.95,
        "pitch": -1.0,
        "volume": 1.0,
    },

    "british": {
        "name": "British Gentleman",
        "description": "Distinguished British male voice",
        "voice_id": "edge_ryan",
        "speed": 0.98,
        "pitch": -1.0,
        "volume": 1.0,
    },

    "whisper": {
        "name": "Whisper Mode",
        "description": "Quiet, intimate for late night",
        "voice_id": "edge_aria",
        "speed": 0.85,
        "pitch": -3.0,
        "volume": 0.5,
    },

    "energetic": {
        "name": "Energetic",
        "description": "High energy for motivation",
        "voice_id": "edge_jenny",
        "speed": 1.15,
        "pitch": 3.0,
        "volume": 1.0,
    },

    "accessibility": {
        "name": "Accessibility (Slow & Clear)",
        "description": "Slower, clearer for accessibility needs",
        "voice_id": "edge_guy",
        "speed": 0.8,
        "pitch": 0.0,
        "volume": 1.0,
    },
}


# =============================================================================
# LANGUAGE-DEFAULT VOICE MAPPING
# =============================================================================

LANGUAGE_DEFAULTS = {
    "en": ["jarvis_prime", "jarvis_vision", "friday", "edith", "edge_aria", "edge_guy", "edge_jenny", "edge_davis"],
    "en-US": ["jarvis_prime", "jarvis_vision", "friday", "edith", "edge_aria", "edge_guy", "edge_jenny", "edge_davis"],
    "en-GB": ["edge_libby", "edge_ryan"],
    "hi": ["edge_swara", "edge_madhur"],
    "hi-IN": ["edge_swara", "edge_madhur"],
    "es": ["edge_elvira"],
    "es-ES": ["edge_elvira"],
    "es-MX": ["edge_elvira"],
    "fr": ["edge_denise"],
    "fr-FR": ["edge_denise"],
    "de": ["edge_katja"],
    "de-DE": ["edge_katja"],
    "ja": ["edge_nanami"],
    "ja-JP": ["edge_nanami"],
    "zh": ["edge_xiaoxiao"],
    "zh-CN": ["edge_xiaoxiao"],
    "ar": [],
    "ru": [],
    "pt": [],
    "it": [],
    "ko": [],
}


# =============================================================================
# VOICE REGISTRY & MANAGEMENT
# =============================================================================

class VoiceRegistry:
    """Central registry for all voice profiles."""

    def __init__(self):
        self.profiles: dict[str, VoiceProfile] = {}
        self._load_defaults()

    def _load_defaults(self) -> None:
        for profile in JARVIS_PREMIUM_VOICES.values():
            self.register(profile)

    def register(self, profile: VoiceProfile) -> None:
        self.profiles[profile.voice_id] = profile

    def get(self, voice_id: str) -> VoiceProfile | None:
        return self.profiles.get(voice_id)

    def get_by_language(self, language: str) -> list[VoiceProfile]:
        voice_ids = LANGUAGE_DEFAULTS.get(language, [])
        return [self.profiles[vid] for vid in voice_ids if vid in self.profiles]

    def get_by_quality(self, quality: VoiceQuality) -> list[VoiceProfile]:
        return [p for p in self.profiles.values() if p.quality == quality]

    def get_by_gender(self, gender: VoiceGender) -> list[VoiceProfile]:
        return [p for p in self.profiles.values() if p.gender == gender]

    def get_by_style(self, style: VoiceStyle) -> list[VoiceProfile]:
        return [p for p in self.profiles.values() if p.style == style]

    def get_premium(self) -> list[VoiceProfile]:
        return [p for p in self.profiles.values() if p.is_premium]

    def get_free(self) -> list[VoiceProfile]:
        return [p for p in self.profiles.values() if not p.is_premium]

    def all(self) -> list[VoiceProfile]:
        return list(self.profiles.values())

    def get_preset(self, preset_name: str) -> dict | None:
        return VOICE_PRESETS.get(preset_name)

    def list_presets(self) -> list[dict]:
        return [
            {"id": k, "name": v["name"], "description": v["description"]}
            for k, v in VOICE_PRESETS.items()
        ]


# Global registry
_voice_registry: VoiceRegistry | None = None


def get_voice_registry() -> VoiceRegistry:
    global _voice_registry
    if _voice_registry is None:
        _voice_registry = VoiceRegistry()
    return _voice_registry


def get_voice_profile(voice_id: str) -> VoiceProfile | None:
    return get_voice_registry().get(voice_id)


def get_voices_for_language(language: str) -> list[VoiceProfile]:
    return get_voice_registry().get_by_language(language)


def get_voice_preset(preset_name: str) -> dict | None:
    return get_voice_registry().get_preset(preset_name)


def list_voice_presets() -> list[dict]:
    return get_voice_registry().list_presets()


def list_all_voices() -> list[VoiceProfile]:
    return get_voice_registry().all()


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "VoiceGender",
    "VoiceStyle",
    "VoiceQuality",
    "VoiceProfile",
    "JARVIS_PREMIUM_VOICES",
    "VOICE_PRESETS",
    "LANGUAGE_DEFAULTS",
    "VoiceRegistry",
    "get_voice_registry",
    "get_voice_profile",
    "get_voices_for_language",
    "get_voice_preset",
    "list_voice_presets",
    "list_all_voices",
]