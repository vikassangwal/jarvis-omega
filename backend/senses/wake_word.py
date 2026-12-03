"""
JARVIS OMEGA - Wake Word Engine
================================
Double-clap detection + "Hey Jarvis"/"Hey Vision" wake phrase recognition.
Includes configurable low-CPU mode (energy pre-gating + single-thread inference)
and microphone input device listing/selection.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

import numpy as np

logger = logging.getLogger("jarvis.senses.wake_word")


# =============================================================================
# AUDIO INPUT DEVICE HELPERS
# =============================================================================

def list_audio_input_devices() -> list[dict[str, Any]]:
    """Enumerate available microphone input devices via PyAudio (empty list if unavailable)."""
    try:
        import pyaudio  # type: ignore

        pa = pyaudio.PyAudio()
        devices: list[dict[str, Any]] = []
        try:
            for idx in range(pa.get_device_count()):
                info = pa.get_device_info_by_index(idx)
                if int(info.get("maxInputChannels", 0)) > 0:
                    devices.append({
                        "index": int(info.get("index", idx)),
                        "name": str(info.get("name", f"Device {idx}")),
                        "channels": int(info.get("maxInputChannels", 1)),
                        "default_sample_rate": float(info.get("defaultSampleRate", 16000.0)),
                    })
        finally:
            pa.terminate()
        return devices
    except Exception as exc:
        logger.debug("Audio input device enumeration skipped: %s", exc)
        return []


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

        self._clap_times: deque[float] = deque(maxlen=10)
        self._last_trigger = 0.0
        self._audio_buffer: deque[float] = deque(maxlen=sample_rate * 2)
        self._recent_peak = 0.0

    def process_audio(self, audio_chunk: np.ndarray) -> Optional[WakeEvent]:
        """Process audio chunk and detect double-claps."""
        if audio_chunk is None or len(audio_chunk) == 0:
            return None

        now = time.time()
        if now - self._last_trigger < self.cooldown:
            return None

        self._audio_buffer.extend(audio_chunk.tolist())

        peak = float(np.max(np.abs(audio_chunk)))
        # Track decaying peak to avoid reallocating full buffer array each chunk
        self._recent_peak = max(peak, self._recent_peak * 0.98)
        normalized_peak = peak / (self._recent_peak + 1e-6)

        if peak > 0.05 and normalized_peak > self.threshold:
            self._clap_times.append(now)

            if len(self._clap_times) >= 2:
                interval = self._clap_times[-1] - self._clap_times[-2]
                if self.min_interval <= interval <= self.max_interval:
                    self._last_trigger = now
                    self._clap_times.clear()

                    snippet_len = int(self.sample_rate * 0.5)
                    buf_list = list(self._audio_buffer)[-snippet_len:]
                    return WakeEvent(
                        source=WakeSource.CLAP,
                        confidence=min(1.0, normalized_peak),
                        timestamp=now,
                        audio_snippet=np.array(buf_list, dtype=np.float32),
                        metadata={"interval": interval, "peak": peak, "normalized_peak": normalized_peak},
                    )

        return None

    def reset(self) -> None:
        self._clap_times.clear()
        self._last_trigger = 0.0
        self._recent_peak = 0.0


# =============================================================================
# PHRASE DETECTOR (openWakeWord)
# =============================================================================

class PhraseDetector:
    """
    Wake phrase detection using openWakeWord models with low-CPU ONNX options.
    Supports "Hey Jarvis", "Hey Vision", and custom phrases.
    """

    def __init__(
        self,
        model_path: str | None = None,
        threshold: float = 0.7,
        sample_rate: int = 16000,
        low_cpu_mode: bool = True,
        cpu_threads: int = 1,
        inference_framework: str = "onnx",
    ):
        self.model_path = model_path
        self.threshold = threshold
        self.sample_rate = sample_rate
        self.low_cpu_mode = low_cpu_mode
        self.cpu_threads = cpu_threads
        self.inference_framework = inference_framework
        self._model = None
        self._enabled = False

    async def initialize(self) -> bool:
        """Initialize openWakeWord model."""
        try:
            from openwakeword import Model

            models = [self.model_path] if self.model_path else ["hey_jarvis"]
            kwargs: dict[str, Any] = {"wakeword_models": models}
            if self.low_cpu_mode:
                kwargs["inference_framework"] = self.inference_framework

            try:
                self._model = Model(**kwargs)
            except TypeError:
                self._model = Model(wakeword_models=models)

            self._enabled = True
            logger.info("Phrase detector initialized with openWakeWord (low_cpu=%s)", self.low_cpu_mode)
            return True

        except ImportError:
            logger.warning("openWakeWord not installed, using fallback")
            return await self._init_fallback()
        except Exception as e:
            logger.error(f"Phrase detector init failed: {e}")
            return await self._init_fallback()

    async def _init_fallback(self) -> bool:
        """Fallback when openWakeWord is unavailable."""
        self._enabled = True
        return True

    def process_audio(self, audio_chunk: np.ndarray) -> Optional[WakeEvent]:
        """Process audio chunk for wake phrase."""
        if not self._enabled or self._model is None or len(audio_chunk) == 0:
            return None

        try:
            if audio_chunk.dtype != np.int16:
                audio_chunk = np.clip(audio_chunk * 32767.0, -32768, 32767).astype(np.int16)

            prediction = self._model.predict(audio_chunk)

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
    Unified wake word engine combining clap detection and phrase detection,
    with configurable low-CPU mode (energy gate + frame skip) and mic selection.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.sample_rate = int(self.config.get("sample_rate", 16000))
        self.chunk_size = int(self.config.get("chunk_size", 1024))

        # Low-CPU configuration
        self.low_cpu_mode = bool(self.config.get("low_cpu_mode", True))
        self.energy_gate_threshold = float(self.config.get("energy_gate_threshold", 0.01))
        self.cpu_threads = int(self.config.get("cpu_threads", 1))
        self.enable_clap = bool(self.config.get("enable_clap", True))
        self.enable_phrase = bool(self.config.get("enable_phrase", True))
        self.input_device_index: int | None = self.config.get("input_device_index")

        # Detectors
        self.clap_detector = ClapDetector(
            sample_rate=self.sample_rate,
            threshold=float(self.config.get("clap_threshold", 0.8)),
            min_interval=float(self.config.get("clap_min_interval", 0.1)),
            max_interval=float(self.config.get("clap_max_interval", 1.0)),
            cooldown=float(self.config.get("clap_cooldown", 2.0)),
        )

        self.phrase_detector = PhraseDetector(
            model_path=self.config.get("phrase_model_path"),
            threshold=float(self.config.get("phrase_threshold", 0.7)),
            sample_rate=self.sample_rate,
            low_cpu_mode=self.low_cpu_mode,
            cpu_threads=self.cpu_threads,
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

    def list_input_devices(self) -> list[dict[str, Any]]:
        """List available microphone input devices."""
        return list_audio_input_devices()

    def select_input_device(self, device: int | str | None) -> int | None:
        """Select microphone input device by index, name substring, or None for default."""
        if device is None:
            self.input_device_index = None
            return None

        devices = self.list_input_devices()
        if isinstance(device, int):
            if device < 0:
                raise ValueError(f"Invalid audio input device index: {device}")
            if devices and not any(d["index"] == device for d in devices):
                raise ValueError(f"Audio input device index {device} not found")
            self.input_device_index = device
            return device

        query = str(device).strip().lower()
        for d in devices:
            if query in d["name"].lower():
                self.input_device_index = d["index"]
                return d["index"]
        raise ValueError(f"No audio input device matching '{device}'")

    def set_low_cpu_mode(
        self,
        enabled: bool,
        *,
        energy_gate_threshold: float | None = None,
    ) -> None:
        """Configure low-CPU energy gating dynamically."""
        self.low_cpu_mode = bool(enabled)
        self.phrase_detector.low_cpu_mode = self.low_cpu_mode
        if energy_gate_threshold is not None:
            self.energy_gate_threshold = float(energy_gate_threshold)

    async def initialize(self) -> bool:
        """Initialize enabled detectors."""
        phrase_ok = True
        if self.enable_phrase:
            phrase_ok = await self.phrase_detector.initialize()
        logger.info("WakeWordEngine initialized (low_cpu_mode=%s)", self.low_cpu_mode)
        return phrase_ok

    async def start(self) -> None:
        """Start wake word detection."""
        if self._running:
            return

        self._running = True
        self._loop = asyncio.get_running_loop()

        await self._start_audio_stream()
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
        """Start audio input stream using selected input device."""
        try:
            import pyaudio

            self._pyaudio = pyaudio.PyAudio()
            open_kwargs: dict[str, Any] = {
                "format": pyaudio.paInt16,
                "channels": 1,
                "rate": self.sample_rate,
                "input": True,
                "frames_per_buffer": self.chunk_size,
                "stream_callback": self._audio_callback,
            }
            if self.input_device_index is not None:
                open_kwargs["input_device_index"] = self.input_device_index

            self._stream = self._pyaudio.open(**open_kwargs)
            self._stream.start_stream()
        except Exception as e:
            logger.error(f"Failed to start audio stream: {e}")
            self._stream = None

    async def _stop_audio_stream(self) -> None:
        """Stop audio input stream."""
        if self._stream:
            self._stream.stop_stream()
            self._stream.close()
            self._stream = None
        if hasattr(self, "_pyaudio"):
            self._pyaudio.terminate()
            delattr(self, "_pyaudio")

    def _audio_callback(self, in_data, frame_count, time_info, status):
        """PyAudio callback for audio input."""
        import pyaudio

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

    def _passes_energy_gate(self, audio_chunk: np.ndarray) -> bool:
        """Cheap RMS energy gate to skip neural inference on silent frames in low-CPU mode."""
        if not self.low_cpu_mode or self.energy_gate_threshold <= 0.0:
            return True
        if len(audio_chunk) == 0:
            return False
        rms = float(np.sqrt(np.mean(np.square(audio_chunk))))
        return rms >= self.energy_gate_threshold

    async def process_chunk(self, audio_chunk: np.ndarray) -> list[WakeEvent]:
        """Process a single audio chunk through configured detectors (with low-CPU gating)."""
        if not self._passes_energy_gate(audio_chunk):
            return []

        events: list[WakeEvent] = []
        if self.enable_clap:
            clap_event = self.clap_detector.process_audio(audio_chunk)
            if clap_event:
                events.append(clap_event)
        if self.enable_phrase:
            phrase_event = self.phrase_detector.process_audio(audio_chunk)
            if phrase_event:
                events.append(phrase_event)

        for ev in events:
            await self._emit_event(ev)
        return events

    async def _process_loop(self) -> None:
        """Main processing loop."""
        while self._running:
            try:
                audio_chunk = await asyncio.wait_for(
                    self._audio_queue.get(),
                    timeout=0.1,
                )
                await self.process_chunk(audio_chunk)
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

    def trigger_manual(self) -> WakeEvent:
        """Manually trigger a wake event (safe in sync or async contexts)."""
        event = WakeEvent(
            source=WakeSource.MANUAL,
            confidence=1.0,
            timestamp=time.time(),
        )
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._emit_event(event))
        except RuntimeError:
            pass
        return event

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "low_cpu_mode": self.low_cpu_mode,
            "energy_gate_threshold": self.energy_gate_threshold,
            "input_device_index": self.input_device_index,
            "phrase_detector_enabled": self.phrase_detector._enabled and self.enable_phrase,
            "clap_detector_enabled": self.enable_clap,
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
    "list_audio_input_devices",
    "get_wake_word_engine",
    "init_wake_word_engine",
    "shutdown_wake_word_engine",
]
