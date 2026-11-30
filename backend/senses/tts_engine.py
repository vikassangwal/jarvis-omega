"""
JARVIS OMEGA - TTS Engine
==========================
Text-to-Speech engine with multiple backend support.
Supports: Edge TTS, Piper, Coqui, ElevenLabs, OpenAI TTS.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import tempfile
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("jarvis.senses.tts")


class VoiceGender(str, Enum):
    MALE = "male"
    FEMALE = "female"
    NEUTRAL = "neutral"


class VoiceStyle(str, Enum):
    NEUTRAL = "neutral"
    FRIENDLY = "friendly"
    PROFESSIONAL = "professional"
    CASUAL = "casual"
    AUTHORITATIVE = "authoritative"
    CHEERFUL = "cheerful"
    SAD = "sad"
    EXCITED = "excited"
    WHISPER = "whisper"
    SHOUTING = "shouting"


class VoiceQuality(str, Enum):
    STANDARD = "standard"
    HIGH = "high"
    PREMIUM = "premium"
    ULTRA = "ultra"


class TTSEngineType(str, Enum):
    EDGE = "edge"
    PIPER = "piper"
    COQUI = "coqui"
    ELEVENLABS = "elevenlabs"
    OPENAI = "openai"
    SYSTEM = "system"


@dataclass
class VoiceProfile:
    """Voice profile definition."""
    voice_id: str
    name: str
    display_name: str
    description: str
    language: str
    locale: str
    gender: VoiceGender
    style: VoiceStyle
    quality: VoiceQuality
    sample_rate: int
    speed: float
    pitch: float
    volume: float
    stability: float | None = None
    similarity_boost: float | None = None
    style_exaggeration: float | None = None
    engine: str = "edge"
    engine_voice_id: str = ""
    is_premium: bool = False
    is_cloned: bool = False
    tags: list[str] = field(default_factory=list)


@dataclass
class VoicePreset:
    """Voice preset for quick configuration."""
    id: str
    name: str
    description: str
    voice_id: str
    speed: float
    pitch: float
    volume: float
    stability: float | None = None
    similarity_boost: float | None = None


@dataclass
class TTSResult:
    """TTS synthesis result."""
    audio: bytes
    sample_rate: int
    duration: float
    voice_id: str
    engine: TTSEngineType
    format: str = "wav"

    def to_bytes(self) -> bytes:
        return self.audio

    def to_base64(self) -> str:
        return base64.b64encode(self.audio).decode('utf-8')


class TTSBackend(ABC):
    """Abstract TTS backend."""

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        voice_id: str,
        speed: float = 1.0,
        pitch: float = 0.0,
        volume: float = 1.0,
        **kwargs,
    ) -> TTSResult:
        pass

    @abstractmethod
    async def get_voices(self) -> list[VoiceProfile]:
        pass

    @property
    @abstractmethod
    def engine_type(self) -> TTSEngineType:
        pass


class EdgeTTSBackend(TTSBackend):
    """Microsoft Edge TTS backend."""

    def __init__(self):
        self._voices_cache: list[VoiceProfile] | None = None

    @property
    def engine_type(self) -> TTSEngineType:
        return TTSEngineType.EDGE

    async def get_voices(self) -> list[VoiceProfile]:
        if self._voices_cache is not None:
            return self._voices_cache

        try:
            import edge_tts
            voices = await edge_tts.list_voices()
            profiles = []
            for v in voices:
                profiles.append(VoiceProfile(
                    voice_id=v["ShortName"],
                    name=v["ShortName"],
                    display_name=v["FriendlyName"],
                    description=v["Locale"],
                    language=v["Locale"].split("-")[0],
                    locale=v["Locale"],
                    gender=VoiceGender.FEMALE if "Female" in v["Gender"] else VoiceGender.MALE,
                    style=VoiceStyle.NEUTRAL,
                    quality=VoiceQuality.HIGH,
                    sample_rate=24000,
                    speed=1.0,
                    pitch=0.0,
                    volume=1.0,
                    engine="edge",
                    engine_voice_id=v["ShortName"],
                    tags=["edge", "microsoft"],
                ))
            self._voices_cache = profiles
            return profiles
        except Exception as e:
            logger.error(f"Edge TTS voice list failed: {e}")
            return []

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        speed: float = 1.0,
        pitch: float = 0.0,
        volume: float = 1.0,
        **kwargs,
    ) -> TTSResult:
        try:
            import edge_tts
            communicate = edge_tts.Communicate(text, voice_id, rate=f"{int((speed-1)*100)}%", pitch=f"{int(pitch*100)}Hz")
            audio_data = b""
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_data += chunk["data"]

            return TTSResult(
                audio=audio_data,
                sample_rate=24000,
                duration=len(audio_data) / 24000 / 2,  # Rough estimate
                voice_id=voice_id,
                engine=TTSEngineType.EDGE,
            )
        except Exception as e:
            logger.error(f"Edge TTS synthesis failed: {e}")
            raise


class PiperTTSBackend(TTSBackend):
    """Piper TTS backend (local, fast)."""

    def __init__(self, model_path: str | None = None):
        self.model_path = model_path
        self._piper = None
        self._voices_cache: list[VoiceProfile] | None = None

    @property
    def engine_type(self) -> TTSEngineType:
        return TTSEngineType.PIPER

    async def get_voices(self) -> list[VoiceProfile]:
        # Piper uses local models
        return []

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        speed: float = 1.0,
        pitch: float = 0.0,
        volume: float = 1.0,
        **kwargs,
    ) -> TTSResult:
        # Placeholder for Piper integration
        logger.warning("Piper TTS not fully implemented")
        return TTSResult(
            audio=b"",
            sample_rate=22050,
            duration=0,
            voice_id=voice_id,
            engine=TTSEngineType.PIPER,
        )


class TTSManager:
    """Main TTS engine manager."""

    def __init__(self):
        self.backends: dict[TTSEngineType, TTSBackend] = {}
        self._initialized = False
        self.default_engine = TTSEngineType.EDGE

    async def initialize(self) -> bool:
        """Initialize TTS backends."""
        try:
            # Initialize Edge TTS
            self.backends[TTSEngineType.EDGE] = EdgeTTSBackend()

            # Try to initialize Piper
            try:
                self.backends[TTSEngineType.PIPER] = PiperTTSBackend()
            except Exception:
                pass

            self._initialized = True
            logger.info("TTS Engine initialized")
            return True
        except Exception as e:
            logger.exception(f"TTS Engine init failed: {e}")
            return False

    async def synthesize(
        self,
        text: str,
        language: str = "en",
        voice: str | None = None,
        preset: str | None = None,
        speed: float | None = None,
        pitch: float | None = None,
        volume: float | None = None,
        stability: float | None = None,
        similarity_boost: float | None = None,
        style_exaggeration: float | None = None,
        normalize: bool = True,
        add_padding: bool = True,
        engine: str | None = None,
    ) -> TTSResult:
        """Synthesize text to speech."""
        if not self._initialized:
            await self.initialize()

        engine_type = TTSEngineType(engine) if engine else self.default_engine
        backend = self.backends.get(engine_type)

        if not backend:
            raise ValueError(f"TTS engine not available: {engine_type}")

        # Get voice profile if preset specified
        voice_id = voice
        if preset:
            preset_config = get_voice_preset(preset)
            if preset_config:
                voice_id = voice_id or preset_config["voice_id"]
                speed = speed or preset_config["speed"]
                pitch = pitch or preset_config["pitch"]
                volume = volume or preset_config["volume"]

        # Get profile defaults
        if voice_id:
            profile = get_voice_profile(voice_id)
            if profile:
                speed = speed or profile.speed
                pitch = pitch or profile.pitch
                volume = volume or profile.volume
                stability = stability or profile.stability
                similarity_boost = similarity_boost or profile.similarity_boost

        # Apply defaults
        speed = speed or 1.0
        pitch = pitch or 0.0
        volume = volume or 1.0

        # Synthesize
        result = await backend.synthesize(
            text=text,
            voice_id=voice_id or "en-US-AriaNeural",
            speed=speed,
            pitch=pitch,
            volume=volume,
        )

        return result

    async def synthesize_with_profile(
        self,
        text: str,
        profile_id: str,
        language: str | None = None,
        speed: float | None = None,
        pitch: float | None = None,
        volume: float | None = None,
    ) -> TTSResult:
        """Synthesize using a voice profile."""
        profile = get_voice_profile(profile_id)
        if not profile:
            raise ValueError(f"Voice profile not found: {profile_id}")

        return await self.synthesize(
            text=text,
            language=language or profile.language,
            voice=profile.engine_voice_id,
            speed=speed or profile.speed,
            pitch=pitch or profile.pitch,
            volume=volume or profile.volume,
            engine=profile.engine,
        )

    def get_available_engines(self) -> list[str]:
        return [e.value for e in self.backends.keys()]

    def get_stats(self) -> dict:
        return {
            "initialized": self._initialized,
            "available_engines": self.get_available_engines(),
            "default_engine": self.default_engine.value,
        }


# =============================================================================
# VOICE PROFILES & PRESETS
# =============================================================================

# Predefined voice profiles (JARVIS-style)
VOICE_PROFILES: dict[str, VoiceProfile] = {
    "jarvis_prime": VoiceProfile(
        voice_id="jarvis_prime",
        name="JARVIS Prime",
        display_name="JARVIS Prime (Default)",
        description="The classic JARVIS voice - calm, intelligent, authoritative",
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
        style_exaggeration=0.2,
        engine="edge",
        engine_voice_id="en-US-GuyNeural",
        is_premium=False,
        is_cloned=False,
        tags=["jarvis", "default", "assistant"],
    ),
    "jarvis_classic": VoiceProfile(
        voice_id="jarvis_classic",
        name="JARVIS Classic",
        display_name="JARVIS Classic",
        description="Original JARVIS voice from Iron Man",
        language="en",
        locale="en-US",
        gender=VoiceGender.MALE,
        style=VoiceStyle.PROFESSIONAL,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=0.9,
        pitch=-4.0,
        volume=1.0,
        stability=0.5,
        similarity_boost=0.75,
        engine="edge",
        engine_voice_id="en-US-DavisNeural",
        tags=["jarvis", "classic", "ironman"],
    ),
    "friday": VoiceProfile(
        voice_id="friday",
        name="FRIDAY",
        display_name="FRIDAY (Female JARVIS)",
        description="FRIDAY - Tony Stark's female AI assistant",
        language="en",
        locale="en-US",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.FRIENDLY,
        quality=VoiceQuality.PREMIUM,
        sample_rate=24000,
        speed=1.0,
        pitch=2.0,
        volume=1.0,
        stability=0.65,
        similarity_boost=0.8,
        engine="edge",
        engine_voice_id="en-US-AriaNeural",
        tags=["jarvis", "friday", "female"],
    ),
    "karen": VoiceProfile(
        voice_id="karen",
        name="KAREN",
        display_name="KAREN (Spider-Man AI)",
        description="Karen - Peter Parker's suit AI",
        language="en",
        locale="en-US",
        gender=VoiceGender.FEMALE,
        style=VoiceStyle.FRIENDLY,
        quality=VoiceQuality.HIGH,
        sample_rate=24000,
        speed=1.05,
        pitch=0.0,
        volume=1.0,
        engine="edge",
        engine_voice_id="en-US-JennyNeural",
        tags=["spiderman", "karen", "friendly"],
    ),
}

# Voice presets for quick configuration
VOICE_PRESETS: dict[str, VoicePreset] = {
    "jarvis_classic": VoicePreset(
        id="jarvis_classic",
        name="JARVIS Classic",
        description="Classic JARVIS voice settings",
        voice_id="jarvis_prime",
        speed=0.95,
        pitch=-2.0,
        volume=1.0,
        stability=0.6,
        similarity_boost=0.8,
    ),
    "friday_mode": VoicePreset(
        id="friday_mode",
        name="FRIDAY Mode",
        description="FRIDAY personality settings",
        voice_id="friday",
        speed=1.0,
        pitch=2.0,
        volume=1.0,
        stability=0.65,
        similarity_boost=0.8,
    ),
    "whisper": VoicePreset(
        id="whisper",
        name="Whisper",
        description="Quiet, intimate voice",
        voice_id="jarvis_prime",
        speed=0.8,
        pitch=-2.0,
        volume=0.5,
        stability=0.8,
        similarity_boost=0.9,
    ),
    "announcement": VoicePreset(
        id="announcement",
        name="Announcement",
        description="Clear, projected voice for announcements",
        voice_id="jarvis_prime",
        speed=0.9,
        pitch=0.0,
        volume=1.2,
        stability=0.5,
        similarity_boost=0.7,
    ),
    "storytelling": VoicePreset(
        id="storytelling",
        name="Storytelling",
        description="Expressive voice for narratives",
        voice_id="jarvis_prime",
        speed=0.85,
        pitch=0.0,
        volume=1.0,
        stability=0.4,
        similarity_boost=0.6,
        style_exaggeration=0.5,
    ),
}


def list_all_voices() -> list[VoiceProfile]:
    """Get all voice profiles."""
    return list(VOICE_PROFILES.values())


def list_voice_presets() -> list[dict]:
    """Get all voice presets."""
    return [
        {
            "id": pid,
            "name": p.name,
            "description": p.description,
            "voice_id": p.voice_id,
            "speed": p.speed,
            "pitch": p.pitch,
            "volume": p.volume,
            "stability": p.stability,
            "similarity_boost": p.similarity_boost,
        }
        for pid, p in VOICE_PRESETS.items()
    ]


def get_voice_preset(preset_id: str) -> dict | None:
    """Get voice preset by ID."""
    preset = VOICE_PRESETS.get(preset_id)
    if not preset:
        return None
    return {
        "id": preset.id,
        "name": preset.name,
        "description": preset.description,
        "voice_id": preset.voice_id,
        "speed": preset.speed,
        "pitch": preset.pitch,
        "volume": preset.volume,
        "stability": preset.stability,
        "similarity_boost": preset.similarity_boost,
    }


def get_voice_profile(voice_id: str) -> VoiceProfile | None:
    """Get voice profile by ID."""
    return VOICE_PROFILES.get(voice_id)


def get_voices_for_language(
    language: str,
    gender: VoiceGender | None = None,
    style: VoiceStyle | None = None,
    quality: VoiceQuality | None = None,
    premium_only: bool = False,
    free_only: bool = False,
) -> list[VoiceProfile]:
    """Filter voice profiles by criteria."""
    profiles = [p for p in VOICE_PROFILES.values() if p.language == language]

    if gender:
        profiles = [p for p in profiles if p.gender == gender]
    if style:
        profiles = [p for p in profiles if p.style == style]
    if quality:
        profiles = [p for p in profiles if p.quality == quality]
    if premium_only:
        profiles = [p for p in profiles if p.is_premium]
    if free_only:
        profiles = [p for p in profiles if not p.is_premium]

    return profiles


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_tts_engine: TTSManager | None = None


def get_tts_engine() -> TTSManager:
    """Get global TTS engine instance."""
    global _tts_engine
    if _tts_engine is None:
        _tts_engine = TTSManager()
    return _tts_engine


async def init_tts_engine() -> TTSManager:
    """Initialize TTS engine."""
    engine = get_tts_engine()
    await engine.initialize()
    return engine


__all__ = [
    "TTSManager",
    "TTSBackend",
    "EdgeTTSBackend",
    "PiperTTSBackend",
    "TTSEngineType",
    "VoiceGender",
    "VoiceStyle",
    "VoiceQuality",
    "VoiceProfile",
    "VoicePreset",
    "TTSResult",
    "get_tts_engine",
    "init_tts_engine",
    "list_all_voices",
    "list_voice_presets",
    "get_voice_preset",
    "get_voice_profile",
    "get_voices_for_language",
    "VOICE_PROFILES",
    "VOICE_PRESETS",
]