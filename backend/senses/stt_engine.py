"""
JARVIS OMEGA - Speech-to-Text Engine
=====================================
Multi-engine STT with faster-whisper (local 8 GB CPU-friendly default),
whisper.cpp (CLI / HTTP server bridge), Vosk (thread-safe offline),
OpenAI Whisper API, and Google Cloud STT (strictly cloud-gated).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import tempfile
import threading
import time
import wave
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, AsyncGenerator, Optional

import numpy as np

logger = logging.getLogger("jarvis.senses.stt")


# =============================================================================
# STT TYPES & HELPERS
# =============================================================================

class STTEngineType(Enum):
    FASTER_WHISPER = "faster_whisper"
    WHISPER_CPP = "whisper_cpp"
    OPENAI_API = "openai_api"
    GOOGLE_CLOUD = "google_cloud"
    VOSK = "vosk"


@dataclass
class TranscriptionResult:
    """Result of speech transcription."""
    text: str
    language: str
    language_probability: float
    duration: float
    segments: list[dict] = field(default_factory=list)
    engine: STTEngineType = STTEngineType.FASTER_WHISPER
    confidence: float = 0.0
    is_final: bool = True


@dataclass
class StreamingTranscription:
    """Streaming transcription chunk."""
    text: str
    is_final: bool
    start_time: float
    end_time: float
    language: str = ""


def _save_wav(path: str, audio: np.ndarray, sample_rate: int) -> None:
    """Write mono PCM16 WAV file from float or int16 numpy array."""
    arr = np.asarray(audio)
    if arr.dtype == np.float32 or arr.dtype == np.float64:
        arr = np.clip(arr * 32767.0, -32768, 32767).astype(np.int16)
    elif arr.dtype != np.int16:
        arr = arr.astype(np.int16)

    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(arr.tobytes())


def _is_cloud_api_allowed(explicit: bool | None = None) -> bool:
    """Resolve cloud_api_allowed gate safely (fail-closed if unavailable)."""
    if explicit is not None:
        return bool(explicit)
    try:
        from config import get_settings
        return bool(get_settings().security.cloud_api_allowed)
    except Exception:
        try:
            from backend.config import get_settings
            return bool(get_settings().security.cloud_api_allowed)
        except Exception:
            return False


# =============================================================================
# FASTER WHISPER ENGINE (Local, 8 GB RAM CPU-friendly defaults)
# =============================================================================

class FasterWhisperEngine:
    """Local STT using faster-whisper (CTranslate2 optimized, offline-first)."""

    def __init__(
        self,
        model_size: str = "tiny",
        device: str = "cpu",
        compute_type: str = "int8",
        download_root: str | None = None,
    ):
        default_dir = Path(__file__).resolve().parents[1] / "data" / "models" / "whisper"
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root or os.getenv("JARVIS_WHISPER_DIR") or str(default_dir)
        self._model = None
        self._initialized = False

    async def initialize(self) -> bool:
        """Initialize faster-whisper model (CPU int8 offline-first using cached weights)."""
        try:
            from faster_whisper import WhisperModel

            if self.device == "auto":
                has_cuda = False
                try:
                    import torch
                    has_cuda = bool(torch.cuda.is_available())
                except Exception:
                    has_cuda = False
                self.device = "cuda" if has_cuda else "cpu"
                if self.device == "cuda" and self.compute_type == "int8":
                    self.compute_type = "float16"
                elif self.device == "cpu":
                    self.compute_type = "int8"

            Path(self.download_root).mkdir(parents=True, exist_ok=True)

            def _load_model():
                candidates = [self.model_size]
                if self.model_size != "tiny":
                    candidates.append("tiny")
                # 1. Try cached offline model first with zero network overhead
                for cand in candidates:
                    try:
                        model = WhisperModel(
                            cand,
                            device=self.device,
                            compute_type=self.compute_type,
                            download_root=self.download_root,
                            local_files_only=True,
                        )
                        self.model_size = cand
                        return model
                    except Exception:
                        continue
                # 2. Fall back to network download if not cached locally yet
                return WhisperModel(
                    self.model_size,
                    device=self.device,
                    compute_type=self.compute_type,
                    download_root=self.download_root,
                )

            self._model = await asyncio.to_thread(_load_model)
            self._initialized = self._model is not None
            if self._initialized:
                logger.info(
                    "Faster-Whisper initialized: %s on %s (%s)",
                    self.model_size,
                    self.device,
                    self.compute_type,
                )
            return self._initialized

        except ImportError:
            logger.warning("faster-whisper not installed")
            self._initialized = False
            return False
        except Exception as e:
            logger.error(f"Faster-Whisper init failed: {e}")
            self._initialized = False
            return False

    def _run_transcribe_sync(
        self,
        wav_path: str,
        language: str | None,
        vad_filter: bool,
    ) -> tuple[list[dict[str, Any]], str, float, str]:
        """Execute blocking faster-whisper inference and materialize segments in worker thread."""
        if self._model is None:
            raise RuntimeError("Faster-Whisper model is not initialized")

        segments, info = self._model.transcribe(
            wav_path,
            language=language,
            vad_filter=vad_filter,
            vad_parameters=dict(min_silence_duration_ms=500),
            beam_size=5,
            best_of=5,
        )

        segment_list: list[dict[str, Any]] = []
        full_text: list[str] = []
        for seg in segments:
            segment_list.append({
                "start": seg.start,
                "end": seg.end,
                "text": seg.text,
                "probability": getattr(seg, "avg_logprob", 0.0),
            })
            full_text.append(seg.text)

        detected_lang = getattr(info, "language", None) or language or "en"
        lang_prob = float(getattr(info, "language_probability", 1.0))
        return segment_list, detected_lang, lang_prob, " ".join(full_text).strip()

    async def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: str | None = None,
        vad_filter: bool = True,
    ) -> TranscriptionResult:
        """Transcribe audio array without blocking the asyncio event loop."""
        if not self._initialized or self._model is None:
            ok = await self.initialize()
            if not ok or self._model is None:
                return TranscriptionResult(
                    text="",
                    language=language or "en",
                    language_probability=0.0,
                    duration=0.0,
                    engine=STTEngineType.FASTER_WHISPER,
                )

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            _save_wav(tmp.name, audio, sample_rate)
            tmp_path = tmp.name

        try:
            start = time.time()
            segment_list, detected_lang, lang_prob, text = await asyncio.to_thread(
                self._run_transcribe_sync,
                tmp_path,
                language,
                vad_filter,
            )
            duration = time.time() - start

            return TranscriptionResult(
                text=text,
                language=detected_lang,
                language_probability=lang_prob,
                duration=duration,
                segments=segment_list,
                engine=STTEngineType.FASTER_WHISPER,
                confidence=lang_prob,
            )

        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    async def transcribe_streaming(
        self,
        audio_chunks: AsyncGenerator[np.ndarray, None],
        sample_rate: int = 16000,
        language: str | None = None,
    ) -> AsyncGenerator[StreamingTranscription, None]:
        """Streaming transcription with 2-second chunk buffering."""
        buffer: list[np.ndarray] = []
        buffer_duration = 0.0

        async for chunk in audio_chunks:
            buffer.append(chunk)
            buffer_duration += len(chunk) / max(1, sample_rate)

            if buffer_duration >= 2.0:
                combined = np.concatenate(buffer)
                result = await self.transcribe(combined, sample_rate, language)
                now = time.time()
                yield StreamingTranscription(
                    text=result.text,
                    is_final=True,
                    start_time=now - buffer_duration,
                    end_time=now,
                    language=result.language,
                )
                buffer = []
                buffer_duration = 0.0

        if buffer:
            combined = np.concatenate(buffer)
            result = await self.transcribe(combined, sample_rate, language)
            now = time.time()
            yield StreamingTranscription(
                text=result.text,
                is_final=True,
                start_time=now - buffer_duration,
                end_time=now,
                language=result.language,
            )


# =============================================================================
# WHISPER.CPP ENGINE (Local CLI / HTTP Server Bridge)
# =============================================================================

class WhisperCppEngine:
    """
    Local STT bridge for whisper.cpp via CLI (`whisper-cli` / `whisper-cpp`)
    or whisper.cpp HTTP server (`/inference`).
    """

    DEFAULT_BINARIES = ("whisper-cli", "whisper-cpp", "main")

    def __init__(
        self,
        binary_path: str | None = None,
        model_path: str | None = None,
        server_url: str | None = None,
        threads: int = 4,
        timeout: float = 60.0,
    ):
        self.binary_path = binary_path or os.getenv("WHISPER_CPP_BIN")
        self.model_path = model_path or os.getenv("WHISPER_CPP_MODEL")
        self.server_url = (server_url or os.getenv("WHISPER_CPP_URL") or "").rstrip("/") or None
        self.threads = threads
        self.timeout = timeout
        self._resolved_binary: str | None = None
        self._initialized = False

    def find_binary(self) -> str | None:
        """Locate whisper-cli or whisper.cpp binary cleanly on PATH or explicit path."""
        if self.binary_path:
            if Path(self.binary_path).is_file():
                return self.binary_path
            found = shutil.which(self.binary_path)
            if found:
                return found

        for candidate in self.DEFAULT_BINARIES:
            found = shutil.which(candidate)
            if found:
                return found
        return None

    async def initialize(self) -> bool:
        """Verify whisper.cpp server URL or CLI binary + model availability."""
        if self.server_url:
            try:
                import httpx
                async with httpx.AsyncClient(timeout=2.0) as client:
                    resp = await client.get(self.server_url)
                    if resp.status_code < 500:
                        self._initialized = True
                        logger.info("WhisperCppEngine initialized via server: %s", self.server_url)
                        return True
            except Exception as e:
                logger.warning("whisper.cpp server check failed (%s): %s", self.server_url, e)

        self._resolved_binary = self.find_binary()
        if not self._resolved_binary:
            logger.info("whisper-cli binary not found on PATH")
            self._initialized = False
            return False

        if not self.model_path or not Path(self.model_path).exists():
            logger.info("whisper.cpp model path missing or not found: %s", self.model_path)
            self._initialized = False
            return False

        self._initialized = True
        logger.info("WhisperCppEngine initialized via CLI: %s", self._resolved_binary)
        return True

    async def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe audio using whisper.cpp HTTP server or CLI subprocess."""
        if not self._initialized:
            ok = await self.initialize()
            if not ok:
                return TranscriptionResult(
                    text="",
                    language=language or "en",
                    language_probability=0.0,
                    duration=0.0,
                    engine=STTEngineType.WHISPER_CPP,
                )

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            _save_wav(tmp.name, audio, sample_rate)
            tmp_path = tmp.name

        try:
            start = time.time()
            if self.server_url:
                return await self._transcribe_server(tmp_path, language, start)
            return await self._transcribe_cli(tmp_path, language, start)
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    async def _transcribe_server(
        self,
        wav_path: str,
        language: str | None,
        start: float,
    ) -> TranscriptionResult:
        import httpx

        data: dict[str, str] = {"response_format": "json"}
        if language:
            data["language"] = language

        with open(wav_path, "rb") as f:
            files = {"file": ("audio.wav", f, "audio/wav")}
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(f"{self.server_url}/inference", data=data, files=files)
                resp.raise_for_status()
                payload = resp.json()

        text = str(payload.get("text", "")).strip()
        return TranscriptionResult(
            text=text,
            language=str(payload.get("language") or language or "en"),
            language_probability=1.0 if text else 0.0,
            duration=time.time() - start,
            segments=list(payload.get("segments") or []),
            engine=STTEngineType.WHISPER_CPP,
            confidence=1.0 if text else 0.0,
        )

    async def _transcribe_cli(
        self,
        wav_path: str,
        language: str | None,
        start: float,
    ) -> TranscriptionResult:
        if not self._resolved_binary or not self.model_path:
            return TranscriptionResult(
                text="",
                language=language or "en",
                language_probability=0.0,
                duration=0.0,
                engine=STTEngineType.WHISPER_CPP,
            )

        out_prefix = f"{wav_path}.out"
        json_out = Path(f"{out_prefix}.json")
        cmd = [
            self._resolved_binary,
            "-m", str(self.model_path),
            "-f", wav_path,
            "-t", str(self.threads),
            "-oj",
            "-of", out_prefix,
            "-nt",
        ]
        if language:
            cmd.extend(["-l", language])

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=self.timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise TimeoutError("whisper-cli transcription timed out")

        if proc.returncode != 0:
            err_msg = stderr.decode(errors="replace").strip()
            raise RuntimeError(f"whisper-cli failed ({proc.returncode}): {err_msg}")

        segments: list[dict[str, Any]] = []
        text = ""
        detected_lang = language or "en"

        if json_out.exists():
            try:
                parsed = json.loads(json_out.read_text(encoding="utf-8"))
                detected_lang = (
                    parsed.get("result", {}).get("language")
                    or detected_lang
                )
                for seg in parsed.get("transcription", []):
                    seg_text = str(seg.get("text", "")).strip()
                    if seg_text:
                        segments.append({
                            "start": seg.get("offsets", {}).get("from", 0) / 1000.0,
                            "end": seg.get("offsets", {}).get("to", 0) / 1000.0,
                            "text": seg_text,
                        })
                text = " ".join(s["text"] for s in segments).strip()
            finally:
                json_out.unlink(missing_ok=True)

        if not text:
            text = stdout.decode(errors="replace").strip()

        return TranscriptionResult(
            text=text,
            language=detected_lang,
            language_probability=1.0 if text else 0.0,
            duration=time.time() - start,
            segments=segments,
            engine=STTEngineType.WHISPER_CPP,
            confidence=0.9 if text else 0.0,
        )


