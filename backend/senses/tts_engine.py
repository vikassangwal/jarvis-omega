"""
JARVIS OMEGA - Text-to-Speech Engine
=====================================
Multi-engine TTS with Edge-TTS (local, free), Coqui TTS, ElevenLabs, OpenAI TTS.
Supports 70+ languages, voice cloning, emotional expression, and streaming audio.
Enhanced with premium voice profiles and audio quality optimization.
"""

from __future__ import annotations

import asyncio
import base64
import inspect
import logging
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, AsyncGenerator, Optional

import numpy as np

# Import enhanced voice profiles
from senses.voice_profiles import (
    VoiceProfile as EnhancedVoiceProfile,
    VoiceGender,
    VoiceStyle,
    VoiceQuality,
    JARVIS_PREMIUM_VOICES,
    VOICE_PRESETS,
    LANGUAGE_DEFAULTS,
    get_voice_profile,
    get_voices_for_language,
    get_voice_preset,
    list_voice_presets,
    list_all_voices,
)

logger = logging.getLogger("jarvis.senses.tts")


# =============================================================================
# TTS TYPES
# =============================================================================

class TTSEngineType(Enum):
    EDGE_TTS = "edge_tts"           # Microsoft Edge TTS (free, high quality)
    COQUI_TTS = "coqui_tts"         # Coqui TTS (local, voice cloning)
    ELEVENLABS = "elevenlabs"       # ElevenLabs (premium, best quality)
    OPENAI_TTS = "openai_tts"       # OpenAI TTS API
    PYTTSX3 = "pyttsx3"             # System TTS (offline fallback)


# Re-export enhanced types
VoiceGender = VoiceGender
VoiceStyle = VoiceStyle
VoiceQuality = VoiceQuality
EnhancedVoiceProfile = EnhancedVoiceProfile


def _normalize_engine_type(engine: "str | TTSEngineType") -> TTSEngineType:
    """Normalize string aliases like 'edge' or 'coqui' to TTSEngineType."""
    if isinstance(engine, TTSEngineType):
        return engine
    aliases = {
        "edge": "edge_tts",
        "edge_tts": "edge_tts",
        "coqui": "coqui_tts",
        "coqui_tts": "coqui_tts",
        "elevenlabs": "elevenlabs",
        "openai": "openai_tts",
        "openai_tts": "openai_tts",
        "pyttsx3": "pyttsx3",
    }
    key = str(engine).lower().strip()
    return TTSEngineType(aliases.get(key, key))


@dataclass
class VoiceProfile:
    """Voice configuration profile (legacy compatibility)."""
    voice_id: str
    name: str
    language: str
    gender: str = "neutral"
    style: str = "neutral"
    speed: float = 1.0
    pitch: float = 1.0
    volume: float = 1.0
    engine: TTSEngineType = TTSEngineType.EDGE_TTS
    sample_rate: int = 24000

    @classmethod
    def from_enhanced(cls, enhanced: EnhancedVoiceProfile) -> "VoiceProfile":
        """Convert enhanced profile to legacy format."""
        return cls(
            voice_id=enhanced.voice_id,
            name=enhanced.display_name,
            language=enhanced.language,
            gender=enhanced.gender.value,
            style=enhanced.style.value,
            speed=enhanced.speed,
            pitch=enhanced.pitch,
            volume=enhanced.volume,
            engine=_normalize_engine_type(enhanced.engine),
            sample_rate=enhanced.sample_rate,
        )


@dataclass
class TTSResult:
    """Result of text-to-speech synthesis."""
    audio: np.ndarray
    sample_rate: int
    duration: float
    text: str
    voice_id: str
    engine: TTSEngineType
    format: str = "wav"
    raw_bytes: bytes | None = None

    def to_bytes(self) -> bytes:
        """Convert audio to bytes for transmission."""
        if self.raw_bytes is not None:
            return self.raw_bytes
        # Convert float32 [-1, 1] to int16
        audio_int16 = np.clip(self.audio * 32767, -32768, 32767).astype(np.int16)
        return audio_int16.tobytes()

    @classmethod
    def from_bytes(cls, data: bytes, sample_rate: int, **kwargs) -> "TTSResult":
        """Create from raw bytes."""
        audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32767.0
        return cls(audio=audio, sample_rate=sample_rate, **kwargs)


# =============================================================================
# AUDIO PROCESSING UTILITIES
# =============================================================================

