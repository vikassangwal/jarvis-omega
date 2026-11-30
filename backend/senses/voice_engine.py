"""
JARVIS OMEGA - Voice Engine
============================
Unified voice engine combining wake word detection, STT, TTS, and voice management.
This is the main entry point imported by main.py for voice capabilities.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger("jarvis.senses.voice_engine")


@dataclass
class VoiceEngineConfig:
    """Configuration for the voice engine."""
    wake_word: str = "hey jarvis"
    wake_word_threshold: float = 0.7
    clap_detection: bool = True
    clap_threshold: float = 0.8
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024
    vad_enabled: bool = True
    vad_sensitivity: float = 0.5
    language: str = "en"
    voice_preset: str = "jarvis_classic"
    voice_profile_id: str = "jarvis_prime"


class VoiceEngine:
    """
    Unified voice engine that coordinates:
    - Wake word detection (Porcupine / custom)
    - Speech-to-Text (Whisper / faster-whisper)
    - Text-to-Speech (Edge TTS / Piper / Coqui / ElevenLabs)
    - Voice Manager for profiles and presets
    """

    def __init__(
        self,
        websocket_manager: Any = None,
        event_bus: Any = None,
        config: VoiceEngineConfig | None = None,
    ):
        self.websocket_manager = websocket_manager
        self.event_bus = event_bus
        self.config = config or VoiceEngineConfig()

        # Component references (initialized lazily)
        self._voice_manager = None
        self._stt_engine = None
        self._tts_engine = None
        self._wake_word_detector = None

        # State
        self._running = False
        self._listening = False
        self._audio_buffer = bytearray()
        self._background_tasks: set[asyncio.Task] = set()

        # Stats
        self._stats = {
            "wake_word_detections": 0,
            "stt_requests": 0,
            "tts_requests": 0,
            "errors": 0,
            "total_audio_processed": 0,
        }

        logger.info("VoiceEngine initialized")

    async def start(self) -> bool:
        """Start the voice engine and all sub-components."""
        try:
            self._running = True

            # Initialize Voice Manager (handles profiles, presets, TTS)
            await self._init_voice_manager()

            # Initialize STT Engine
            await self._init_stt_engine()

            # Initialize TTS Engine
            await self._init_tts_engine()

            # Initialize Wake Word Detector
            await self._init_wake_word()

            # Start audio processing loop
            task = asyncio.create_task(self._audio_processing_loop())
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

            logger.info("✅ VoiceEngine started successfully")
            return True

        except Exception as e:
            logger.exception(f"VoiceEngine startup failed: {e}")
            self._running = False
            return False

    async def stop(self) -> None:
        """Stop the voice engine and all sub-components."""
        self._running = False
        self._listening = False

        # Cancel background tasks
        for task in self._background_tasks:
            task.cancel()
        if self._background_tasks:
            await asyncio.gather(*self._background_tasks, return_exceptions=True)

        # Stop components
        if self._voice_manager:
            await self._voice_manager.stop()
        if self._stt_engine:
            await self._stt_engine.stop()
        if self._tts_engine:
            await self._tts_engine.stop()
        if self._wake_word_detector:
            await self._wake_word_detector.stop()

        logger.info("✅ VoiceEngine stopped")

    # -------------------------------------------------------------------------
    # COMPONENT INITIALIZATION
    # -------------------------------------------------------------------------

    async def _init_voice_manager(self) -> None:
        """Initialize the voice manager for TTS and voice profiles."""
        try:
            from senses.voice_manager import VoiceManager, VoiceConfig, init_voice_manager
            voice_config = VoiceConfig(
                default_language=self.config.language,
                voice_preset=self.config.voice_preset,
                voice_profile_id=self.config.voice_profile_id,
                barge_in_enabled=True,
            )
            self._voice_manager = VoiceManager(voice_config)
            await self._voice_manager.initialize()
            logger.info("✅ VoiceManager initialized")
        except Exception as e:
            logger.warning(f"VoiceManager init failed: {e}")

    async def _init_stt_engine(self) -> None:
        """Initialize the STT engine."""
        try:
            from senses.stt_engine import get_stt_engine, init_stt_engine
            self._stt_engine = get_stt_engine()
            if not self._stt_engine._initialized:
                await init_stt_engine(model_size=self.config.sample_rate == 16000 and "large-v3" or "base")
            logger.info("✅ STT Engine initialized")
        except Exception as e:
            logger.warning(f"STT Engine init failed: {e}")

    async def _init_tts_engine(self) -> None:
        """Initialize the TTS engine."""
        try:
            from senses.tts_engine import get_tts_engine, init_tts_engine
            self._tts_engine = get_tts_engine()
            if not self._tts_engine._initialized:
                await init_tts_engine()
            logger.info("✅ TTS Engine initialized")
        except Exception as e:
            logger.warning(f"TTS Engine init failed: {e}")

    async def _init_wake_word(self) -> None:
        """Initialize wake word detection."""
        try:
            from senses.wake_word import WakeWordDetector, WakeWordConfig
            wake_config = WakeWordConfig(
                wake_word=self.config.wake_word,
                threshold=self.config.wake_word_threshold,
                clap_detection=self.config.clap_detection,
                clap_threshold=self.config.clap_threshold,
            )
            self._wake_word_detector = WakeWordDetector(wake_config)
            await self._wake_word_detector.initialize()
            logger.info("✅ Wake Word Detector initialized")
        except Exception as e:
            logger.warning(f"Wake Word Detector init failed: {e}")

    # -------------------------------------------------------------------------
    # AUDIO PROCESSING
    # -------------------------------------------------------------------------

    async def _audio_processing_loop(self) -> None:
        """Background loop for continuous audio processing."""
        while self._running:
            try:
                if self._listening and self._wake_word_detector:
                    # Process audio for wake word
                    result = await self._wake_word_detector.process()
                    if result and result.get("detected"):
                        await self._on_wake_word_detected(result)

                await asyncio.sleep(0.1)  # 100ms loop

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Audio processing loop error: {e}")
                self._stats["errors"] += 1
                await asyncio.sleep(1)

    async def _on_wake_word_detected(self, result: dict) -> None:
        """Handle wake word detection."""
        self._stats["wake_word_detections"] += 1
        logger.info(f"Wake word detected: {result.get('word', 'unknown')}")

        # Emit event
        if self.event_bus:
            await self.event_bus.emit("voice.wake_word", {
                "word": result.get("word"),
                "confidence": result.get("confidence"),
                "timestamp": time.time(),
            })

        # Broadcast to HUD
        if self.websocket_manager:
            await self.websocket_manager.broadcast({
                "type": "wake_word",
                "payload": {
                    "word": result.get("word"),
                    "confidence": result.get("confidence"),
                },
            }, room="hud")

        # Start listening for command
        await self.start_listening()

    async def start_listening(self) -> None:
        """Start active listening mode for voice commands."""
        self._listening = True
        self._audio_buffer.clear()

        if self._voice_manager:
            await self._voice_manager.start_listening()

        logger.info("Voice engine: Started listening")

    async def stop_listening(self) -> None:
        """Stop active listening mode."""
        self._listening = False

        if self._voice_manager:
            await self._voice_manager.stop_listening()

        logger.info("Voice engine: Stopped listening")

    # -------------------------------------------------------------------------
    # PUBLIC API
    # -------------------------------------------------------------------------

    async def process_audio(self, payload: dict) -> dict:
        """Process incoming audio data (from WebSocket or file)."""
        try:
            audio_data = payload.get("audio")
            if not audio_data:
                return {"error": "No audio data provided"}

            # Convert base64 if needed
            if isinstance(audio_data, str):
                import base64
                audio_bytes = base64.b64decode(audio_data)
            else:
                audio_bytes = audio_data

            self._stats["total_audio_processed"] += len(audio_bytes)

            # Process through STT
            if self._stt_engine:
                self._stats["stt_requests"] += 1
                result = await self._stt_engine.transcribe(audio_bytes)
                return {"transcription": result.text, "confidence": result.confidence}

            return {"error": "STT engine not available"}

        except Exception as e:
            logger.error(f"Audio processing error: {e}")
            self._stats["errors"] += 1
            return {"error": str(e)}

    async def synthesize(self, text: str, **kwargs) -> dict:
        """Synthesize text to speech."""
        try:
            if not self._tts_engine and not self._voice_manager:
                return {"error": "TTS engine not available"}

            self._stats["tts_requests"] += 1

            # Use voice manager if available (handles presets/profiles)
            if self._voice_manager:
                result = await self._voice_manager.synthesize(text, **kwargs)
            elif self._tts_engine:
                result = await self._tts_engine.synthesize(text, **kwargs)
            else:
                return {"error": "No TTS engine available"}

            # Convert to base64 for transport
            import base64
            audio_base64 = base64.b64encode(result.to_bytes()).decode('utf-8')

            return {
                "audio_base64": audio_base64,
                "sample_rate": result.sample_rate,
                "duration": result.duration,
                "voice_id": result.voice_id,
            }

        except Exception as e:
            logger.error(f"TTS synthesis error: {e}")
            self._stats["errors"] += 1
            return {"error": str(e)}

    async def set_voice_preset(self, preset_id: str) -> bool:
        """Set the active voice preset."""
        if self._voice_manager:
            return self._voice_manager.set_voice_preset(preset_id)
        return False

    async def set_voice_profile(self, profile_id: str) -> bool:
        """Set the active voice profile."""
        if self._voice_manager:
            return self._voice_manager.set_voice_profile(profile_id)
        return False

    def get_status(self) -> dict:
        """Get voice engine status."""
        status = {
            "running": self._running,
            "listening": self._listening,
            "stats": self._stats,
            "components": {
                "voice_manager": self._voice_manager is not None,
                "stt_engine": self._stt_engine is not None,
                "tts_engine": self._tts_engine is not None,
                "wake_word_detector": self._wake_word_detector is not None,
            },
        }

        if self._voice_manager:
            status["voice_manager_status"] = self._voice_manager.get_status()

        return status

    async def health_check(self) -> dict:
        """Health check for monitoring."""
        healthy = self._running and (
            (self._voice_manager is not None) or
            (self._stt_engine is not None and self._tts_engine is not None)
        )

        return {
            "healthy": healthy,
            "running": self._running,
            "components": {
                "voice_manager": self._voice_manager is not None,
                "stt_engine": self._stt_engine is not None,
                "tts_engine": self._tts_engine is not None,
                "wake_word": self._wake_word_detector is not None,
            },
        }


# =============================================================================
# FACTORY FUNCTION
# =============================================================================

async def create_voice_engine(
    websocket_manager: Any = None,
    event_bus: Any = None,
    config: VoiceEngineConfig | None = None,
) -> VoiceEngine:
    """Factory to create and initialize voice engine."""
    engine = VoiceEngine(
        websocket_manager=websocket_manager,
        event_bus=event_bus,
        config=config,
    )
    await engine.start()
    return engine


__all__ = [
    "VoiceEngine",
    "VoiceEngineConfig",
    "create_voice_engine",
]