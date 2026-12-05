"""
JARVIS OMEGA - Main Application Entry Point
============================================
FastAPI + WebSocket server with security middleware, lifespan management,
and modular router architecture.

Security Features:
- Zero-knowledge data anonymization middleware
- Biometric authentication enforcement
- Rate limiting & DDoS protection
- CORS & CSP hardening
- Request/Response logging & audit trail
- WebSocket authentication & authorization
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import hmac
import json
import logging
import math
import os
import secrets
import signal
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

try:
    from prometheus_client import Counter, Histogram, generate_latest
    from prometheus_client.core import CollectorRegistry
    HAS_PROMETHEUS = True
except ImportError:
    HAS_PROMETHEUS = False

    class CollectorRegistry:  # type: ignore[no-redef]
        pass

    class _NoopMetric:
        def labels(self, *args, **kwargs):
            return self
        def inc(self, amount: float = 1.0):
            pass
        def observe(self, value: float):
            pass

    def Counter(*args, **kwargs):  # type: ignore[no-redef]
        return _NoopMetric()

    def Histogram(*args, **kwargs):  # type: ignore[no-redef]
        return _NoopMetric()

    def generate_latest(registry):  # type: ignore[no-redef]
        return b"# prometheus_client not installed\n"

from config import get_settings, settings
from security.anonymizer import EntityType, get_anonymizer
from security.auth import AuthClaims, get_auth_manager
from security.rate_limiter import AtomicRateLimiter
from security.security_governance import (
    PERMISSION_METADATA,
    PermissionCategory,
    PermissionDecision,
    RiskLevel,
    get_security_governance,
)
from api.voice_routes import router as voice_router

# Configure logging (ensure log directory exists first)
Path("logs").mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("logs/jarvis.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("jarvis.main")

# Prometheus metrics
REGISTRY = CollectorRegistry()
HTTP_REQUESTS_TOTAL = Counter(
    "jarvis_http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
    registry=REGISTRY,
)
HTTP_REQUEST_DURATION = Histogram(
    "jarvis_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    registry=REGISTRY,
)
WS_CONNECTIONS = Counter(
    "jarvis_ws_connections_total",
    "Total WebSocket connections",
    ["status"],
    registry=REGISTRY,
)
WS_MESSAGES = Counter(
    "jarvis_ws_messages_total",
    "Total WebSocket messages",
    ["direction", "type"],
    registry=REGISTRY,
)

# Application state
class AppState:
    def __init__(self):
        self.settings = get_settings()
        self.start_time = time.time()
        self.redis_client = None
        self.websocket_manager = None
        self.orchestrator = None
        self.task_queue = None
        self.event_bus = None
        self.state_manager = None
        self.memory_manager = None
        self.tool_registry = None
        self.llm_client = None
        self.voice_engine = None
        self.vision_engine = None
        self.scheduler = None
        self.resource_scheduler = None
        self.circuit_breakers: dict[str, Any] = {}
        self.background_tasks: set[asyncio.Task] = set()
        self.shutdown_event = asyncio.Event()

    @property
    def uptime(self) -> float:
        return time.time() - self.start_time


app_state = AppState()

# =============================================================================
# AUTHENTICATION, RBAC, RATE LIMITING & PII HELPERS
# =============================================================================

PUBLIC_HTTP_PATHS: frozenset[str] = frozenset({
    "/health/live",
    "/api/v1/auth/token",
    "/api/v1/auth/login",
})

VALID_ROLES: frozenset[str] = frozenset({"viewer", "user", "operator", "admin", "voice"})
ROLE_HIERARCHY: dict[str, int] = {
    "viewer": 0,
    "user": 1,
    "voice": 1,
    "operator": 2,
    "admin": 3,
}

_READ_ROLES = ("viewer", "user", "operator", "admin")
_USER_ROLES = ("user", "operator", "admin")
_OPERATOR_ROLES = ("operator", "admin")
_ADMIN_ROLES = ("admin",)

_PII_ENTITY_TYPES: list[EntityType] = [
    EntityType.EMAIL,
    EntityType.PHONE,
    EntityType.SSN,
    EntityType.CREDIT_CARD,
    EntityType.PASSPORT,
    EntityType.API_KEY,
    EntityType.JWT_TOKEN,
    EntityType.PASSWORD,
    EntityType.PRIVATE_KEY,
    EntityType.ACCESS_TOKEN,
    EntityType.BEARER_TOKEN,
    EntityType.AWS_KEY,
    EntityType.GITHUB_TOKEN,
    EntityType.GITLAB_TOKEN,
    EntityType.SLACK_TOKEN,
    EntityType.DISCORD_TOKEN,
    EntityType.DATABASE_URL,
    EntityType.CONNECTION_STRING,
]

_SKIP_ANONYMIZE_PATHS: frozenset[str] = frozenset({
    "/api/v1/auth/token",
    "/api/v1/auth/login",
    "/openapi.json",
    "/docs",
    "/redoc",
    "/health/live",
    "/metrics",
})
_SKIP_ANONYMIZE_KEYS: frozenset[str] = frozenset({
    "audio_base64",
    "image_base64",
    "frame_data",
    "access_token",
})
_MAX_ANONYMIZE_BODY_BYTES = 2 * 1024 * 1024  # 2 MB


def _is_auth_required() -> bool:
    """Return True when HTTP/WS authentication must be enforced (always in production)."""
    cfg = get_settings()
    return bool(cfg.require_auth or cfg.environment.strip().lower() == "production")


def _authenticate_token(token: str) -> Optional[AuthClaims]:
    """Verify a Bearer JWT or API key against current config and AuthManager."""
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


def _extract_http_token(request: Request) -> str:
    """Extract Bearer JWT or X-API-Key token from HTTP request headers."""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip()
    return request.headers.get("x-api-key", "").strip()


async def verify_http_auth(request: Request) -> AuthClaims:
    """Centralized FastAPI dependency verifying HTTP authentication."""
    existing = getattr(request.state, "auth_claims", None)
    if isinstance(existing, AuthClaims):
        return existing

    token = _extract_http_token(request)
    claims = _authenticate_token(token)
    if claims is None:
        if _is_auth_required():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        claims = AuthClaims(subject="dev_local", role="operator")

    request.state.auth_claims = claims
    return claims


def require_role(*allowed_roles: str):
    """FastAPI dependency factory enforcing RBAC role authorization."""
    allowed = set(allowed_roles)

    async def _dependency(claims: AuthClaims = Depends(verify_http_auth)) -> AuthClaims:
        if allowed and claims.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{claims.role}' is not authorized for this resource",
            )
        return claims

    return _dependency


def _redact_json_value(value: Any, anonymizer: Any) -> Any:
    """Recursively redact PII strings in JSON structures while skipping binary media keys."""
    if isinstance(value, str):
        redacted, _ = anonymizer.anonymize(value, entity_types=_PII_ENTITY_TYPES)
        return redacted
    if isinstance(value, list):
        return [_redact_json_value(item, anonymizer) for item in value]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if k in _SKIP_ANONYMIZE_KEYS:
                out[k] = v
            else:
                out[k] = _redact_json_value(v, anonymizer)
        return out
    return value


def _anonymize_for_cloud(text: str, active_provider: Any) -> tuple[str, bool]:
    """Anonymize outbound chat prompt before sending to a non-local cloud provider."""
    cfg = get_settings()
    if not cfg.security.auto_anonymize or not text:
        return text, False
    protocol = getattr(getattr(active_provider, "protocol", None), "value", None)
    if active_provider is None or protocol == "ollama":
        return text, False
    anonymized, meta = get_anonymizer().anonymize(text, entity_types=_PII_ENTITY_TYPES)
    return anonymized, bool(meta.get("replacements_made", 0))


SlidingWindowRateLimiter = AtomicRateLimiter
_rate_limiter = AtomicRateLimiter()


# =============================================================================
# MIDDLEWARE
# =============================================================================

async def auth_middleware(request: Request, call_next):
    """Centralized default-deny HTTP authentication middleware."""
    if request.method == "OPTIONS" or request.url.path in PUBLIC_HTTP_PATHS:
        return await call_next(request)

    token = _extract_http_token(request)
    claims = _authenticate_token(token)
    if claims is None:
        client_ip = request.client.host if request.client else "unknown"
        if token:
            get_security_governance().record_auth_failure(client_ip, "invalid_http_token")
        if _is_auth_required():
            if not token:
                get_security_governance().record_auth_failure(client_ip, "missing_http_token")
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"error": "Authentication required"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        claims = AuthClaims(subject="dev_local", role="operator")

    request.state.auth_claims = claims
    return await call_next(request)


async def rate_limit_middleware(request: Request, call_next):
    """Sliding-window HTTP rate limiting middleware."""
    if request.method == "OPTIONS" or request.url.path == "/health/live":
        return await call_next(request)

    cfg = get_settings()
    limit = max(1, int(cfg.network.rate_limit))
    window = max(1, int(cfg.network.rate_limit_window))
    client_ip = request.client.host if request.client else "unknown"

    identity = None
    existing_claims = getattr(request.state, "auth_claims", None)
    if isinstance(existing_claims, AuthClaims):
        identity = existing_claims.subject

    allowed, remaining, retry_after, backend = await _rate_limiter.check(
        client_ip=client_ip,
        path=request.url.path,
        limit=limit,
        window_seconds=window,
        identity=identity,
    )
    if not allowed:
        get_security_governance().record_security_event(
            event_type="rate_limit_exceeded",
            severity="medium",
            message=f"Rate limit exceeded on {request.url.path} from {client_ip}",
            recommendation="Inspect automated client loops or tune rate-limit policies.",
        )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"error": "Rate limit exceeded", "retry_after": retry_after},
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Backend": backend,
            },
        )

    response = await call_next(request)
    response.headers["X-RateLimit-Limit"] = str(limit)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    response.headers["X-RateLimit-Backend"] = backend
    return response


async def metrics_middleware(request: Request, call_next):
    """Prometheus metrics middleware."""
    start_time = time.time()
    response = await call_next(request)
    duration = time.time() - start_time

    HTTP_REQUESTS_TOTAL.labels(
        method=request.method,
        endpoint=request.url.path,
        status=response.status_code,
    ).inc()
    HTTP_REQUEST_DURATION.labels(
        method=request.method,
        endpoint=request.url.path,
    ).observe(duration)

    return response


async def anonymization_middleware(request: Request, call_next):
    """Zero-knowledge data anonymization middleware for outgoing JSON responses."""
    response = await call_next(request)
    cfg = get_settings()

    if not cfg.security.auto_anonymize:
        return response
    if request.url.path in _SKIP_ANONYMIZE_PATHS:
        return response

    content_type = (response.headers.get("content-type") or response.media_type or "").lower()
    if "application/json" not in content_type or "content-encoding" in response.headers:
        return response
    if not hasattr(response, "body_iterator"):
        return response

    chunks: list[bytes] = []
    total_bytes = 0
    exceeded = False
    async for chunk in response.body_iterator:
        chunk_bytes = chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")
        chunks.append(chunk_bytes)
        total_bytes += len(chunk_bytes)
        if total_bytes > _MAX_ANONYMIZE_BODY_BYTES:
            exceeded = True
            break

    headers = {
        k: v for k, v in response.headers.items()
        if k.lower() != "content-length"
    }

    if exceeded:
        async def _passthrough_stream():
            for buffered in chunks:
                yield buffered
            async for rest in response.body_iterator:
                yield rest

        return StreamingResponse(
            _passthrough_stream(),
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )

    raw_body = b"".join(chunks)
    if not raw_body:
        return Response(
            content=raw_body,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )

    try:
        parsed = json.loads(raw_body.decode("utf-8"))
        anonymizer = get_anonymizer()
        redacted = _redact_json_value(parsed, anonymizer)
        encoded = json.dumps(redacted, ensure_ascii=False).encode("utf-8")
        return Response(
            content=encoded,
            status_code=response.status_code,
            headers=headers,
            media_type="application/json",
        )
    except Exception:
        return Response(
            content=raw_body,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )


async def security_headers_middleware(request: Request, call_next):
    """Security headers middleware."""
    response = await call_next(request)

    # Security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"

    # CSP for production
    if not get_settings().debug:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "font-src 'self' data:; "
            "connect-src 'self' ws: wss:; "
            "frame-ancestors 'none';"
        )

    return response


async def audit_log_middleware(request: Request, call_next):
    """Audit logging middleware."""
    start_time = time.time()
    request_id = request.headers.get("X-Request-ID", "")

    logger.info(
        "Request started",
        extra={
            "method": request.method,
            "path": request.url.path,
            "request_id": request_id,
            "client": request.client.host if request.client else "unknown",
        }
    )

    response = await call_next(request)

    duration = time.time() - start_time
    logger.info(
        "Request completed",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": round(duration * 1000, 2),
            "request_id": request_id,
        }
    )

    return response


# =============================================================================
# WEBSOCKET MANAGER
# =============================================================================

class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, WebSocket] = {}
        self.connection_metadata: dict[str, dict] = {}
        self.rooms: dict[str, set[str]] = {}
        self._lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        client_id: str,
        metadata: dict | None = None,
        already_accepted: bool = False,
        subprotocol: str | None = None,
    ) -> None:
        if not already_accepted:
            await websocket.accept(subprotocol=subprotocol)
        async with self._lock:
            self.active_connections[client_id] = websocket
            self.connection_metadata[client_id] = metadata or {}

    async def disconnect(
        self,
        client_id: str,
        code: int = 1000,
        reason: str = "Normal closure",
        websocket: WebSocket | None = None,
    ) -> None:
        async with self._lock:
            existing = self.active_connections.get(client_id)
            if websocket is not None and existing is not None and existing is not websocket:
                return
            if client_id in self.active_connections:
                del self.active_connections[client_id]
            if client_id in self.connection_metadata:
                del self.connection_metadata[client_id]
            for room in self.rooms.values():
                room.discard(client_id)

    async def send_personal_message(self, client_id: str, message: dict) -> bool:
        websocket = None
        async with self._lock:
            websocket = self.active_connections.get(client_id)
        if websocket:
            try:
                await websocket.send_json(message)
                return True
            except Exception as e:
                logger.error(f"Failed to send personal message to {client_id}: {e}")
                await self.disconnect(client_id, code=1011, reason=f"Send failed: {e}")
        return False

    async def send_to_user(self, user_id: str, message: dict) -> int:
        """Deliver a message strictly to connections authenticated as user_id (no cross-user leak)."""
        sent = 0
        async with self._lock:
            targets = [
                (cid, self.active_connections.get(cid))
                for cid, meta in self.connection_metadata.items()
                if meta.get("user") == user_id or (user_id == "dev_local" and meta.get("user") == "dev_local")
            ]

        failed_clients: list[str] = []
        for client_id, websocket in targets:
            if websocket:
                try:
                    await websocket.send_json(message)
                    sent += 1
                except Exception:
                    failed_clients.append(client_id)

        for client_id in failed_clients:
            await self.disconnect(client_id, code=1011, reason="User targeted send failed")
        return sent

    async def send_to_roles(self, roles: set[str], message: dict) -> int:
        """Deliver a message strictly to connections holding one of the allowed RBAC roles."""
        sent = 0
        async with self._lock:
            targets = [
                (cid, self.active_connections.get(cid))
                for cid, meta in self.connection_metadata.items()
                if meta.get("role") in roles
            ]
        for client_id, websocket in targets:
            if websocket:
                try:
                    await websocket.send_json(message)
                    sent += 1
                except Exception:
                    pass
        return sent

    async def broadcast(self, message: dict, room: str | None = None, exclude: str | None = None) -> int:
        sent = 0
        async with self._lock:
            if room:
                targets = self.rooms.get(room, set())
            else:
                targets = set(self.active_connections.keys())

            if exclude:
                targets.discard(exclude)

            snapshot = [
                (client_id, self.active_connections.get(client_id))
                for client_id in list(targets)
            ]

        failed_clients: list[str] = []
        for client_id, websocket in snapshot:
            if websocket:
                try:
                    await websocket.send_json(message)
                    sent += 1
                except Exception:
                    failed_clients.append(client_id)

        for client_id in failed_clients:
            await self.disconnect(client_id, code=1011, reason="Broadcast failed")

        return sent

    async def join_room(self, client_id: str, room: str) -> None:
        async with self._lock:
            if room not in self.rooms:
                self.rooms[room] = set()
            self.rooms[room].add(client_id)

    async def leave_room(self, client_id: str, room: str) -> None:
        async with self._lock:
            if room in self.rooms:
                self.rooms[room].discard(client_id)

    def get_connection_count(self) -> int:
        return len(self.active_connections)

    def get_room_members(self, room: str) -> list[str]:
        return list(self.rooms.get(room, set()))


_WS_ROLE_REQUIREMENTS: dict[str, set[str]] = {
    "ping": {"viewer", "user", "operator", "admin"},
    "get_state": {"viewer", "user", "operator", "admin"},
    "subscribe": {"viewer", "user", "operator", "admin"},
    "unsubscribe": {"viewer", "user", "operator", "admin"},
    "chat": {"user", "operator", "admin"},
    "voice_input": {"user", "operator", "admin"},
    "vision_frame": {"user", "operator", "admin"},
    "agent_command": {"operator", "admin"},
    "approval_response": {"operator", "admin"},
}


class _WSMessageEnvelope(BaseModel):
    """Strict inbound schema preventing malformed WebSocket frames or injection payloads."""

    type: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    payload: dict[str, Any] = Field(default_factory=dict)
    request_id: Optional[str] = Field(default=None, max_length=128)
    requestId: Optional[str] = Field(default=None, max_length=128)


class WebSocketManager:
    def __init__(self):
        self.connection_manager = ConnectionManager()
        self.message_handlers: dict[str, callable] = {}
        self._register_default_handlers()

    def _register_default_handlers(self) -> None:
        self.message_handlers.update({
            "ping": self._handle_ping,
            "get_state": self._handle_get_state,
            "chat": self._handle_chat,
            "subscribe": self._handle_subscribe,
            "unsubscribe": self._handle_unsubscribe,
            "agent_command": self._handle_agent_command,
            "voice_input": self._handle_voice_input,
            "vision_frame": self._handle_vision_frame,
            "approval_response": self._handle_approval_response,
        })

    def register_handler(self, message_type: str, handler: callable) -> None:
        self.message_handlers[message_type] = handler

    def _check_ws_permission(self, client_id: str, allowed_roles: set[str]) -> Optional[str]:
        """Return an error reason if client is unauthenticated or lacks an allowed role."""
        meta = self.connection_manager.connection_metadata.get(client_id, {})
        if not meta.get("authenticated"):
            return "Authentication required"
        role = str(meta.get("role") or "")
        if role not in allowed_roles:
            return f"Role '{role}' is not authorized for this operation"
        return None

    async def handle_connection(
        self,
        websocket: WebSocket,
        client_id: str,
        metadata: dict | None = None,
        already_accepted: bool = False,
        subprotocol: str | None = None,
    ) -> None:
        await self.connection_manager.connect(
            websocket,
            client_id,
            metadata=metadata,
            already_accepted=already_accepted,
            subprotocol=subprotocol,
        )
        await self.connection_manager.join_room(client_id, "hud")

        active_tasks: set[asyncio.Task[Any]] = set()
        try:
            while True:
                data = await websocket.receive_json()
                task = asyncio.create_task(self._route_message(client_id, data))
                active_tasks.add(task)
                task.add_done_callback(active_tasks.discard)
        except WebSocketDisconnect as e:
            await self.connection_manager.disconnect(client_id, code=e.code, reason=e.reason, websocket=websocket)
        except Exception as e:
            logger.error(f"WebSocket error: {e}")
            await self.connection_manager.disconnect(client_id, code=1011, reason=str(e), websocket=websocket)
        finally:
            for task in list(active_tasks):
                if not task.done():
                    task.cancel()

    async def _route_message(self, client_id: str, message: Any) -> None:
        raw_req_id = message.get("request_id") or message.get("requestId") if isinstance(message, dict) else None
        try:
            envelope = _WSMessageEnvelope.model_validate(message)
        except (ValidationError, Exception) as exc:
            await self.connection_manager.send_personal_message(client_id, {
                "type": "error",
                "request_id": raw_req_id,
                "requestId": raw_req_id,
                "payload": {"message": f"Invalid WebSocket message schema: {exc}", "code": "INVALID_SCHEMA"},
            })
            return

        message_type = envelope.type
        payload = envelope.payload
        request_id = envelope.request_id or envelope.requestId

        WS_MESSAGES.labels(direction="inbound", type=str(message_type)).inc()

        allowed_roles = _WS_ROLE_REQUIREMENTS.get(str(message_type), {"user", "operator", "admin"})
        if (perm_err := self._check_ws_permission(client_id, allowed_roles)) is not None:
            code = "AUTH_REQUIRED" if perm_err == "Authentication required" else "FORBIDDEN"
            await self.connection_manager.send_personal_message(client_id, {
                "type": "error",
                "request_id": request_id,
                "requestId": request_id,
                "payload": {"message": perm_err, "code": code},
            })
            return

        handler = self.message_handlers.get(message_type)
        if handler:
            try:
                response = await handler(client_id, payload)
                if response is not None and request_id:
                    await self.connection_manager.send_personal_message(client_id, {
                        "type": "response",
                        "request_id": request_id,
                        "requestId": request_id,
                        "payload": response,
                    })
            except Exception as e:
                logger.error(f"Handler error for {message_type}: {e}")
                if request_id:
                    await self.connection_manager.send_personal_message(client_id, {
                        "type": "error",
                        "request_id": request_id,
                        "requestId": request_id,
                        "payload": {"message": str(e), "code": "HANDLER_ERROR"},
                    })
        else:
            logger.warning(f"Unknown message type: {message_type}")
            if request_id:
                await self.connection_manager.send_personal_message(client_id, {
                    "type": "error",
                    "request_id": request_id,
                    "requestId": request_id,
                    "payload": {"message": f"Unknown message type: {message_type}", "code": "UNKNOWN_TYPE"},
                })

    async def _handle_ping(self, client_id: str, payload: dict) -> dict:
        return {"pong": True, "timestamp": time.time()}

    async def _handle_get_state(self, client_id: str, payload: dict) -> dict:
        agents_state = {}
        if app_state.orchestrator:
            for name, agent in app_state.orchestrator.registry.agents.items():
                agents_state[name] = {
                    "name": name,
                    "status": agent.state.value,
                    "lastUpdate": time.time(),
                }
            agents_state["orchestrator"] = {
                "name": "orchestrator",
                "status": app_state.orchestrator.state.value,
                "lastUpdate": time.time(),
            }
        return {
            "connected": True,
            "uptime": round(app_state.uptime, 2),
            "agents": agents_state,
        }

    async def _handle_chat(self, client_id: str, payload: dict) -> dict:
        if not app_state.orchestrator:
            return {"error": "Orchestrator not initialized"}

        message_text = payload.get("message", "")
        raw_ctx = payload.get("context", {})
        context = dict(raw_ctx) if isinstance(raw_ctx, dict) else {}
        meta = self.connection_manager.connection_metadata.get(client_id, {})
        caller_user = str(meta.get("user") or "dev_local")
        context["user_id"] = caller_user
        context["session_id"] = client_id
        stream = bool(payload.get("stream", False))
        message_id = payload.get("message_id") or str(time.time())

        if not message_text:
            return {"error": "Message is required"}

        started = time.perf_counter()
        try:
            # Check instant voice/chat evolution & UI mutation shortcuts first
            from core.voice_command_router import get_voice_command_router
            from tools.tool_registry import ApprovalRequiredError
            try:
                shortcut_res = await get_voice_command_router().process_command(
                    message_text,
                    user_id=caller_user,
                    session_id=client_id,
                    approval_token=payload.get("approval_token"),
                )
            except ApprovalRequiredError as app_err:
                if app_err.approval_request:
                    await self.connection_manager.send_to_user(
                        caller_user,
                        {"type": "approval_request", "payload": app_err.approval_request},
                    )
                msg_text = f"Approval required: {app_err}"
                await self.connection_manager.send_personal_message(client_id, {
                    "type": "chat_response",
                    "payload": {"message_id": message_id, "content": msg_text, "approval_required": True},
                })
                return {"status": "approval_required", "message_id": message_id, "response": msg_text}

            if shortcut_res.get("handled"):
                ui_data = (shortcut_res.get("data") or {}).get("ui_state")
                if isinstance(ui_data, dict):
                    await self.connection_manager.send_to_user(
                        caller_user,
                        {"type": "ui_mutated", "payload": ui_data},
                    )
                reply_text = str(shortcut_res.get("reply") or "Completed.")
                await self.connection_manager.send_personal_message(client_id, {
                    "type": "chat_response",
                    "payload": {
                        "message_id": message_id,
                        "content": reply_text,
                        "raw": shortcut_res,
                    },
                })
                return {"status": "ok", "message_id": message_id, "response": reply_text, "raw": shortcut_res}

            from core.skills_and_traces import get_efficiency_tracker, get_skill_registry
            from core.inference_providers import get_inference_manager
            mgr = get_inference_manager()
            active_prov = mgr.get_active_provider()
            prov_id = active_prov.id if active_prov else mgr.active_provider_id
            model_id = active_prov.default_model if active_prov else "default"
            outbound_text, pii_anonymized = _anonymize_for_cloud(message_text, active_prov)
            if pii_anonymized:
                context["pii_anonymized"] = True
            matched_skill = get_skill_registry().match_skill(outbound_text)
            if matched_skill and "skill_instructions" not in context:
                context["skill_instructions"] = matched_skill["instructions"]

            if stream:
                full_text = ""
                async for chunk in app_state.orchestrator.chat_stream(outbound_text, context):
                    full_text += chunk
                    await self.connection_manager.send_personal_message(client_id, {
                        "type": "chat_chunk",
                        "payload": {
                            "message_id": message_id,
                            "chunk": chunk,
                            "content": chunk,
                            "done": False,
                        },
                    })
                await self.connection_manager.send_personal_message(client_id, {
                    "type": "chat_complete",
                    "payload": {
                        "message_id": message_id,
                        "content": full_text,
                        "response": full_text,
                        "done": True,
                    },
                })
                get_efficiency_tracker().record(
                    kind="ws_chat_stream",
                    prompt=message_text,
                    response=full_text,
                    provider=prov_id,
                    model=model_id,
                    latency_ms=(time.perf_counter() - started) * 1000.0,
                    success=True,
                    skill_used=matched_skill["id"] if matched_skill else None,
                )
                return {"status": "streamed", "message_id": message_id, "response": full_text}

            result = await app_state.orchestrator.chat(outbound_text, context, stream=False)
            content = result.get("response") if isinstance(result, dict) and "response" in result else result
            if not isinstance(content, str):
                import json as _json
                content = _json.dumps(content, default=str)

            get_efficiency_tracker().record(
                kind="ws_chat",
                prompt=message_text,
                response=content,
                provider=prov_id,
                model=model_id,
                latency_ms=(time.perf_counter() - started) * 1000.0,
                success=True,
                skill_used=matched_skill["id"] if matched_skill else None,
            )

            await self.connection_manager.send_personal_message(client_id, {
                "type": "chat_response",
                "payload": {
                    "message_id": message_id,
                    "content": content,
                    "raw": result,
                },
            })
            return {"status": "ok", "message_id": message_id, "response": content, "raw": result}
        except Exception as exc:
            try:
                from core.skills_and_traces import get_efficiency_tracker
                get_efficiency_tracker().record(
                    kind="ws_chat",
                    prompt=message_text,
                    latency_ms=(time.perf_counter() - started) * 1000.0,
                    success=False,
                    error=str(exc),
                )
            except Exception:
                pass
            err_msg = f"Chat error: {exc}"
            logger.error(err_msg)
            return {"error": str(exc), "message_id": message_id}

    async def _handle_approval_response(self, client_id: str, payload: dict) -> dict:
        if (perm_err := self._check_ws_permission(client_id, {"operator", "admin"})) is not None:
            return {"error": perm_err, "code": "FORBIDDEN"}

        approval_id = str(payload.get("approval_id") or "").strip()
        raw_approved = payload.get("approved")
        if type(raw_approved) is not bool:
            return {
                "error": "Approval 'approved' field must be a strict boolean (true or false)",
                "code": "INVALID_APPROVAL_BOOLEAN",
                "approval_id": approval_id,
            }
        grant_mode = str(payload.get("grant_mode") or "once").strip().lower()
        if grant_mode not in ("once", "session", "scope"):
            return {"error": "Invalid grant_mode", "code": "INVALID_GRANT_MODE", "approval_id": approval_id}

        meta = self.connection_manager.connection_metadata.get(client_id, {})
        caller_user = str(meta.get("user") or "dev_local")

        gov = get_security_governance()
        gov_ok, gov_status = gov.resolve_approval(
            approval_id,
            raw_approved,
            user_id=caller_user,
            grant_mode=grant_mode,
        )
        orch_ok = False
        if app_state.orchestrator and gov_ok:
            try:
                orch_ok = app_state.orchestrator.approve_task(
                    approval_id,
                    raw_approved,
                    user_id=caller_user,
                    grant_mode=grant_mode,
                )
            except ValueError:
                orch_ok = False
        if not gov_ok:
            return {
                "resolved": False,
                "error": gov_status,
                "approval_id": approval_id,
            }

        minted_token = gov.get_approval_token(approval_id, user_id=caller_user) if raw_approved else None
        return {
            "resolved": True,
            "status": gov_status,
            "approval_id": approval_id,
            "approved": raw_approved,
            "grant_mode": grant_mode,
            "approval_token": minted_token,
        }

    async def _handle_subscribe(self, client_id: str, payload: dict) -> dict:
        room = str(payload.get("room") or "").strip()
        if not room:
            return {"error": "No room specified"}
        privileged_rooms = {"hud", "vision", "screen", "security", "alerts", "metrics"}
        if room.lower() in privileged_rooms:
            if (perm_err := self._check_ws_permission(client_id, {"operator", "admin"})) is not None:
                return {"error": perm_err, "code": "FORBIDDEN"}
        await self.connection_manager.join_room(client_id, room)
        return {"subscribed": room}

    async def _handle_unsubscribe(self, client_id: str, payload: dict) -> dict:
        room = payload.get("room")
        if room:
            await self.connection_manager.leave_room(client_id, room)
            return {"unsubscribed": room}
        return {"error": "No room specified"}

    async def _handle_agent_command(self, client_id: str, payload: dict) -> dict:
        if (perm_err := self._check_ws_permission(client_id, {"operator", "admin"})) is not None:
            return {"error": perm_err, "code": "FORBIDDEN"}
        if app_state.orchestrator:
            if "command" in payload:
                return await app_state.orchestrator.handle_command(client_id, payload)
            task = payload.get("task", "")
            agent = payload.get("agent")
            context = payload.get("context", {})
            return await app_state.orchestrator.handle_command(
                client_id,
                {"command": "execute", "args": {"task": task, "agent": agent, "context": context}},
            )
        return {"error": "Orchestrator not initialized"}

    async def _handle_voice_input(self, client_id: str, payload: dict) -> dict:
        if app_state.voice_engine:
            return await app_state.voice_engine.process_audio(payload)
        return {"error": "Voice engine not initialized"}

    async def _handle_vision_frame(self, client_id: str, payload: dict) -> dict:
        result = await _analyze_vision_payload(payload)
        await self.connection_manager.broadcast({
            "type": "vision_result",
            "payload": result,
        }, room="vision")
        return result

    async def broadcast_agent_status(self, agent: str, status: str, data: dict | None = None) -> None:
        await self.connection_manager.broadcast({
            "type": "agent_status",
            "payload": {"agent": agent, "status": status, "data": data or {}, "timestamp": time.time()},
        }, room="hud")

    async def broadcast_system_metrics(self, metrics: dict) -> None:
        await self.connection_manager.broadcast({
            "type": "system_metrics",
            "payload": metrics,
        }, room="hud")

    async def broadcast_notification(self, notification: dict) -> None:
        await self.connection_manager.broadcast({
            "type": "notification",
            "payload": notification,
        })


# =============================================================================
# LIFESPAN
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 JARVIS OMEGA starting up...")

    try:
        await startup()
        yield
    finally:
        logger.info("🛑 JARVIS OMEGA shutting down...")
        await shutdown()


async def startup() -> None:
    """Initialize all subsystems."""
    try:
        # Initialize WebSocket manager
        app_state.websocket_manager = WebSocketManager()
        logger.info("✅ WebSocket manager initialized")

        # Wire SecurityGovernanceEngine live approval & security-alert notifiers to WebSocket
        gov = get_security_governance()

        async def _ws_approval_notifier(rec_payload: dict[str, Any]) -> None:
            if not app_state.websocket_manager:
                return
            target_user = str(rec_payload.get("user_id") or "dev_local")
            msg = {"type": "approval_request", "payload": rec_payload}
            delivered = await app_state.websocket_manager.connection_manager.send_to_user(target_user, msg)
            if delivered == 0 and target_user == "dev_local":
                await app_state.websocket_manager.connection_manager.send_to_roles({"operator", "admin"}, msg)

        async def _ws_alert_notifier(alert_entry: dict[str, Any]) -> None:
            if not app_state.websocket_manager:
                return
            await app_state.websocket_manager.connection_manager.send_to_roles(
                {"operator", "admin"},
                {"type": "security_alert", "payload": alert_entry},
            )

        gov.register_approval_notifier(_ws_approval_notifier)
        gov.register_alert_notifier(_ws_alert_notifier)

        # Initialize event bus
        from core.event_bus import EventBus
        app_state.event_bus = EventBus()
        await app_state.event_bus.start()
        logger.info("✅ Event bus started")

        # Initialize optional shared Redis client for atomic rate limiting across workers
        redis_url = str(getattr(get_settings(), "redis_url", "") or "").strip()
        if redis_url:
            try:
                import redis.asyncio as aioredis
                redis_client = aioredis.from_url(redis_url, encoding="utf-8", decode_responses=True, socket_connect_timeout=1.5)
                await asyncio.wait_for(redis_client.ping(), timeout=1.5)
                app_state.redis_client = redis_client
                _rate_limiter.attach_redis(redis_client)
                logger.info("✅ Atomic rate limiter attached to Redis")
            except Exception as re_err:
                logger.debug(f"Redis unavailable at startup; using atomic in-memory rate limiter: {re_err}")

        # Initialize state manager
        from core.state_manager import StateManager
        state_manager = StateManager()
        await state_manager.initialize()
        app_state.state_manager = state_manager
        if app_state.redis_client is None and getattr(state_manager, "_redis", None) is not None:
            _rate_limiter.attach_redis(state_manager._redis)
            logger.info("✅ Atomic rate limiter attached to StateManager Redis")
        logger.info("✅ State manager initialized")

        # Initialize task queue
        from core.task_queue import TaskQueue
        app_state.task_queue = TaskQueue()
        await app_state.task_queue.start()
        logger.info("✅ Task queue started")

        # Initialize memory manager
        from memory.memory_manager import MemoryManager
        app_state.memory_manager = MemoryManager()
        await app_state.memory_manager.initialize()
        logger.info("✅ Memory manager initialized")

        # Initialize tool registry, LLM client, circuit breakers & inference manager
        from tools.tool_registry import get_tool_registry
        from core.llm_client import get_llm_client
        from core.circuit_breaker import (
            get_ollama_circuit_breaker,
            get_database_circuit_breaker,
            get_redis_circuit_breaker,
            get_neo4j_circuit_breaker,
            get_chromadb_circuit_breaker,
        )

        app_state.tool_registry = get_tool_registry(register_builtin=True)
        app_state.llm_client = get_llm_client()
        app_state.circuit_breakers = {
            "ollama": get_ollama_circuit_breaker(),
            "database": get_database_circuit_breaker(),
            "redis": get_redis_circuit_breaker(),
            "neo4j": get_neo4j_circuit_breaker(),
            "chromadb": get_chromadb_circuit_breaker(),
        }
        try:
            from core.inference_providers import get_inference_manager
            get_inference_manager()
        except Exception as ie:
            logger.warning(f"Inference manager init deferred: {ie}")
        logger.info("✅ Tool registry, LLM client & circuit breakers initialized")

        # Initialize orchestrator (multi-agent brain)
        from agents.orchestrator import Orchestrator
        from agents import (
            ExecutorAgent,
            ResearcherAgent,
            CreativeAgent,
            GuardianAgent,
            PlannerAgent,
            ToolsmithAgent,
            build_specialist_roster,
        )

        app_state.orchestrator = Orchestrator(
            event_bus=app_state.event_bus,
            memory_manager=app_state.memory_manager,
            task_queue=app_state.task_queue,
            websocket_manager=app_state.websocket_manager,
            llm_client=app_state.llm_client,
        )
        app_state.orchestrator.tool_registry = app_state.tool_registry
        await app_state.orchestrator.initialize()

        # Instantiate and register all legacy full agents
        specialist_classes = [
            ExecutorAgent,
            ResearcherAgent,
            CreativeAgent,
            GuardianAgent,
            PlannerAgent,
            ToolsmithAgent,
        ]
        for agent_cls in specialist_classes:
            agent = agent_cls(
                event_bus=app_state.event_bus,
                memory_manager=app_state.memory_manager,
                tool_registry=app_state.tool_registry,
                llm_client=app_state.llm_client,
            )
            await agent.initialize()
            app_state.orchestrator.register_agent(agent)

        # Instantiate and register all additional canonical specialist roles
        specialist_roster = build_specialist_roster(
            event_bus=app_state.event_bus,
            memory_manager=app_state.memory_manager,
            tool_registry=app_state.tool_registry,
            llm_client=app_state.llm_client,
        )
        for role, specialist in specialist_roster.items():
            if role == "orchestrator":
                continue
            if app_state.orchestrator.registry.get_agent(role) is None:
                specialist.config.name = role
                await specialist.initialize()
                app_state.orchestrator.register_agent(specialist)

        logger.info(
            f"✅ Orchestrator initialized with {len(app_state.orchestrator.registry.agents)} specialist agents"
        )

        # Initialize voice engine
        if get_settings().stt_enabled:
            try:
                from senses.voice_engine import VoiceEngine
                app_state.voice_engine = VoiceEngine(
                    websocket_manager=app_state.websocket_manager,
                    event_bus=app_state.event_bus,
                )
                await app_state.voice_engine.start()
                logger.info("✅ Voice engine started")
            except Exception as ve:
                logger.warning(f"Voice engine startup skipped: {ve}")

        # Initialize vision engine
        if get_settings().vision_enabled:
            try:
                from senses.vision_engine import VisionEngine
                app_state.vision_engine = VisionEngine(
                    websocket_manager=app_state.websocket_manager,
                    event_bus=app_state.event_bus,
                )
                await app_state.vision_engine.start()
                logger.info("✅ Vision engine started")
            except Exception as vie:
                logger.warning(f"Vision engine startup skipped: {vie}")

        # Start background monitoring
        task = asyncio.create_task(proactive_monitor())
        app_state.background_tasks.add(task)
        task.add_done_callback(app_state.background_tasks.discard)
        logger.info("✅ Proactive monitor started")

        # Start scheduled routines engine
        from core.scheduler import get_scheduler
        app_state.scheduler = get_scheduler()
        app_state.scheduler.attach(
            orchestrator=app_state.orchestrator,
            metrics_collector=lambda: _collect_system_metrics(0.1),
            notifier=app_state.websocket_manager.broadcast_notification if app_state.websocket_manager else None,
        )
        await app_state.scheduler.start()
        logger.info("✅ Agent scheduler started")

        # Start adaptive RAM/CPU/GPU resource scheduler
        from core.resource_scheduler import get_resource_scheduler
        app_state.resource_scheduler = get_resource_scheduler()
        await app_state.resource_scheduler.start()
        logger.info("✅ Adaptive resource scheduler started")

        logger.info("🎉 JARVIS OMEGA startup complete!")

    except Exception as e:
        logger.exception("Startup failed")
        raise


async def shutdown() -> None:
    """Graceful shutdown of all subsystems."""
    app_state.shutdown_event.set()

    # Cancel background tasks
    for task in app_state.background_tasks:
        task.cancel()
    if app_state.background_tasks:
        await asyncio.gather(*app_state.background_tasks, return_exceptions=True)

    # Shutdown components in reverse order
    if app_state.resource_scheduler:
        await app_state.resource_scheduler.stop()
        logger.info("✅ Adaptive resource scheduler stopped")

    if app_state.scheduler:
        await app_state.scheduler.stop()
        logger.info("✅ Agent scheduler stopped")

    if app_state.vision_engine:
        await app_state.vision_engine.stop()
        logger.info("✅ Vision engine stopped")

    if app_state.voice_engine:
        await app_state.voice_engine.stop()
        logger.info("✅ Voice engine stopped")

    if app_state.orchestrator:
        await app_state.orchestrator.shutdown()
        logger.info("✅ Orchestrator stopped")

    if app_state.task_queue:
        await app_state.task_queue.stop()
        logger.info("✅ Task queue stopped")

    if app_state.memory_manager:
        await app_state.memory_manager.shutdown()
        logger.info("✅ Memory manager stopped")

    if app_state.event_bus:
        await app_state.event_bus.stop()
        logger.info("✅ Event bus stopped")

    if getattr(app_state, "redis_client", None) is not None:
        with contextlib.suppress(Exception):
            await app_state.redis_client.aclose()
        app_state.redis_client = None
        _rate_limiter.attach_redis(None)

    logger.info("👋 JARVIS OMEGA shutdown complete")


def _collect_system_metrics(interval: float = 0.2) -> dict[str, Any]:
    """Collect real OS CPU, memory, disk, network, battery, and process telemetry via psutil."""
    import psutil

    cpu_percent = float(psutil.cpu_percent(interval=interval))
    try:
        cpu_per_core = [float(c) for c in psutil.cpu_percent(interval=None, percpu=True)]
    except Exception:
        cpu_per_core = []
    try:
        freq = psutil.cpu_freq()
        cpu_freq_mhz = round(float(freq.current), 1) if freq and freq.current else 0.0
    except Exception:
        cpu_freq_mhz = 0.0

    vm = psutil.virtual_memory()
    try:
        swap_percent = float(psutil.swap_memory().percent)
    except Exception:
        swap_percent = 0.0

    disk_root = os.path.abspath(os.sep)
    du = psutil.disk_usage(disk_root)

    try:
        net = psutil.net_io_counters()
        net_sent = int(net.bytes_sent)
        net_recv = int(net.bytes_recv)
        net_pkts_sent = int(net.packets_sent)
        net_pkts_recv = int(net.packets_recv)
    except Exception:
        net_sent = net_recv = net_pkts_sent = net_pkts_recv = 0

    try:
        batt = psutil.sensors_battery()
        battery_percent = round(float(batt.percent), 1) if batt is not None else None
        battery_plugged = bool(batt.power_plugged) if batt is not None else None
        battery_time_left = (
            int(batt.secsleft)
            if batt is not None and batt.secsleft not in (None, psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN)
            else None
        )
    except Exception:
        battery_percent = None
        battery_plugged = None
        battery_time_left = None

    top_processes: list[dict[str, Any]] = []
    process_count = 0
    try:
        procs = list(psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]))
        process_count = len(procs)
        ranked = sorted(
            (p.info for p in procs if p.info.get("name")),
            key=lambda info: (info.get("cpu_percent") or 0.0) + (info.get("memory_percent") or 0.0),
            reverse=True,
        )[:8]
        for info in ranked:
            top_processes.append({
                "pid": info["pid"],
                "name": info["name"],
                "cpu_percent": round(float(info.get("cpu_percent") or 0.0), 1),
                "memory_percent": round(float(info.get("memory_percent") or 0.0), 1),
            })
    except Exception:
        pass

    return {
        "cpu_percent": round(cpu_percent, 1),
        "cpu_per_core": cpu_per_core,
        "cpu_freq_mhz": cpu_freq_mhz,
        "memory_percent": round(float(vm.percent), 1),
        "memory_total": int(vm.total),
        "memory_used": int(vm.used),
        "memory_available": int(vm.available),
        "swap_percent": round(swap_percent, 1),
        "disk_percent": round(float(du.percent), 1),
        "disk_total": int(du.total),
        "disk_used": int(du.used),
        "disk_free": int(du.free),
        "net_bytes_sent": net_sent,
        "net_bytes_recv": net_recv,
        "net_packets_sent": net_pkts_sent,
        "net_packets_recv": net_pkts_recv,
        "battery_percent": battery_percent,
        "battery_plugged": battery_plugged,
        "battery_time_left": battery_time_left,
        "process_count": process_count,
        "top_processes": top_processes,
        "timestamp": time.time(),
    }


def _data_dir() -> Path:
    data_root = getattr(get_settings(), "data_dir", None) or (Path(__file__).parent / "data")
    p = Path(data_root)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _load_json_list(filename: str) -> list[dict[str, Any]]:
    path = _data_dir() / filename
    if not path.exists():
        return []
    try:
        import json as _json
        data = _json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_json_list(filename: str, items: list[dict[str, Any]]) -> None:
    import json as _json
    path = _data_dir() / filename
    path.write_text(_json.dumps(items, indent=2), encoding="utf-8")


async def _analyze_vision_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Analyze a base64 image frame via VisionEngine if enabled or lightweight image inspector."""
    started = time.perf_counter()
    if app_state.vision_engine:
        normalized = dict(payload)
        if "frame_data" in normalized and "frame" not in normalized:
            normalized["frame"] = normalized["frame_data"]
        return await app_state.vision_engine.process_frame(normalized)

    raw_b64 = payload.get("frame_data") or payload.get("frame") or payload.get("image_base64") or ""
    source = payload.get("source", "webcam")
    width = int(payload.get("width") or 0)
    height = int(payload.get("height") or 0)
    detections: list[dict[str, Any]] = []

    if raw_b64:
        import base64 as _b64
        encoded = raw_b64.split(",", 1)[-1]
        img_bytes = _b64.b64decode(encoded)
        mean_luma = None
        try:
            import io as _io
            from PIL import Image, ImageStat  # type: ignore

            with Image.open(_io.BytesIO(img_bytes)) as img:
                width, height = img.size
                gray = img.convert("L")
                mean_luma = round(float(ImageStat.Stat(gray).mean[0]), 1)
        except Exception:
            pass

        label = f"{source} frame ({width}x{height})" if width and height else f"{source} frame ({len(img_bytes)} B)"
        if mean_luma is not None:
            lighting = "dark" if mean_luma < 50 else ("bright" if mean_luma > 200 else "normal")
            label = f"{label} · luma {mean_luma} ({lighting})"

        detections.append({
            "id": f"det_{int(time.time() * 1000)}",
            "type": "scene",
            "label": label,
            "confidence": 1.0,
            "bbox": [0.05, 0.05, 0.9, 0.9] if width and height else None,
            "timestamp": time.time(),
            "source": source,
            "metadata": {"width": width, "height": height, "bytes": len(img_bytes), "mean_luma": mean_luma},
        })

    return {
        "detections": detections,
        "width": width,
        "height": height,
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "timestamp": time.time(),
    }


