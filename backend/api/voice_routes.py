"""
JARVIS OMEGA - Voice API Routes
================================
FastAPI routes for voice system: profiles, presets, synthesis, settings.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import io
import json
import logging
import os
import threading
import time
import wave
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from config import get_settings
from security.auth import AuthClaims, get_auth_manager
from senses.stt_engine import STTEngineType

from senses.tts_engine import (
    get_tts_engine,
    init_tts_engine,
    list_all_voices,
    list_voice_presets,
    get_voice_preset,
    get_voice_profile,
    get_voices_for_language,
    VoiceGender,
    VoiceStyle,
    VoiceQuality,
)
from senses.voice_manager import (
    VoiceManager,
    VoiceConfig,
    get_voice_manager,
    init_voice_manager,
)

logger = logging.getLogger("jarvis.api.voice")

router = APIRouter(prefix="/api/voice", tags=["voice"])

# Global voice manager instance
_voice_manager: VoiceManager | None = None

# Cached faster-whisper model (reused across transcription requests)
_whisper_model: Any = None
_whisper_model_unavailable: bool = False
_whisper_lock = threading.Lock()

MAX_TRANSCRIBE_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB decoded limit
MAX_TRANSCRIBE_B64_CHARS = 15 * 1024 * 1024    # Pre-decode base64 safety cap

_VOICE_READ_ROLES = ("viewer", "user", "operator", "admin", "voice")
_VOICE_ACTION_ROLES = ("user", "operator", "admin", "voice")
_VOICE_MUTATE_ROLES = ("operator", "admin", "voice")


# =============================================================================
# AUTH & RBAC HELPERS
# =============================================================================

def _extract_ws_credentials(websocket: WebSocket) -> tuple[str, str | None, bool]:
    """Extract token from headers or Sec-WebSocket-Protocol; flag deprecated query param."""
    auth_header = websocket.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip(), None, False

    api_key_header = websocket.headers.get("x-api-key", "").strip()
    if api_key_header:
        return api_key_header, None, False

    proto_header = websocket.headers.get("sec-websocket-protocol", "")
    if proto_header:
        parts = [p.strip() for p in proto_header.split(",") if p.strip()]
        for idx, part in enumerate(parts):
            lower = part.lower()
            if lower.startswith("bearer."):
                return part.split(".", 1)[1].strip(), part, False
            if lower.startswith("token."):
                return part.split(".", 1)[1].strip(), part, False
            if lower == "bearer" and idx + 1 < len(parts):
                return parts[idx + 1], part, False

    query_token = websocket.query_params.get("token", "").strip()
    if query_token:
        return query_token, None, True

    return "", None, False


def _verify_voice_token(token: str) -> Optional[AuthClaims]:
    """Verify JWT or API key consistently with AuthManager and current config."""
    if not token:
        return None
    cfg = get_settings()
    configured_api_key = cfg.api_key or os.getenv("JARVIS_API_KEY", "")
    if cfg.environment.strip().lower() == "production" and not (
        cfg.jwt_secret or configured_api_key or os.getenv("JWT_SECRET", "")
    ):
        return None
    if configured_api_key and hmac.compare_digest(token, configured_api_key):
        return AuthClaims(
            subject="api_key_client",
            role="admin",
            issued_at=int(time.time()),
            expires_at=0,
        )
    return get_auth_manager().verify_token(token)


async def verify_http_auth(request: Request) -> AuthClaims:
    """FastAPI dependency enforcing Bearer JWT or X-API-Key authentication."""
    existing = getattr(request.state, "auth_claims", None)
    if isinstance(existing, AuthClaims):
        return existing

    auth_header = request.headers.get("authorization", "")
    token = auth_header.split(" ", 1)[1].strip() if auth_header.lower().startswith("bearer ") else ""
    if not token:
        token = request.headers.get("x-api-key", "").strip()

    claims = _verify_voice_token(token)
    cfg = get_settings()
    if claims is None:
        if cfg.require_auth or cfg.environment.strip().lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        claims = AuthClaims(subject="dev_local", role="operator")

    request.state.auth_claims = claims
    return claims


def require_role(*allowed_roles: str):
    """FastAPI dependency factory enforcing RBAC role membership on voice routes."""
    allowed = set(allowed_roles)

    async def _role_dependency(claims: AuthClaims = Depends(verify_http_auth)) -> AuthClaims:
        if allowed and claims.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{claims.role}' is not authorized for this voice operation",
            )
        return claims

    return _role_dependency


def _get_cached_whisper_model() -> Any:
    """Return a shared local faster-whisper WhisperModel instance (offline-first)."""
    global _whisper_model, _whisper_model_unavailable
    if _whisper_model is not None:
        return _whisper_model
    if _whisper_model_unavailable:
        return None
    with _whisper_lock:
        if _whisper_model is not None:
            return _whisper_model
        if _whisper_model_unavailable:
            return None
        try:
            from pathlib import Path
            from faster_whisper import WhisperModel  # type: ignore

            cache_dir = Path(os.getenv("JARVIS_WHISPER_DIR") or (Path(__file__).resolve().parents[1] / "data" / "models" / "whisper"))
            cache_dir.mkdir(parents=True, exist_ok=True)
            model_name = os.getenv("JARVIS_WHISPER_MODEL", "tiny").strip() or "tiny"
            try:
                _whisper_model = WhisperModel(
                    model_name,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(cache_dir),
                    local_files_only=True,
                )
            except Exception:
                _whisper_model = WhisperModel(
                    model_name,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(cache_dir),
                )
            return _whisper_model
        except ImportError:
            _whisper_model_unavailable = True
            return None


# =============================================================================
# PYDANTIC MODELS
# =============================================================================

class VoiceProfileResponse(BaseModel):
    voice_id: str
    name: str
    display_name: str
    description: str
    language: str
    locale: str
    gender: str
    style: str
    quality: str
    sample_rate: int
    speed: float
    pitch: float
    volume: float
    stability: float | None = None
    similarity_boost: float | None = None
    style_exaggeration: float | None = None
    engine: str
    engine_voice_id: str
    is_premium: bool
    is_cloned: bool
    tags: list[str]


class VoicePresetResponse(BaseModel):
    id: str
    name: str
    description: str
    voice_id: str
    speed: float
    pitch: float
    volume: float
    stability: float | None = None
    similarity_boost: float | None = None


class SynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    language: str = "en"
    voice: str | None = None
    preset: str | None = None
    speed: float | None = Field(None, ge=0.5, le=2.0)
    pitch: float | None = Field(None, ge=-12.0, le=12.0)
    volume: float | None = Field(None, ge=0.0, le=2.0)
    stability: float | None = Field(None, ge=0.0, le=1.0)
    similarity_boost: float | None = Field(None, ge=0.0, le=1.0)
    style_exaggeration: float | None = Field(None, ge=0.0, le=1.0)
    normalize: bool = True
    add_padding: bool = True
    engine: str | None = None


class SynthesizeResponse(BaseModel):
    audio_base64: str
    sample_rate: int
    duration: float
    voice_id: str
    engine: str


class VoiceSettingsResponse(BaseModel):
    voice_preset: str
    voice_profile_id: str
    tts_speed: float
    tts_pitch: float
    tts_volume: float
    tts_stability: float | None = None
    tts_similarity_boost: float | None = None
    tts_style_exaggeration: float | None = None
    tts_normalize: bool
    tts_add_padding: bool
    tts_engine: str


class VoiceSettingsUpdate(BaseModel):
    voice_preset: str | None = None
    voice_profile_id: str | None = None
    tts_speed: float | None = Field(None, ge=0.5, le=2.0)
    tts_pitch: float | None = Field(None, ge=-12.0, le=12.0)
    tts_volume: float | None = Field(None, ge=0.0, le=2.0)
    tts_stability: float | None = Field(None, ge=0.0, le=1.0)
    tts_similarity_boost: float | None = Field(None, ge=0.0, le=1.0)
    tts_style_exaggeration: float | None = Field(None, ge=0.0, le=1.0)
    tts_normalize: bool | None = None
    tts_add_padding: bool | None = None
    tts_engine: str | None = None


class HealthResponse(BaseModel):
    status: str
    engines: list[str]
    profiles_count: int
    presets_count: int


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

async def get_or_init_tts():
    """Get or initialize TTS engine."""
    tts = get_tts_engine()
    if hasattr(tts, "initialize") and not getattr(tts, "_initialized", False):
        await tts.initialize()
    return tts


def _ensure_wav_bytes(audio_bytes: bytes, sample_rate: int = 24000, channels: int = 1, sample_width: int = 2) -> bytes:
    """Wrap raw PCM bytes in a RIFF/WAV header so browsers can decode/play reliably."""
    if (
        not audio_bytes
        or audio_bytes[:4] in (b"RIFF", b"OggS")
        or audio_bytes.startswith(b"ID3")
        or audio_bytes[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")
    ):
        return audio_bytes
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_bytes)
    return buf.getvalue()


async def get_or_init_voice_manager():
    """Get or initialize VoiceManager."""
    global _voice_manager
    if _voice_manager is None:
        config = VoiceConfig(
            default_language="en",
            voice_preset="jarvis_classic",
            voice_profile_id="jarvis_prime",
            tts_speed=0.95,
            tts_pitch=-2.0,
            tts_volume=1.0,
            tts_stability=0.6,
            tts_similarity_boost=0.8,
            barge_in_enabled=True,
        )
        _voice_manager = VoiceManager(config)
        await _voice_manager.initialize()
    return _voice_manager


def profile_to_response(profile) -> VoiceProfileResponse:
    """Convert enhanced profile to API response."""
    return VoiceProfileResponse(
        voice_id=profile.voice_id,
        name=profile.name,
        display_name=profile.display_name,
        description=profile.description,
        language=profile.language,
        locale=profile.locale,
        gender=profile.gender.value,
        style=profile.style.value,
        quality=profile.quality.value,
        sample_rate=profile.sample_rate,
        speed=profile.speed,
        pitch=profile.pitch,
        volume=profile.volume,
        stability=profile.stability,
        similarity_boost=profile.similarity_boost,
        style_exaggeration=profile.style_exaggeration,
        engine=profile.engine,
        engine_voice_id=profile.engine_voice_id,
        is_premium=profile.is_premium,
        is_cloned=profile.is_cloned,
        tags=profile.tags,
    )


def preset_to_response(preset_id: str, preset: dict) -> VoicePresetResponse:
    """Convert preset dict to API response."""
    return VoicePresetResponse(
        id=preset_id,
        name=preset["name"],
        description=preset["description"],
        voice_id=preset["voice_id"],
        speed=preset["speed"],
        pitch=preset["pitch"],
        volume=preset["volume"],
        stability=preset.get("stability"),
        similarity_boost=preset.get("similarity_boost"),
    )


# =============================================================================
# VOICE PROFILES ENDPOINTS
# =============================================================================

@router.get("/profiles", response_model=list[VoiceProfileResponse])
async def get_profiles(
    language: str | None = Query(None, description="Filter by language code"),
    _claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES)),
):
    """Get all voice profiles, optionally filtered by language."""
    try:
        if language:
            profiles = get_voices_for_language(language)
        else:
            profiles = list_all_voices()
        return [profile_to_response(p) for p in profiles]
    except Exception as e:
        logger.error(f"Failed to get profiles: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/profiles/search", response_model=list[VoiceProfileResponse])
async def search_profiles(
    query: str = Query("", description="Search query"),
    language: str | None = Query(None, description="Language filter"),
    gender: str | None = Query(None, description="Gender filter (male/female/neutral)"),
    style: str | None = Query(None, description="Style filter"),
    quality: str | None = Query(None, description="Quality filter (standard/high/premium/ultra)"),
    premium_only: bool = Query(False, description="Only premium profiles"),
    free_only: bool = Query(False, description="Only free profiles"),
    _claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES)),
):
    """Search voice profiles with filters."""
    try:
        tts = await get_or_init_tts()

        gender_enum = VoiceGender(gender) if gender else None
        style_enum = VoiceStyle(style) if style else None
        quality_enum = VoiceQuality(quality) if quality else None

        profiles = tts.search_voices(
            query=query,
            language=language,
            gender=gender_enum,
            style=style_enum,
            quality=quality_enum,
            premium_only=premium_only,
            free_only=free_only,
        )
        return [profile_to_response(p) for p in profiles]
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Failed to search profiles: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/profiles/{voice_id}", response_model=VoiceProfileResponse)
async def get_profile(
    voice_id: str,
    _claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES)),
):
    """Get a specific voice profile by ID."""
    profile = get_voice_profile(voice_id)
    if not profile:
        raise HTTPException(status_code=404, detail=f"Voice profile not found: {voice_id}")
    return profile_to_response(profile)


# =============================================================================
# VOICE PRESETS ENDPOINTS
# =============================================================================

@router.get("/presets", response_model=list[VoicePresetResponse])
async def get_presets(_claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES))):
    """Get all available voice presets."""
    try:
        presets = list_voice_presets()
        return [preset_to_response(p["id"], p) for p in presets]
    except Exception as e:
        logger.error(f"Failed to get presets: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/presets/{preset_id}", response_model=VoicePresetResponse)
async def get_preset(
    preset_id: str,
    _claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES)),
):
    """Get a specific voice preset by ID."""
    preset = get_voice_preset(preset_id)
    if not preset:
        raise HTTPException(status_code=404, detail=f"Voice preset not found: {preset_id}")
    return preset_to_response(preset_id, preset)


# =============================================================================
# SYNTHESIS ENDPOINTS
# =============================================================================

@router.post("/synthesize", response_model=SynthesizeResponse)
async def synthesize(
    request: SynthesizeRequest,
    _claims: AuthClaims = Depends(require_role(*_VOICE_ACTION_ROLES)),
):
    """Synthesize text to speech with optional preset/profile."""
    try:
        tts = await get_or_init_tts()

        # Convert request to TTS parameters
        result = await tts.synthesize(
            text=request.text,
            language=request.language,
            voice=request.voice,
            preset=request.preset,
            speed=request.speed,
            pitch=request.pitch,
            volume=request.volume,
            stability=request.stability,
            similarity_boost=request.similarity_boost,
            style_exaggeration=request.style_exaggeration,
            normalize=request.normalize,
            add_padding=request.add_padding,
            engine=request.engine,
        )

        raw = result.to_bytes()
        if not raw:
            raise HTTPException(status_code=500, detail="No audio generated")

        # Convert audio to browser-playable WAV/MP3 bytes
        audio_bytes = _ensure_wav_bytes(
            raw,
            sample_rate=getattr(result, "sample_rate", 24000) or 24000,
        )
        audio_base64 = base64.b64encode(audio_bytes).decode('utf-8')

        return SynthesizeResponse(
            audio_base64=audio_base64,
            sample_rate=result.sample_rate,
            duration=result.duration,
            voice_id=result.voice_id,
            engine=result.engine.value,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Synthesis failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/synthesize/profile/{profile_id}", response_model=SynthesizeResponse)
async def synthesize_with_profile(
    profile_id: str,
    text: str = Query(..., min_length=1, max_length=5000),
    language: str | None = Query(None),
    speed: float | None = Query(None, ge=0.5, le=2.0),
    pitch: float | None = Query(None, ge=-12.0, le=12.0),
    volume: float | None = Query(None, ge=0.0, le=2.0),
    _claims: AuthClaims = Depends(require_role(*_VOICE_ACTION_ROLES)),
):
    """Synthesize using a specific voice profile."""
    try:
        tts = await get_or_init_tts()

        profile = get_voice_profile(profile_id)
        if not profile:
            raise HTTPException(status_code=404, detail=f"Voice profile not found: {profile_id}")

        result = await tts.synthesize_with_profile(
            text=text,
            profile_id=profile_id,
            language=language or profile.language,
            speed=speed,
            pitch=pitch,
            volume=volume,
        )

        if len(result.audio) == 0:
            raise HTTPException(status_code=500, detail="No audio generated")

        audio_bytes = _ensure_wav_bytes(
            result.to_bytes(),
            sample_rate=getattr(result, "sample_rate", 24000) or 24000,
        )
        audio_base64 = base64.b64encode(audio_bytes).decode('utf-8')

        return SynthesizeResponse(
            audio_base64=audio_base64,
            sample_rate=result.sample_rate,
            duration=result.duration,
            voice_id=result.voice_id,
            engine=result.engine.value,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Profile synthesis failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# VOICE MANAGER SETTINGS ENDPOINTS
# =============================================================================

def _build_voice_settings_response(config: VoiceConfig) -> VoiceSettingsResponse:
    """Serialize VoiceConfig into a VoiceSettingsResponse."""
    return VoiceSettingsResponse(
        voice_preset=config.voice_preset or "jarvis_classic",
        voice_profile_id=config.voice_profile_id or "jarvis_prime",
        tts_speed=config.tts_speed,
        tts_pitch=config.tts_pitch,
        tts_volume=config.tts_volume,
        tts_stability=config.tts_stability,
        tts_similarity_boost=config.tts_similarity_boost,
        tts_style_exaggeration=config.tts_style_exaggeration,
        tts_normalize=config.tts_normalize,
        tts_add_padding=config.tts_add_padding,
        tts_engine=config.tts_engine or "edge",
    )


@router.get("/settings", response_model=VoiceSettingsResponse)
async def get_voice_settings(_claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES))):
    """Get current voice manager settings."""
    try:
        manager = await get_or_init_voice_manager()
        return _build_voice_settings_response(manager.config)
    except Exception as e:
        logger.error(f"Failed to get settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.patch("/settings", response_model=VoiceSettingsResponse)
async def update_settings(
    update: VoiceSettingsUpdate,
    _claims: AuthClaims = Depends(require_role(*_VOICE_MUTATE_ROLES)),
):
    """Update voice manager settings."""
    try:
        manager = await get_or_init_voice_manager()
        config = manager.config

        # Update only provided fields
        if update.voice_preset is not None:
            config.voice_preset = update.voice_preset
        if update.voice_profile_id is not None:
            config.voice_profile_id = update.voice_profile_id
        if update.tts_speed is not None:
            config.tts_speed = update.tts_speed
        if update.tts_pitch is not None:
            config.tts_pitch = update.tts_pitch
        if update.tts_volume is not None:
            config.tts_volume = update.tts_volume
        if update.tts_stability is not None:
            config.tts_stability = update.tts_stability
        if update.tts_similarity_boost is not None:
            config.tts_similarity_boost = update.tts_similarity_boost
        if update.tts_style_exaggeration is not None:
            config.tts_style_exaggeration = update.tts_style_exaggeration
        if update.tts_normalize is not None:
            config.tts_normalize = update.tts_normalize
        if update.tts_add_padding is not None:
            config.tts_add_padding = update.tts_add_padding
        if update.tts_engine is not None:
            config.tts_engine = update.tts_engine

        return _build_voice_settings_response(config)
    except Exception as e:
        logger.error(f"Failed to update settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/settings/preset/{preset_id}")
async def set_preset(
    preset_id: str,
    _claims: AuthClaims = Depends(require_role(*_VOICE_MUTATE_ROLES)),
):
    """Set voice preset."""
    try:
        manager = await get_or_init_voice_manager()
        success = manager.set_voice_preset(preset_id)
        if not success:
            raise HTTPException(status_code=400, detail=f"Invalid preset: {preset_id}")
        return {"success": True, "preset": preset_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to set preset: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/settings/profile/{profile_id}")
async def set_profile(
    profile_id: str,
    _claims: AuthClaims = Depends(require_role(*_VOICE_MUTATE_ROLES)),
):
    """Set voice profile."""
    try:
        manager = await get_or_init_voice_manager()
        success = manager.set_voice_profile(profile_id)
        if not success:
            raise HTTPException(status_code=400, detail=f"Invalid profile: {profile_id}")
        return {"success": True, "profile": profile_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to set profile: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# STATUS & HEALTH ENDPOINTS
# =============================================================================

@router.get("/status")
async def get_status(_claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES))):
    """Get voice manager status."""
    try:
        manager = await get_or_init_voice_manager()
        return manager.get_status()
    except Exception as e:
        logger.error(f"Failed to get status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/engines")
async def get_engines(_claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES))):
    """Get available TTS engines."""
    try:
        tts = await get_or_init_tts()
        return tts.get_stats()
    except Exception as e:
        logger.error(f"Failed to get engines: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/health", response_model=HealthResponse)
async def health_check(_claims: AuthClaims = Depends(require_role(*_VOICE_READ_ROLES))):
    """Health check endpoint."""
    try:
        tts = await get_or_init_tts()
        stats = tts.get_stats()
        profiles = list_all_voices()
        presets = list_voice_presets()

        return HealthResponse(
            status="healthy",
            engines=stats.get("available_engines", []),
            profiles_count=len(profiles),
            presets_count=len(presets),
        )
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return HealthResponse(
            status="unhealthy",
            engines=[],
            profiles_count=0,
            presets_count=0,
        )


# =============================================================================
# WEBSOCKET ENDPOINT (Real-time Voice Streaming)
# =============================================================================

async def _authenticate_voice_websocket(websocket: WebSocket) -> tuple[Optional[AuthClaims], bool]:
    """Authenticate /api/voice/ws via header/subprotocol before accept or immediate auth frame."""
    cfg = get_settings()
    auth_required = cfg.require_auth or cfg.environment.strip().lower() == "production"
    token, subprotocol, from_query = _extract_ws_credentials(websocket)

    if from_query:
        if cfg.environment.strip().lower() == "production":
            logger.warning("Rejected voice WebSocket query-param token in production")
            await websocket.close(code=1008, reason="Query token authentication is disabled in production")
            return None, False
        logger.warning("Deprecated query-param token used on /api/voice/ws; prefer Authorization header or auth frame")

    if token:
        claims = _verify_voice_token(token)
        if not claims or claims.role not in _VOICE_ACTION_ROLES:
            await websocket.close(code=1008, reason="Authentication required")
            return None, False
        await websocket.accept(subprotocol=subprotocol)
        return claims, True

    if not auth_required:
        await websocket.accept(subprotocol=subprotocol)
        return AuthClaims(subject="dev_local", role="operator"), True

    # Accept briefly to receive an immediate JSON {type: "auth", token: ...} handshake frame
    await websocket.accept(subprotocol=subprotocol)
    try:
        raw_msg = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
        payload = json.loads(raw_msg)
    except Exception:
        await websocket.send_json({"type": "error", "code": "AUTH_REQUIRED", "message": "Authentication required"})
        await websocket.close(code=1008, reason="Authentication required")
        return None, True

    if not isinstance(payload, dict) or payload.get("type") != "auth":
        await websocket.send_json({"type": "error", "code": "AUTH_REQUIRED", "message": "First frame must be auth"})
        await websocket.close(code=1008, reason="Authentication required")
        return None, True

    frame_token = str(payload.get("token") or payload.get("api_key") or "").strip()
    claims = _verify_voice_token(frame_token)
    if not claims or claims.role not in _VOICE_ACTION_ROLES:
        await websocket.send_json({"type": "error", "code": "AUTH_INVALID", "message": "Invalid credentials or role"})
        await websocket.close(code=1008, reason="Authentication required")
        return None, True

    await websocket.send_json({"type": "auth_ok", "subject": claims.subject, "role": claims.role})
    return claims, True


@router.websocket("/ws")
async def voice_websocket(websocket: WebSocket):
    """WebSocket for real-time voice streaming (STT/TTS)."""
    claims, _accepted = await _authenticate_voice_websocket(websocket)
    if claims is None:
        return

    logger.info("Voice WebSocket connected (subject=%s, role=%s)", claims.subject, claims.role)

    manager = await get_or_init_voice_manager()
    tts = await get_or_init_tts()

    # Track connection state
    is_listening = False
    audio_buffer = bytearray()

    try:
        while True:
            data = await websocket.receive()
            if data.get("type") == "websocket.disconnect":
                break

            if "bytes" in data and data["bytes"] is not None:
                # Binary audio data for STT
                audio_chunk = data["bytes"]
                if len(audio_buffer) + len(audio_chunk) > MAX_TRANSCRIBE_AUDIO_BYTES:
                    audio_buffer.clear()
                    await websocket.send_json({
                        "type": "error",
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": "Audio buffer exceeded 10 MB limit",
                    })
                    continue

                audio_buffer.extend(audio_chunk)

                # Process when we have enough PCM data (~1 second at 16kHz 16-bit mono)
                if len(audio_buffer) >= 32000:
                    raw_pcm = bytes(audio_buffer)
                    audio_buffer.clear()
                    await _process_ws_audio_chunk(websocket, manager, raw_pcm)

            elif "text" in data and data["text"] is not None:
                # Text message (commands)
                try:
                    message = json.loads(data["text"])
                    msg_type = message.get("type")

                    if msg_type == "synthesize":
                        # Streaming TTS request
                        text = message.get("text", "")
                        voice = message.get("voice")
                        preset = message.get("preset")
                        language = message.get("language", "en")

                        # Synthesize and stream chunks
                        result = await tts.synthesize(
                            text=text,
                            language=language,
                            voice=voice,
                            preset=preset,
                        )

                        if len(result.audio) > 0:
                            # Send in chunks
                            chunk_size = 4096
                            audio_bytes = result.to_bytes()
                            for i in range(0, len(audio_bytes), chunk_size):
                                chunk = audio_bytes[i:i+chunk_size]
                                await websocket.send_bytes(chunk)
                                await asyncio.sleep(0.01)

                            # Send final status
                            await websocket.send_json({
                                "type": "synthesis_complete",
                                "voice_id": result.voice_id,
                                "duration": result.duration,
                            })

                    elif msg_type == "start_listening":
                        is_listening = True
                        await manager.start()
                        await websocket.send_json({"type": "listening_started"})

                    elif msg_type == "stop_listening":
                        is_listening = False
                        await manager.stop()
                        await websocket.send_json({"type": "listening_stopped"})

                    elif msg_type == "get_status":
                        await websocket.send_json({
                            "type": "status",
                            "payload": manager.get_status(),
                        })

                    elif msg_type == "set_preset":
                        if claims.role not in _VOICE_MUTATE_ROLES:
                            await websocket.send_json({
                                "type": "error",
                                "code": "FORBIDDEN",
                                "message": "Insufficient role to update voice preset",
                            })
                            continue
                        preset_id = message.get("preset_id")
                        if preset_id:
                            manager.set_voice_preset(preset_id)
                            await websocket.send_json({
                                "type": "preset_changed",
                                "preset": preset_id,
                            })

                    elif msg_type == "set_profile":
                        if claims.role not in _VOICE_MUTATE_ROLES:
                            await websocket.send_json({
                                "type": "error",
                                "code": "FORBIDDEN",
                                "message": "Insufficient role to update voice profile",
                            })
                            continue
                        profile_id = message.get("profile_id")
                        if profile_id:
                            manager.set_voice_profile(profile_id)
                            await websocket.send_json({
                                "type": "profile_changed",
                                "profile": profile_id,
                            })

                except json.JSONDecodeError:
                    await websocket.send_json({"type": "error", "message": "Invalid JSON"})
                except Exception as e:
                    logger.error(f"WebSocket message error: {e}")
                    await websocket.send_json({"type": "error", "message": str(e)})

    except WebSocketDisconnect:
        logger.info("Voice WebSocket disconnected")
    except Exception as e:
        logger.error(f"Voice WebSocket error: {e}")
    finally:
        if is_listening:
            await manager.stop()


async def _process_ws_audio_chunk(websocket: WebSocket, manager: VoiceManager, raw_pcm: bytes) -> None:
    """Forward buffered PCM16 audio through available STT engine or report offline status."""
    cfg = get_settings()
    stt = getattr(manager, "stt", None)
    if stt is None:
        await websocket.send_json({
            "type": "stt_status",
            "available": False,
            "offline": not cfg.security.cloud_api_allowed,
            "message": "STT engine is not configured",
        })
        return

    local_engines = [
        et for et, eng in getattr(stt, "engines", {}).items()
        if et != STTEngineType.OPENAI_API and getattr(eng, "_initialized", False)
    ]
    if not local_engines and not cfg.security.cloud_api_allowed:
        await websocket.send_json({
            "type": "stt_status",
            "available": False,
            "offline": True,
            "message": "No local STT engine initialized and cloud STT is disabled",
        })
        return

    try:
        import numpy as np

        even_len = len(raw_pcm) - (len(raw_pcm) % 2)
        if even_len <= 0:
            return
        samples = np.frombuffer(raw_pcm[:even_len], dtype=np.int16).astype(np.float32) / 32768.0
        target_engine = None if cfg.security.cloud_api_allowed else (local_engines[0] if local_engines else STTEngineType.FASTER_WHISPER)
        result = await stt.transcribe(
            samples,
            sample_rate=manager.config.sample_rate,
            language=manager.config.default_language,
            engine=target_engine,
        )
        await websocket.send_json({
            "type": "transcription",
            "text": result.text,
            "language": result.language,
            "confidence": result.confidence,
            "is_final": result.is_final,
            "engine": result.engine.value if hasattr(result.engine, "value") else str(result.engine),
        })
    except Exception as exc:
        logger.warning(f"WebSocket STT chunk failed: {exc}")
        await websocket.send_json({
            "type": "stt_status",
            "available": False,
            "offline": not cfg.security.cloud_api_allowed,
            "message": f"STT processing unavailable: {exc}",
        })


class TranscribeRequest(BaseModel):
    audio_base64: str = Field(..., min_length=1)
    mime_type: str = "audio/webm"
    language: str = "en"


def _run_whisper_transcribe(model: Any, audio_path: str, language: str | None) -> tuple[str, str | None]:
    """Run synchronous faster-whisper transcription on a cached model instance."""
    segments, info = model.transcribe(audio_path, language=language)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    return text, getattr(info, "language", language)


@router.post("/transcribe")
async def transcribe_audio(
    request: TranscribeRequest,
    _claims: AuthClaims = Depends(require_role(*_VOICE_ACTION_ROLES)),
) -> dict[str, Any]:
    """Transcribe base64 audio to text using local STT (or cloud STT when explicitly allowed)."""
    import tempfile
    from pathlib import Path

    raw_b64 = request.audio_base64.split(",", 1)[-1].strip()
    if len(raw_b64) > MAX_TRANSCRIBE_B64_CHARS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Audio payload exceeds 10 MB limit",
        )

    try:
        audio_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid base64 audio: {exc}")

    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio payload is empty")
    if len(audio_bytes) > MAX_TRANSCRIBE_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Decoded audio payload exceeds 10 MB limit",
        )

    ext = ".wav" if "wav" in request.mime_type.lower() else ".webm"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = Path(tmp.name)

        # Reuse cached local faster-whisper instance if installed
        model = _get_cached_whisper_model()
        if model is not None:
            text, detected_lang = await asyncio.to_thread(
                _run_whisper_transcribe,
                model,
                str(tmp_path),
                request.language or None,
            )
            return {
                "ok": True,
                "text": text,
                "engine": "faster-whisper",
                "language": detected_lang or request.language,
            }

        cfg = get_settings()
        if not cfg.security.cloud_api_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cloud STT is disabled (cloud_api_allowed=False) and no local STT engine is available.",
            )

        # Cloud SpeechRecognition fallback (only when cloud_api_allowed=True and WAV input)
        if ext == ".wav":
            try:
                import speech_recognition as sr  # type: ignore

                def _recognize_google_sync() -> str:
                    rec = sr.Recognizer()
                    with sr.AudioFile(str(tmp_path)) as source:
                        audio_data = rec.record(source)
                    return rec.recognize_google(audio_data, language=request.language or "en-US")

                text = await asyncio.to_thread(_recognize_google_sync)
                return {
                    "ok": True,
                    "text": text,
                    "engine": "speech_recognition",
                    "language": request.language,
                }
            except ImportError:
                pass
            except Exception as stt_exc:
                return {"ok": False, "text": "", "error": f"SpeechRecognition failed: {stt_exc}"}

        return {
            "ok": False,
            "text": "",
            "error": "No backend STT engine available (use browser SpeechRecognition or install faster-whisper)",
        }
    finally:
        if tmp_path and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)