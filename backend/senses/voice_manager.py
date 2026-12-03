"""
JARVIS OMEGA - Voice Manager
=============================
Unified voice interface coordinating wake word, STT, TTS, and VAD.
Manages full-duplex conversation with barge-in support and mic input device selection.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, AsyncGenerator, Callable

import numpy as np

from .wake_word import WakeWordEngine, WakeEvent, list_audio_input_devices
from .stt_engine import STTEngine, TranscriptionResult
from .tts_engine import TTSEngine, TTSResult, get_voice_preset, get_voice_profile, VoiceGender, VoiceStyle

logger = logging.getLogger("jarvis.senses.voice")


# =============================================================================
# VOICE TYPES
# =============================================================================

class VoiceState(Enum):
    SLEEPING = "sleeping"           # Waiting for wake word
    LISTENING = "listening"         # Active listening after wake
    PROCESSING = "processing"       # STT processing
    SPEAKING = "speaking"           # TTS output
    BARGE_IN = "barge_in"           # User interrupted


@dataclass
class VoiceConfig:
    """Voice system configuration."""
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024
    input_device_index: int | None = None
    vad_threshold: float = 0.5
    vad_enabled: bool = True
    auto_language: bool = True
    default_language: str = "en"
    barge_in_enabled: bool = True
    silence_timeout: float = 3.0
    max_utterance_length: float = 30.0
    wake_low_cpu_mode: bool = True
    wake_energy_gate_threshold: float = 0.01

    # Enhanced voice settings
    voice_preset: str | None = "jarvis_classic"
    voice_profile_id: str | None = None
    tts_speed: float = 1.0
    tts_pitch: float = 0.0
    tts_volume: float = 1.0
    tts_stability: float | None = None
    tts_similarity_boost: float | None = None
    tts_style_exaggeration: float | None = None
    tts_normalize: bool = True
    tts_add_padding: bool = True
    tts_engine: str | None = None


@dataclass
class ConversationTurn:
    """Single conversation turn."""
    turn_id: str
    user_text: str
    assistant_text: str
    language: str
    timestamp: float
    latency_stt: float
    latency_tts: float
    latency_total: float


# =============================================================================
# VAD (Voice Activity Detection)
# =============================================================================

class VADProcessor:
    """Voice Activity Detection using Silero VAD or energy-based fallback."""

    def __init__(self, sample_rate: int = 16000, threshold: float = 0.5):
        self.sample_rate = sample_rate
        self.threshold = threshold
        self._model = None
        self._enabled = False

    async def initialize(self) -> bool:
        try:
            import torch
            self._model, utils = torch.hub.load(
                repo_or_dir="snakers4/silero-vad",
                model="silero_vad",
                force_reload=False,
                trust_repo=True,
            )
            self._get_speech_timestamps = utils[0]
            self._enabled = True
            logger.info("Silero VAD initialized")
            return True
        except Exception:
            logger.warning("Silero VAD not available, using energy-based VAD")
            self._enabled = True
            return True

    def is_speech(self, audio_chunk: np.ndarray) -> tuple[bool, float]:
        """Check if audio chunk contains speech."""
        if len(audio_chunk) == 0:
            return False, 0.0

        if self._model is not None:
            try:
                import torch
                if len(audio_chunk) >= 512:
                    tensor = torch.from_numpy(audio_chunk[:512].astype(np.float32))
                    speech_prob = self._model(tensor, self.sample_rate).item()
                    return speech_prob > self.threshold, speech_prob
            except Exception:
                pass

        energy = float(np.sqrt(np.mean(audio_chunk ** 2)))
        return energy > self.threshold, energy


# =============================================================================
# VOICE MANAGER
# =============================================================================

class VoiceManager:
    """
    Unified voice interface managing the complete voice pipeline:
    Wake Word -> VAD -> STT -> Processing -> TTS -> Output (with barge-in)
    """

    def __init__(
        self,
        config: VoiceConfig | None = None,
        websocket_manager=None,
        event_bus=None,
    ):
        self.config = config or VoiceConfig()
        self.websocket_manager = websocket_manager
        self.event_bus = event_bus

        # Components
        self.wake_word = WakeWordEngine({
            "sample_rate": self.config.sample_rate,
            "chunk_size": self.config.chunk_size,
            "low_cpu_mode": self.config.wake_low_cpu_mode,
            "energy_gate_threshold": self.config.wake_energy_gate_threshold,
            "input_device_index": self.config.input_device_index,
        })
        self.stt = STTEngine()
        self.tts = TTSEngine()
        self.vad = VADProcessor(
            sample_rate=self.config.sample_rate,
            threshold=self.config.vad_threshold,
        )

        # State
        self.state = VoiceState.SLEEPING
        self._running = False
        self._interrupted = False
        self._audio_queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._output_queue: asyncio.Queue = asyncio.Queue(maxsize=200)

        # Audio processing
        self._input_stream = None
        self._output_stream = None
        self._process_task: asyncio.Task | None = None
        self._output_task: asyncio.Task | None = None

        # Conversation
        self.current_turn: ConversationTurn | None = None
        self.conversation_history: list[ConversationTurn] = []
        self._utterance_buffer: list[np.ndarray] = []
        self._silence_start: float | None = None
        self._utterance_start: float | None = None

        # Callbacks
        self._on_transcription: Callable[[TranscriptionResult], Any] | None = None
        self._on_tts_complete: Callable[[TTSResult], Any] | None = None
        self._on_wake: Callable[[WakeEvent], Any] | None = None

        self.wake_word.add_callback(self._on_wake_event)

    # -------------------------------------------------------------------------
    # INITIALIZATION & DEVICE SELECTION
    # -------------------------------------------------------------------------

    def list_input_devices(self) -> list[dict[str, Any]]:
        """Enumerate available microphone input devices."""
        return list_audio_input_devices()

    def select_input_device(self, device: int | str | None) -> int | None:
        """Select microphone input device by index, name substring, or None for default."""
        selected = self.wake_word.select_input_device(device)
        self.config.input_device_index = selected
        return selected

    async def initialize(self) -> bool:
        """Initialize all voice components."""
        results = [
            await self.wake_word.initialize(),
            await self.stt.initialize(),
            await self.tts.initialize(),
            await self.vad.initialize(),
        ]
        success = all(results)
        if success:
            logger.info("VoiceManager fully initialized")
        else:
            logger.warning(f"VoiceManager partial init: {results}")
        return success

    async def start(self) -> None:
        """Start voice processing pipeline."""
        if self._running:
            return

        self._running = True
        self._loop = asyncio.get_running_loop()

        await self.wake_word.start()
        await self._start_audio_streams()

        self._process_task = asyncio.create_task(self._process_loop())
        self._output_task = asyncio.create_task(self._output_loop())
        logger.info("VoiceManager started")

    async def stop(self) -> None:
        """Stop voice processing."""
        self._running = False
        await self.wake_word.stop()

        for task in [self._process_task, self._output_task]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        await self._stop_audio_streams()
        logger.info("VoiceManager stopped")

    # -------------------------------------------------------------------------
    # AUDIO STREAMS
    # -------------------------------------------------------------------------

    async def _start_audio_streams(self) -> None:
        """Start input/output audio streams."""
        try:
            import pyaudio

            self._pyaudio = pyaudio.PyAudio()
            input_kwargs: dict[str, Any] = {
                "format": pyaudio.paInt16,
                "channels": self.config.channels,
                "rate": self.config.sample_rate,
                "input": True,
                "frames_per_buffer": self.config.chunk_size,
                "stream_callback": self._input_callback,
            }
            if self.config.input_device_index is not None:
                input_kwargs["input_device_index"] = self.config.input_device_index

            self._input_stream = self._pyaudio.open(**input_kwargs)
            self._input_stream.start_stream()

            self._output_stream = self._pyaudio.open(
                format=pyaudio.paFloat32,
                channels=self.config.channels,
                rate=24000,
                output=True,
                frames_per_buffer=self.config.chunk_size,
            )

        except Exception as e:
            logger.error(f"Audio stream init failed: {e}")

    async def _stop_audio_streams(self) -> None:
        """Stop audio streams."""
        for stream in [self._input_stream, self._output_stream]:
            if stream:
                stream.stop_stream()
                stream.close()
        self._input_stream = None
        self._output_stream = None
        if hasattr(self, "_pyaudio"):
            self._pyaudio.terminate()
            delattr(self, "_pyaudio")

    def _input_callback(self, in_data, frame_count, time_info, status):
        """PyAudio input callback."""
        import pyaudio

        audio = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32767.0
        loop = getattr(self, "_loop", None)
        if loop and not loop.is_closed():
            def _enqueue():
                try:
                    self._audio_queue.put_nowait(audio)
                except asyncio.QueueFull:
                    pass
            loop.call_soon_threadsafe(_enqueue)
        return (None, pyaudio.paContinue)

    # -------------------------------------------------------------------------
    # BARGE-IN & INTERRUPTION
    # -------------------------------------------------------------------------

    def _clear_output_queue(self) -> int:
        cleared = 0
        while not self._output_queue.empty():
            try:
                self._output_queue.get_nowait()
                cleared += 1
            except asyncio.QueueEmpty:
                break
        return cleared

    async def interrupt(self) -> bool:
        """
        Immediately interrupt ongoing TTS playback / streaming (barge-in),
        flush queued audio, and switch to LISTENING.
        """
        was_active = self.state == VoiceState.SPEAKING or not self._output_queue.empty()
        self._interrupted = True
        self.state = VoiceState.BARGE_IN
        self._clear_output_queue()
        self._utterance_buffer = []
        self._silence_start = None
        self._utterance_start = None
        self.state = VoiceState.LISTENING

        if self.event_bus:
            try:
                await self.event_bus.publish_sync(
                    event_type="voice.barge_in",
                    source="voice_manager",
                    payload={"was_active": was_active, "timestamp": time.time()},
                )
            except Exception:
                pass

        logger.info("VoiceManager interrupted (barge-in, was_active=%s)", was_active)
        return was_active

    async def barge_in(self) -> bool:
        """Alias for interrupt() supporting explicit barge-in invocation."""
        return await self.interrupt()

    # -------------------------------------------------------------------------
    # PROCESSING LOOPS
    # -------------------------------------------------------------------------

    async def _process_loop(self) -> None:
        """Main audio processing loop."""
        while self._running:
            try:
                audio_chunk = await asyncio.wait_for(
                    self._audio_queue.get(),
                    timeout=0.1,
                )
                await self._process_audio_chunk(audio_chunk)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Voice process error: {e}")
                await asyncio.sleep(0.1)

    async def _process_audio_chunk(self, audio_chunk: np.ndarray) -> None:
        """Process single audio chunk based on current state."""
        if self.state == VoiceState.SLEEPING:
            pass
        elif self.state == VoiceState.LISTENING:
            await self._handle_listening(audio_chunk)
        elif self.state == VoiceState.SPEAKING:
            if self.config.barge_in_enabled:
                await self._check_barge_in(audio_chunk)

    async def _handle_listening(self, audio_chunk: np.ndarray) -> None:
        """Handle audio during listening state."""
        is_speech, _confidence = self.vad.is_speech(audio_chunk)
        now = time.time()

        if is_speech:
            self._utterance_buffer.append(audio_chunk)
            self._silence_start = None
            if self._utterance_start is None:
                self._utterance_start = now
            if self._utterance_start and (now - self._utterance_start) > self.config.max_utterance_length:
                await self._finalize_utterance()
        else:
            if self._utterance_buffer and self._silence_start is None:
                self._silence_start = now
            if (
                self._silence_start
                and self._utterance_buffer
                and (now - self._silence_start) > self.config.silence_timeout
            ):
                await self._finalize_utterance()

    async def _check_barge_in(self, audio_chunk: np.ndarray) -> None:
        """Check if user is interrupting (barge-in)."""
        is_speech, _ = self.vad.is_speech(audio_chunk)
        if is_speech:
            await self.interrupt()

    async def _finalize_utterance(self) -> None:
        """Process buffered utterance through STT."""
        if not self._utterance_buffer:
            return

        self.state = VoiceState.PROCESSING
        utterance = np.concatenate(self._utterance_buffer)
        self._utterance_buffer = []
        self._silence_start = None
        self._utterance_start = None

        stt_start = time.time()
        result = await self.stt.transcribe(
            utterance,
            sample_rate=self.config.sample_rate,
            language=None if self.config.auto_language else self.config.default_language,
        )
        stt_latency = time.time() - stt_start

        if result.text.strip():
            self.current_turn = ConversationTurn(
                turn_id=f"turn_{int(time.time() * 1000)}",
                user_text=result.text,
                assistant_text="",
                language=result.language,
                timestamp=time.time(),
                latency_stt=stt_latency,
                latency_tts=0.0,
                latency_total=0.0,
            )

            if self._on_transcription:
                await self._on_transcription(result)

            if self.event_bus:
                await self.event_bus.publish_sync(
                    event_type="voice.transcription",
                    source="voice_manager",
                    payload=result.__dict__,
                )

        self.state = VoiceState.LISTENING

    # -------------------------------------------------------------------------
    # OUTPUT LOOP (TTS PLAYBACK)
    # -------------------------------------------------------------------------

    async def _output_loop(self) -> None:
        """Play TTS audio output."""
        while self._running:
            try:
                audio_chunk = await asyncio.wait_for(
                    self._output_queue.get(),
                    timeout=0.1,
                )
                if self._output_stream and not self._interrupted:
                    audio_bytes = (audio_chunk * 32767).astype(np.int16).tobytes()
                    self._output_stream.write(audio_bytes)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Output loop error: {e}")
                await asyncio.sleep(0.1)

    # -------------------------------------------------------------------------
    # PUBLIC API
    # -------------------------------------------------------------------------

    async def speak(
        self,
        text: str,
        language: str | None = None,
        voice: str | None = None,
        interrupt: bool = False,
        preset: str | None = None,
        **kwargs,
    ) -> TTSResult:
        """Synthesize and queue text for speech output with barge-in support."""
        if interrupt:
            self._clear_output_queue()

        self._interrupted = False
        self.state = VoiceState.SPEAKING

        voice = voice or self.config.voice_profile_id
        preset = preset or self.config.voice_preset

        tts_kwargs = {
            "speed": kwargs.get("speed", self.config.tts_speed),
            "pitch": kwargs.get("pitch", self.config.tts_pitch),
            "volume": kwargs.get("volume", self.config.tts_volume),
            "stability": kwargs.get("stability", self.config.tts_stability),
            "similarity_boost": kwargs.get("similarity_boost", self.config.tts_similarity_boost),
            "style_exaggeration": kwargs.get("style_exaggeration", self.config.tts_style_exaggeration),
            "normalize": kwargs.get("normalize", self.config.tts_normalize),
            "add_padding": kwargs.get("add_padding", self.config.tts_add_padding),
            "apply_effects": True,
        }
        if self.config.tts_engine:
            tts_kwargs["engine"] = self.config.tts_engine
        tts_kwargs.update({k: v for k, v in kwargs.items() if k not in tts_kwargs})

        tts_start = time.time()
        result = await self.tts.synthesize(
            text=text,
            language=language or self.config.default_language,
            voice=voice,
            preset=preset,
            **tts_kwargs,
        )
        tts_latency = time.time() - tts_start

        if self.current_turn:
            self.current_turn.assistant_text = text
            self.current_turn.latency_tts = tts_latency
            self.current_turn.latency_total = (
                self.current_turn.latency_stt + self.current_turn.latency_tts
            )

        if len(result.audio) > 0 and not self._interrupted:
            chunk_size = self.config.chunk_size * 2
            for i in range(0, len(result.audio), chunk_size):
                if self._interrupted:
                    break
                chunk = result.audio[i:i + chunk_size]
                await self._output_queue.put(chunk)

        if self._on_tts_complete and not self._interrupted:
            await self._on_tts_complete(result)

        self.state = VoiceState.LISTENING
        return result

    async def speak_with_profile(
        self,
        text: str,
        profile_id: str,
        interrupt: bool = False,
        **kwargs,
    ) -> TTSResult:
        """Speak using a specific enhanced voice profile."""
        profile = get_voice_profile(profile_id)
        if not profile:
            raise ValueError(f"Voice profile not found: {profile_id}")

        return await self.speak(
            text=text,
            language=profile.language,
            voice=profile_id,
            interrupt=interrupt,
            preset=None,
            **kwargs,
        )

    def set_voice_preset(self, preset_name: str) -> bool:
        """Set the default voice preset."""
        preset = get_voice_preset(preset_name)
        if preset:
            self.config.voice_preset = preset_name
            self.config.voice_profile_id = preset.get("voice_id")
            logger.info(f"Voice preset changed to: {preset_name}")
            return True
        return False

    def set_voice_profile(self, profile_id: str) -> bool:
        """Set the default voice profile."""
        profile = get_voice_profile(profile_id)
        if profile:
            self.config.voice_profile_id = profile_id
            self.config.voice_preset = None
            logger.info(f"Voice profile changed to: {profile_id} ({profile.display_name})")
            return True
        return False

    def get_available_presets(self) -> list[dict]:
        from .tts_engine import list_voice_presets
        return list_voice_presets()

    def get_available_profiles(self, language: str | None = None) -> list[dict]:
        from .tts_engine import list_all_voices
        profiles = list_all_voices()
        if language:
            profiles = [p for p in profiles if p.language == language]
        return [p.to_dict() for p in profiles]

    def search_profiles(
        self,
        query: str = "",
        gender: VoiceGender | None = None,
        style: VoiceStyle | None = None,
        premium_only: bool = False,
        free_only: bool = False,
    ) -> list[dict]:
        from .tts_engine import get_tts_engine
        engine = get_tts_engine()
        profiles = engine.search_voices(
            query=query,
            language=self.config.default_language,
            gender=gender,
            style=style,
            premium_only=premium_only,
            free_only=free_only,
        )
        return [p.to_dict() for p in profiles]

    async def speak_streaming(
        self,
        text: str,
        language: str | None = None,
        voice: str | None = None,
    ) -> AsyncGenerator[np.ndarray, None]:
        """Stream TTS audio directly with barge-in cancellation checks."""
        self._interrupted = False
        self.state = VoiceState.SPEAKING

        async for chunk in self.tts.synthesize_streaming(
            text=text,
            language=language or self.config.default_language,
            voice=voice,
        ):
            if self._interrupted:
                break
            yield chunk
            await self._output_queue.put(chunk)

        self.state = VoiceState.LISTENING

    def set_callbacks(
        self,
        on_transcription: Callable[[TranscriptionResult], Any] | None = None,
        on_tts_complete: Callable[[TTSResult], Any] | None = None,
        on_wake: Callable[[WakeEvent], Any] | None = None,
    ) -> None:
        self._on_transcription = on_transcription
        self._on_tts_complete = on_tts_complete
        self._on_wake = on_wake

    async def _on_wake_event(self, event: WakeEvent) -> None:
        """Handle wake word detection."""
        logger.info(f"Wake word detected: {event.source.value} (confidence: {event.confidence:.2f})")

        if self.state == VoiceState.SLEEPING:
            self.state = VoiceState.LISTENING
            self._utterance_buffer = []
            self._silence_start = None
            self._utterance_start = None
            await self.speak("Yes, sir?", interrupt=True)

        if self._on_wake:
            await self._on_wake(event)

    def on_transcription(self, callback: Callable[[TranscriptionResult], Any]) -> None:
        self._on_transcription = callback

    def on_tts_complete(self, callback: Callable[[TTSResult], Any]) -> None:
        self._on_tts_complete = callback

    def on_wake(self, callback: Callable[[WakeEvent], Any]) -> None:
        self._on_wake = callback

    def get_status(self) -> dict:
        return {
            "state": self.state.value,
            "running": self._running,
            "config": {
                "sample_rate": self.config.sample_rate,
                "vad_enabled": self.config.vad_enabled,
                "barge_in_enabled": self.config.barge_in_enabled,
                "input_device_index": self.config.input_device_index,
            },
            "components": {
                "wake_word": self.wake_word.get_status(),
                "stt": self.stt.get_stats(),
                "tts": self.tts.get_stats(),
            },
        }

    def get_conversation_history(self, limit: int = 50) -> list[ConversationTurn]:
        return self.conversation_history[-limit:]


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_voice: VoiceManager | None = None


def get_voice_manager(
    config: VoiceConfig | None = None,
    websocket_manager=None,
    event_bus=None,
) -> VoiceManager:
    global _global_voice
    if _global_voice is None:
        _global_voice = VoiceManager(config, websocket_manager, event_bus)
    return _global_voice


async def init_voice_manager(
    config: VoiceConfig | None = None,
    websocket_manager=None,
    event_bus=None,
) -> VoiceManager:
    manager = get_voice_manager(config, websocket_manager, event_bus)
    await manager.initialize()
    return manager


async def shutdown_voice_manager() -> None:
    global _global_voice
    if _global_voice:
        await _global_voice.stop()
        _global_voice = None


__all__ = [
    "VoiceManager",
    "VoiceConfig",
    "VoiceState",
    "ConversationTurn",
    "VADProcessor",
    "get_voice_manager",
    "init_voice_manager",
    "shutdown_voice_manager",
]