async def proactive_monitor() -> None:
    """Background proactive monitoring task."""
    while not app_state.shutdown_event.is_set():
        try:
            metrics = await asyncio.to_thread(_collect_system_metrics, 0.3)

            if app_state.websocket_manager:
                await app_state.websocket_manager.broadcast_system_metrics(metrics)

            await check_anomalies(metrics)

            await asyncio.sleep(3)

        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Proactive monitor error: {e}")
            await asyncio.sleep(5)


async def check_anomalies(metrics: dict) -> None:
    """Check for system anomalies and trigger alerts."""
    thresholds = {
        "battery_percent": 20,
        "cpu_percent": 90,
        "memory_percent": 90,
        "disk_percent": 90,
    }

    alerts = []

    if metrics.get("battery_percent") is not None and metrics["battery_percent"] < 20:
        alerts.append({"type": "battery_low", "value": metrics["battery_percent"], "threshold": 20})

    if metrics["cpu_percent"] > 90:
        alerts.append({"type": "cpu_high", "value": metrics["cpu_percent"], "threshold": 90})

    if metrics["memory_percent"] > 90:
        alerts.append({"type": "memory_high", "value": metrics["memory_percent"], "threshold": 90})

    if metrics["disk_percent"] > 90:
        alerts.append({"type": "disk_high", "value": metrics["disk_percent"], "threshold": 90})

    for alert in alerts:
        if app_state.websocket_manager:
            await app_state.websocket_manager.broadcast_notification({
                "id": f"anomaly_{alert['type']}_{int(time.time())}",
                "level": "warning",
                "title": f"System Alert: {alert['type'].replace('_', ' ').title()}",
                "message": f"{alert['type'].replace('_', ' ').title()} at {alert['value']:.1f}% (threshold: {alert['threshold']}%)",
                "timestamp": time.time(),
                "data": alert,
            })


