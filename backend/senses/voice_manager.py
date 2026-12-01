"""
JARVIS OMEGA - Voice Manager
=============================
Unified voice interface coordinating wake word, STT, TTS, and VAD.
Manages full-duplex conversation with barge-in support.
"""

from __future__ import annotations

import asyncio
import logging
import numpy as np
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncGenerator, Callable, Optional

from senses.wake_word import WakeWordEngine, WakeEvent, WakeSource
from senses.stt_engine import STTEngine, TranscriptionResult
from senses.tts_engine import TTSEngine, TTSResult, get_voice_preset, get_voice_profile, VoiceGender, VoiceStyle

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
    vad_threshold: float = 0.5
    vad_enabled: bool = True
    auto_language: bool = True
    default_language: str = "en"
    barge_in_enabled: bool = True
    silence_timeout: float = 3.0
    max_utterance_length: float = 30.0

    # Enhanced voice settings
    voice_preset: str | None = "jarvis_classic"  # jarvis_classic, friday_mode, tactical, etc.
    voice_profile_id: str | None = None  # Specific profile ID (jarvis_prime, edge_aria, etc.)
    tts_speed: float = 1.0
    tts_pitch: float = 0.0
    tts_volume: float = 1.0
    tts_stability: float | None = None
    tts_similarity_boost: float | None = None
    tts_style_exaggeration: float | None = None
    tts_normalize: bool = True
    tts_add_padding: bool = True
    tts_engine: str | None = None  # edge_tts, elevenlabs, openai_tts, coqui_tts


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
            # Load Silero VAD
            self._model, utils = torch.hub.load(
                repo_or_dir='snakers4/silero-vad',
                model='silero_vad',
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
        if self._model is not None:
            try:
                import torch
                # Silero expects 512 samples at 16kHz
                if len(audio_chunk) >= 512:
                    tensor = torch.from_numpy(audio_chunk[:512].astype(np.float32))
                    speech_prob = self._model(tensor, self.sample_rate).item()
                    return speech_prob > self.threshold, speech_prob
            except Exception:
                pass

        # Fallback: energy-based
        energy = np.sqrt(np.mean(audio_chunk ** 2))
        return energy > self.threshold, float(energy)


# =============================================================================
# VOICE MANAGER
# =============================================================================

class VoiceManager:
    """
    Unified voice interface managing the complete voice pipeline:
    Wake Word -> VAD -> STT -> Processing -> TTS -> Output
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

        # Register wake word callback
        self.wake_word.add_callback(self._on_wake_event)

    # -------------------------------------------------------------------------
    # INITIALIZATION
    # -------------------------------------------------------------------------

    async def initialize(self) -> bool:
        """Initialize all voice components."""
        results = []

        # Initialize wake word
        results.append(await self.wake_word.initialize())

        # Initialize STT
        results.append(await self.stt.initialize())

        # Initialize TTS
        results.append(await self.tts.initialize())

        # Initialize VAD
        results.append(await self.vad.initialize())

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

        # Start wake word detection
        await self.wake_word.start()

        # Start audio I/O
        await self._start_audio_streams()

        # Start processing loops
        self._process_task = asyncio.create_task(self._process_loop())
        self._output_task = asyncio.create_task(self._output_loop())

        logger.info("VoiceManager started")

    async def stop(self) -> None:
        """Stop voice processing."""
        self._running = False

        # Stop wake word
        await self.wake_word.stop()

        # Stop tasks
        for task in [self._process_task, self._output_task]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        # Stop audio streams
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

            # Input stream
            self._input_stream = self._pyaudio.open(
                format=pyaudio.paInt16,
                channels=self.config.channels,
                rate=self.config.sample_rate,
                input=True,
                frames_per_buffer=self.config.chunk_size,
                stream_callback=self._input_callback,
            )
            self._input_stream.start_stream()

            # Output stream
            self._output_stream = self._pyaudio.open(
                format=pyaudio.paFloat32,
                channels=self.config.channels,
                rate=24000,  # TTS sample rate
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
        if hasattr(self, '_pyaudio'):
            self._pyaudio.terminate()

    def _input_callback(self, in_data, frame_count, time_info, status):
        """PyAudio input callback."""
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
            # Only wake word detection
            pass  # Handled by wake_word engine callback

        elif self.state == VoiceState.LISTENING:
            # VAD + buffer for STT
            await self._handle_listening(audio_chunk)

        elif self.state == VoiceState.SPEAKING:
            # Check for barge-in
            if self.config.barge_in_enabled:
                await self._check_barge_in(audio_chunk)

    async def _handle_listening(self, audio_chunk: np.ndarray) -> None:
        """Handle audio during listening state."""
        is_speech, confidence = self.vad.is_speech(audio_chunk)
        now = time.time()

        if is_speech:
            # Speech detected
            self._utterance_buffer.append(audio_chunk)
            self._silence_start = None

            if self._utterance_start is None:
                self._utterance_start = now

            # Check max utterance length
            if self._utterance_start and (now - self._utterance_start) > self.config.max_utterance_length:
                await self._finalize_utterance()

        else:
            # Silence detected
            if self._utterance_buffer and self._silence_start is None:
                self._silence_start = now

            # Check silence timeout
            if (self._silence_start and
                self._utterance_buffer and
                (now - self._silence_start) > self.config.silence_timeout):
                await self._finalize_utterance()

    async def _check_barge_in(self, audio_chunk: np.ndarray) -> None:
        """Check if user is interrupting (barge-in)."""
        is_speech, _ = self.vad.is_speech(audio_chunk)

        if is_speech:
            # User started speaking during TTS - interrupt
            self.state = VoiceState.BARGE_IN
            logger.info("Barge-in detected - interrupting TTS")

            # Clear output queue
            while not self._output_queue.empty():
                try:
                    self._output_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

            # Switch to listening
            self.state = VoiceState.LISTENING
            self._utterance_buffer = []
            self._silence_start = None
            self._utterance_start = None

    async def _finalize_utterance(self) -> None:
        """Process buffered utterance through STT."""
        if not self._utterance_buffer:
            return

        self.state = VoiceState.PROCESSING

        # Combine audio
        utterance = np.concatenate(self._utterance_buffer)
        self._utterance_buffer = []
        self._silence_start = None
        self._utterance_start = None

        # Run STT
        stt_start = time.time()
        result = await self.stt.transcribe(
            utterance,
            sample_rate=self.config.sample_rate,
            language=None if self.config.auto_language else self.config.default_language,
        )
        stt_latency = time.time() - stt_start

        if result.text.strip():
            # Create conversation turn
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

            # Callback
            if self._on_transcription:
                await self._on_transcription(result)

            # Emit event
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
                # Get audio from output queue
                audio_chunk = await asyncio.wait_for(
                    self._output_queue.get(),
                    timeout=0.1,
                )

                if self._output_stream:
                    # Convert float32 to bytes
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
        """Synthesize and queue text for speech output with enhanced quality settings.

        Args:
            text: Text to speak
            language: Language code (defaults to config default_language)
            voice: Voice profile ID or engine voice ID
            interrupt: Whether to interrupt current speech
            preset: Voice preset name (jarvis_classic, friday_mode, tactical, etc.)
            **kwargs: Additional TTS parameters (speed, pitch, volume, stability, etc.)
        """
        if interrupt:
            # Clear any pending output
            while not self._output_queue.empty():
                try:
                    self._output_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

        self.state = VoiceState.SPEAKING

        # Determine voice and preset from config if not provided
        voice = voice or self.config.voice_profile_id
        preset = preset or self.config.voice_preset

        # Prepare TTS parameters from config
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

        # Add engine override if specified
        if self.config.tts_engine:
            tts_kwargs["engine"] = self.config.tts_engine

        # Merge with any additional kwargs
        tts_kwargs.update({k: v for k, v in kwargs.items() if k not in tts_kwargs})

        # Synthesize with enhanced settings
        tts_start = time.time()
        result = await self.tts.synthesize(
            text=text,
            language=language or self.config.default_language,
            voice=voice,
            preset=preset,
            **tts_kwargs,
        )
        tts_latency = time.time() - tts_start

        # Update turn
        if self.current_turn:
            self.current_turn.assistant_text = text
            self.current_turn.latency_tts = tts_latency
            self.current_turn.latency_total = (
                self.current_turn.latency_stt + self.current_turn.latency_tts
            )

        # Queue audio in chunks
        if len(result.audio) > 0:
            chunk_size = self.config.chunk_size * 2
            for i in range(0, len(result.audio), chunk_size):
                chunk = result.audio[i:i+chunk_size]
                await self._output_queue.put(chunk)

        # Callback
        if self._on_tts_complete:
            await self._on_tts_complete(result)

        # Return to listening after speech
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
            preset=None,  # Profile has its own settings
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
        """Get list of available voice presets."""
        from senses.tts_engine import list_voice_presets
        return list_voice_presets()

    def get_available_profiles(self, language: str | None = None) -> list[dict]:
        """Get available enhanced voice profiles."""
        from senses.tts_engine import list_all_voices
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
        """Search voice profiles with filters."""
        from senses.tts_engine import get_tts_engine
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
        """Stream TTS audio directly."""
        self.state = VoiceState.SPEAKING

        async for chunk in self.tts.synthesize_streaming(
            text=text,
            language=language or self.config.default_language,
            voice=voice,
        ):
            yield chunk
            await self._output_queue.put(chunk)

        self.state = VoiceState.LISTENING

    def set_callbacks(
        self,
        on_transcription: Callable[[TranscriptionResult], Any] = None,
        on_tts_complete: Callable[[TTSResult], Any] = None,
        on_wake: Callable[[WakeEvent], Any] = None,
    ) -> None:
        """Set event callbacks."""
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

            # Play wake acknowledgment
            await self.speak("Yes, sir?", interrupt=True)

        if self._on_wake:
            await self._on_wake(event)

    # Callbacks for external integration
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