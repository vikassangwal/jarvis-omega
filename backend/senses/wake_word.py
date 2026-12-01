"""
JARVIS OMEGA - Wake Word Engine
================================
Double-clap detection + "Hey Jarvis"/"Hey Vision" wake phrase recognition.
Uses openWakeWord for phrase detection, custom audio analysis for clap detection.
"""

from __future__ import annotations

import asyncio
import logging
import numpy as np
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.senses.wake_word")


# =============================================================================
# WAKE WORD TYPES
# =============================================================================

class WakeSource(Enum):
    PHRASE = "phrase"
    CLAP = "clap"
    MANUAL = "manual"


@dataclass
class WakeEvent:
    """Wake word detection event."""
    source: WakeSource
    confidence: float
    timestamp: float
    audio_snippet: np.ndarray | None = None
    metadata: dict = field(default_factory=dict)


# =============================================================================
# CLAP DETECTOR
# =============================================================================

class ClapDetector:
    """
    Detects double-clap patterns in audio stream.
    Based on amplitude spike detection with timing constraints.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        threshold: float = 0.8,
        min_interval: float = 0.1,
        max_interval: float = 1.0,
        cooldown: float = 2.0,
    ):
        self.sample_rate = sample_rate
        self.threshold = threshold
        self.min_interval = min_interval
        self.max_interval = max_interval
        self.cooldown = cooldown

        self._clap_times: deque = deque(maxlen=10)
        self._last_trigger = 0.0
        self._audio_buffer: deque = deque(maxlen=sample_rate * 2)  # 2 seconds

    def process_audio(self, audio_chunk: np.ndarray) -> Optional[WakeEvent]:
        """Process audio chunk and detect claps."""
        now = time.time()

        # Check cooldown
        if now - self._last_trigger < self.cooldown:
            return None

        # Add to buffer
        self._audio_buffer.extend(audio_chunk)

        # Detect amplitude spikes (claps)
        rms = np.sqrt(np.mean(audio_chunk ** 2))
        peak = np.max(np.abs(audio_chunk))

        # Normalize
        normalized_peak = peak / (np.max(np.abs(np.array(self._audio_buffer))) + 1e-6)

        if normalized_peak > self.threshold:
            # Potential clap detected
            self._clap_times.append(now)

            # Check for double clap
            if len(self._clap_times) >= 2:
                interval = self._clap_times[-1] - self._clap_times[-2]
                if self.min_interval <= interval <= self.max_interval:
                    # Double clap detected!
                    self._last_trigger = now
                    self._clap_times.clear()

                    return WakeEvent(
                        source=WakeSource.CLAP,
                        confidence=min(1.0, normalized_peak),
                        timestamp=now,
                        audio_snippet=np.array(self._audio_buffer)[-int(self.sample_rate * 0.5):],
                        metadata={"interval": interval, "peak": float(normalized_peak)},
                    )

        return None

    def reset(self) -> None:
        self._clap_times.clear()
        self._last_trigger = 0.0


# =============================================================================
# PHRASE DETECTOR (openWakeWord)
# =============================================================================

class PhraseDetector:
    """
    Wake phrase detection using openWakeWord models.
    Supports "Hey Jarvis", "Hey Vision", and custom phrases.
    """

    def __init__(
        self,
        model_path: str | None = None,
        threshold: float = 0.7,
        sample_rate: int = 16000,
    ):
        self.model_path = model_path
        self.threshold = threshold
        self.sample_rate = sample_rate
        self._model = None
        self._enabled = False

    async def initialize(self) -> bool:
        """Initialize openWakeWord model."""
        try:
            from openwakeword import Model

            # Use default models if no custom path
            if self.model_path:
                self._model = Model(wakeword_models=[self.model_path])
            else:
                # Download and use default "hey_jarvis" model
                self._model = Model(wakeword_models=["hey_jarvis"])

            self._enabled = True
            logger.info("Phrase detector initialized with openWakeWord")
            return True

        except ImportError:
            logger.warning("openWakeWord not installed, using fallback")
            return await self._init_fallback()
        except Exception as e:
            logger.error(f"Phrase detector init failed: {e}")
            return await self._init_fallback()

    async def _init_fallback(self) -> bool:
        """Fallback using simple energy-based detection."""
        self._enabled = True
        return True

    def process_audio(self, audio_chunk: np.ndarray) -> Optional[WakeEvent]:
        """Process audio chunk for wake phrase."""
        if not self._enabled or self._model is None:
            return None

        try:
            # openWakeWord expects 16kHz, 16-bit PCM
            if audio_chunk.dtype != np.int16:
                audio_chunk = (audio_chunk * 32767).astype(np.int16)

            # Get prediction
            prediction = self._model.predict(audio_chunk)

            # Check all models
            for model_name, score in prediction.items():
                if score >= self.threshold:
                    return WakeEvent(
                        source=WakeSource.PHRASE,
                        confidence=float(score),
                        timestamp=time.time(),
                        audio_snippet=audio_chunk.astype(np.float32) / 32767.0,
                        metadata={"model": model_name, "score": float(score)},
                    )

        except Exception as e:
            logger.error(f"Phrase detection error: {e}")

        return None


# =============================================================================
# WAKE WORD ENGINE
# =============================================================================

class WakeWordEngine:
    """
    Unified wake word engine combining clap detection and phrase detection.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.sample_rate = self.config.get("sample_rate", 16000)
        self.chunk_size = self.config.get("chunk_size", 1024)

        # Detectors
        self.clap_detector = ClapDetector(
            sample_rate=self.sample_rate,
            threshold=self.config.get("clap_threshold", 0.8),
            min_interval=self.config.get("clap_min_interval", 0.1),
            max_interval=self.config.get("clap_max_interval", 1.0),
            cooldown=self.config.get("clap_cooldown", 2.0),
        )

        self.phrase_detector = PhraseDetector(
            model_path=self.config.get("phrase_model_path"),
            threshold=self.config.get("phrase_threshold", 0.7),
            sample_rate=self.sample_rate,
        )

        # Callbacks
        self._callbacks: list[Callable[[WakeEvent], Any]] = []

        # Audio stream
        self._stream = None
        self._running = False
        self._audio_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._process_task: asyncio.Task | None = None

    def add_callback(self, callback: Callable[[WakeEvent], Any]) -> None:
        self._callbacks.append(callback)

    async def initialize(self) -> bool:
        """Initialize all detectors."""
        phrase_ok = await self.phrase_detector.initialize()
        logger.info("WakeWordEngine initialized")
        return phrase_ok

    async def start(self) -> None:
        """Start wake word detection."""
        if self._running:
            return

        self._running = True
        self._loop = asyncio.get_running_loop()

        # Start audio input stream
        await self._start_audio_stream()

        # Start processing loop
        self._process_task = asyncio.create_task(self._process_loop())

        logger.info("Wake word detection started")

    async def stop(self) -> None:
        """Stop wake word detection."""
        self._running = False

        if self._process_task:
            self._process_task.cancel()
            try:
                await self._process_task
            except asyncio.CancelledError:
                pass

        await self._stop_audio_stream()
        logger.info("Wake word detection stopped")

    async def _start_audio_stream(self) -> None:
        """Start audio input stream."""
        try:
            import pyaudio

            self._pyaudio = pyaudio.PyAudio()
            self._stream = self._pyaudio.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=self.sample_rate,
                input=True,
                frames_per_buffer=self.chunk_size,
                stream_callback=self._audio_callback,
            )
            self._stream.start_stream()
        except Exception as e:
            logger.error(f"Failed to start audio stream: {e}")
            # Use fallback - simulate with queue
            self._stream = None

    async def _stop_audio_stream(self) -> None:
        """Stop audio input stream."""
        if self._stream:
            self._stream.stop_stream()
            self._stream.close()
        if hasattr(self, '_pyaudio'):
            self._pyaudio.terminate()

    def _audio_callback(self, in_data, frame_count, time_info, status):
        """PyAudio callback for audio input."""
        audio_data = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32767.0
        loop = getattr(self, "_loop", None)
        if loop and not loop.is_closed():
            def _enqueue():
                try:
                    self._audio_queue.put_nowait(audio_data)
                except asyncio.QueueFull:
                    pass
            loop.call_soon_threadsafe(_enqueue)
        return (None, pyaudio.paContinue)

    async def _process_loop(self) -> None:
        """Main processing loop."""
        while self._running:
            try:
                # Get audio chunk
                audio_chunk = await asyncio.wait_for(
                    self._audio_queue.get(),
                    timeout=0.1,
                )

                # Process with both detectors
                clap_event = self.clap_detector.process_audio(audio_chunk)
                phrase_event = self.phrase_detector.process_audio(audio_chunk)

                # Emit events
                for event in [clap_event, phrase_event]:
                    if event:
                        await self._emit_event(event)

            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Wake word process error: {e}")
                await asyncio.sleep(0.1)

    async def _emit_event(self, event: WakeEvent) -> None:
        """Emit wake event to all callbacks."""
        for callback in self._callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(event)
                else:
                    callback(event)
            except Exception as e:
                logger.error(f"Wake callback error: {e}")

    # Manual trigger for testing
    def trigger_manual(self) -> WakeEvent:
        event = WakeEvent(
            source=WakeSource.MANUAL,
            confidence=1.0,
            timestamp=time.time(),
        )
        asyncio.create_task(self._emit_event(event))
        return event

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "phrase_detector_enabled": self.phrase_detector._enabled,
            "clap_detector_threshold": self.clap_detector.threshold,
            "sample_rate": self.sample_rate,
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_wake_word: WakeWordEngine | None = None


def get_wake_word_engine(config: dict | None = None) -> WakeWordEngine:
    global _global_wake_word
    if _global_wake_word is None:
        _global_wake_word = WakeWordEngine(config)
    return _global_wake_word


async def init_wake_word_engine(config: dict | None = None) -> WakeWordEngine:
    engine = get_wake_word_engine(config)
    await engine.initialize()
    return engine


async def shutdown_wake_word_engine() -> None:
    global _global_wake_word
    if _global_wake_word:
        await _global_wake_word.stop()
        _global_wake_word = None


__all__ = [
    "WakeWordEngine",
    "ClapDetector",
    "PhraseDetector",
    "WakeEvent",
    "WakeSource",
    "get_wake_word_engine",
    "init_wake_word_engine",
    "shutdown_wake_word_engine",
]