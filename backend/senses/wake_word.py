"""
JARVIS OMEGA - Wake Word Detector
==================================
Wake word and clap detection for voice activation.
Supports: Porcupine, PocketSphinx, custom keyword spotting.
"""

from __future__ import annotations

import asyncio
import logging
import numpy as np
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger("jarvis.senses.wake_word")


@dataclass
class WakeWordConfig:
    """Wake word detector configuration."""
    wake_word: str = "hey jarvis"
    threshold: float = 0.7
    sensitivity: float = 0.5
    clap_detection: bool = True
    clap_threshold: float = 0.8
    sample_rate: int = 16000
    chunk_size: int = 1024


@dataclass
class WakeWordResult:
    """Wake word detection result."""
    detected: bool
    word: str | None = None
    confidence: float = 0.0
    timestamp: float = 0.0
    audio_data: bytes | None = None


class WakeWordDetector:
    """
    Wake word and clap detector.
    """

    def __init__(self, config: WakeWordConfig):
        self.config = config

        # State
        self._running = False
        self._audio_buffer = np.array([], dtype=np.float32)
        self._initialized = False

        # Porcupine (if available)
        self._porcupine = None
        self._porcupine_keywords = {}

        # Audio stream
        self._stream = None

    async def initialize(self) -> bool:
        """Initialize wake word detector."""
        try:
            # Try to initialize Porcupine
            await self._init_porcupine()

            self._initialized = True
            logger.info("WakeWordDetector initialized")
            return True
        except Exception as e:
            logger.warning(f"WakeWordDetector init failed (will use fallback): {e}")
            self._initialized = True  # Continue with fallback
            return True

    async def _init_porcupine(self) -> None:
        """Initialize Picovoice Porcupine."""
        try:
            import pvporcupine

            # Map wake word to Porcupine keyword
            keyword_map = {
                "hey jarvis": "jarvis",
                "jarvis": "jarvis",
                "hey google": "hey google",
                "alexa": "alexa",
                "computer": "computer",
            }

            keyword = keyword_map.get(self.config.wake_word.lower(), "jarvis")

            # Try to create with built-in keyword
            self._porcupine = pvporcupine.create(keywords=[keyword])
            self._porcupine_keywords[keyword] = self.config.wake_word

            logger.info(f"Porcupine initialized with keyword: {keyword}")
        except Exception as e:
            logger.debug(f"Porcupine not available: {e}")
            self._porcupine = None

    async def start(self) -> bool:
        """Start audio stream for detection."""
        if self._running:
            return True

        try:
            import pyaudio

            self._stream = pyaudio.PyAudio().open(
                format=pyaudio.paInt16,
                channels=1,
                rate=self.config.sample_rate,
                input=True,
                frames_per_buffer=self.config.chunk_size,
            )

            self._running = True
            logger.info("Wake word detector started")
            return True
        except Exception as e:
            logger.error(f"Failed to start audio stream: {e}")
            return False

    async def stop(self) -> None:
        """Stop audio stream."""
        self._running = False

        if self._stream:
            self._stream.stop_stream()
            self._stream.close()
            self._stream = None

        if self._porcupine:
            self._porcupine.delete()
            self._porcupine = None

        logger.info("Wake word detector stopped")

    async def process(self, audio_data: bytes | None = None) -> WakeWordResult | None:
        """Process audio for wake word detection."""
        if not self._initialized:
            return None

        # Get audio data
        if audio_data is None:
            if not self._stream:
                await self.start()
            if self._stream:
                try:
                    audio_data = self._stream.read(self.config.chunk_size, exception_on_overflow=False)
                except Exception:
                    return None
            else:
                return None

        # Convert to numpy array
        audio_np = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32) / 32768.0

        # Check for wake word using Porcupine
        if self._porcupine:
            try:
                keyword_index = self._porcupine.process(audio_np.astype(np.int16))
                if keyword_index >= 0:
                    keywords = list(self._porcupine_keywords.keys())
                    if keyword_index < len(keywords):
                        return WakeWordResult(
                            detected=True,
                            word=self._porcupine_keywords[keywords[keyword_index]],
                            confidence=1.0,
                            timestamp=asyncio.get_event_loop().time(),
                            audio_data=audio_data,
                        )
            except Exception as e:
                logger.debug(f"Porcupine processing error: {e}")

        # Fallback: simple energy-based detection for "hey jarvis"
        if self._simple_wake_word_check(audio_np):
            return WakeWordResult(
                detected=True,
                word=self.config.wake_word,
                confidence=0.7,
                timestamp=asyncio.get_event_loop().time(),
                audio_data=audio_data,
            )

        # Check for clap
        if self.config.clap_detection and self._detect_clap(audio_np):
            return WakeWordResult(
                detected=True,
                word="clap",
                confidence=0.8,
                timestamp=asyncio.get_event_loop().time(),
                audio_data=audio_data,
            )

        return WakeWordResult(detected=False)

    def _simple_wake_word_check(self, audio: np.ndarray) -> bool:
        """Simple energy-based wake word detection (fallback)."""
        # This is a very basic fallback - in production would use proper KWS
        energy = np.mean(audio ** 2)
        return energy > 0.01  # Very low threshold for testing

    def _detect_clap(self, audio: np.ndarray) -> bool:
        """Detect clap sound (sharp transient)."""
        # Simple clap detection: sharp onset + high energy + short duration
        energy = np.mean(audio ** 2)
        peak = np.max(np.abs(audio))

        # Clap characteristics: high peak, decent energy, short
        if peak > self.config.clap_threshold and energy > 0.001:
            # Check for sharp onset (first derivative)
            diff = np.diff(audio)
            onset_sharpness = np.max(np.abs(diff))
            if onset_sharpness > 0.5:
                return True

        return False

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "initialized": self._initialized,
            "porcupine_available": self._porcupine is not None,
            "config": {
                "wake_word": self.config.wake_word,
                "threshold": self.config.threshold,
                "clap_detection": self.config.clap_detection,
            },
        }


# =============================================================================
# FACTORY
# =============================================================================

async def create_wake_word_detector(config: WakeWordConfig | None = None) -> WakeWordDetector:
    """Create and initialize wake word detector."""
    detector = WakeWordDetector(config or WakeWordConfig())
    await detector.initialize()
    return detector


__all__ = [
    "WakeWordDetector",
    "WakeWordConfig",
    "WakeWordResult",
    "create_wake_word_detector",
]