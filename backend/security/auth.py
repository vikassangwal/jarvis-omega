"""
JARVIS OMEGA - Authentication & Authorization
============================================
Lightweight JWT (HS256) and API key verification for HTTP and WebSocket routes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from config import get_settings

try:
    from fastapi import HTTPException, Request, status
except ImportError:  # pragma: no cover
    class HTTPException(Exception):  # type: ignore[no-redef]
        def __init__(self, status_code: int, detail: str = "", headers: Optional[dict[str, str]] = None):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail
            self.headers = headers

    class Request:  # type: ignore[no-redef]
        pass

    class _Status:
        HTTP_401_UNAUTHORIZED = 401
        HTTP_403_FORBIDDEN = 403

    status = _Status()  # type: ignore[assignment]

logger = logging.getLogger("jarvis.security.auth")


class Role(str, Enum):
    """Canonical RBAC roles."""

    ADMIN = "admin"
    USER = "user"
    AGENT = "agent"
    SERVICE = "service"


class Permission(str, Enum):
    """Fine-grained RBAC permissions across JARVIS OMEGA subsystems."""

    SYSTEM_ADMIN = "system:admin"
    SYSTEM_READ = "system:read"
    AGENT_SPAWN = "agent:spawn"
    AGENT_CONTROL = "agent:control"
    AGENT_READ = "agent:read"
    MEMORY_READ = "memory:read"
    MEMORY_WRITE = "memory:write"
    MEMORY_DELETE = "memory:delete"
    TOOL_EXECUTE = "tool:execute"
    VOICE_CONTROL = "voice:control"
    VISION_CONTROL = "vision:control"
    FILE_READ = "file:read"
    FILE_WRITE = "file:write"
    SCHEDULE_MANAGE = "schedule:manage"
    INFERENCE_MANAGE = "inference:manage"
    SECURITY_ADMIN = "security:admin"
    PLUGIN_MANAGE = "plugin:manage"
    TRACE_READ = "trace:read"
    DEVICE_MANAGE = "device:manage"


ROLE_PERMISSIONS: dict[str, set[Permission]] = {
    Role.ADMIN.value: set(Permission),
    "operator": {
        Permission.SYSTEM_READ,
        Permission.AGENT_SPAWN,
        Permission.AGENT_CONTROL,
        Permission.AGENT_READ,
        Permission.MEMORY_READ,
        Permission.MEMORY_WRITE,
        Permission.MEMORY_DELETE,
        Permission.TOOL_EXECUTE,
        Permission.VOICE_CONTROL,
        Permission.VISION_CONTROL,
        Permission.FILE_READ,
        Permission.FILE_WRITE,
        Permission.SCHEDULE_MANAGE,
        Permission.TRACE_READ,
        Permission.DEVICE_MANAGE,
    },
    Role.USER.value: {
        Permission.SYSTEM_READ,
        Permission.AGENT_READ,
        Permission.MEMORY_READ,
        Permission.MEMORY_WRITE,
        Permission.TOOL_EXECUTE,
        Permission.VOICE_CONTROL,
        Permission.VISION_CONTROL,
        Permission.FILE_READ,
        Permission.TRACE_READ,
    },
    Role.AGENT.value: {
        Permission.SYSTEM_READ,
        Permission.AGENT_READ,
        Permission.MEMORY_READ,
        Permission.MEMORY_WRITE,
        Permission.TOOL_EXECUTE,
        Permission.FILE_READ,
        Permission.FILE_WRITE,
        Permission.TRACE_READ,
    },
    Role.SERVICE.value: {
        Permission.SYSTEM_READ,
        Permission.AGENT_READ,
        Permission.MEMORY_READ,
        Permission.MEMORY_WRITE,
        Permission.SCHEDULE_MANAGE,
        Permission.TRACE_READ,
        Permission.DEVICE_MANAGE,
    },
}


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _normalize_permission(permission: Permission | str) -> Optional[Permission]:
    """Resolve a Permission enum member from an enum or string value/name."""
    if isinstance(permission, Permission):
        return permission
    raw = str(permission).strip()
    try:
        return Permission(raw)
    except ValueError:
        return Permission.__members__.get(raw.upper())


@dataclass
class AuthClaims:
    """Authenticated subject claims with role and resolved RBAC permissions."""

    subject: str
    role: str = Role.USER.value
    issued_at: int = 0
    expires_at: int = 0
    permissions: set[Permission] = field(default=None)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if isinstance(self.role, Role):
            self.role = self.role.value
        if self.permissions is None:
            self.permissions = set(ROLE_PERMISSIONS.get(str(self.role).lower(), set()))
        else:
            resolved: set[Permission] = set()
            for item in self.permissions:
                norm = _normalize_permission(item)
                if norm is not None:
                    resolved.add(norm)
            self.permissions = resolved


_VALID_JWT_ROLES: frozenset[str] = frozenset({"viewer", "user", "operator", "admin", "voice", "agent", "service"})


class AuthManager:
    """Manages HS256 JWT tokens and API keys."""

    DEFAULT_ISSUER = "jarvis-omega"
    DEFAULT_AUDIENCE = "jarvis-api"

    def __init__(
        self,
        secret: str | None = None,
        api_key: str | None = None,
        issuer: str | None = None,
        audience: str | None = None,
    ):
        cfg = get_settings()
        raw_secret = secret or cfg.jwt_secret or os.getenv("JWT_SECRET", "")
        if cfg.environment == "production" and not raw_secret:
            raise RuntimeError(
                "JWT_SECRET must be set in production environment."
            )
        if not raw_secret:
            if cfg.environment == "development":
                logger.warning(
                    "JWT_SECRET not set in development; using ephemeral random secret."
                )
            raw_secret = secrets.token_urlsafe(32)
        self._secret = raw_secret
        self._api_key = api_key or cfg.api_key or os.getenv("JARVIS_API_KEY", "")
        self._issuer = issuer or os.getenv("JWT_ISSUER", self.DEFAULT_ISSUER)
        self._audience = audience or os.getenv("JWT_AUDIENCE", self.DEFAULT_AUDIENCE)
        self._revoked_jtis: set[str] = set()

    def revoke_token(self, token: str) -> bool:
        """Revoke a JWT token by JTI so subsequent verifications fail closed."""
        parts = (token or "").split(".")
        if len(parts) != 3:
            return False
        try:
            payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
            jti = payload.get("jti")
            if isinstance(jti, str) and jti:
                self._revoked_jtis.add(jti)
                return True
        except Exception:
            pass
        return False

    def issue_token(
        self,
        subject: str,
        role: str | Role = "user",
        ttl_seconds: int = 86400,
        permissions: Optional[list[str] | set[Permission]] = None,
        issuer: Optional[str] = None,
        audience: Optional[str] = None,
    ) -> str:
        now = int(time.time())
        role_str = (role.value if isinstance(role, Role) else str(role)).strip().lower()
        if role_str not in _VALID_JWT_ROLES:
            raise ValueError(f"Unsupported role '{role_str}'")
        header = {"alg": "HS256", "typ": "JWT"}
        payload: dict[str, Any] = {
            "sub": subject,
            "role": role_str,
            "iat": now,
            "nbf": now,
            "exp": now + int(ttl_seconds),
            "iss": issuer or self._issuer,
            "aud": audience or self._audience,
            "jti": secrets.token_hex(16),
        }
        if permissions is not None:
            payload["permissions"] = [
                p.value if isinstance(p, Permission) else str(p) for p in permissions
            ]
        segments = [
            _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
            _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")),
        ]
        signing_input = ".".join(segments).encode("ascii")
        sig = hmac.new(self._secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        return ".".join(segments + [_b64url_encode(sig)])

    def verify_token(self, token: str) -> Optional[AuthClaims]:
        if not token or not isinstance(token, str):
            return None
        if self._api_key and hmac.compare_digest(token, self._api_key):
            return AuthClaims(
                subject="api_key_client",
                role=Role.ADMIN.value,
                issued_at=int(time.time()),
                expires_at=0,
            )

        parts = token.split(".")
        if len(parts) != 3:
            return None

        try:
            header = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
            if not isinstance(header, dict):
                return None
            if str(header.get("alg", "")).upper() != "HS256":
                return None
            if header.get("typ") not in (None, "JWT"):
                return None

            signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
            expected_sig = hmac.new(self._secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
            actual_sig = _b64url_decode(parts[2])
            if not hmac.compare_digest(expected_sig, actual_sig):
                return None

            payload: dict[str, Any] = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
            if not isinstance(payload, dict):
                return None

            now = time.time()
            # Expiration is strictly mandatory on JWTs
            raw_exp = payload.get("exp")
            if raw_exp is None or isinstance(raw_exp, bool):
                return None
            exp = int(raw_exp)
            if exp <= 0 or now > exp:
                return None

            raw_nbf = payload.get("nbf")
            if raw_nbf is not None:
                if isinstance(raw_nbf, bool) or now + 30 < int(raw_nbf):
                    return None

            raw_iss = payload.get("iss")
            if not raw_iss or str(raw_iss) != self._issuer:
                return None

            raw_aud = payload.get("aud")
            if not raw_aud or str(raw_aud) != self._audience:
                return None

            jti = payload.get("jti")
            if not isinstance(jti, str) or not jti or jti in self._revoked_jtis:
                return None

            role_str = str(payload.get("role", Role.USER.value)).strip().lower()
            if role_str not in _VALID_JWT_ROLES:
                return None

            sub = str(payload.get("sub", "")).strip()
            if not sub:
                return None

            raw_perms = payload.get("permissions")
            parsed_perms: Optional[set[Permission]] = None
            if isinstance(raw_perms, list):
                parsed_perms = set()
                for item in raw_perms:
                    norm = _normalize_permission(item)
                    if norm is not None:
                        parsed_perms.add(norm)

            return AuthClaims(
                subject=sub,
                role=role_str,
                issued_at=int(payload.get("iat", 0)),
                expires_at=exp,
                permissions=parsed_perms,
            )
        except Exception:
            return None


def has_permission(claims: Optional[AuthClaims], permission: Permission | str) -> bool:
    """Return True if claims exist and include the specified permission."""
    if claims is None:
        return False
    target = _normalize_permission(permission)
    if target is None:
        return False
    return target in claims.permissions


def require_permission(permission: Permission | str):
    """FastAPI dependency factory enforcing RBAC permission authorization."""
    target = _normalize_permission(permission)
    if target is None:
        raise ValueError(f"Unknown permission: {permission!r}")

    async def _dependency(request: Request) -> AuthClaims:
        if isinstance(request, AuthClaims):
            claims = request
        else:
            claims = getattr(getattr(request, "state", None), "auth_claims", None)
            if not isinstance(claims, AuthClaims):
                auth_header = request.headers.get("authorization", "")
                if auth_header.lower().startswith("bearer "):
                    token = auth_header.split(" ", 1)[1].strip()
                else:
                    token = request.headers.get("x-api-key", "").strip()
                claims = get_auth_manager().verify_token(token) if token else None
                if claims is None:
                    cfg = get_settings()
                    if cfg.require_auth or cfg.environment.strip().lower() == "production":
                        raise HTTPException(
                            status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Authentication required",
                            headers={"WWW-Authenticate": "Bearer"},
                        )
                    claims = AuthClaims(subject="dev_local", role="operator")
                if hasattr(request, "state"):
                    request.state.auth_claims = claims

        if not has_permission(claims, target):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission '{target.value}' required for role '{claims.role}'",
            )
        return claims

    return _dependency


_global_auth_manager: Optional[AuthManager] = None


def get_auth_manager() -> AuthManager:
    global _global_auth_manager
    if _global_auth_manager is None:
        _global_auth_manager = AuthManager()
    return _global_auth_manager


__all__ = [
    "AuthClaims",
    "AuthManager",
    "Permission",
    "ROLE_PERMISSIONS",
    "Role",
    "get_auth_manager",
    "has_permission",
    "require_permission",
]