# =============================================================================
# OPENAI WHISPER API ENGINE (Cloud)
# =============================================================================

class OpenAIWhisperEngine:
    """Cloud STT using OpenAI Whisper API."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "whisper-1",
        cloud_api_allowed: bool | None = None,
    ):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model
        self.cloud_api_allowed = cloud_api_allowed
        self._client = None
        self._initialized = False

    def _check_cloud_allowed(self) -> bool:
        return _is_cloud_api_allowed(self.cloud_api_allowed)

    async def initialize(self) -> bool:
        if not self._check_cloud_allowed():
            logger.info("OpenAIWhisperEngine disabled (cloud_api_allowed=False)")
            return False
        if not self.api_key:
            return False
        try:
            import openai
            self._client = openai.AsyncOpenAI(api_key=self.api_key)
            self._initialized = True
            return True
        except Exception as e:
            logger.error(f"OpenAI client init failed: {e}")
            return False

    async def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: str | None = None,
    ) -> TranscriptionResult:
        if not self._check_cloud_allowed():
            raise PermissionError("OpenAI Whisper cloud STT is disabled (cloud_api_allowed=False)")

        if not self._client:
            return TranscriptionResult(
                text="",
                language=language or "en",
                language_probability=0.0,
                duration=0.0,
                engine=STTEngineType.OPENAI_API,
            )

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            _save_wav(tmp.name, audio, sample_rate)
            tmp_path = tmp.name

        try:
            start = time.time()
            with open(tmp_path, "rb") as f:
                transcript = await self._client.audio.transcriptions.create(
                    model=self.model,
                    file=f,
                    language=language,
                    response_format="verbose_json",
                    timestamp_granularities=["segment"],
                )

            duration = time.time() - start
            segments = []
            if hasattr(transcript, "segments") and transcript.segments:
                for seg in transcript.segments:
                    segments.append({
                        "start": seg.start,
                        "end": seg.end,
                        "text": seg.text,
                    })

            return TranscriptionResult(
                text=transcript.text,
                language=getattr(transcript, "language", language or "en"),
                language_probability=1.0,
                duration=duration,
                segments=segments,
                engine=STTEngineType.OPENAI_API,
                confidence=1.0,
            )

        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


# =============================================================================
# GOOGLE CLOUD STT ENGINE (Strictly Cloud-Gated)
# =============================================================================

class GoogleCloudSTTEngine:
    """
    Cloud STT using Google Cloud Speech-to-Text.
    Strictly gated behind `cloud_api_allowed=True`.
    """

    def __init__(
        self,
        cloud_api_allowed: bool | None = None,
        credentials_path: str | None = None,
        default_language: str = "en-US",
    ):
        self.cloud_api_allowed = _is_cloud_api_allowed(cloud_api_allowed)
        self.credentials_path = credentials_path or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        self.default_language = default_language
        self._client = None
        self._sr_available = False
        self._initialized = False

    def _require_cloud_allowed(self) -> None:
        if not self.cloud_api_allowed:
            raise PermissionError(
                "GoogleCloudSTTEngine is disabled when cloud_api_allowed=False"
            )

    async def initialize(self) -> bool:
        """Initialize Google Cloud Speech client ONLY when cloud_api_allowed=True."""
        if not self.cloud_api_allowed:
            logger.info("GoogleCloudSTTEngine skipped (cloud_api_allowed=False)")
            self._initialized = False
            return False

        try:
            from google.cloud import speech  # type: ignore

            def _make_client():
                if self.credentials_path:
                    return speech.SpeechClient.from_service_account_file(self.credentials_path)
                return speech.SpeechClient()

            self._client = await asyncio.to_thread(_make_client)
            self._initialized = True
            logger.info("GoogleCloudSTTEngine initialized via google-cloud-speech")
            return True
        except ImportError:
            pass
        except Exception as e:
            logger.warning(f"google-cloud-speech init failed: {e}")

        try:
            import speech_recognition  # type: ignore  # noqa: F401
            self._sr_available = True
            self._initialized = True
            logger.info("GoogleCloudSTTEngine initialized via SpeechRecognition fallback")
            return True
        except ImportError:
            logger.warning("Neither google-cloud-speech nor SpeechRecognition installed")
            self._initialized = False
            return False

    async def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe audio via Google Cloud STT (requires cloud_api_allowed=True)."""
        self._require_cloud_allowed()

        if not self._initialized:
            ok = await self.initialize()
            if not ok:
                return TranscriptionResult(
                    text="",
                    language=language or self.default_language,
                    language_probability=0.0,
                    duration=0.0,
                    engine=STTEngineType.GOOGLE_CLOUD,
                )

        lang_code = language or self.default_language
        start = time.time()

        if self._client is not None:
            from google.cloud import speech  # type: ignore

            arr = np.asarray(audio)
            if arr.dtype == np.float32 or arr.dtype == np.float64:
                arr = np.clip(arr * 32767.0, -32768, 32767).astype(np.int16)
            elif arr.dtype != np.int16:
                arr = arr.astype(np.int16)

            def _recognize_gcp():
                recognition_audio = speech.RecognitionAudio(content=arr.tobytes())
                config = speech.RecognitionConfig(
                    encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
                    sample_rate_hertz=sample_rate,
                    language_code=lang_code,
                )
                return self._client.recognize(config=config, audio=recognition_audio)

            response = await asyncio.to_thread(_recognize_gcp)
            texts: list[str] = []
            confidences: list[float] = []
            for res in getattr(response, "results", []):
                if res.alternatives:
                    alt = res.alternatives[0]
                    texts.append(alt.transcript)
                    confidences.append(float(getattr(alt, "confidence", 0.9)))

            full_text = " ".join(texts).strip()
            avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
            return TranscriptionResult(
                text=full_text,
                language=lang_code,
                language_probability=avg_conf if full_text else 0.0,
                duration=time.time() - start,
                engine=STTEngineType.GOOGLE_CLOUD,
                confidence=avg_conf,
            )

        if self._sr_available:
            import speech_recognition as sr  # type: ignore

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                _save_wav(tmp.name, audio, sample_rate)
                tmp_path = tmp.name

            try:
                def _recognize_sr() -> str:
                    rec = sr.Recognizer()
                    with sr.AudioFile(tmp_path) as source:
                        audio_data = rec.record(source)
                    return rec.recognize_google(audio_data, language=lang_code)

                text = await asyncio.to_thread(_recognize_sr)
                return TranscriptionResult(
                    text=text.strip(),
                    language=lang_code,
                    language_probability=0.9 if text.strip() else 0.0,
                    duration=time.time() - start,
                    engine=STTEngineType.GOOGLE_CLOUD,
                    confidence=0.9 if text.strip() else 0.0,
                )
            finally:
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass

        return TranscriptionResult(
            text="",
            language=lang_code,
            language_probability=0.0,
            duration=0.0,
            engine=STTEngineType.GOOGLE_CLOUD,
        )