def apply_audio_effects(
    audio: np.ndarray,
    speed: float = 1.0,
    pitch: float = 0.0,
    volume: float = 1.0,
    sample_rate: int = 24000,
) -> np.ndarray:
    """Apply audio effects (speed, pitch, volume)."""
    result = audio.copy()

    # Volume
    if volume != 1.0:
        result = result * volume

    # Speed (time stretching)
    if speed != 1.0:
        try:
            import librosa
            result = librosa.effects.time_stretch(result, rate=speed)
        except ImportError:
            logger.warning("librosa not available for time stretching")
            # Simple resampling fallback
            new_length = int(len(result) / speed)
            indices = np.linspace(0, len(result) - 1, new_length)
            result = np.interp(indices, np.arange(len(result)), result)

    # Pitch shifting
    if pitch != 0.0:
        try:
            import librosa
            result = librosa.effects.pitch_shift(result, sr=sample_rate, n_steps=pitch)
        except ImportError:
            logger.warning("librosa not available for pitch shifting")

    return result


def normalize_audio(audio: np.ndarray, target_db: float = -3.0) -> np.ndarray:
    """Normalize audio to target dB level."""
    if len(audio) == 0:
        return audio

    rms = np.sqrt(np.mean(audio ** 2))
    if rms == 0:
        return audio

    current_db = 20 * np.log10(rms)
    gain_db = target_db - current_db
    gain = 10 ** (gain_db / 20)

    return np.clip(audio * gain, -1.0, 1.0)


def apply_compression(audio: np.ndarray, threshold: float = 0.5, ratio: float = 4.0) -> np.ndarray:
    """Apply dynamic range compression."""
    result = audio.copy()
    abs_audio = np.abs(result)

    # Soft knee compression
    mask = abs_audio > threshold
    if np.any(mask):
        excess = abs_audio[mask] - threshold
        compressed = threshold + excess / ratio
        result[mask] = np.sign(result[mask]) * compressed

    return result


def add_silence_padding(audio: np.ndarray, sample_rate: int, pre_ms: int = 100, post_ms: int = 200) -> np.ndarray:
    """Add silence padding before and after audio."""
    pre_samples = int(sample_rate * pre_ms / 1000)
    post_samples = int(sample_rate * post_ms / 1000)

    pre_silence = np.zeros(pre_samples, dtype=audio.dtype)
    post_silence = np.zeros(post_samples, dtype=audio.dtype)

    return np.concatenate([pre_silence, audio, post_silence])


# =============================================================================
# EDGE TTS ENGINE (Free, High Quality, 70+ Languages)
# =============================================================================