# =============================================================================
# FASTAPI APPLICATION
# =============================================================================

app = FastAPI(
    title="JARVIS OMEGA",
    description="Advanced Autonomous AI Assistant - 1000x JARVIS",
    version="1.0.0",
    docs_url="/docs" if get_settings().debug else None,
    redoc_url="/redoc" if get_settings().debug else None,
    openapi_url="/openapi.json" if get_settings().debug else None,
    lifespan=lifespan,
)

# Middleware stack (order matters - first registered is innermost, last is outermost)
# Registered so auth_middleware runs BEFORE rate_limit_middleware (claims populated for rate-limit keys).
app.middleware("http")(anonymization_middleware)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.middleware("http")(rate_limit_middleware)
app.middleware("http")(auth_middleware)
app.middleware("http")(metrics_middleware)
app.middleware("http")(security_headers_middleware)
app.middleware("http")(audit_log_middleware)
if not get_settings().debug:
    allowed_hosts = ["jarvis.local", "localhost", "127.0.0.1"]
    if get_settings().environment != "production":
        allowed_hosts.append("testserver")
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=allowed_hosts,
    )
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining"],
)

# =============================================================================
# HEALTH & METRICS ENDPOINTS
# =============================================================================

def _format_component_error(exc: Exception, is_admin: bool) -> str:
    """Sanitize component health failure details to prevent secret leakage."""
    if is_admin:
        return f"unhealthy ({type(exc).__name__})"
    return "unhealthy"


