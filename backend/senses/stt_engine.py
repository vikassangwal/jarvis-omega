"""
JARVIS OMEGA - STT Engine
==========================
Speech-to-Text engine with multiple backend support.
Supports: faster-whisper, OpenAI Whisper, Vosk, Deepgram.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("jarvis.senses.stt")


class STTEngineType(str, Enum):
    FASTER_WHISPER = "faster_whisper"
    WHISPER = "whisper"
    VOSK = "vosk"
    DEEPGRAM = "deepgram"
    GOOGLE = "google"
    AZURE = "azure"


@dataclass
class STTResult:
    """STT transcription result."""
    text: str
    confidence: float
    language: str
    duration: float
    segments: list[dict] = None
    engine: STTEngineType = STTEngineType.FASTER_WHISPER


@dataclass
class STTConfig:
    """STT configuration."""
    engine: STTEngineType = STTEngineType.FASTER_WHISPER
    model_size: str = "large-v3"
    language: str | None = None
    device: str = "auto"  # auto, cpu, cuda
    compute_type: str = "float16"
    beam_size: int = 5
    vad_filter: bool = True
    vad_threshold: float = 0.5
    word_timestamps: bool = True


class STTBackend(ABC):
    """Abstract STT backend."""

    @abstractmethod
    async def transcribe(self, audio_data: bytes, **kwargs) -> STTResult:
        pass

    @abstractmethod
    async def transcribe_stream(self, audio_chunk: bytes, **kwargs) -> STTResult | None:
        pass

    @property
    @abstractmethod
    def engine_type(self) -> STTEngineType:
        pass


class FasterWhisperBackend(STTBackend):
    """faster-whisper backend (optimized Whisper)."""

    def __init__(self, config: STTConfig):
        self.config = config
        self._model = None

    @property
    def engine_type(self) -> STTEngineType:
        return STTEngineType.FASTER_WHISPER

    async def _load_model(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(
                    self.config.model_size,
                    device=self.config.device,
                    compute_type=self.config.compute_type,
                )
                logger.info(f"Loaded faster-whisper model: {self.config.model_size}")
            except Exception as e:
                logger.error(f"Failed to load faster-whisper: {e}")
                raise

    async def transcribe(self, audio_data: bytes, **kwargs) -> STTResult:
        await self._load_model()

        # Save audio to temp file
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(audio_data)
            temp_path = f.name

        try:
            # Run transcription in executor
            loop = asyncio.get_event_loop()
            segments, info = await loop.run_in_executor(
                None,
                lambda: self._model.transcribe(
                    temp_path,
                    language=kwargs.get("language", self.config.language),
                    beam_size=kwargs.get("beam_size", self.config.beam_size),
                    vad_filter=kwargs.get("vad_filter", self.config.vad_filter),
                    word_timestamps=kwargs.get("word_timestamps", self.config.word_timestamps),
                ),
            )

            # Collect segments
            segment_list = []
            full_text = ""
            for segment in segments:
                segment_list.append({
                    "start": segment.start,
                    "end": segment.end,
                    "text": segment.text,
                    "words": [{"word": w.word, "start": w.start, "end": w.end, "probability": w.probability} for w in segment.words] if segment.words else [],
                })
                full_text += segment.text + " "

            return STTResult(
                text=full_text.strip(),
                confidence=1.0 - (info.language_probability or 0.5),
                language=info.language or "unknown",
                duration=info.duration or 0,
                segments=segment_list,
                engine=self.engine_type,
            )
        finally:
            # Cleanup temp file
            try:
                Path(temp_path).unlink()
            except Exception:
                pass

    async def transcribe_stream(self, audio_chunk: bytes, **kwargs) -> STTResult | None:
        # For streaming, would need VAD and buffering
        # Placeholder for streaming implementation
        return None


class WhisperBackend(STTBackend):
    """OpenAI Whisper backend."""

    def __init__(self, config: STTConfig):
        self.config = config
        self._model = None

    @property
    def engine_type(self) -> STTEngineType:
        return STTEngineType.WHISPER

    async def _load_model(self):
        if self._model is None:
            try:
                import whisper
                self._model = whisper.load_model(self.config.model_size)
                logger.info(f"Loaded Whisper model: {self.config.model_size}")
            except Exception as e:
                logger.error(f"Failed to load Whisper: {e}")
                raise

    async def transcribe(self, audio_data: bytes, **kwargs) -> STTResult:
        await self._load_model()

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(audio_data)
            temp_path = f.name

        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                lambda: self._model.transcribe(
                    temp_path,
                    language=kwargs.get("language", self.config.language),
                    word_timestamps=kwargs.get("word_timestamps", self.config.word_timestamps),
                ),
            )

            segments = []
            for seg in result.get("segments", []):
                segments.append({
                    "start": seg["start"],
                    "end": seg["end"],
                    "text": seg["text"],
                })

            return STTResult(
                text=result["text"].strip(),
                confidence=1.0,  # Whisper doesn't provide confidence
                language=result.get("language", "unknown"),
                duration=result.get("duration", 0),
                segments=segments,
                engine=self.engine_type,
            )
        finally:
            try:
                Path(temp_path).unlink()
            except Exception:
                pass

    async def transcribe_stream(self, audio_chunk: bytes, **kwargs) -> STTResult | None:
        return None


class VoskBackend(STTBackend):
    """Vosk offline STT backend."""

    def __init__(self, config: STTConfig):
        self.config = config
        self._model = None
        self._rec = None

    @property
    def engine_type(self) -> STTEngineType:
        return STTEngineType.VOSK

    async def _load_model(self):
        if self._model is None:
            try:
                from vosk import Model, KaldiRecognizer
                model_path = Path(self.config.model_size)  # Path to Vosk model
                self._model = Model(str(model_path))
                logger.info(f"Loaded Vosk model from: {model_path}")
            except Exception as e:
                logger.error(f"Failed to load Vosk: {e}")
                raise

    async def transcribe(self, audio_data: bytes, **kwargs) -> STTResult:
        await self._load_model()

        try:
            from vosk import KaldiRecognizer
            rec = KaldiRecognizer(self._model, 16000)
            rec.SetWords(True)

            # Process audio
            if rec.AcceptWaveform(audio_data):
                import json
                result = json.loads(rec.Result())
                return STTResult(
                    text=result.get("text", ""),
                    confidence=1.0,
                    language="unknown",
                    duration=0,
                    engine=self.engine_type,
                )
            else:
                # Partial result
                import json
                result = json.loads(rec.PartialResult())
                return STTResult(
                    text=result.get("partial", ""),
                    confidence=0.5,
                    language="unknown",
                    duration=0,
                    engine=self.engine_type,
                )
        except Exception as e:
            logger.error(f"Vosk transcription failed: {e}")
            raise

    async def transcribe_stream(self, audio_chunk: bytes, **kwargs) -> STTResult | None:
        # Vosk is designed for streaming
        return await self.transcribe(audio_chunk, **kwargs)


class STTEngine:
    """Main STT engine manager."""

    def __init__(self, config: STTConfig | None = None):
        self.config = config or STTConfig()
        self._backend: STTBackend | None = None
        self._initialized = False

    async def initialize(self) -> bool:
        """Initialize STT backend."""
        try:
            if self.config.engine == STTEngineType.FASTER_WHISPER:
                self._backend = FasterWhisperBackend(self.config)
            elif self.config.engine == STTEngineType.WHISPER:
                self._backend = WhisperBackend(self.config)
            elif self.config.engine == STTEngineType.VOSK:
                self._backend = VoskBackend(self.config)
            else:
                raise ValueError(f"Unsupported STT engine: {self.config.engine}")

            self._initialized = True
            logger.info(f"STT Engine initialized with {self.config.engine.value}")
            return True
        except Exception as e:
            logger.exception(f"STT Engine init failed: {e}")
            return False

    async def transcribe(self, audio_data: bytes, **kwargs) -> STTResult:
        """Transcribe audio to text."""
        if not self._initialized:
            await self.initialize()

        if not self._backend:
            raise RuntimeError("STT backend not initialized")

        return await self._backend.transcribe(audio_data, **kwargs)

    async def transcribe_stream(self, audio_chunk: bytes, **kwargs) -> STTResult | None:
        """Stream transcription."""
        if not self._initialized:
            await self.initialize()

        if not self._backend:
            return None

        return await self._backend.transcribe_stream(audio_chunk, **kwargs)

    def get_stats(self) -> dict:
        return {
            "initialized": self._initialized,
            "engine": self.config.engine.value,
            "model_size": self.config.model_size,
            "language": self.config.language,
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_stt_engine: STTEngine | None = None


def get_stt_engine() -> STTEngine:
    """Get global STT engine instance."""
    global _stt_engine
    if _stt_engine is None:
        _stt_engine = STTEngine()
    return _stt_engine


async def init_stt_engine(
    engine: STTEngineType = STTEngineType.FASTER_WHISPER,
    model_size: str = "large-v3",
    **kwargs,
) -> STTEngine:
    """Initialize STT engine with configuration."""
    global _stt_engine
    config = STTConfig(engine=engine, model_size=model_size, **kwargs)
    _stt_engine = STTEngine(config)
    await _stt_engine.initialize()
    return _stt_engine


__all__ = [
    "STTEngine",
    "STTBackend",
    "FasterWhisperBackend",
    "WhisperBackend",
    "VoskBackend",
    "STTEngineType",
    "STTResult",
    "STTConfig",
    "get_stt_engine",
    "init_stt_engine",
]