class EdgeTTSEngine:
    """Microsoft Edge TTS - Free, neural voices, 70+ languages."""

    # Popular voice mappings
    VOICES = {
        # English
        "en-US-AriaNeural": {"lang": "en", "gender": "female", "style": "neutral"},
        "en-US-GuyNeural": {"lang": "en", "gender": "male", "style": "neutral"},
        "en-US-JennyNeural": {"lang": "en", "gender": "female", "style": "cheerful"},
        "en-US-DavisNeural": {"lang": "en", "gender": "male", "style": "neutral"},
        "en-GB-LibbyNeural": {"lang": "en", "gender": "female", "style": "neutral"},
        "en-GB-RyanNeural": {"lang": "en", "gender": "male", "style": "neutral"},
        "en-AU-NatashaNeural": {"lang": "en", "gender": "female", "style": "neutral"},
        "en-IN-NeerjaNeural": {"lang": "en", "gender": "female", "style": "neutral"},

        # Hindi
        "hi-IN-SwaraNeural": {"lang": "hi", "gender": "female", "style": "neutral"},
        "hi-IN-MadhurNeural": {"lang": "hi", "gender": "male", "style": "neutral"},

        # Spanish
        "es-ES-ElviraNeural": {"lang": "es", "gender": "female", "style": "neutral"},
        "es-ES-AlvaroNeural": {"lang": "es", "gender": "male", "style": "neutral"},
        "es-MX-DaliaNeural": {"lang": "es", "gender": "female", "style": "neutral"},

        # French
        "fr-FR-DeniseNeural": {"lang": "fr", "gender": "female", "style": "neutral"},
        "fr-FR-HenriNeural": {"lang": "fr", "gender": "male", "style": "neutral"},

        # German
        "de-DE-KatjaNeural": {"lang": "de", "gender": "female", "style": "neutral"},
        "de-DE-ConradNeural": {"lang": "de", "gender": "male", "style": "neutral"},

        # Japanese
        "ja-JP-NanamiNeural": {"lang": "ja", "gender": "female", "style": "neutral"},
        "ja-JP-KeitaNeural": {"lang": "ja", "gender": "male", "style": "neutral"},

        # Chinese
        "zh-CN-XiaoxiaoNeural": {"lang": "zh", "gender": "female", "style": "neutral"},
        "zh-CN-YunxiNeural": {"lang": "zh", "gender": "male", "style": "neutral"},

        # Arabic
        "ar-SA-ZariyahNeural": {"lang": "ar", "gender": "female", "style": "neutral"},
        "ar-SA-HamedNeural": {"lang": "ar", "gender": "male", "style": "neutral"},

        # Russian
        "ru-RU-SvetlanaNeural": {"lang": "ru", "gender": "female", "style": "neutral"},
        "ru-RU-DmitryNeural": {"lang": "ru", "gender": "male", "style": "neutral"},

        # Portuguese
        "pt-BR-FranciscaNeural": {"lang": "pt", "gender": "female", "style": "neutral"},
        "pt-BR-AntonioNeural": {"lang": "pt", "gender": "male", "style": "neutral"},

        # Italian
        "it-IT-ElsaNeural": {"lang": "it", "gender": "female", "style": "neutral"},
        "it-IT-DiegoNeural": {"lang": "it", "gender": "male", "style": "neutral"},

        # Korean
        "ko-KR-SunHiNeural": {"lang": "ko", "gender": "female", "style": "neutral"},
        "ko-KR-InJoonNeural": {"lang": "ko", "gender": "male", "style": "neutral"},
    }

    def __init__(self, default_voice: str = "en-US-AriaNeural"):
        self.default_voice = default_voice
        self._communicate = None

    async def initialize(self) -> bool:
        try:
            import edge_tts
            self._edge_tts = edge_tts
            return True
        except ImportError:
            logger.warning("edge-tts not installed")
            return False

    async def synthesize(
        self,
        text: str,
        voice: str | None = None,
        rate: str = "+0%",
        volume: str | float = "+0%",
        pitch: str | float = "+0Hz",
        speed: float | None = None,
        **_kwargs,
    ) -> TTSResult:
        """Synthesize text to speech."""
        voice = voice or self.default_voice
        start = time.time()

        if speed is not None and rate == "+0%":
            pct = max(-50, min(100, round((float(speed) - 1.0) * 100)))
            rate = f"{pct:+d}%"
        if isinstance(pitch, (int, float)):
            pitch = f"{round(float(pitch) * 2):+d}Hz"
        if isinstance(volume, (int, float)):
            vol_pct = max(-50, min(100, round((float(volume) - 1.0) * 50)))
            volume = f"{vol_pct:+d}%"

        # edge-tts accepts rate/volume/pitch directly without injecting raw SSML markup
        communicate = self._edge_tts.Communicate(
            text,
            voice,
            rate=rate,
            volume=volume,
            pitch=pitch,
        )

        # Save to temp file
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            await communicate.save(tmp_path)

            try:
                import soundfile as sf
                audio, sr = sf.read(tmp_path)

                if len(audio.shape) > 1:
                    audio = audio[:, 0]

                if sr != 24000:
                    import librosa
                    audio = librosa.resample(audio, orig_sr=sr, target_sr=24000)
                    sr = 24000

                duration = time.time() - start

                return TTSResult(
                    audio=audio.astype(np.float32),
                    sample_rate=sr,
                    duration=duration,
                    text=text,
                    voice_id=voice,
                    engine=TTSEngineType.EDGE_TTS,
                )
            except Exception as decode_err:
                mp3_bytes = Path(tmp_path).read_bytes()
                if mp3_bytes:
                    logger.debug(f"Returning raw Edge-TTS MP3 bytes ({decode_err})")
                    return TTSResult(
                        audio=np.array([0.0], dtype=np.float32),
                        sample_rate=24000,
                        duration=time.time() - start,
                        text=text,
                        voice_id=voice,
                        engine=TTSEngineType.EDGE_TTS,
                        format="mp3",
                        raw_bytes=mp3_bytes,
                    )
                raise

        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    async def synthesize_streaming(
        self,
        text: str,
        voice: str | None = None,
        chunk_size: int = 1024,
    ) -> AsyncGenerator[np.ndarray, None]:
        """Stream audio chunks as they're generated."""
        voice = voice or self.default_voice
        communicate = self._edge_tts.Communicate(text, voice)

        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                yield np.frombuffer(chunk["data"], dtype=np.int16).astype(np.float32) / 32767.0

    def get_voices_for_language(self, lang: str) -> list[dict]:
        """Get available voices for a language."""
        return [
            {"voice_id": vid, **info}
            for vid, info in self.VOICES.items()
            if info["lang"] == lang
        ]

    def list_all_voices(self) -> list[dict]:
        return [{"voice_id": vid, **info} for vid, info in self.VOICES.items()]


# =============================================================================
# SYSTEM / OFFLINE TTS ENGINE (Windows SAPI + pyttsx3 fallback)
# =============================================================================

