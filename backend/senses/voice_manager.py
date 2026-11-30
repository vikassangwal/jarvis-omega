"""
JARVIS OMEGA - Voice Manager
=============================
High-level voice management combining TTS, STT, wake word, and voice profiles.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger("jarvis.senses.voice_manager")


@dataclass
class VoiceConfig:
    """Voice manager configuration."""
    default_language: str = "en"
    voice_preset: str = "jarvis_classic"
    voice_profile_id: str = "jarvis_prime"
    tts_speed: float = 1.0
    tts_pitch: float = 0.0
    tts_volume: float = 1.0
    tts_stability: float | None = None
    tts_similarity_boost: float | None = None
    tts_style_exaggeration: float | None = None
    tts_normalize: bool = True
    tts_add_padding: bool = True
    tts_engine: str = "edge"
    stt_enabled: bool = True
    stt_model: str = "large-v3"
    stt_language: str | None = None
    wake_word: str = "hey jarvis"
    wake_word_threshold: float = 0.7
    clap_detection: bool = True
    clap_threshold: float = 0.8
    barge_in_enabled: bool = True
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024


class VoiceManager:
    """
    High-level voice manager coordinating all voice components.
    """

    def __init__(self, config: VoiceConfig):
        self.config = config

        # Components
        self._tts_engine = None
        self._stt_engine = None
        self._wake_word_detector = None

        # State
        self._listening = False
        self._speaking = False
        self._initialized = False

        # Audio processing
        self._audio_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._processing_task: asyncio.Task | None = None

        # Callbacks
        self._on_wake_word: callable | None = None
        self._on_transcription: callable | None = None
        self._on_synthesis_complete: callable | None = None

    async def initialize(self) -> bool:
        """Initialize all voice components."""
        try:
            # Initialize TTS
            from senses.tts_engine import init_tts_engine
            self._tts_engine = await init_tts_engine()

            # Initialize STT if enabled
            if self.config.stt_enabled:
                from senses.stt_engine import init_stt_engine, STTEngineType
                self._stt_engine = await init_stt_engine(
                    engine=STTEngineType.FASTER_WHISPER,
                    model_size=self.config.stt_model,
                    language=self.config.stt_language,
                )

            # Initialize wake word detector
            from senses.wake_word import WakeWordDetector, WakeWordConfig
            wake_config = WakeWordConfig(
                wake_word=self.config.wake_word,
                threshold=self.config.wake_word_threshold,
                clap_detection=self.config.clap_detection,
                clap_threshold=self.config.clap_threshold,
            )
            self._wake_word_detector = WakeWordDetector(wake_config)
            await self._wake_word_detector.initialize()

            self._initialized = True
            logger.info("VoiceManager initialized")
            return True

        except Exception as e:
            logger.exception(f"VoiceManager init failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown voice manager."""
        await self.stop_listening()
        await self.stop_speaking()

        if self._wake_word_detector:
            await self._wake_word_detector.stop()

        self._initialized = False
        logger.info("VoiceManager shutdown")

    # -------------------------------------------------------------------------
    # VOICE PROFILE / PRESET MANAGEMENT
    # -------------------------------------------------------------------------

    def set_voice_preset(self, preset_id: str) -> bool:
        """Set active voice preset."""
        from senses.tts_engine import get_voice_preset
        preset = get_voice_preset(preset_id)
        if not preset:
            return False

        self.config.voice_preset = preset_id
        self.config.voice_profile_id = preset["voice_id"]
        self.config.tts_speed = preset["speed"]
        self.config.tts_pitch = preset["pitch"]
        self.config.tts_volume = preset["volume"]
        self.config.tts_stability = preset.get("stability")
        self.config.tts_similarity_boost = preset.get("similarity_boost")
        return True

    def set_voice_profile(self, profile_id: str) -> bool:
        """Set active voice profile."""
        from senses.tts_engine import get_voice_profile
        profile = get_voice_profile(profile_id)
        if not profile:
            return False

        self.config.voice_profile_id = profile_id
        self.config.voice_preset = "custom"
        self.config.tts_speed = profile.speed
        self.config.tts_pitch = profile.pitch
        self.config.tts_volume = profile.volume
        self.config.tts_stability = profile.stability
        self.config.tts_similarity_boost = profile.similarity_boost
        self.config.tts_style_exaggeration = profile.style_exaggeration
        self.config.tts_engine = profile.engine
        return True

    # -------------------------------------------------------------------------
    # TTS (TEXT-TO-SPEECH)
    # -------------------------------------------------------------------------

    async def speak(
        self,
        text: str,
        language: str | None = None,
        **kwargs,
    ) -> dict:
        """Synthesize and play text."""
        if not self._tts_engine:
            return {"error": "TTS not initialized"}

        self._speaking = True

        try:
            result = await self._tts_engine.synthesize(
                text=text,
                language=language or self.config.default_language,
                voice=kwargs.get("voice"),
                preset=kwargs.get("preset", self.config.voice_preset),
                speed=kwargs.get("speed", self.config.tts_speed),
                pitch=kwargs.get("pitch", self.config.tts_pitch),
                volume=kwargs.get("volume", self.config.tts_volume),
                stability=kwargs.get("stability", self.config.tts_stability),
                similarity_boost=kwargs.get("similarity_boost", self.config.tts_similarity_boost),
                style_exaggeration=kwargs.get("style_exaggeration", self.config.tts_style_exaggeration),
                normalize=kwargs.get("normalize", self.config.tts_normalize),
                add_padding=kwargs.get("add_padding", self.config.tts_add_padding),
                engine=kwargs.get("engine", self.config.tts_engine),
            )

            if self._on_synthesis_complete:
                await self._on_synthesis_complete(result)

            return {
                "audio_base64": result.to_base64(),
                "sample_rate": result.sample_rate,
                "duration": result.duration,
                "voice_id": result.voice_id,
            }

        except Exception as e:
            logger.error(f"Speech synthesis failed: {e}")
            return {"error": str(e)}
        finally:
            self._speaking = False

    async def speak_with_profile(
        self,
        text: str,
        profile_id: str,
        **kwargs,
    ) -> dict:
        """Speak using a specific voice profile."""
        if not self._tts_engine:
            return {"error": "TTS not initialized"}

        try:
            result = await self._tts_engine.synthesize_with_profile(
                text=text,
                profile_id=profile_id,
                **kwargs,
            )

            return {
                "audio_base64": result.to_base64(),
                "sample_rate": result.sample_rate,
                "duration": result.duration,
                "voice_id": result.voice_id,
            }
        except Exception as e:
            logger.error(f"Profile speech failed: {e}")
            return {"error": str(e)}

    # -------------------------------------------------------------------------
    # STT (SPEECH-TO-TEXT)
    # -------------------------------------------------------------------------

    async def transcribe(self, audio_data: bytes, **kwargs) -> dict:
        """Transcribe audio to text."""
        if not self._stt_engine:
            return {"error": "STT not initialized"}

        try:
            result = await self._stt_engine.transcribe(audio_data, **kwargs)

            if self._on_transcription:
                await self._on_transcription(result)

            return {
                "text": result.text,
                "confidence": result.confidence,
                "language": result.language,
                "duration": result.duration,
            }
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            return {"error": str(e)}

    # -------------------------------------------------------------------------
    # WAKE WORD DETECTION
    # -------------------------------------------------------------------------

    async def start_listening(self) -> bool:
        """Start continuous listening for wake word."""
        if self._listening:
            return True

        if not self._wake_word_detector:
            return False

        self._listening = True
        self._processing_task = asyncio.create_task(self._listening_loop())
        logger.info("VoiceManager: Started listening")
        return True

    async def stop_listening(self) -> None:
        """Stop listening."""
        self._listening = False

        if self._processing_task:
            self._processing_task.cancel()
            try:
                await self._processing_task
            except asyncio.CancelledError:
                pass

        logger.info("VoiceManager: Stopped listening")

    async def _listening_loop(self) -> None:
        """Background listening loop."""
        while self._listening:
            try:
                if self._wake_word_detector:
                    result = await self._wake_word_detector.process()
                    if result and result.get("detected"):
                        await self._on_wake_word_detected(result)

                await asyncio.sleep(0.1)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Listening loop error: {e}")
                await asyncio.sleep(1)

    async def _on_wake_word_detected(self, result: dict) -> None:
        """Handle wake word detection."""
        logger.info(f"Wake word detected: {result.get('word', 'unknown')}")

        if self._on_wake_word:
            await self._on_wake_word(result)

        # Could auto-start transcription here
        if self.config.barge_in_enabled and self._speaking:
            await self.stop_speaking()

    # -------------------------------------------------------------------------
    # CALLBACKS
    # -------------------------------------------------------------------------

    def on_wake_word(self, callback: callable) -> None:
        self._on_wake_word = callback

    def on_transcription(self, callback: callable) -> None:
        self._on_transcription = callback

    def on_synthesis_complete(self, callback: callable) -> None:
        self._on_synthesis_complete = callback

    # -------------------------------------------------------------------------
    # STATUS
    # -------------------------------------------------------------------------

    def get_status(self) -> dict:
        return {
            "initialized": self._initialized,
            "listening": self._listening,
            "speaking": self._speaking,
            "config": {
                "voice_preset": self.config.voice_preset,
                "voice_profile_id": self.config.voice_profile_id,
                "tts_speed": self.config.tts_speed,
                "tts_pitch": self.config.tts_pitch,
                "tts_volume": self.config.tts_volume,
                "tts_engine": self.config.tts_engine,
                "stt_enabled": self.config.stt_enabled,
                "wake_word": self.config.wake_word,
            },
            "components": {
                "tts": self._tts_engine is not None,
                "stt": self._stt_engine is not None,
                "wake_word": self._wake_word_detector is not None,
            },
        }

    async def health_check(self) -> dict:
        return {
            "healthy": self._initialized,
            "components": {
                "tts": self._tts_engine is not None,
                "stt": self._stt_engine is not None,
                "wake_word": self._wake_word_detector is not None,
            },
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_voice_manager: VoiceManager | None = None


def get_voice_manager() -> VoiceManager | None:
    """Get global voice manager instance."""
    return _voice_manager


async def init_voice_manager(config: VoiceConfig | None = None) -> VoiceManager:
    """Initialize global voice manager."""
    global _voice_manager
    _voice_manager = VoiceManager(config or VoiceConfig())
    await _voice_manager.initialize()
    return _voice_manager


__all__ = [
    "VoiceManager",
    "VoiceConfig",
    "get_voice_manager",
    "init_voice_manager",
]