# =============================================================================
# VOSK ENGINE (Offline, Lightweight, Thread-Locked)
# =============================================================================

class VoskEngine:
    """Offline STT using Vosk with thread-safe KaldiRecognizer locking."""

    def __init__(self, model_path: str | None = None, sample_rate: int = 16000):
        self.model_path = model_path or os.getenv("VOSK_MODEL_PATH")
        self.sample_rate = sample_rate
        self._model = None
        self._rec = None
        self._initialized = False
        self._lock = threading.Lock()

    async def initialize(self) -> bool:
        try:
            from vosk import Model, KaldiRecognizer

            if not self.model_path or not Path(self.model_path).exists():
                logger.warning("Vosk model not found")
                self._initialized = False
                return False

            def _init_sync():
                model = Model(self.model_path)
                rec = KaldiRecognizer(model, self.sample_rate)
                rec.SetWords(True)
                return model, rec

            self._model, self._rec = await asyncio.to_thread(_init_sync)
            self._initialized = True
            return True

        except ImportError:
            logger.warning("vosk not installed")
            self._initialized = False
            return False
        except Exception as e:
            logger.error(f"Vosk init failed: {e}")
            self._initialized = False
            return False

    def _transcribe_sync(self, audio_bytes: bytes) -> str:
        """Run Vosk waveform decoding under a thread lock."""
        with self._lock:
            if self._rec is None:
                return ""
            chunk_size = 4000
            results: list[str] = []

            for i in range(0, len(audio_bytes), chunk_size):
                chunk = audio_bytes[i:i + chunk_size]
                if self._rec.AcceptWaveform(chunk):
                    res = json.loads(self._rec.Result())
                    if res.get("text"):
                        results.append(res["text"])

            final = json.loads(self._rec.FinalResult())
            if final.get("text"):
                results.append(final["text"])

            return " ".join(results).strip()

    async def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: str | None = None,
    ) -> TranscriptionResult:
        if not self._rec or not self._model:
            return TranscriptionResult(
                text="",
                language=language or "en",
                language_probability=0.0,
                duration=0.0,
                engine=STTEngineType.VOSK,
            )

        start = time.time()
        arr = np.asarray(audio)
        if arr.dtype == np.float32 or arr.dtype == np.float64:
            arr = np.clip(arr * 32767.0, -32768, 32767).astype(np.int16)
        elif arr.dtype != np.int16:
            arr = arr.astype(np.int16)

        full_text = await asyncio.to_thread(self._transcribe_sync, arr.tobytes())
        duration = time.time() - start

        return TranscriptionResult(
            text=full_text,
            language=language or "en",
            language_probability=1.0 if full_text else 0.0,
            duration=duration,
            engine=STTEngineType.VOSK,
            confidence=0.8 if full_text else 0.0,
        )