class SystemTTSEngine:
    """Offline OS TTS fallback using Windows System.Speech or pyttsx3."""

    def __init__(self):
        self._available = False

    async def initialize(self) -> bool:
        if sys.platform == "win32":
            self._available = True
            return True
        try:
            import pyttsx3  # noqa: F401
            self._available = True
            return True
        except ImportError:
            return False

    def _synthesize_windows_sapi(self, text: str, speed: float = 1.0) -> bytes:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            rate = max(-10, min(10, round((float(speed or 1.0) - 1.0) * 8)))
            ps_script = (
                "Add-Type -AssemblyName System.Speech\n"
                "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
                f"$synth.Rate = {rate}\n"
                "$text = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('"
                + base64.b64encode(text.encode("utf-8")).decode("ascii")
                + "'))\n"
                "$out = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('"
                + base64.b64encode(tmp_path.encode("utf-8")).decode("ascii")
                + "'))\n"
                "$synth.SetOutputToWaveFile($out)\n"
                "$synth.Speak($text)\n"
                "$synth.Dispose()\n"
            )
            encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                capture_output=True,
                timeout=20,
            )
            if proc.returncode == 0 and os.path.exists(tmp_path):
                data = Path(tmp_path).read_bytes()
                if len(data) > 44:
                    return data
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return b""

    def _synthesize_pyttsx3(self, text: str, speed: float = 1.0) -> bytes:
        import pyttsx3

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", int(175 * max(0.5, min(2.0, float(speed or 1.0)))))
            engine.save_to_file(text, tmp_path)
            engine.runAndWait()
            if os.path.exists(tmp_path):
                return Path(tmp_path).read_bytes()
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return b""

    async def synthesize(
        self,
        text: str,
        voice: str | None = None,
        speed: float = 1.0,
        **_kwargs,
    ) -> TTSResult:
        start = time.time()
        wav_bytes = b""
        if sys.platform == "win32":
            wav_bytes = await asyncio.to_thread(self._synthesize_windows_sapi, text, speed)
        if not wav_bytes:
            try:
                wav_bytes = await asyncio.to_thread(self._synthesize_pyttsx3, text, speed)
            except Exception:
                wav_bytes = b""
        return TTSResult(
            audio=np.array([0.0], dtype=np.float32) if wav_bytes else np.array([], dtype=np.float32),
            sample_rate=22050,
            duration=time.time() - start,
            text=text,
            voice_id=voice or "system_offline",
            engine=TTSEngineType.PYTTSX3,
            format="wav",
            raw_bytes=wav_bytes or None,
        )


# =============================================================================
# COQUI TTS ENGINE (Local, Voice Cloning)
# =============================================================================

class CoquiTTSEngine:
    """Coqui TTS - Local neural TTS with voice cloning support."""

    def __init__(self, model_name: str = "tts_models/multilingual/multi-dataset/xtts_v2"):
        self.model_name = model_name
        self._model = None
        self._speaker_wav = None

    async def initialize(self) -> bool:
        try:
            from TTS.api import TTS

            # Use GPU if available
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"

            self._model = TTS(self.model_name).to(device)
            logger.info(f"Coqui TTS initialized: {self.model_name} on {device}")
            return True

        except ImportError:
            logger.warning("Coqui TTS not installed")
            return False
        except Exception as e:
            logger.error(f"Coqui TTS init failed: {e}")
            return False

    def set_speaker_reference(self, speaker_wav_path: str) -> None:
        """Set reference audio for voice cloning."""
        self._speaker_wav = speaker_wav_path

    async def synthesize(
        self,
        text: str,
        language: str = "en",
        voice: str | None = None,
        speed: float = 1.0,
    ) -> TTSResult:
        if not self._model:
            return TTSResult(audio=np.array([]), sample_rate=22050, duration=0, text="", voice_id="", engine=TTSEngineType.COQUI_TTS)

        start = time.time()

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            # Synthesize
            if self._speaker_wav:
                self._model.tts_to_file(
                    text=text,
                    file_path=tmp_path,
                    speaker_wav=self._speaker_wav,
                    language=language,
                    speed=speed,
                )
            else:
                self._model.tts_to_file(
                    text=text,
                    file_path=tmp_path,
                    speaker=voice,
                    language=language,
                    speed=speed,
                )

            # Load result
            import soundfile as sf
            audio, sr = sf.read(tmp_path)

            if len(audio.shape) > 1:
                audio = audio[:, 0]

            duration = time.time() - start

            return TTSResult(
                audio=audio.astype(np.float32),
                sample_rate=sr,
                duration=duration,
                text=text,
                voice_id=voice or "cloned",
                engine=TTSEngineType.COQUI_TTS,
            )

        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


# =============================================================================
# ELEVENLABS ENGINE (Premium, Best Quality)
# =============================================================================