@app.get("/health", tags=["Health"])
async def health_check(claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """Comprehensive health check (authenticated)."""
    is_admin = claims.role == "admin"
    checks = {
        "status": "healthy",
        "version": "1.0.0",
        "environment": get_settings().environment,
        "uptime_seconds": round(app_state.uptime, 2),
        "components": {},
    }

    # Check database
    engine = None
    try:
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy import text
        engine = create_async_engine(get_settings().database_url)
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["components"]["database"] = "healthy"
    except Exception as e:
        checks["components"]["database"] = _format_component_error(e, is_admin)
        checks["status"] = "degraded"
    finally:
        if engine is not None:
            await engine.dispose()

    # Check Redis
    try:
        import redis.asyncio as redis
        r = redis.from_url(get_settings().redis_url)
        await r.ping()
        await r.close()
        checks["components"]["redis"] = "healthy"
    except Exception as e:
        checks["components"]["redis"] = _format_component_error(e, is_admin)
        checks["status"] = "degraded"

    # Check Neo4j
    try:
        from neo4j import AsyncGraphDatabase
        driver = AsyncGraphDatabase.driver(get_settings().neo4j_uri, auth=(get_settings().neo4j_user, get_settings().neo4j_password))
        async with driver.session() as session:
            await session.run("RETURN 1")
        await driver.close()
        checks["components"]["neo4j"] = "healthy"
    except Exception as e:
        checks["components"]["neo4j"] = _format_component_error(e, is_admin)
        checks["status"] = "degraded"

    # Check ChromaDB
    try:
        import chromadb
        client = chromadb.HttpClient(host=get_settings().chromadb_host, port=get_settings().chromadb_port)
        client.heartbeat()
        checks["components"]["chromadb"] = "healthy"
    except Exception as e:
        checks["components"]["chromadb"] = _format_component_error(e, is_admin)
        checks["status"] = "degraded"

    # Check Ollama
    try:
        import httpx
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{get_settings().ollama_host}/api/tags")
            resp.raise_for_status()
        checks["components"]["ollama"] = "healthy"
    except Exception as e:
        checks["components"]["ollama"] = _format_component_error(e, is_admin)
        checks["status"] = "degraded"

    # WebSocket connections
    if app_state.websocket_manager:
        checks["components"]["websocket_connections"] = app_state.websocket_manager.connection_manager.get_connection_count()

    return checks


@app.get("/health/live", tags=["Health"])
async def liveness_check() -> PlainTextResponse:
    """Kubernetes liveness probe."""
    return PlainTextResponse("OK")


@app.get("/health/ready", tags=["Health"])
async def readiness_check(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """Kubernetes readiness probe."""
    ready = (
        app_state.orchestrator is not None and
        app_state.memory_manager is not None and
        app_state.task_queue is not None
    )
    return {"ready": ready, "orchestrator": app_state.orchestrator is not None}


@app.get("/metrics", tags=["Monitoring"])
async def metrics(_claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES))) -> PlainTextResponse:
    """Prometheus metrics endpoint (operator/admin only)."""
    return PlainTextResponse(generate_latest(REGISTRY), media_type="text/plain")