# =============================================================================
# STT ENGINE MANAGER
# =============================================================================

class STTEngine:
    """
    Unified STT engine with automatic fallback, streaming support, and cloud gating.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.engines: dict[STTEngineType, Any] = {}
        self.primary_engine = STTEngineType(self.config.get("primary_engine", "faster_whisper"))
        self.fallback_engines = [
            STTEngineType(e)
            for e in self.config.get(
                "fallback_engines", ["whisper_cpp", "vosk", "openai_api", "google_cloud"]
            )
        ]

        self.supported_languages = self.config.get("languages", [
            "en", "hi", "es", "fr", "de", "ja", "ar", "ru", "zh", "pt",
            "it", "ko", "nl", "pl", "tr", "vi", "th", "id", "ms", "ta",
            "te", "bn", "mr", "gu", "kn", "ml", "pa", "or", "as", "ur",
        ])

        self._init_engines()

    def _init_engines(self) -> None:
        cloud_allowed = _is_cloud_api_allowed(self.config.get("cloud_api_allowed"))

        # Faster-Whisper (primary local, 8 GB RAM CPU-friendly defaults)
        fw_config = self.config.get("faster_whisper", {})
        self.engines[STTEngineType.FASTER_WHISPER] = FasterWhisperEngine(
            model_size=fw_config.get("model_size", "base"),
            device=fw_config.get("device", "cpu"),
            compute_type=fw_config.get("compute_type", "int8"),
            download_root=fw_config.get("download_root"),
        )

        # whisper.cpp (local CLI / HTTP server bridge)
        wcpp_config = self.config.get("whisper_cpp", {})
        self.engines[STTEngineType.WHISPER_CPP] = WhisperCppEngine(
            binary_path=wcpp_config.get("binary_path"),
            model_path=wcpp_config.get("model_path"),
            server_url=wcpp_config.get("server_url"),
            threads=wcpp_config.get("threads", 4),
        )

        # Vosk (lightweight offline)
        vosk_config = self.config.get("vosk", {})
        self.engines[STTEngineType.VOSK] = VoskEngine(
            model_path=vosk_config.get("model_path"),
            sample_rate=vosk_config.get("sample_rate", 16000),
        )

        # OpenAI API (cloud fallback, only registered when cloud allowed & key present)
        openai_config = self.config.get("openai", {})
        if cloud_allowed and (openai_config.get("api_key") or os.getenv("OPENAI_API_KEY")):
            self.engines[STTEngineType.OPENAI_API] = OpenAIWhisperEngine(
                api_key=openai_config.get("api_key"),
                model=openai_config.get("model", "whisper-1"),
                cloud_api_allowed=True,
            )

        # Google Cloud STT (strictly cloud-gated)
        gcp_config = self.config.get("google_cloud", {})
        if cloud_allowed:
            self.engines[STTEngineType.GOOGLE_CLOUD] = GoogleCloudSTTEngine(
                cloud_api_allowed=True,
                credentials_path=gcp_config.get("credentials_path"),
                default_language=gcp_config.get("language", "en-US"),
            )

    async def initialize(self) -> bool:
        """Initialize all configured engines."""
        results = {}
        for engine_type, engine in self.engines.items():
            try:
                results[engine_type] = await engine.initialize()
            except Exception as e:
                logger.error(f"Engine {engine_type} init failed: {e}")
                results[engine_type] = False

        working = [k for k, v in results.items() if v]
        if not working:
            logger.warning("No STT engines initialized!")
            return False

        logger.info(f"STT engines initialized: {[e.value for e in working]}")
        return True

    async def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: str | None = None,
        engine: STTEngineType | None = None,
    ) -> TranscriptionResult:
        """Transcribe with automatic fallback across available engines."""
        selected = engine or self.primary_engine

        if selected in self.engines:
            try:
                result = await self.engines[selected].transcribe(audio, sample_rate, language)
                if result.text.strip():
                    return result
            except Exception as e:
                logger.warning(f"Primary engine {selected} failed: {e}")

        for fallback in self.fallback_engines:
            if fallback in self.engines and fallback != selected:
                try:
                    result = await self.engines[fallback].transcribe(audio, sample_rate, language)
                    if result.text.strip():
                        logger.info(f"Used fallback engine: {fallback.value}")
                        return result
                except Exception as e:
                    logger.warning(f"Fallback {fallback} failed: {e}")

        return TranscriptionResult(
            text="",
            language=language or "en",
            language_probability=0.0,
            duration=0.0,
            engine=selected,
        )

    async def transcribe_streaming(
        self,
        audio_chunks: AsyncGenerator[np.ndarray, None],
        sample_rate: int = 16000,
        language: str | None = None,
        engine: STTEngineType | None = None,
        chunk_seconds: float = 2.0,
    ) -> AsyncGenerator[StreamingTranscription, None]:
        """Stream audio chunks into STT and yield incremental StreamingTranscription results."""
        selected = engine or self.primary_engine
        target_engine = self.engines.get(selected)

        if target_engine is not None and hasattr(target_engine, "transcribe_streaming") and getattr(target_engine, "_initialized", False):
            async for item in target_engine.transcribe_streaming(
                audio_chunks, sample_rate=sample_rate, language=language
            ):
                yield item
            return

        buffer: list[np.ndarray] = []
        buffer_duration = 0.0
        safe_sr = max(1, sample_rate)

        async for chunk in audio_chunks:
            if len(chunk) == 0:
                continue
            buffer.append(chunk)
            buffer_duration += len(chunk) / safe_sr

            if buffer_duration >= chunk_seconds:
                combined = np.concatenate(buffer)
                result = await self.transcribe(combined, sample_rate, language, selected)
                now = time.time()
                yield StreamingTranscription(
                    text=result.text,
                    is_final=True,
                    start_time=now - buffer_duration,
                    end_time=now,
                    language=result.language,
                )
                buffer = []
                buffer_duration = 0.0

        if buffer:
            combined = np.concatenate(buffer)
            result = await self.transcribe(combined, sample_rate, language, selected)
            now = time.time()
            yield StreamingTranscription(
                text=result.text,
                is_final=True,
                start_time=now - buffer_duration,
                end_time=now,
                language=result.language,
            )

    async def transcribe_file(
        self,
        file_path: str,
        language: str | None = None,
        engine: STTEngineType | None = None,
    ) -> TranscriptionResult:
        """Transcribe audio file directly."""
        import soundfile as sf
        audio, sr = sf.read(file_path)
        if len(audio.shape) > 1:
            audio = audio[:, 0]
        return await self.transcribe(audio, sr, language, engine)

    def get_available_engines(self) -> list[str]:
        return [e.value for e, eng in self.engines.items() if eng is not None]

    def get_stats(self) -> dict:
        return {
            "primary_engine": self.primary_engine.value,
            "fallback_engines": [e.value for e in self.fallback_engines],
            "available_engines": self.get_available_engines(),
            "supported_languages": len(self.supported_languages),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_stt: STTEngine | None = None


def get_stt_engine(config: dict | None = None) -> STTEngine:
    global _global_stt
    if _global_stt is None:
        _global_stt = STTEngine(config)
    return _global_stt


async def init_stt_engine(config: dict | None = None) -> STTEngine:
    engine = get_stt_engine(config)
    await engine.initialize()
    return engine


async def shutdown_stt_engine() -> None:
    global _global_stt
    _global_stt = None


__all__ = [
    "STTEngine",
    "FasterWhisperEngine",
    "WhisperCppEngine",
    "OpenAIWhisperEngine",
    "GoogleCloudSTTEngine",
    "VoskEngine",
    "TranscriptionResult",
    "StreamingTranscription",
    "STTEngineType",
    "get_stt_engine",
    "init_stt_engine",
    "shutdown_stt_engine",
]