class ElevenLabsEngine:
    """ElevenLabs TTS - Premium quality, voice cloning, emotional control."""

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("ELEVENLABS_API_KEY")
        self._client = None

    async def initialize(self) -> bool:
        if not self.api_key:
            return False
        try:
            from elevenlabs import ElevenLabs
            self._client = ElevenLabs(api_key=self.api_key)
            return True
        except ImportError:
            logger.warning("elevenlabs not installed")
            return False

    async def synthesize(
        self,
        text: str,
        voice_id: str = "21m00Tcm4TlvDq8ikWAM",  # Rachel
        model_id: str = "eleven_multilingual_v2",
        stability: float = 0.5,
        similarity_boost: float = 0.75,
        style: float = 0.0,
        use_speaker_boost: bool = True,
    ) -> TTSResult:
        if not self._client:
            return TTSResult(audio=np.array([]), sample_rate=22050, duration=0, text="", voice_id="", engine=TTSEngineType.ELEVENLABS)

        start = time.time()

        try:
            audio_generator = self._client.generate(
                text=text,
                voice=voice_id,
                model=model_id,
                voice_settings={
                    "stability": stability,
                    "similarity_boost": similarity_boost,
                    "style": style,
                    "use_speaker_boost": use_speaker_boost,
                },
            )

            # Collect audio chunks
            audio_chunks = []
            for chunk in audio_generator:
                audio_chunks.append(chunk)

            audio_bytes = b"".join(audio_chunks)

            # Save and load
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            import soundfile as sf
            audio, sr = sf.read(tmp_path)

            if len(audio.shape) > 1:
                audio = audio[:, 0]

            duration = time.time() - start

            return TTSResult(
                audio=audio.astype(np.float32),
                sample_rate=sr,
                duration=duration,
                text=text,
                voice_id=voice_id,
                engine=TTSEngineType.ELEVENLABS,
            )

        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


# =============================================================================
# OPENAI TTS ENGINE
# =============================================================================

class OpenAITTSEngine:
    """OpenAI TTS API - High quality, multiple voices."""

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self._client = None

    async def initialize(self) -> bool:
        if not self.api_key:
            return False
        try:
            import openai
            self._client = openai.AsyncOpenAI(api_key=self.api_key)
            return True
        except Exception:
            return False

    async def synthesize(
        self,
        text: str,
        voice: str = "alloy",  # alloy, echo, fable, onyx, nova, shimmer
        model: str = "tts-1-hd",  # tts-1, tts-1-hd
        speed: float = 1.0,
    ) -> TTSResult:
        if not self._client:
            return TTSResult(audio=np.array([]), sample_rate=24000, duration=0, text="", voice_id="", engine=TTSEngineType.OPENAI_TTS)

        start = time.time()

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            response = await self._client.audio.speech.create(
                model=model,
                voice=voice,
                input=text,
                speed=speed,
            )

            with open(tmp_path, "wb") as f:
                f.write(response.content)

            import soundfile as sf
            audio, sr = sf.read(tmp_path)

            if len(audio.shape) > 1:
                audio = audio[:, 0]

            duration = time.time() - start

            return TTSResult(
                audio=audio.astype(np.float32),
                sample_rate=sr,
                duration=duration,
                text=text,
                voice_id=voice,
                engine=TTSEngineType.OPENAI_TTS,
            )

        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


# =============================================================================
# TTS ENGINE MANAGER
# =============================================================================