# =============================================================================
# WEBSOCKET ENDPOINT
# =============================================================================

def _extract_ws_token_and_subprotocol(websocket: WebSocket) -> tuple[str, str | None, bool]:
    """Extract WebSocket auth token from Authorization, X-API-Key, Sec-WebSocket-Protocol, or ?token."""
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


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Main WebSocket endpoint for real-time communication with strict authentication."""
    if app_state.websocket_manager is None:
        WS_CONNECTIONS.labels(status="rejected").inc()
        await websocket.close(code=1013, reason="WebSocket manager not initialized")
        return

    cfg = get_settings()
    auth_required = _is_auth_required()
    token, subprotocol, from_query = _extract_ws_token_and_subprotocol(websocket)

    if from_query:
        if cfg.environment.strip().lower() == "production":
            logger.warning("Rejected /ws connection using query-parameter token in production")
            WS_CONNECTIONS.labels(status="rejected").inc()
            await websocket.close(code=1008, reason="Query token authentication is disabled in production")
            return
        logger.warning("Deprecated ?token= query parameter used on /ws; use Authorization header, Sec-WebSocket-Protocol, or auth frame")

    claims: Optional[AuthClaims] = None
    already_accepted = False

    if token:
        claims = _authenticate_token(token)
        if not claims:
            get_security_governance().record_auth_failure(
                websocket.client.host if websocket.client else "unknown",
                "invalid_ws_token",
            )
            WS_CONNECTIONS.labels(status="rejected").inc()
            await websocket.close(code=1008, reason="Authentication required")
            return
    elif auth_required:
        await websocket.accept(subprotocol=subprotocol)
        already_accepted = True
        try:
            raw_frame = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
            frame = json.loads(raw_frame)
        except Exception:
            WS_CONNECTIONS.labels(status="rejected").inc()
            await websocket.send_json({"type": "error", "payload": {"code": "AUTH_REQUIRED", "message": "Authentication frame required"}})
            await websocket.close(code=1008, reason="Authentication required")
            return

        if not isinstance(frame, dict) or frame.get("type") != "auth":
            WS_CONNECTIONS.labels(status="rejected").inc()
            await websocket.send_json({"type": "error", "payload": {"code": "AUTH_REQUIRED", "message": "First frame must have type 'auth'"}})
            await websocket.close(code=1008, reason="Authentication required")
            return

        frame_payload = frame.get("payload") if isinstance(frame.get("payload"), dict) else {}
        frame_token = str(frame.get("token") or frame.get("api_key") or frame_payload.get("token") or "").strip()
        claims = _authenticate_token(frame_token)
        if not claims:
            get_security_governance().record_auth_failure(
                websocket.client.host if websocket.client else "unknown",
                "invalid_ws_auth_frame",
            )
            WS_CONNECTIONS.labels(status="rejected").inc()
            await websocket.send_json({"type": "error", "payload": {"code": "AUTH_INVALID", "message": "Invalid credentials"}})
            await websocket.close(code=1008, reason="Authentication required")
            return

        await websocket.send_json({"type": "auth_ok", "payload": {"subject": claims.subject, "role": claims.role}})
    else:
        claims = AuthClaims(subject="dev_local", role="operator")

    WS_CONNECTIONS.labels(status="accepted").inc()
    # Always generate a unique server-side connection ID (never trust client query params)
    client_id = f"ws_{secrets.token_urlsafe(12)}"
    metadata = {"user": claims.subject, "role": claims.role, "authenticated": True, "client_id": client_id}
    await app_state.websocket_manager.handle_connection(
        websocket,
        client_id,
        metadata=metadata,
        already_accepted=already_accepted,
        subprotocol=subprotocol,
    )


# =============================================================================
# REST API ENDPOINTS
# =============================================================================

@app.get("/api/v1/status", tags=["Status"])
async def get_status(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """Get system status."""
    registered_agents = (
        ["orchestrator", *list(app_state.orchestrator.registry.agents.keys())]
        if app_state.orchestrator
        else []
    )
    return {
        "name": "JARVIS OMEGA",
        "version": "1.0.0",
        "environment": get_settings().environment,
        "uptime_seconds": round(app_state.uptime, 2),
        "features": {
            "voice": app_state.voice_engine is not None,
            "vision": app_state.vision_engine is not None,
            "memory": app_state.memory_manager is not None,
            "proactive": any(not t.done() for t in app_state.background_tasks),
            "tools": app_state.tool_registry is not None,
            "inference": True,
        },
        "agents": registered_agents,
        "websocket_connections": app_state.websocket_manager.connection_manager.get_connection_count() if app_state.websocket_manager else 0,
    }


@app.post("/api/v1/auth/login", tags=["Auth"])
@app.post("/api/v1/auth/token", tags=["Auth"])
async def issue_auth_token(request: Request) -> Any:
    """Issue a JWT token after verifying configured API key or valid admin credential."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "Invalid JSON body"},
        )
    if not isinstance(body, dict):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "JSON object payload required"},
        )

    cfg = get_settings()
    configured_api_key = cfg.api_key or os.getenv("JARVIS_API_KEY", "")
    provided_api_key = str(body.get("api_key") or request.headers.get("x-api-key") or "").strip()

    issuer_claims: Optional[AuthClaims] = None
    if configured_api_key and provided_api_key and hmac.compare_digest(provided_api_key, configured_api_key):
        issuer_claims = AuthClaims(subject="api_key_issuer", role="admin")
    else:
        bearer_token = _extract_http_token(request)
        candidate = _authenticate_token(bearer_token) if bearer_token else None
        if candidate and candidate.role == "admin":
            issuer_claims = candidate

    if issuer_claims is None:
        client_ip = request.client.host if request.client else "unknown"
        get_security_governance().record_auth_failure(client_ip, "invalid_login_credentials")
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"error": "Valid API key or admin credential required"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    requested_role = str(body.get("role", "user")).strip().lower()
    if requested_role not in VALID_ROLES:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": f"Invalid role '{requested_role}'"},
        )
    if ROLE_HIERARCHY[requested_role] > ROLE_HIERARCHY.get(issuer_claims.role, 0):
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": f"Cannot issue role '{requested_role}' exceeding issuer privilege"},
        )

    subject = str(body.get("user_id") or body.get("username") or "jarvis_user").strip()[:128]
    if not subject:
        subject = "jarvis_user"

    try:
        ttl_raw = int(body.get("ttl_seconds", 86400))
    except (TypeError, ValueError):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "ttl_seconds must be an integer"},
        )
    ttl_seconds = max(60, min(ttl_raw, 86400))

    token = get_auth_manager().issue_token(subject=subject, role=requested_role, ttl_seconds=ttl_seconds)
    return {
        "access_token": token,
        "token_type": "bearer",
        "subject": subject,
        "role": requested_role,
        "expires_in": ttl_seconds,
    }


@app.get("/api/v1/agents", tags=["Agents"])
async def list_agents(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """List all configured and canonical 16 specialist agents with their live status."""
    from agents import SPECIALIST_ROSTER_SPECS

    agents_info: dict[str, Any] = {}
    registered = app_state.orchestrator.registry.agents if app_state.orchestrator else {}
    cfg_agents = get_settings().agents

    for name, config in cfg_agents.items():
        live = registered.get(name)
        spec = SPECIALIST_ROSTER_SPECS.get(name)
        agents_info[name] = {
            "name": name,
            "agent_id": spec.agent_id if spec else name,
            "role": spec.role if spec else name,
            "display_name": spec.display_name if spec else name,
            "description": spec.description if spec else None,
            "model": config.get("model"),
            "temperature": config.get("temperature"),
            "enabled": True,
            "registered": live is not None or name == "orchestrator",
            "status": (
                app_state.orchestrator.state.value
                if name == "orchestrator" and app_state.orchestrator
                else (live.state.value if live else "offline")
            ),
        }

    for role, spec in SPECIALIST_ROSTER_SPECS.items():
        if role in agents_info:
            continue
        live = registered.get(role)
        role_cfg = cfg_agents.get(role, {})
        agents_info[role] = {
            "name": role,
            "agent_id": spec.agent_id,
            "role": spec.role,
            "display_name": spec.display_name,
            "description": spec.description,
            "model": role_cfg.get("model", "default"),
            "temperature": role_cfg.get("temperature", 0.3),
            "enabled": True,
            "registered": live is not None or role == "orchestrator",
            "status": (
                app_state.orchestrator.state.value
                if role == "orchestrator" and app_state.orchestrator
                else (live.state.value if live else "offline")
            ),
        }

    return {"agents": agents_info}


@app.get("/api/v1/agents/audit", tags=["Agents"])
async def list_agent_audit(
    limit: int = 50,
    agent_id: str | None = None,
    user_id: str | None = None,
    action: str | None = None,
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """Return specialist agent execution audit log entries."""
    from agents import get_audit_log

    clamped_limit = max(1, min(limit, 500))
    entries = get_audit_log(
        agent_id=agent_id,
        user_id=user_id,
        action=action,
        limit=clamped_limit,
    )
    return {"entries": [entry.model_dump(mode="json") for entry in entries]}


@app.post("/api/v1/agents/{agent_name}/execute", tags=["Agents"])
async def execute_agent(
    agent_name: str,
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Execute a task on a specific agent."""
    from agents import SPECIALIST_ROSTER_SPECS

    registered = app_state.orchestrator.registry.agents if app_state.orchestrator else {}
    if (
        agent_name not in get_settings().agents
        and agent_name not in SPECIALIST_ROSTER_SPECS
        and agent_name not in registered
    ):
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": f"Agent '{agent_name}' not found"},
        )

    body = await request.json()
    task = body.get("task")
    raw_ctx = body.get("context", {})
    context = dict(raw_ctx) if isinstance(raw_ctx, dict) else {}
    context["user_id"] = _claims.subject
    context.setdefault("session_id", str(request.headers.get("X-Session-ID") or "default"))

    if not task:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "Task is required"},
        )

    if not app_state.orchestrator:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": "Orchestrator not initialized"},
        )

    result = await app_state.orchestrator.execute_task(agent_name, task, context)
    return result


@app.post("/api/v1/chat", tags=["Chat"])
async def chat(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Main chat endpoint - routes to orchestrator."""
    body = await request.json()
    message = body.get("message")
    raw_ctx = body.get("context", {})
    context = dict(raw_ctx) if isinstance(raw_ctx, dict) else {}
    context["user_id"] = _claims.subject
    context.setdefault("session_id", str(request.headers.get("X-Session-ID") or "default"))
    stream = body.get("stream", False)

    if not message:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "Message is required"},
        )

    if not app_state.orchestrator:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": "Orchestrator not initialized"},
        )

    started = time.perf_counter()
    try:
        from core.skills_and_traces import get_efficiency_tracker, get_skill_registry
        from core.inference_providers import get_inference_manager
        mgr = get_inference_manager()
        active_prov = mgr.get_active_provider()
        prov_id = active_prov.id if active_prov else mgr.active_provider_id
        model_id = active_prov.default_model if active_prov else "default"
        outbound_message, pii_anonymized = _anonymize_for_cloud(message, active_prov)
        if pii_anonymized and isinstance(context, dict):
            context["pii_anonymized"] = True
        matched_skill = get_skill_registry().match_skill(outbound_message)
        if matched_skill and isinstance(context, dict) and "skill_instructions" not in context:
            context["skill_instructions"] = matched_skill["instructions"]

        if stream:
            async def event_stream():
                chunks: list[str] = []
                async for chunk in app_state.orchestrator.chat_stream(outbound_message, context):
                    chunks.append(chunk)
                    yield chunk
                get_efficiency_tracker().record(
                    kind="http_chat_stream",
                    prompt=outbound_message,
                    response="".join(chunks),
                    provider=prov_id,
                    model=model_id,
                    latency_ms=(time.perf_counter() - started) * 1000.0,
                    success=True,
                    skill_used=matched_skill["id"] if matched_skill else None,
                )
            return StreamingResponse(event_stream(), media_type="text/plain")

        result = await app_state.orchestrator.chat(outbound_message, context, stream=False)
        reply_text = result.get("response") if isinstance(result, dict) and "response" in result else str(result)
        get_efficiency_tracker().record(
            kind="http_chat",
            prompt=outbound_message,
            response=str(reply_text),
            provider=prov_id,
            model=model_id,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            success=True,
            skill_used=matched_skill["id"] if matched_skill else None,
        )
        return result
    except Exception as exc:
        try:
            from core.skills_and_traces import get_efficiency_tracker
            get_efficiency_tracker().record(
                kind="http_chat",
                prompt=message,
                latency_ms=(time.perf_counter() - started) * 1000.0,
                success=False,
                error=str(exc),
            )
        except Exception:
            pass
        logger.error(f"POST /api/v1/chat failed: {exc}")
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": str(exc)},
        )


