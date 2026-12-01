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
from dataclasses import dataclass
from typing import Any, Optional

from config import get_settings

logger = logging.getLogger("jarvis.security.auth")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


@dataclass
class AuthClaims:
    subject: str
    role: str = "user"
    issued_at: int = 0
    expires_at: int = 0


class AuthManager:
    """Manages HS256 JWT tokens and API keys."""

    def __init__(self, secret: str | None = None, api_key: str | None = None):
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

    def issue_token(
        self,
        subject: str,
        role: str = "user",
        ttl_seconds: int = 86400,
    ) -> str:
        now = int(time.time())
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {
            "sub": subject,
            "role": role,
            "iat": now,
            "exp": now + ttl_seconds,
        }
        segments = [
            _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
            _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")),
        ]
        signing_input = ".".join(segments).encode("ascii")
        sig = hmac.new(self._secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        return ".".join(segments + [_b64url_encode(sig)])

    def verify_token(self, token: str) -> Optional[AuthClaims]:
        if not token:
            return None
        if self._api_key and hmac.compare_digest(token, self._api_key):
            return AuthClaims(subject="api_key_client", role="admin", issued_at=int(time.time()), expires_at=0)

        parts = token.split(".")
        if len(parts) != 3:
            return None

        try:
            signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
            expected_sig = hmac.new(self._secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
            actual_sig = _b64url_decode(parts[2])
            if not hmac.compare_digest(expected_sig, actual_sig):
                return None

            payload: dict[str, Any] = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
            exp = int(payload.get("exp", 0))
            if exp and time.time() > exp:
                return None

            return AuthClaims(
                subject=str(payload.get("sub", "anonymous")),
                role=str(payload.get("role", "user")),
                issued_at=int(payload.get("iat", 0)),
                expires_at=exp,
            )
        except Exception:
            return None


_global_auth_manager: Optional[AuthManager] = None


def get_auth_manager() -> AuthManager:
    global _global_auth_manager
    if _global_auth_manager is None:
        _global_auth_manager = AuthManager()
    return _global_auth_manager


__all__ = ["AuthClaims", "AuthManager", "get_auth_manager"]