class TTSEngine:
    """
    Unified TTS engine with automatic engine selection and voice management.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.engines: dict[TTSEngineType, Any] = {}
        self.primary_engine = _normalize_engine_type(self.config.get("primary_engine", "edge_tts"))
        self.fallback_engines = [
            _normalize_engine_type(e)
            for e in self.config.get(
                "fallback_engines",
                ["edge_tts", "pyttsx3", "coqui_tts", "openai_tts", "elevenlabs"],
            )
        ]

        # Default voice profiles per language
        self.default_voices = self.config.get("default_voices", {
            "en": "en-US-AriaNeural",
            "en-in": "en-IN-NeerjaNeural",
            "hi": "hi-IN-SwaraNeural",
            "pa": "pa-IN-OjasNeural",
            "bn": "bn-IN-TanishaaNeural",
            "mr": "mr-IN-AarohiNeural",
            "gu": "gu-IN-DhwaniNeural",
            "ta": "ta-IN-PallaviNeural",
            "te": "te-IN-ShrutiNeural",
            "kn": "kn-IN-SapnaNeural",
            "ml": "ml-IN-SobhanaNeural",
            "ur": "ur-PK-UzmaNeural",
            "es": "es-ES-ElviraNeural",
            "fr": "fr-FR-DeniseNeural",
            "de": "de-DE-KatjaNeural",
            "ja": "ja-JP-NanamiNeural",
            "zh": "zh-CN-XiaoxiaoNeural",
            "ar": "ar-SA-ZariyahNeural",
            "ru": "ru-RU-SvetlanaNeural",
            "pt": "pt-BR-FranciscaNeural",
            "it": "it-IT-ElsaNeural",
            "ko": "ko-KR-SunHiNeural",
        })

        self._init_engines()

    def _init_engines(self) -> None:
        # Edge TTS (primary - free, high quality)
        self.engines[TTSEngineType.EDGE_TTS] = EdgeTTSEngine(
            default_voice=self.default_voices.get("en", "en-US-AriaNeural")
        )

        # Coqui TTS (local, voice cloning)
        coqui_config = self.config.get("coqui", {})
        self.engines[TTSEngineType.COQUI_TTS] = CoquiTTSEngine(
            model_name=coqui_config.get("model", "tts_models/multilingual/multi-dataset/xtts_v2")
        )

        # ElevenLabs (premium)
        if self.config.get("elevenlabs", {}).get("api_key") or os.getenv("ELEVENLABS_API_KEY"):
            self.engines[TTSEngineType.ELEVENLABS] = ElevenLabsEngine(
                api_key=self.config.get("elevenlabs", {}).get("api_key")
            )

        # OpenAI TTS
        if self.config.get("openai", {}).get("api_key") or os.getenv("OPENAI_API_KEY"):
            self.engines[TTSEngineType.OPENAI_TTS] = OpenAITTSEngine(
                api_key=self.config.get("openai", {}).get("api_key")
            )

        # System / Offline TTS fallback (Windows SAPI / pyttsx3)
        self.engines[TTSEngineType.PYTTSX3] = SystemTTSEngine()

    async def initialize(self) -> bool:
        """Initialize all engines."""
        results = {}
        for engine_type, engine in self.engines.items():
            try:
                results[engine_type] = await engine.initialize()
            except Exception as e:
                logger.error(f"TTS Engine {engine_type} init failed: {e}")
                results[engine_type] = False

        working = [k for k, v in results.items() if v]
        if not working:
            logger.error("No TTS engines available!")
            return False

        logger.info(f"TTS engines initialized: {[e.value for e in working]}")
        return True

    def get_voice_for_language(self, lang: str) -> str:
        """Get default voice for language."""
        return self.default_voices.get(lang, self.default_voices.get("en", "en-US-AriaNeural"))

    async def synthesize(
        self,
        text: str,
        language: str = "en",
        voice: str | None = None,
        engine: TTSEngineType | None = None,
        preset: str | None = None,
        speed: float | None = None,
        pitch: float | None = None,
        volume: float | None = None,
        stability: float | None = None,
        similarity_boost: float | None = None,
        style_exaggeration: float | None = None,
        apply_effects: bool = True,
        normalize: bool = True,
        add_padding: bool = True,
        **kwargs,
    ) -> TTSResult:
        """Synthesize with automatic fallback and enhanced quality settings.

        Args:
            text: Text to synthesize
            language: Language code (en, hi, es, fr, de, ja, zh, etc.)
            voice: Voice ID (can be legacy engine voice or enhanced profile ID)
            engine: TTS engine to use
            preset: Voice preset name (jarvis_classic, friday_mode, tactical, etc.)
            speed: Speech speed multiplier (0.5-2.0)
            pitch: Pitch shift in semitones (-12 to +12)
            volume: Volume multiplier (0.0-2.0)
            stability: Voice stability (0-1, ElevenLabs)
            similarity_boost: Similarity boost (0-1, ElevenLabs)
            style_exaggeration: Style exaggeration (0-1, ElevenLabs)
            apply_effects: Apply audio effects (speed, pitch, volume)
            normalize: Normalize audio level
            add_padding: Add silence padding
            **kwargs: Additional engine-specific parameters
        """
        if engine:
            try:
                engine = _normalize_engine_type(engine)
            except ValueError:
                logger.warning(f"Unknown TTS engine '{engine}', falling back to {self.primary_engine.value}")
                engine = self.primary_engine
        else:
            engine = self.primary_engine

        # Apply preset if specified
        if preset:
            preset_config = get_voice_preset(preset)
            if preset_config:
                voice = preset_config.get("voice_id", voice)
                speed = speed or preset_config.get("speed", 1.0)
                pitch = pitch or preset_config.get("pitch", 0.0)
                volume = volume or preset_config.get("volume", 1.0)
                stability = stability or preset_config.get("stability")
                similarity_boost = similarity_boost or preset_config.get("similarity_boost")
                logger.info(f"Applied voice preset: {preset}")

        # Check if voice is an enhanced profile
        enhanced_profile = get_voice_profile(voice) if voice else None

        # Auto-select voice for language if not specified
        if voice is None:
            if enhanced_profile:
                voice = enhanced_profile.engine_voice_id or enhanced_profile.voice_id
            else:
                voice = self.get_voice_for_language(language)

        # Use enhanced profile settings as defaults
        if enhanced_profile:
            speed = speed if speed is not None else enhanced_profile.speed
            pitch = pitch if pitch is not None else enhanced_profile.pitch
            volume = volume if volume is not None else enhanced_profile.volume
            stability = stability if stability is not None else enhanced_profile.stability
            similarity_boost = similarity_boost if similarity_boost is not None else enhanced_profile.similarity_boost
            style_exaggeration = style_exaggeration if style_exaggeration is not None else enhanced_profile.style_exaggeration

        # Prepare engine-specific kwargs
        engine_kwargs = {
            "speed": speed or 1.0,
            "pitch": pitch or 0.0,
            "volume": volume or 1.0,
            "stability": stability,
            "similarity_boost": similarity_boost,
            "style": style_exaggeration,
            "use_speaker_boost": enhanced_profile.use_speaker_boost if enhanced_profile else True,
            **kwargs,
        }

        # Try primary engine
        if engine in self.engines:
            try:
                engine_impl = self.engines[engine]
                sig = inspect.signature(engine_impl.synthesize)
                accepts_var_kw = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD
                    for p in sig.parameters.values()
                )
                filtered_kwargs = (
                    engine_kwargs
                    if accepts_var_kw
                    else {k: v for k, v in engine_kwargs.items() if k in sig.parameters}
                )
                result = await engine_impl.synthesize(
                    text, voice=voice, **filtered_kwargs
                )
                if result.raw_bytes:
                    result.voice_id = voice
                    return result
                if len(result.audio) > 0:
                    # Post-process audio
                    if apply_effects:
                        result.audio = apply_audio_effects(
                            result.audio,
                            speed=speed or 1.0,
                            pitch=pitch or 0.0,
                            volume=volume or 1.0,
                            sample_rate=result.sample_rate,
                        )
                    if normalize:
                        result.audio = normalize_audio(result.audio)
                    if add_padding:
                        result.audio = add_silence_padding(result.audio, result.sample_rate)

                    # Update result metadata
                    result.voice_id = voice
                    return result
            except Exception as e:
                logger.warning(f"Primary TTS engine {engine} failed: {e}")

        # Try fallbacks
        for fallback in self.fallback_engines:
            if fallback in self.engines and fallback != engine:
                try:
                    result = await self.engines[fallback].synthesize(
                        text, voice=voice, **kwargs
                    )
                    if getattr(result, "raw_bytes", None) or len(result.audio) > 0:
                        logger.info(f"Used fallback TTS engine: {fallback.value}")
                        return result
                except Exception as e:
                    logger.warning(f"Fallback TTS {fallback} failed: {e}")

        # Return empty result
        return TTSResult(
            audio=np.array([]),
            sample_rate=24000,
            duration=0.0,
            text=text,
            voice_id=voice or "",
            engine=engine,
        )

    async def synthesize_streaming(
        self,
        text: str,
        language: str = "en",
        voice: str | None = None,
        engine: TTSEngineType | None = None,
    ) -> AsyncGenerator[np.ndarray, None]:
        """Stream audio chunks."""
        if engine:
            try:
                engine = _normalize_engine_type(engine)
            except ValueError:
                logger.warning(f"Unknown TTS engine '{engine}', falling back to {self.primary_engine.value}")
                engine = self.primary_engine
        else:
            engine = self.primary_engine
        voice = voice or self.get_voice_for_language(language)

        if engine == TTSEngineType.EDGE_TTS and engine in self.engines:
            async for chunk in self.engines[engine].synthesize_streaming(text, voice):
                yield chunk
        else:
            # Fallback: synthesize full and yield in chunks
            result = await self.synthesize(text, language, voice, engine)
            if len(result.audio) > 0:
                chunk_size = 1024
                for i in range(0, len(result.audio), chunk_size):
                    yield result.audio[i:i+chunk_size]
                    await asyncio.sleep(0.01)

    def get_available_voices(self, engine: TTSEngineType | None = None) -> list[dict]:
        """Get available voices."""
        if engine and engine in self.engines:
            eng = self.engines[engine]
            if hasattr(eng, 'list_all_voices'):
                return eng.list_all_voices()
            if hasattr(eng, 'get_voices_for_language'):
                return eng.get_voices_for_language("en")

        # Return all Edge TTS voices as default
        if TTSEngineType.EDGE_TTS in self.engines:
            return self.engines[TTSEngineType.EDGE_TTS].list_all_voices()

        return []

    def get_stats(self) -> dict:
        return {
            "primary_engine": self.primary_engine.value,
            "fallback_engines": [e.value for e in self.fallback_engines],
            "available_engines": [e.value for e, eng in self.engines.items() if eng is not None],
            "supported_languages": len(self.default_voices),
        }

    # =============================================================================
    # ENHANCED VOICE PROFILE METHODS
    # =============================================================================

    def get_enhanced_profiles(self, language: str | None = None) -> list[EnhancedVoiceProfile]:
        """Get all enhanced voice profiles, optionally filtered by language."""
        profiles = list_all_voices()
        if language:
            profiles = [p for p in profiles if p.language == language]
        return profiles

    def get_premium_profiles(self) -> list[EnhancedVoiceProfile]:
        """Get all premium (ElevenLabs) profiles."""
        from senses.voice_profiles import get_voice_registry
        return get_voice_registry().get_premium()

    def get_free_profiles(self) -> list[EnhancedVoiceProfile]:
        """Get all free (Edge TTS) profiles."""
        from senses.voice_profiles import get_voice_registry
        return get_voice_registry().get_free()

    def get_profiles_by_gender(self, gender: VoiceGender) -> list[EnhancedVoiceProfile]:
        """Get profiles by gender."""
        from senses.voice_profiles import get_voice_registry
        return get_voice_registry().get_by_gender(gender)

    def get_profiles_by_style(self, style: VoiceStyle) -> list[EnhancedVoiceProfile]:
        """Get profiles by style."""
        from senses.voice_profiles import get_voice_registry
        return get_voice_registry().get_by_style(style)

    def get_profiles_by_quality(self, quality: VoiceQuality) -> list[EnhancedVoiceProfile]:
        """Get profiles by quality tier."""
        from senses.voice_profiles import get_voice_registry
        return get_voice_registry().get_by_quality(quality)

    def get_presets(self) -> list[dict]:
        """Get all available voice presets."""
        return list_voice_presets()

    def get_preset(self, preset_name: str) -> dict | None:
        """Get a specific voice preset."""
        return get_voice_preset(preset_name)

    def apply_preset(self, preset_name: str) -> bool:
        """Apply a voice preset as default."""
        preset = get_voice_preset(preset_name)
        if preset:
            voice_id = preset.get("voice_id")
            if voice_id:
                # Set as default for the language
                enhanced = get_voice_profile(voice_id)
                if enhanced:
                    self.default_voices[enhanced.language] = enhanced.engine_voice_id or voice_id
                    logger.info(f"Applied preset {preset_name} as default for {enhanced.language}")
                    return True
        return False

    async def synthesize_with_profile(
        self,
        text: str,
        profile_id: str,
        **kwargs,
    ) -> TTSResult:
        """Synthesize using an enhanced voice profile."""
        profile = get_voice_profile(profile_id)
        if not profile:
            raise ValueError(f"Voice profile not found: {profile_id}")

        return await self.synthesize(
            text=text,
            language=profile.language,
            voice=profile_id,
            engine=TTSEngineType(profile.engine),
            speed=profile.speed,
            pitch=profile.pitch,
            volume=profile.volume,
            stability=profile.stability,
            similarity_boost=profile.similarity_boost,
            style_exaggeration=profile.style_exaggeration,
            **kwargs,
        )

    def list_all_enhanced_voices(self) -> list[dict]:
        """List all enhanced voices as dicts for API/UI."""
        return [p.to_dict() for p in list_all_voices()]

    def search_voices(
        self,
        query: str = "",
        language: str | None = None,
        gender: VoiceGender | None = None,
        style: VoiceStyle | None = None,
        quality: VoiceQuality | None = None,
        premium_only: bool = False,
        free_only: bool = False,
    ) -> list[EnhancedVoiceProfile]:
        """Search voices with filters."""
        profiles = list_all_voices()

        if query:
            query = query.lower()
            profiles = [p for p in profiles
                       if query in p.name.lower()
                       or query in p.display_name.lower()
                       or query in p.description.lower()
                       or query in p.tags]

        if language:
            profiles = [p for p in profiles if p.language == language]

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

_global_tts: TTSEngine | None = None


def get_tts_engine(config: dict | None = None) -> TTSEngine:
    global _global_tts
    if _global_tts is None:
        _global_tts = TTSEngine(config)
    return _global_tts


async def init_tts_engine(config: dict | None = None) -> TTSEngine:
    engine = get_tts_engine(config)
    await engine.initialize()
    return engine


async def shutdown_tts_engine() -> None:
    global _global_tts
    _global_tts = None


__all__ = [
    "TTSEngine",
    "EdgeTTSEngine",
    "CoquiTTSEngine",
    "ElevenLabsEngine",
    "OpenAITTSEngine",
    "TTSResult",
    "VoiceProfile",
    "TTSEngineType",
    "VoiceGender",
    "VoiceStyle",
    "VoiceQuality",
    "EnhancedVoiceProfile",
    "JARVIS_PREMIUM_VOICES",
    "VOICE_PRESETS",
    "LANGUAGE_DEFAULTS",
    "apply_audio_effects",
    "normalize_audio",
    "apply_compression",
    "add_silence_padding",
    "get_tts_engine",
    "init_tts_engine",
    "shutdown_tts_engine",
    "get_voice_profile",
    "get_voices_for_language",
    "get_voice_preset",
    "list_voice_presets",
    "list_all_voices",
]