@app.get("/api/v1/schedules/presets", tags=["Automation"])
async def list_schedule_presets(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    from core.scheduler import get_scheduler
    return {"presets": get_scheduler().list_presets()}


@app.get("/api/v1/schedules", tags=["Automation"])
async def list_schedules(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    from core.scheduler import get_scheduler
    return {"schedules": get_scheduler().list_schedules()}


@app.post("/api/v1/schedules", tags=["Automation"])
async def upsert_schedule_api(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> dict[str, Any]:
    from core.scheduler import get_scheduler
    body = await request.json()
    return {"schedule": get_scheduler().upsert_schedule(body)}


@app.patch("/api/v1/schedules/{schedule_id}", tags=["Automation"])
async def patch_schedule_api(
    schedule_id: str,
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    from core.scheduler import get_scheduler
    body = await request.json()
    updated = get_scheduler().update_schedule(schedule_id, body)
    if not updated:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": "Schedule not found"})
    return {"schedule": updated}


@app.post("/api/v1/schedules/{schedule_id}/run", tags=["Automation"])
async def run_schedule_now_api(
    schedule_id: str,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    from core.scheduler import get_scheduler
    sched = get_scheduler()
    sched.attach(
        orchestrator=app_state.orchestrator,
        metrics_collector=lambda: _collect_system_metrics(0.1),
        notifier=app_state.websocket_manager.broadcast_notification if app_state.websocket_manager else None,
    )
    try:
        return {"schedule": await sched.run_now(schedule_id)}
    except KeyError as exc:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": str(exc)})


@app.delete("/api/v1/schedules/{schedule_id}", tags=["Automation"])
async def delete_schedule_api(
    schedule_id: str,
    _claims: AuthClaims = Depends(require_role(*_ADMIN_ROLES)),
) -> Any:
    from core.scheduler import get_scheduler
    if not get_scheduler().delete_schedule(schedule_id):
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": "Schedule not found"})
    return {"status": "deleted", "id": schedule_id}


@app.get("/api/v1/skills", tags=["Skills"])
async def list_skills_api(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    from core.skills_and_traces import get_skill_registry
    return {"skills": get_skill_registry().list_skills()}


@app.post("/api/v1/skills", tags=["Skills"])
async def upsert_skill_api(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    from core.skills_and_traces import get_skill_registry
    body = await request.json()
    try:
        return {"skill": get_skill_registry().upsert_skill(body)}
    except ValueError as exc:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": str(exc)})


@app.post("/api/v1/skills/reload", tags=["Skills"])
async def reload_skills_api(_claims: AuthClaims = Depends(require_role(*_ADMIN_ROLES))) -> dict[str, Any]:
    from core.skills_and_traces import get_skill_registry
    reg = get_skill_registry()
    reg.reload()
    return {"skills": reg.list_skills()}


@app.get("/api/v1/traces", tags=["Efficiency"])
async def list_traces_api(
    limit: int = 30,
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    from core.skills_and_traces import get_efficiency_tracker
    return {"traces": get_efficiency_tracker().list_traces(limit=limit)}


@app.get("/api/v1/efficiency", tags=["Efficiency"])
async def get_efficiency_summary_api(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    from core.skills_and_traces import get_efficiency_tracker
    tracker = get_efficiency_tracker()
    return {"summary": tracker.get_summary(), "recent": tracker.list_traces(limit=10)}


@app.get("/api/v1/system", tags=["System"])
async def get_system_metrics_snapshot(_claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES))) -> dict[str, Any]:
    """Return an immediate snapshot of full OS telemetry."""
    return await asyncio.to_thread(_collect_system_metrics, 0.1)


@app.post("/api/v1/vision/analyze", tags=["Vision"])
async def analyze_vision_frame(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> dict[str, Any]:
    """Analyze a camera/screen frame sent from VisionPanel."""
    body = await request.json()
    result = await _analyze_vision_payload(body)
    if app_state.websocket_manager:
        await app_state.websocket_manager.connection_manager.broadcast(
            {"type": "vision_result", "payload": result},
            room="vision",
        )
    return result


@app.get("/api/v1/tasks", tags=["Tasks"])
async def list_tasks(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """List persisted user/agent tasks."""
    return {"tasks": _load_json_list("tasks.json")}


@app.post("/api/v1/tasks", tags=["Tasks"])
async def create_task(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Create and persist a task."""
    import uuid as _uuid
    body = await request.json()
    title = (body.get("title") or "").strip()
    if not title:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "Task title is required"})
    now_ms = int(time.time() * 1000)
    task_item = {
        "id": body.get("id") or f"task_{_uuid.uuid4().hex[:10]}",
        "title": title,
        "description": body.get("description") or "",
        "priority": body.get("priority") or "medium",
        "status": body.get("status") or "todo",
        "dueDate": body.get("dueDate"),
        "tags": body.get("tags") or [],
        "assignee": body.get("assignee"),
        "createdAt": body.get("createdAt") or now_ms,
        "updatedAt": now_ms,
        "agentResult": body.get("agentResult"),
    }
    tasks = _load_json_list("tasks.json")
    tasks.insert(0, task_item)
    _save_json_list("tasks.json", tasks)
    return {"task": task_item}


@app.patch("/api/v1/tasks/{task_id}", tags=["Tasks"])
async def update_task_item(
    task_id: str,
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Update a persisted task."""
    body = await request.json()
    tasks = _load_json_list("tasks.json")
    for idx, t in enumerate(tasks):
        if t.get("id") == task_id:
            updated = {**t, **{k: v for k, v in body.items() if k != "id"}, "updatedAt": int(time.time() * 1000)}
            tasks[idx] = updated
            _save_json_list("tasks.json", tasks)
            return {"task": updated}
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": f"Task '{task_id}' not found"})


@app.delete("/api/v1/tasks/{task_id}", tags=["Tasks"])
async def delete_task_item(
    task_id: str,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Delete a persisted task."""
    tasks = _load_json_list("tasks.json")
    filtered = [t for t in tasks if t.get("id") != task_id]
    if len(filtered) == len(tasks):
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": f"Task '{task_id}' not found"})
    _save_json_list("tasks.json", filtered)
    return {"status": "deleted", "id": task_id}


@app.post("/api/v1/tasks/{task_id}/run", tags=["Tasks"])
async def run_task_with_agent(
    task_id: str,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Execute a saved task using the JARVIS Orchestrator."""
    tasks = _load_json_list("tasks.json")
    target = next((t for t in tasks if t.get("id") == task_id), None)
    if not target:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": f"Task '{task_id}' not found"})
    if not app_state.orchestrator:
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content={"error": "Orchestrator not initialized"})

    prompt = f"{target.get('title', '')}\n{target.get('description', '')}".strip()
    try:
        from core.inference_providers import get_inference_manager
        active_prov = get_inference_manager().get_active_provider()
        outbound_prompt, _ = _anonymize_for_cloud(prompt, active_prov)
    except Exception:
        outbound_prompt = prompt

    try:
        res = await app_state.orchestrator.chat(outbound_prompt, {"task_id": task_id}, stream=False)
        text = res.get("response") if isinstance(res, dict) and "response" in res else str(res)
        target["status"] = "completed"
        target["agentResult"] = text
        target["updatedAt"] = int(time.time() * 1000)
        _save_json_list("tasks.json", tasks)
        return {"task": target, "result": res}
    except Exception as exc:
        target["status"] = "failed"
        target["agentResult"] = f"Error: {exc}"
        target["updatedAt"] = int(time.time() * 1000)
        _save_json_list("tasks.json", tasks)
        return JSONResponse(status_code=status.HTTP_502_BAD_GATEWAY, content={"task": target, "error": str(exc)})


@app.get("/api/v1/notifications", tags=["Notifications"])
async def list_notifications(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """List persisted notifications."""
    return {"notifications": _load_json_list("notifications.json")}


@app.patch("/api/v1/notifications/{notification_id}/read", tags=["Notifications"])
async def mark_notification_read_api(
    notification_id: str,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    items = _load_json_list("notifications.json")
    for n in items:
        if n.get("id") == notification_id:
            n["read"] = True
            _save_json_list("notifications.json", items)
            return {"notification": n}
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": "Notification not found"})


@app.post("/api/v1/notifications/read-all", tags=["Notifications"])
async def mark_all_notifications_read_api(_claims: AuthClaims = Depends(require_role(*_USER_ROLES))) -> dict[str, Any]:
    items = _load_json_list("notifications.json")
    for n in items:
        n["read"] = True
    _save_json_list("notifications.json", items)
    return {"status": "ok"}


@app.delete("/api/v1/notifications", tags=["Notifications"])
async def clear_notifications_api(_claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES))) -> dict[str, Any]:
    _save_json_list("notifications.json", [])
    return {"status": "cleared"}


@app.delete("/api/v1/notifications/{notification_id}", tags=["Notifications"])
async def delete_notification_api(
    notification_id: str,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> dict[str, Any]:
    items = _load_json_list("notifications.json")
    _save_json_list("notifications.json", [n for n in items if n.get("id") != notification_id])
    return {"status": "deleted", "id": notification_id}


def _build_resources_payload(scheduler: Any) -> dict[str, Any]:
    """Build unified adaptive resource budget, loaded models, and offline queue payload."""
    status_data = scheduler.get_status()
    deferred = [task.to_dict() for task in scheduler.get_deferred_tasks()]
    return {
        **status_data,
        "profile": status_data["budget"]["profile"],
        "offline_queue": {
            "size": status_data["deferred_queue_size"],
            "tasks": deferred,
        },
    }


@app.get("/api/v1/resources", tags=["System"])
async def get_resources_status(
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """Return live RAM/CPU/GPU budget, active profile, loaded models, and offline queue."""
    from core.resource_scheduler import get_resource_scheduler

    scheduler = app_state.resource_scheduler or get_resource_scheduler()
    return _build_resources_payload(scheduler)


@app.post("/api/v1/resources/evict", tags=["System"])
async def evict_resources_models(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> dict[str, Any]:
    """Evict idle models or a specific model from the adaptive resource scheduler."""
    from core.resource_scheduler import get_resource_scheduler

    scheduler = app_state.resource_scheduler or get_resource_scheduler()
    body: dict[str, Any] = {}
    try:
        raw_body = await request.body()
        if raw_body:
            parsed = json.loads(raw_body)
            if isinstance(parsed, dict):
                body = parsed
    except Exception:
        body = {}

    model_name = body.get("model_name")
    if isinstance(model_name, str) and model_name.strip():
        target = model_name.strip()
        unloaded = await scheduler.unload_model(target)
        evicted = [target] if unloaded else []
    else:
        raw_timeout = 0.0 if body.get("force") else body.get("idle_timeout_seconds")
        timeout = float(raw_timeout) if raw_timeout is not None else None
        evicted = await scheduler.evict_idle_models(idle_timeout_seconds=timeout)

    return {
        "evicted": evicted,
        "count": len(evicted),
        **_build_resources_payload(scheduler),
    }


@app.get("/api/v1/devices", tags=["Devices"])
async def list_devices(
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """Return real local host/platform status and honest smart-home bridge state."""
    import platform as _platform
    import socket as _socket
    from datetime import datetime, timezone

    hostname = _socket.gethostname()
    sys_name = _platform.system()
    release = _platform.release()
    machine = _platform.machine()
    now_iso = datetime.now(timezone.utc).isoformat()
    platform_label = f"{sys_name} {release} ({machine})".strip()

    local_host = {
        "id": f"host-{hostname}",
        "name": hostname,
        "kind": "host",
        "online": True,
        "status": "online",
        "platform": platform_label,
        "os": sys_name,
        "architecture": machine,
        "last_seen": now_iso,
    }
    return {
        "host": {
            "hostname": hostname,
            "platform": sys_name,
            "release": release,
            "architecture": machine,
            "python_version": _platform.python_version(),
            "uptime_seconds": round(app_state.uptime, 2),
        },
        "devices": [local_host],
        "bridge_configured": False,
        "smart_home_bridge": {
            "configured": False,
            "status": "unconfigured",
            "devices": [],
        },
    }


def _resolve_scope_user_id(claims: AuthClaims, requested_user_id: str | None) -> str:
    """Resolve user_id scope, blocking non-admin cross-user access with HTTP 403."""
    cleaned = requested_user_id.strip() if isinstance(requested_user_id, str) else ""
    if claims.subject == "dev_local" and not get_settings().require_auth:
        return cleaned or "jarvis_user"
    if not cleaned or cleaned == claims.subject:
        return claims.subject
    if claims.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot access memories for another user without admin privileges",
        )
    return cleaned


@app.get("/api/v1/memory/search", tags=["Memory"])
async def search_memory(
    q: str,
    limit: int = 10,
    tier: str | None = None,
    user_id: str | None = None,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Search memory across tiers strictly within resolved user scope."""
    if not app_state.memory_manager:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": "Memory manager not initialized"},
        )

    scope_user_id = _resolve_scope_user_id(_claims, user_id)
    search_res = await app_state.memory_manager.search(
        q,
        limit=limit,
        tier=tier,
        user_id=scope_user_id,
    )
    return {
        "results": search_res.get("results", []),
        "count": search_res.get("count", 0),
        "user_id": search_res.get("user_id", scope_user_id),
        "query": q,
        "limit": limit,
    }


@app.post("/api/v1/memory/ingest", tags=["Memory"])
async def ingest_memory(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Ingest content into memory strictly within resolved user scope."""
    if not app_state.memory_manager:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": "Memory manager not initialized"},
        )

    body = await request.json()
    content = body.get("content")
    metadata = body.get("metadata", {})
    tier = body.get("tier", "episodic")

    if not content:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "Content is required"},
        )

    requested_user_id = body.get("user_id")
    if not requested_user_id and isinstance(metadata, dict):
        requested_user_id = metadata.get("user_id")
    scope_user_id = _resolve_scope_user_id(_claims, requested_user_id)

    try:
        importance = float(body.get("importance", 0.5))
    except (TypeError, ValueError):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "importance must be a number"},
        )

    tags = body.get("tags")
    source = str(body.get("source") or "user")
    result = await app_state.memory_manager.ingest(
        content=content,
        metadata=metadata if isinstance(metadata, dict) else {},
        tier=tier,
        importance=importance,
        tags=tags if isinstance(tags, list) else [],
        source=source,
        user_id=scope_user_id,
    )
    return result


@app.get("/api/v1/memory/export", tags=["Memory"])
async def export_memory(
    format: str = "json",
    user_id: str | None = None,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Export all non-expired memories for the resolved user in JSON or Markdown."""
    if not app_state.memory_manager:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": "Memory manager not initialized"},
        )

    scope_user_id = _resolve_scope_user_id(_claims, user_id)
    fmt = format.strip().lower()
    try:
        exported = await app_state.memory_manager.export_memories(
            user_id=scope_user_id,
            format=fmt,
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": str(exc)},
        )

    if fmt in ("markdown", "md"):
        return PlainTextResponse(content=exported, media_type="text/markdown")
    return Response(content=exported, media_type="application/json")


@app.delete("/api/v1/memory/user", tags=["Memory"])
async def wipe_user_memories(
    user_id: str | None = None,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Wipe all memories scoped to the resolved user across all tiers."""
    if not app_state.memory_manager:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": "Memory manager not initialized"},
        )

    scope_user_id = _resolve_scope_user_id(_claims, user_id)
    result = await app_state.memory_manager.delete_user_memories(user_id=scope_user_id)
    return {"status": "deleted", **result}


@app.delete("/api/v1/memory/{entry_id}", tags=["Memory"])
async def delete_memory_entry(
    entry_id: str,
    tier: str | None = None,
    user_id: str | None = None,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Delete a single memory entry owned by the resolved user."""
    if not app_state.memory_manager:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"error": "Memory manager not initialized"},
        )

    from memory.memory_manager import parse_memory_tier

    scope_user_id = _resolve_scope_user_id(_claims, user_id)
    resolved_tier = parse_memory_tier(tier) if tier is not None else None
    deleted = await app_state.memory_manager.delete(
        entry_id,
        tier=resolved_tier,
        user_id=scope_user_id,
    )
    if not deleted:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": f"Memory entry '{entry_id}' not found"},
        )
    return {"status": "deleted", "entry_id": entry_id, "user_id": scope_user_id}


@app.get("/api/v1/tools", tags=["Tools"])
async def list_tools(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """List all available tools."""
    from tools.tool_registry import get_tool_registry
    registry = app_state.tool_registry or get_tool_registry()
    tools = await registry.list_tools()
    return {"tools": tools}


@app.post("/api/v1/tools/execute", tags=["Tools"])
async def execute_tool(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Execute a tool by name through centralized permission & approval enforcement."""
    from tools.tool_registry import ApprovalRequiredError, get_tool_registry
    registry = app_state.tool_registry or get_tool_registry()

    body = await request.json()
    tool_name = body.get("tool")
    params = body.get("params", {})
    approval_token = body.get("approval_token") or request.headers.get("X-Approval-Token")
    session_id = str(body.get("session_id") or request.headers.get("X-Session-ID") or "default")

    if not tool_name:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "Tool name is required"},
        )

    try:
        result = await registry.execute(
            tool_name,
            params,
            requestor=_claims.subject,
            approval_token=approval_token,
            user_id=_claims.subject,
            session_id=session_id,
        )
        return {"status": "success", "tool": tool_name, "result": result}
    except ApprovalRequiredError as e:
        if app_state.websocket_manager and e.approval_request:
            await app_state.websocket_manager.connection_manager.send_to_user(
                _claims.subject,
                {"type": "approval_request", "payload": e.approval_request},
            )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "error": str(e),
                "approval_required": True,
                "approval_request": e.approval_request,
            },
        )
    except PermissionError as e:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": str(e)},
        )
    except KeyError as e:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": str(e)},
        )
    except ValueError as e:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": str(e)},
        )


@app.get("/api/v1/circuit-breakers", tags=["Status"])
async def get_circuit_breakers_status(_claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES))) -> dict[str, Any]:
    """Inspect health/state of all external dependency circuit breakers."""
    from core.circuit_breaker import get_circuit_breaker_registry
    return {"circuit_breakers": get_circuit_breaker_registry().get_all_status()}


# =============================================================================
# UNIVERSAL INFERENCE / THIRD-PARTY API ROUTES
# =============================================================================

@app.get("/api/v1/inference/presets", tags=["Inference"])
async def list_inference_presets(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """List built-in provider presets (OpenAI, Anthropic, Gemini, OpenRouter, Groq, Custom URL, etc.)."""
    from core.inference_providers import get_inference_manager
    mgr = get_inference_manager()
    return {"presets": mgr.list_presets()}


@app.get("/api/v1/inference/providers", tags=["Inference"])
async def list_inference_providers(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """List all configured inference providers (with masked API keys) and active selection."""
    from core.inference_providers import get_inference_manager
    mgr = get_inference_manager()
    return {
        "active_provider": mgr.active_provider_id,
        "providers": mgr.list_providers(include_status=True),
    }


@app.post("/api/v1/inference/providers", tags=["Inference"])
async def upsert_inference_provider(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Add or update any third-party inference or custom HTTP API configuration."""
    from core.inference_providers import get_inference_manager
    body = await request.json()
    activate = bool(body.pop("activate", True))
    try:
        mgr = get_inference_manager()
        provider = mgr.upsert_provider(body)
        if activate:
            mgr.set_active(provider.id)
        return {
            "status": "saved",
            "active_provider": mgr.active_provider_id,
            "provider": provider.to_public_dict(),
        }
    except ValueError as e:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": str(e)})


@app.post("/api/v1/inference/providers/test", tags=["Inference"])
async def test_unsaved_inference_provider(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> dict[str, Any]:
    """Test any inference configuration payload live before or after saving."""
    from core.inference_providers import get_inference_manager
    body = await request.json()
    mgr = get_inference_manager()
    return await mgr.test_provider(body)


@app.post("/api/v1/inference/providers/{provider_id}/test", tags=["Inference"])
async def test_saved_inference_provider(
    provider_id: str,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Test a saved inference provider connection and detect available models."""
    from core.inference_providers import get_inference_manager
    mgr = get_inference_manager()
    if not mgr.get_provider(provider_id):
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": f"Provider '{provider_id}' not found"})
    return await mgr.test_provider(provider_id)


@app.post("/api/v1/inference/providers/{provider_id}/activate", tags=["Inference"])
async def activate_inference_provider(
    provider_id: str,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Switch active runtime inference provider without restart."""
    from core.inference_providers import get_inference_manager
    mgr = get_inference_manager()
    try:
        provider = mgr.set_active(provider_id)
        return {"status": "activated", "active_provider": mgr.active_provider_id, "provider": provider.to_public_dict()}
    except KeyError as e:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": str(e)})


@app.delete("/api/v1/inference/providers/{provider_id}", tags=["Inference"])
async def delete_inference_provider(
    provider_id: str,
    _claims: AuthClaims = Depends(require_role(*_ADMIN_ROLES)),
) -> Any:
    """Remove a configured third-party inference provider."""
    from core.inference_providers import get_inference_manager
    mgr = get_inference_manager()
    if not mgr.remove_provider(provider_id):
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"error": f"Provider '{provider_id}' not found"})
    return {"status": "deleted", "active_provider": mgr.active_provider_id}


# =============================================================================
# SECURITY & PRIVACY CONTROL CENTER API
# =============================================================================

@app.get("/api/v1/security/status", tags=["Security Control Center"])
async def get_security_control_status(
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """Return full security control center snapshot: autonomy mode, 25 permissions, alerts, privacy, pending approvals."""
    gov = get_security_governance()
    policy = gov.list_permissions()
    privacy = gov.get_privacy_dashboard(limit=50)
    events = gov.list_security_events(limit=60)
    approvals = gov.list_pending_approvals(user_id=_claims.subject)
    return {
        **policy,
        "risk_levels": [
            {"level": int(lvl.value), "name": lvl.name.lower()}
            for lvl in RiskLevel
        ],
        "categories_meta": {
            cat.value: {
                "label": meta.get("label", cat.value),
                "description": meta.get("description", meta.get("label", cat.value)),
                "default": meta["default"].value,
                "risk": int(meta.get("risk", meta.get("min_risk", 2))),
                "group": meta.get("group", "General"),
            }
            for cat, meta in PERMISSION_METADATA.items()
        },
        "pending_approvals": approvals,
        "security_events": events,
        "privacy": privacy,
    }


@app.put("/api/v1/security/autonomy", tags=["Security Control Center"])
async def update_security_autonomy_mode(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Switch intelligent autonomy mode (maximum_protection | balanced | autonomous)."""
    body = await request.json()
    mode_raw = body.get("mode")
    if not mode_raw:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "mode is required"})
    try:
        mode = get_security_governance().set_autonomy_mode(str(mode_raw), actor=_claims.subject)
        return {"status": "updated", "autonomy_mode": mode.value}
    except ValueError as e:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": str(e)})


@app.get("/api/v1/security/permissions", tags=["Security Control Center"])
async def list_security_permissions(
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """List all 25 granular permissions, expirations, scopes, and history."""
    return get_security_governance().list_permissions()


@app.patch("/api/v1/security/permissions/{category}", tags=["Security Control Center"])
async def update_security_permission(
    category: str,
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Update a single permission category rule (allow, deny, ask, allow_session, allow_timed, allow_scoped)."""
    body = await request.json()
    decision = body.get("decision")
    if not decision:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "decision is required"})
    try:
        rule = get_security_governance().set_permission(
            category=category,
            decision=str(decision),
            duration_seconds=body.get("duration_seconds"),
            session_id=body.get("session_id") or request.headers.get("X-Session-ID") or "default",
            allowed_scopes=body.get("allowed_scopes"),
            actor=_claims.subject,
            note=str(body.get("note") or ""),
        )
        return {"status": "updated", "permission": rule.to_dict()}
    except ValueError as e:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": str(e)})


@app.post("/api/v1/security/permissions/{category}/revoke", tags=["Security Control Center"])
async def revoke_security_permission(
    category: str,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Immediately revoke any granted/scoped/timed permission back to ask."""
    try:
        rule = get_security_governance().revoke_permission(category, actor=_claims.subject)
        return {"status": "revoked", "permission": rule.to_dict()}
    except ValueError as e:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": str(e)})


@app.get("/api/v1/security/approvals", tags=["Security Control Center"])
async def list_pending_security_approvals(
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """List pending smart approvals for the authenticated user."""
    return {"approvals": get_security_governance().list_pending_approvals(user_id=_claims.subject)}


@app.post("/api/v1/security/approvals/{approval_id}/resolve", tags=["Security Control Center"])
async def resolve_security_approval(
    approval_id: str,
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Resolve a pending approval using strict boolean validation and return single-use token if approved."""
    body = await request.json()
    raw_approved = body.get("approved")
    if type(raw_approved) is not bool:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "'approved' must be a strict JSON boolean (true or false)"},
        )
    grant_mode = str(body.get("grant_mode") or "once")
    gov = get_security_governance()
    try:
        ok, status_str = gov.resolve_approval(
            approval_id,
            raw_approved,
            user_id=_claims.subject,
            grant_mode=grant_mode,
        )
    except ValueError as e:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": str(e)})

    if not ok:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND if "not found" in status_str.lower() else status.HTTP_403_FORBIDDEN,
            content={"resolved": False, "error": status_str, "approval_id": approval_id},
        )

    if app_state.orchestrator:
        try:
            app_state.orchestrator.approve_task(approval_id, raw_approved)
        except Exception:
            pass

    token = gov.get_approval_token(approval_id, user_id=_claims.subject) if raw_approved else None
    return {
        "resolved": True,
        "approval_id": approval_id,
        "approved": raw_approved,
        "status": status_str,
        "grant_mode": grant_mode,
        "approval_token": token,
    }


@app.get("/api/v1/security/events", tags=["Security Control Center"])
async def list_security_monitoring_events(
    limit: int = 100,
    severity: Optional[str] = None,
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """List continuous security monitoring events and alerts."""
    return {"events": get_security_governance().list_security_events(limit=limit, severity=severity)}


@app.get("/api/v1/security/privacy", tags=["Security Control Center"])
async def get_privacy_dashboard_data(
    limit: int = 100,
    _claims: AuthClaims = Depends(require_role(*_READ_ROLES)),
) -> dict[str, Any]:
    """Return privacy dashboard telemetry and data retention controls."""
    return get_security_governance().get_privacy_dashboard(limit=limit)


@app.patch("/api/v1/security/privacy", tags=["Security Control Center"])
async def update_privacy_settings_route(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> dict[str, Any]:
    """Update data retention window and data minimization settings."""
    body = await request.json()
    updated = get_security_governance().set_privacy_settings(
        data_retention_days=body.get("data_retention_days"),
        data_minimization=body.get("data_minimization"),
        actor=_claims.subject,
    )
    return {"status": "updated", **updated}


@app.delete("/api/v1/security/privacy/history", tags=["Security Control Center"])
async def clear_privacy_activity_history(
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> dict[str, Any]:
    """Clear recorded privacy activity ledger."""
    cleared = get_security_governance().clear_privacy_history()
    return {"status": "cleared", "cleared_count": cleared}


# =============================================================================
# SELF-EVOLUTION, DYNAMIC UI HOLOGRAM, LOCAL RAG & VOICE SHORTCUTS (V5 MERGE)
# =============================================================================


async def _execute_governed_tool_http(
    tool_name: str,
    params: dict[str, Any],
    claims: AuthClaims,
    request: Request,
    approval_token: str | None = None,
) -> Any:
    """Shared helper to execute any tool via ToolRegistry + SecurityGovernanceEngine over HTTP."""
    from tools.tool_registry import ApprovalRequiredError, get_tool_registry

    registry = app_state.tool_registry or get_tool_registry(register_builtin=True)
    tok = approval_token or request.headers.get("X-Approval-Token")
    session_id = str(request.headers.get("X-Session-ID") or "default")
    try:
        return await registry.execute(
            tool_name,
            params,
            requestor=claims.subject,
            approval_token=tok,
            user_id=claims.subject,
            session_id=session_id,
        )
    except ApprovalRequiredError as exc:
        if app_state.websocket_manager and exc.approval_request:
            await app_state.websocket_manager.connection_manager.send_to_user(
                claims.subject,
                {"type": "approval_request", "payload": exc.approval_request},
            )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": str(exc), "approval_required": True, "approval_request": exc.approval_request},
        )
    except PermissionError as exc:
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"error": str(exc)})


@app.get("/api/v1/evolution/ui", tags=["Self-Evolution"])
async def get_evolution_ui_state(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """Return current dynamic HUD color palette & 3D hologram shape state."""
    from core.self_evolution import get_evolution_engine
    return {"ok": True, "ui_state": get_evolution_engine().get_ui_state()}


@app.post("/api/v1/evolution/mutate-ui", tags=["Self-Evolution"])
async def mutate_evolution_ui_state(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Mutate HUD colors and 3D hologram geometry from natural language."""
    body = await request.json()
    instruction = str(body.get("instruction") or "").strip()
    if not instruction:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "instruction is required"})
    res = await _execute_governed_tool_http(
        "mutate_ui",
        {"instruction": instruction},
        _claims,
        request,
        approval_token=body.get("approval_token"),
    )
    if isinstance(res, JSONResponse):
        return res
    if app_state.websocket_manager and isinstance(res, dict) and isinstance(res.get("ui_state"), dict):
        await app_state.websocket_manager.connection_manager.send_to_user(
            _claims.subject,
            {"type": "ui_mutated", "payload": res["ui_state"]},
        )
    return res


@app.post("/api/v1/evolution/reset-ui", tags=["Self-Evolution"])
async def reset_evolution_ui_state(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Reset HUD theme & 3D hologram shape back to JARVIS cyan defaults."""
    res = await _execute_governed_tool_http("reset_ui", {}, _claims, request)
    if isinstance(res, JSONResponse):
        return res
    if app_state.websocket_manager and isinstance(res, dict) and isinstance(res.get("ui_state"), dict):
        await app_state.websocket_manager.connection_manager.send_to_user(
            _claims.subject,
            {"type": "ui_mutated", "payload": res["ui_state"]},
        )
    return res


@app.get("/api/v1/evolution/skills", tags=["Self-Evolution"])
async def list_evolution_skills(_claims: AuthClaims = Depends(require_role(*_READ_ROLES))) -> dict[str, Any]:
    """List dynamically absorbed and sandboxed skills."""
    from core.self_evolution import get_evolution_engine
    skills = get_evolution_engine().list_dynamic_skills()
    return {"total": len(skills), "skills": skills}


@app.post("/api/v1/evolution/absorb-file", tags=["Self-Evolution"])
async def absorb_evolution_file(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """AST-validate and absorb a workspace .py script through SecurityGovernanceEngine."""
    body = await request.json()
    res = await _execute_governed_tool_http(
        "absorb_script",
        {"script_path": body.get("script_path", ""), "custom_name": body.get("custom_name", "")},
        _claims,
        request,
        approval_token=body.get("approval_token"),
    )
    return res


@app.post("/api/v1/evolution/create-skill", tags=["Self-Evolution"])
async def create_evolution_skill(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Generate, AST-validate, and register a new sandboxed Python skill."""
    body = await request.json()
    res = await _execute_governed_tool_http(
        "create_new_skill",
        {"feature_request": body.get("feature_request", "")},
        _claims,
        request,
        approval_token=body.get("approval_token"),
    )
    return res


@app.get("/api/v1/evolution/doctor", tags=["Self-Evolution"])
async def run_repo_doctor_route(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_OPERATOR_ROLES)),
) -> Any:
    """Run non-destructive repository Python AST & runtime dependency diagnostics."""
    return await _execute_governed_tool_http("repo_doctor", {}, _claims, request)


@app.post("/api/v1/rag/index", tags=["Document RAG"])
async def index_rag_document(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Index a workspace document (.pdf/.xlsx/.docx/.txt/.md) into local SQLite RAG."""
    body = await request.json()
    return await _execute_governed_tool_http(
        "index_document",
        {"file_path": body.get("file_path", "")},
        _claims,
        request,
        approval_token=body.get("approval_token"),
    )


@app.post("/api/v1/rag/query", tags=["Document RAG"])
async def query_rag_documents(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Query indexed workspace documents with multi-term passage ranking."""
    body = await request.json()
    return await _execute_governed_tool_http(
        "ask_documents",
        {"question": body.get("question", ""), "top_k": int(body.get("top_k", 5))},
        _claims,
        request,
        approval_token=body.get("approval_token"),
    )


@app.post("/api/v1/voice/command", tags=["Voice"])
async def handle_voice_shortcut_command(
    request: Request,
    _claims: AuthClaims = Depends(require_role(*_USER_ROLES)),
) -> Any:
    """Route voice shortcuts (UI/hologram mutation, skill absorption, RAG) under central governance."""
    from core.voice_command_router import get_voice_command_router
    from tools.tool_registry import ApprovalRequiredError

    body = await request.json()
    transcript = str(body.get("transcript") or body.get("command") or "").strip()
    session_id = str(body.get("session_id") or request.headers.get("X-Session-ID") or "default")
    tok = body.get("approval_token") or request.headers.get("X-Approval-Token")
    try:
        res = await get_voice_command_router().process_command(
            transcript,
            user_id=_claims.subject,
            session_id=session_id,
            approval_token=tok,
        )
    except ApprovalRequiredError as exc:
        if app_state.websocket_manager and exc.approval_request:
            await app_state.websocket_manager.connection_manager.send_to_user(
                _claims.subject,
                {"type": "approval_request", "payload": exc.approval_request},
            )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": str(exc), "approval_required": True, "approval_request": exc.approval_request},
        )
    except PermissionError as exc:
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"error": str(exc)})

    ui_data = (res.get("data") or {}).get("ui_state") if isinstance(res, dict) else None
    if app_state.websocket_manager and isinstance(ui_data, dict):
        await app_state.websocket_manager.connection_manager.send_to_user(
            _claims.subject,
            {"type": "ui_mutated", "payload": ui_data},
        )
    return res


# =============================================================================
# API ROUTERS
# =============================================================================

app.include_router(voice_router)


# =============================================================================
# STATIC FILES (Frontend)
# =============================================================================

frontend_build = Path(__file__).parent.parent / "frontend" / "dist"
if frontend_build.exists():
    app.mount("/", StaticFiles(directory=str(frontend_build), html=True), name="frontend")


# =============================================================================
# SIGNAL HANDLERS
# =============================================================================

def setup_signal_handlers() -> None:
    def signal_handler(signum, frame):
        logger.info(f"Received signal {signum}, initiating shutdown...")
        app_state.shutdown_event.set()

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    setup_signal_handlers()

    uvicorn.run(
        "main:app",
        host=get_settings().host,
        port=get_settings().port,
        workers=get_settings().workers if get_settings().environment == "production" else 1,
        reload=get_settings().environment == "development",
        log_level=get_settings().log_level.lower(),
        access_log=get_settings().environment == "development",
        ws_ping_interval=20,
        ws_ping_timeout=30,
    )


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "app",
    "app_state",
    "WebSocketManager",
    "ConnectionManager",
    "get_settings",
    "settings",
    "verify_http_auth",
    "require_role",
]