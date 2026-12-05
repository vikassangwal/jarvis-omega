"""
JARVIS OMEGA - Universal Inference & Custom API Provider System
=================================================================
Plug-and-play multi-protocol LLM inference router supporting:
  1. ollama            - Local/remote Ollama (/api/chat, /api/tags)
  2. openai_compatible - Any OpenAI-compatible HTTP API (/chat/completions, /models)
  3. anthropic         - Anthropic Claude Messages API (/messages)
  4. gemini            - Google Gemini REST API (:generateContent, :streamGenerateContent)
  5. custom_http       - Arbitrary REST JSON endpoint with header/payload templates
                         and dot-notation response extraction.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, AsyncGenerator, Optional
from urllib.parse import urlparse

import httpx

from .circuit_breaker import CircuitBreakerOpenError, get_circuit_breaker

try:
    from config import get_settings
except ImportError:  # pragma: no cover
    from backend.config import get_settings

try:
    from security.anonymizer import get_anonymizer
except ImportError:  # pragma: no cover
    from backend.security.anonymizer import get_anonymizer

try:
    from security.network_guard import SSRFBlockedError, is_restricted_ip, redact_secrets, validate_outbound_url
except ImportError:  # pragma: no cover
    from backend.security.network_guard import SSRFBlockedError, is_restricted_ip, redact_secrets, validate_outbound_url

logger = logging.getLogger("jarvis.core.inference_providers")

_LOCALHOST_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1", ""})


class InferenceError(RuntimeError):
    """Raised when an inference request fails across all available providers."""


class InferenceProtocol(str, Enum):
    """Supported inference transport protocols."""

    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    CUSTOM_HTTP = "custom_http"


PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "ollama": {
        "id": "ollama",
        "name": "Ollama (Local / Remote)",
        "protocol": InferenceProtocol.OLLAMA.value,
        "base_url": "http://localhost:11434",
        "default_model": "llama3.2:latest",
        "requires_api_key": False,
        "description": "Local or remote Ollama server for open-weight models.",
    },
    "openai": {
        "id": "openai",
        "name": "OpenAI",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "requires_api_key": True,
        "description": "Official OpenAI Chat Completions API.",
    },
    "anthropic": {
        "id": "anthropic",
        "name": "Anthropic Claude",
        "protocol": InferenceProtocol.ANTHROPIC.value,
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-5-sonnet-latest",
        "requires_api_key": True,
        "description": "Anthropic Messages API for Claude models.",
    },
    "gemini": {
        "id": "gemini",
        "name": "Google Gemini",
        "protocol": InferenceProtocol.GEMINI.value,
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "default_model": "gemini-2.0-flash",
        "requires_api_key": True,
        "description": "Google Gemini REST API via Generative Language endpoint.",
    },
    "openrouter": {
        "id": "openrouter",
        "name": "OpenRouter",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4o-mini",
        "requires_api_key": True,
        "description": "Unified gateway to 100+ cloud models via OpenRouter.",
    },
    "groq": {
        "id": "groq",
        "name": "Groq",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "requires_api_key": True,
        "description": "Ultra-low-latency LPU inference via Groq Cloud.",
    },
    "deepseek": {
        "id": "deepseek",
        "name": "DeepSeek",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "requires_api_key": True,
        "description": "DeepSeek V3 / R1 reasoning and chat API.",
    },
    "mistral": {
        "id": "mistral",
        "name": "Mistral AI",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "https://api.mistral.ai/v1",
        "default_model": "mistral-small-latest",
        "requires_api_key": True,
        "description": "Mistral AI La Plateforme inference endpoint.",
    },
    "xai": {
        "id": "xai",
        "name": "xAI Grok",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-2-latest",
        "requires_api_key": True,
        "description": "xAI Grok API (OpenAI-compatible).",
    },
    "together": {
        "id": "together",
        "name": "Together AI",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "https://api.together.xyz/v1",
        "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "requires_api_key": True,
        "description": "Together AI fast open-source model hosting.",
    },
    "lmstudio": {
        "id": "lmstudio",
        "name": "LM Studio",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "http://localhost:1234/v1",
        "default_model": "local-model",
        "requires_api_key": False,
        "description": "Local LM Studio OpenAI-compatible server.",
    },
    "vllm": {
        "id": "vllm",
        "name": "vLLM Server",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "http://localhost:8000/v1",
        "default_model": "default",
        "requires_api_key": False,
        "description": "Self-hosted vLLM OpenAI-compatible inference server.",
    },
    "custom_openai": {
        "id": "custom_openai",
        "name": "Custom OpenAI-Compatible",
        "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
        "base_url": "http://localhost:8080/v1",
        "default_model": "default",
        "requires_api_key": False,
        "description": "Any OpenAI-compatible server (llama.cpp, LocalAI, Jan, TabbyAPI, etc.).",
    },
    "custom_http": {
        "id": "custom_http",
        "name": "Custom HTTP JSON Endpoint",
        "protocol": InferenceProtocol.CUSTOM_HTTP.value,
        "base_url": "",
        "default_model": "custom",
        "requires_api_key": False,
        "description": "Arbitrary REST JSON inference API with templated headers/payload and dot-path extraction.",
    },
}

_ENV_PROVIDER_MAP: list[tuple[str, str]] = [
    ("OPENAI_API_KEY", "openai"),
    ("ANTHROPIC_API_KEY", "anthropic"),
    ("GEMINI_API_KEY", "gemini"),
    ("OPENROUTER_API_KEY", "openrouter"),
    ("GROQ_API_KEY", "groq"),
    ("DEEPSEEK_API_KEY", "deepseek"),
]

_DEFAULT_AUTO_RESPONSE_PATHS: tuple[str, ...] = (
    "choices.0.message.content",
    "choices.0.text",
    "content.0.text",
    "candidates.0.content.parts.0.text",
    "message.content",
    "output.text",
    "output",
    "response",
    "text",
    "result",
    "generated_text",
    "answer",
    "data.text",
    "data.content",
)


def mask_api_key(api_key: str) -> str:
    """Mask an API key for safe display without exposing the full secret."""
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "***"
    return f"{api_key[:3]}...{api_key[-4:]}"


_SENSITIVE_HEADER_TOKENS: tuple[str, ...] = (
    "auth",
    "key",
    "token",
    "secret",
    "cookie",
    "credential",
    "password",
    "bearer",
)


_SAFE_PUBLIC_HEADERS: frozenset[str] = frozenset({
    "content-type", "accept", "accept-encoding", "accept-language",
    "user-agent", "x-request-id", "anthropic-version", "openai-beta",
})


def mask_sensitive_headers(headers: dict[str, str] | None) -> dict[str, str]:
    """Mask all custom headers except safe non-secret standard metadata headers."""
    if not headers:
        return {}
    masked: dict[str, str] = {}
    for k, v in headers.items():
        key_lower = str(k).lower().strip()
        val_str = str(v)
        if key_lower in _SAFE_PUBLIC_HEADERS or "{api_key}" in val_str:
            masked[k] = val_str
        else:
            masked[k] = mask_api_key(val_str) if val_str else ""
    return masked


def _get_provider_cipher():
    """Return a cryptography.fernet.Fernet instance backed by env key or local 0600 master key."""
    try:
        from cryptography.fernet import Fernet
    except ImportError:  # pragma: no cover
        return None

    raw_secret = (
        os.getenv("JARVIS_PROVIDER_MASTER_KEY")
        or os.getenv("SECRET_KEY")
        or os.getenv("JWT_SECRET")
        or ""
    ).strip()
    if not raw_secret:
        key_file = Path(os.getenv("PROVIDER_MASTER_KEY_FILE", "./data/.provider_master.key"))
        if key_file.exists():
            raw_secret = key_file.read_text(encoding="utf-8").strip()
        else:
            key_file.parent.mkdir(parents=True, exist_ok=True)
            raw_secret = secrets.token_urlsafe(48)
            key_file.write_text(raw_secret, encoding="utf-8")
            try:
                os.chmod(key_file, 0o600)
            except OSError:
                pass
    derived = base64.urlsafe_b64encode(hashlib.sha256(raw_secret.encode("utf-8")).digest())
    return Fernet(derived)


def encrypt_provider_secret(plaintext: str) -> str:
    """Encrypt a provider secret cleanly for at-rest JSON storage."""
    if not plaintext:
        return ""
    if plaintext.startswith("enc:v1:"):
        return plaintext
    fernet = _get_provider_cipher()
    if fernet is not None:
        token = fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
        return f"enc:v1:{token}"
    raise InferenceError("cryptography library required to encrypt provider secrets")


def decrypt_provider_secret(ciphertext: str) -> str:
    """Decrypt a stored provider secret transparently (supports legacy plaintext migration)."""
    if not ciphertext:
        return ""
    if not ciphertext.startswith("enc:v1:"):
        return ciphertext
    payload = ciphertext[len("enc:v1:"):]
    fernet = _get_provider_cipher()
    if fernet is None:
        raise InferenceError("cryptography library required to decrypt stored provider secrets")
    try:
        return fernet.decrypt(payload.encode("ascii")).decode("utf-8")
    except Exception as exc:
        logger.error(f"Failed decrypting stored provider secret: {exc}")
        return ""


def validate_provider_url(url: str, protocol: InferenceProtocol | str, *, provider_id: str = "") -> None:
    """Block cloud metadata and private-network SSRF targets on external/custom providers."""
    raw = (url or "").strip()
    if not raw:
        return
    from urllib.parse import urlparse
    proto = protocol if isinstance(protocol, InferenceProtocol) else InferenceProtocol(str(protocol))
    pid = (provider_id or "").strip().lower()
    parsed = urlparse(raw)
    host = (parsed.hostname or "").strip().lower()
    is_localhost = host in _LOCALHOST_HOSTS or host in {"127.0.0.1", "::1"}
    is_local_engine = (
        proto == InferenceProtocol.OLLAMA
        or (
            proto == InferenceProtocol.OPENAI_COMPATIBLE
            and is_localhost
            and (pid in {"ollama", "lmstudio", "vllm"} or pid.startswith("local-"))
        )
    )
    validate_outbound_url(raw, allow_local=is_local_engine, resolve_dns=False)
    try:
        import socket
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if host and host not in _LOCALHOST_HOSTS:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            for _f, _t, _p, _c, sockaddr in infos:
                blocked, reason = is_restricted_ip(str(sockaddr[0]), allow_private_non_metadata=is_local_engine)
                if blocked:
                    raise SSRFBlockedError(f"Provider host '{host}' resolved to restricted IP: {reason}")
    except SSRFBlockedError:
        raise
    except Exception as exc:
        if host and host not in _LOCALHOST_HOSTS and not is_local_engine:
            logger.debug(f"Provider DNS lookup deferred/failed for '{host}': {exc}")


def _extract_by_path(data: Any, path: str) -> Any:
    """Resolve a dot-separated path (e.g. 'choices.0.message.content') in nested dicts/lists."""
    if not path:
        return None
    cur = data
    for segment in path.split("."):
        if isinstance(cur, dict) and segment in cur:
            cur = cur[segment]
        elif isinstance(cur, list) and segment.isdigit():
            idx = int(segment)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return None
        else:
            return None
    return cur


def _coerce_text_value(value: Any) -> str | None:
    """Convert an extracted JSON value into a string response if possible."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        if parts:
            return "".join(parts)
    if isinstance(value, dict) and isinstance(value.get("text"), str):
        return value["text"]
    return None


def _extract_custom_response(data: Any, response_path: str = "") -> str:
    """Extract text from an arbitrary JSON response using response_path or auto-detection."""
    if isinstance(data, str):
        return data

    if response_path:
        extracted = _coerce_text_value(_extract_by_path(data, response_path))
        if extracted is not None:
            return extracted

    for candidate_path in _DEFAULT_AUTO_RESPONSE_PATHS:
        extracted = _coerce_text_value(_extract_by_path(data, candidate_path))
        if extracted is not None:
            return extracted

    raise InferenceError(f"Could not extract text response from payload: {data}")


def _split_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]], str]:
    """Extract concatenated system prompt, non-system messages, and latest user prompt."""
    system_parts: list[str] = []
    non_system: list[dict[str, Any]] = []
    last_user = ""
    last_any = ""

    for msg in messages:
        role = str(msg.get("role", "user")).lower()
        content = msg.get("content", "")
        text = content if isinstance(content, str) else json.dumps(content)
        last_any = text
        if role == "system":
            if text:
                system_parts.append(text)
        else:
            non_system.append({"role": role, "content": content})
            if role == "user":
                last_user = text

    return "\n\n".join(system_parts), non_system, (last_user or last_any)


def _format_headers(
    headers: dict[str, str],
    api_key: str,
    model: str,
) -> dict[str, str]:
    """Substitute {api_key} and {model} placeholders inside header values."""
    formatted: dict[str, str] = {}
    for k, v in headers.items():
        val = str(v).replace("{api_key}", api_key).replace("{model}", model)
        formatted[str(k)] = val
    return formatted


def _render_template_value(value: Any, vars_map: dict[str, Any]) -> Any:
    """Recursively substitute template placeholders in dicts, lists, and strings."""
    if isinstance(value, dict):
        return {k: _render_template_value(v, vars_map) for k, v in value.items()}
    if isinstance(value, list):
        return [_render_template_value(item, vars_map) for item in value]
    if isinstance(value, str):
        exact_key = value.strip()
        if exact_key.startswith("{") and exact_key.endswith("}"):
            token = exact_key[1:-1]
            if token in vars_map:
                return copy.deepcopy(vars_map[token])
        rendered = value
        for key, replacement in vars_map.items():
            placeholder = f"{{{key}}}"
            if placeholder in rendered:
                rep_str = (
                    json.dumps(replacement)
                    if isinstance(replacement, (list, dict))
                    else str(replacement)
                )
                rendered = rendered.replace(placeholder, rep_str)
        return rendered
    return value


def _build_custom_payload(
    template: dict[str, Any] | str | None,
    messages: list[dict[str, Any]],
    model: str,
    temperature: float,
    max_tokens: int,
    extra_params: dict[str, Any],
) -> dict[str, Any]:
    """Construct JSON payload for a custom_http provider."""
    system_prompt, _, prompt = _split_messages(messages)
    vars_map: dict[str, Any] = {
        "prompt": prompt,
        "system": system_prompt,
        "messages": messages,
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    if not template:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "prompt": prompt,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if system_prompt:
            payload["system"] = system_prompt
    elif isinstance(template, dict):
        payload = _render_template_value(template, vars_map)
    elif isinstance(template, str):
        try:
            parsed = json.loads(template)
            payload = _render_template_value(parsed, vars_map)
        except json.JSONDecodeError:
            rendered_str = template
            for key, val in vars_map.items():
                placeholder = f"{{{key}}}"
                if placeholder in rendered_str:
                    if isinstance(val, str):
                        # Strip outer quotes if already inside JSON quotes
                        escaped = json.dumps(val)[1:-1]
                        rendered_str = rendered_str.replace(placeholder, escaped)
                    else:
                        rendered_str = rendered_str.replace(placeholder, json.dumps(val))
            payload = json.loads(rendered_str)
    else:
        raise InferenceError(f"Unsupported request_template type: {type(template).__name__}")

    if extra_params and isinstance(payload, dict):
        payload = {**payload, **extra_params}
    return payload


@dataclass
class InferenceProviderConfig:
    """Configuration for an inference provider endpoint."""

    id: str
    name: str
    protocol: InferenceProtocol | str
    base_url: str = ""
    api_key: str = ""
    default_model: str = ""
    models: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    extra_params: dict[str, Any] = field(default_factory=dict)
    request_template: dict[str, Any] | str | None = None
    response_path: str = ""
    http_method: str = "POST"
    timeout: float = 120.0
    enabled: bool = True
    priority: int = 100

    def __post_init__(self) -> None:
        if not isinstance(self.protocol, InferenceProtocol):
            self.protocol = InferenceProtocol(str(self.protocol))
        self.base_url = (self.base_url or "").strip()
        if self.protocol != InferenceProtocol.CUSTOM_HTTP:
            self.base_url = self.base_url.rstrip("/")
        self.http_method = (self.http_method or "POST").strip().upper()
        self.timeout = float(self.timeout)
        self.priority = int(self.priority)
        self.models = list(self.models or [])
        self.headers = dict(self.headers or {})
        self.extra_params = dict(self.extra_params or {})

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize configuration for API/UI consumption with masked API keys and sensitive headers."""
        return {
            "id": self.id,
            "name": self.name,
            "protocol": self.protocol.value,
            "base_url": self.base_url,
            "api_key": mask_api_key(self.api_key),
            "has_api_key": bool(self.api_key),
            "default_model": self.default_model,
            "models": list(self.models),
            "headers": mask_sensitive_headers(self.headers),
            "extra_params": dict(self.extra_params),
            "request_template": copy.deepcopy(self.request_template),
            "response_path": self.response_path,
            "http_method": self.http_method,
            "timeout": self.timeout,
            "enabled": self.enabled,
            "priority": self.priority,
        }

    def to_storage_dict(self, include_api_key: bool = True, encrypt_secrets: bool = False) -> dict[str, Any]:
        """Serialize configuration for disk persistence, encrypting secrets when writing to disk."""
        stored_key = ""
        if include_api_key and self.api_key:
            stored_key = encrypt_provider_secret(self.api_key) if encrypt_secrets else self.api_key

        stored_headers: dict[str, str] = {}
        for k, v in self.headers.items():
            key_lower = str(k).lower().strip()
            if encrypt_secrets and key_lower not in _SAFE_PUBLIC_HEADERS and "{api_key}" not in str(v):
                stored_headers[k] = encrypt_provider_secret(str(v))
            else:
                stored_headers[k] = str(v)

        return {
            "id": self.id,
            "name": self.name,
            "protocol": self.protocol.value,
            "base_url": self.base_url,
            "api_key": stored_key,
            "default_model": self.default_model,
            "models": list(self.models),
            "headers": stored_headers,
            "extra_params": dict(self.extra_params),
            "request_template": copy.deepcopy(self.request_template),
            "response_path": self.response_path,
            "http_method": self.http_method,
            "timeout": self.timeout,
            "enabled": self.enabled,
            "priority": self.priority,
        }


class InferenceManager:
    """Manages provider configurations, active selection, routing, fallback, and circuit breaking."""

    def __init__(self, storage_path: str | Path | None = None):
        self.storage_path = Path(storage_path or os.getenv("INFERENCE_PROVIDERS_PATH", "./data/inference_providers.json"))
        self._providers: dict[str, InferenceProviderConfig] = {}
        self._user_configured_keys: set[str] = set()
        self._persisted_ids: set[str] = set()
        self._active_provider_id: str = "ollama"
        self._load()

    @property
    def active_provider_id(self) -> str:
        """ID of the currently active provider."""
        return self._active_provider_id

    @active_provider_id.setter
    def active_provider_id(self, value: str) -> None:
        self._active_provider_id = value

    def _build_ollama_default(self) -> InferenceProviderConfig:
        preset = PROVIDER_PRESETS["ollama"]
        try:
            cfg = get_settings()
            host = cfg.ollama.host
            default_model = cfg.ollama.default_model
            timeout = float(cfg.ollama.timeout)
        except Exception:
            host = preset["base_url"]
            default_model = preset["default_model"]
            timeout = 120.0
        return InferenceProviderConfig(
            id="ollama",
            name=preset["name"],
            protocol=InferenceProtocol.OLLAMA,
            base_url=host,
            default_model=default_model,
            timeout=timeout,
            enabled=True,
            priority=10,
        )

    def _load(self) -> None:
        """Load persisted configs and auto-seed Ollama & environment-variable providers."""
        self._providers.clear()
        self._user_configured_keys.clear()
        self._persisted_ids.clear()

        if self.storage_path.exists():
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                saved_active = raw.get("active_provider_id")
                for item in raw.get("providers", []):
                    item_copy = dict(item)
                    if isinstance(item_copy.get("api_key"), str) and item_copy["api_key"]:
                        item_copy["api_key"] = decrypt_provider_secret(item_copy["api_key"])
                    if isinstance(item_copy.get("headers"), dict):
                        item_copy["headers"] = {
                            k: decrypt_provider_secret(str(v))
                            for k, v in item_copy["headers"].items()
                        }
                    cfg = InferenceProviderConfig(**item_copy)
                    self._providers[cfg.id] = cfg
                    self._persisted_ids.add(cfg.id)
                    if cfg.api_key:
                        self._user_configured_keys.add(cfg.id)
                if saved_active:
                    self._active_provider_id = saved_active
            except Exception as exc:
                logger.warning(f"Failed loading inference providers from {self.storage_path}: {exc}")

        if "ollama" not in self._providers:
            self._providers["ollama"] = self._build_ollama_default()

        self._seed_env_providers()

        if self._active_provider_id not in self._providers:
            self._active_provider_id = "ollama" if "ollama" in self._providers else next(iter(self._providers), "")

    def _seed_env_providers(self) -> None:
        """Auto-seed providers from environment variables without persisting plain secrets."""
        for env_var, preset_id in _ENV_PROVIDER_MAP:
            env_key = os.getenv(env_var, "").strip()
            if not env_key:
                continue
            if preset_id in self._providers:
                existing = self._providers[preset_id]
                if not existing.api_key:
                    existing.api_key = env_key
            else:
                preset = PROVIDER_PRESETS[preset_id]
                self._providers[preset_id] = InferenceProviderConfig(
                    id=preset["id"],
                    name=preset["name"],
                    protocol=preset["protocol"],
                    base_url=preset["base_url"],
                    api_key=env_key,
                    default_model=preset["default_model"],
                    enabled=True,
                    priority=50,
                )

        custom_url = os.getenv("CUSTOM_INFERENCE_URL", "").strip()
        if custom_url:
            custom_key = os.getenv("CUSTOM_INFERENCE_API_KEY", "").strip()
            custom_model = os.getenv("CUSTOM_INFERENCE_MODEL", "custom").strip() or "custom"
            if "custom_http" in self._providers:
                existing = self._providers["custom_http"]
                if not existing.base_url:
                    existing.base_url = custom_url
                if custom_key and not existing.api_key:
                    existing.api_key = custom_key
            else:
                self._providers["custom_http"] = InferenceProviderConfig(
                    id="custom_http",
                    name="Custom Inference URL",
                    protocol=InferenceProtocol.CUSTOM_HTTP,
                    base_url=custom_url,
                    api_key=custom_key,
                    default_model=custom_model,
                    enabled=True,
                    priority=60,
                )

    def _save(self) -> None:
        """Persist user-configured providers and active provider ID cleanly to disk."""
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        providers_out: list[dict[str, Any]] = []
        for pid, provider in self._providers.items():
            # Only persist providers that are either user-created/persisted or ollama default
            # (env-only seeded providers aren't persisted with plain secrets).
            if pid not in self._persisted_ids and pid != "ollama":
                continue
            include_key = pid in self._user_configured_keys
            providers_out.append(
                provider.to_storage_dict(include_api_key=include_key, encrypt_secrets=True)
            )

        payload = {
            "active_provider_id": self._active_provider_id,
            "providers": providers_out,
        }
        self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_presets(self) -> list[dict[str, Any]]:
        """Return all built-in provider presets."""
        return [copy.deepcopy(preset) for preset in PROVIDER_PRESETS.values()]

    def list_providers(self, include_status: bool = True) -> list[dict[str, Any]]:
        """List configured providers with masked secrets and optional circuit breaker status."""
        ordered = sorted(self._providers.values(), key=lambda p: (p.priority, p.id))
        result: list[dict[str, Any]] = []
        for provider in ordered:
            item = provider.to_public_dict()
            item["is_active"] = provider.id == self._active_provider_id
            if include_status:
                cb = get_circuit_breaker(f"inference:{provider.id}")
                item["circuit_breaker"] = cb.get_status()
                item["available"] = provider.enabled and cb.is_available()
            result.append(item)
        return result

    def get_provider(self, provider_id: str) -> InferenceProviderConfig | None:
        """Fetch a configured provider by ID."""
        return self._providers.get(provider_id)

    def get_active_provider(self) -> InferenceProviderConfig | None:
        """Return the currently active enabled provider, falling back to first enabled."""
        active = self._providers.get(self._active_provider_id)
        if active and active.enabled:
            return active
        if "ollama" in self._providers and self._providers["ollama"].enabled:
            return self._providers["ollama"]
        for provider in sorted(self._providers.values(), key=lambda p: (p.priority, p.id)):
            if provider.enabled:
                return provider
        return None

    def _slugify_id(self, name: str) -> str:
        slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")
        return slug or f"provider-{uuid.uuid4().hex[:8]}"

    def upsert_provider(self, data: dict[str, Any]) -> InferenceProviderConfig:
        """Create or update an inference provider configuration and persist it."""
        payload = dict(data)
        preset_key = payload.pop("preset", None) or payload.get("id")
        preset = PROVIDER_PRESETS.get(str(preset_key)) if preset_key else None

        provider_id = payload.get("id") or (
            self._slugify_id(payload["name"]) if payload.get("name") else f"provider-{uuid.uuid4().hex[:8]}"
        )
        existing = self._providers.get(provider_id)

        merged: dict[str, Any] = {}
        if preset:
            merged.update(
                {
                    "name": preset["name"],
                    "protocol": preset["protocol"],
                    "base_url": preset["base_url"],
                    "default_model": preset["default_model"],
                }
            )
        if existing:
            merged.update(existing.to_storage_dict(include_api_key=True))

        # Preserve existing api_key unless explicitly replaced
        explicit_api_key = "api_key" in payload and payload["api_key"] is not None
        if not explicit_api_key:
            payload.pop("api_key", None)

        # Preserve existing masked headers so UI updates don't overwrite secrets with "***"
        if isinstance(payload.get("headers"), dict) and existing:
            merged_headers = dict(existing.headers)
            for hk, hv in payload["headers"].items():
                val_s = str(hv)
                if hk in existing.headers and (val_s == "***" or val_s == mask_api_key(existing.headers[hk])):
                    continue
                merged_headers[hk] = val_s
            payload["headers"] = merged_headers

        merged.update(payload)
        merged["id"] = provider_id
        merged.setdefault("name", provider_id)
        if "protocol" not in merged:
            raise ValueError("Provider configuration requires 'protocol'")

        config = InferenceProviderConfig(**merged)
        validate_provider_url(config.base_url, config.protocol, provider_id=config.id)
        self._providers[config.id] = config
        self._persisted_ids.add(config.id)
        if explicit_api_key:
            if config.api_key:
                self._user_configured_keys.add(config.id)
            else:
                self._user_configured_keys.discard(config.id)

        self._save()
        return config

    def remove_provider(self, provider_id: str) -> bool:
        """Remove a provider by ID and persist the change."""
        if provider_id not in self._providers:
            return False
        del self._providers[provider_id]
        self._persisted_ids.discard(provider_id)
        self._user_configured_keys.discard(provider_id)

        if self._active_provider_id == provider_id:
            if "ollama" in self._providers and self._providers["ollama"].enabled:
                self._active_provider_id = "ollama"
            else:
                enabled = [
                    p.id
                    for p in sorted(self._providers.values(), key=lambda p: (p.priority, p.id))
                    if p.enabled
                ]
                self._active_provider_id = enabled[0] if enabled else ""

        self._save()
        return True

    def set_active(self, provider_id: str) -> InferenceProviderConfig:
        """Set the active provider by ID and persist."""
        provider = self._providers.get(provider_id)
        if provider is None:
            raise KeyError(f"Inference provider '{provider_id}' not found")
        if not provider.enabled:
            raise ValueError(f"Inference provider '{provider_id}' is disabled")
        self._active_provider_id = provider_id
        self._persisted_ids.add(provider_id)
        self._save()
        return provider

    def _candidate_providers(
        self,
        provider_id: str | None = None,
        fallback: bool = True,
    ) -> list[InferenceProviderConfig]:
        """Build ordered list of enabled candidate providers."""
        primary = (
            self._providers.get(provider_id)
            if provider_id is not None
            else self.get_active_provider()
        )
        if provider_id is not None and primary is None:
            raise KeyError(f"Inference provider '{provider_id}' not found")

        candidates: list[InferenceProviderConfig] = []
        if primary and primary.enabled:
            candidates.append(primary)

        if fallback:
            primary_id = primary.id if primary else None
            others = [
                p
                for p in sorted(self._providers.values(), key=lambda p: (p.priority, p.id))
                if p.enabled and p.id != primary_id
            ]
            candidates.extend(others)
        return candidates

    def _resolve_provider_model(self, provider: InferenceProviderConfig, model: str | None) -> str:
        """Resolve requested model or fall back to provider's default_model."""
        if model and model != "default":
            return model
        if provider.default_model:
            return provider.default_model
        if provider.models:
            return provider.models[0]
        return "default"

    @staticmethod
    def _is_local_ollama(provider: InferenceProviderConfig) -> bool:
        """Return True only when provider uses Ollama protocol bound to localhost."""
        if provider.protocol != InferenceProtocol.OLLAMA:
            return False
        parsed = urlparse(provider.base_url or "")
        hostname = (parsed.hostname or "").strip().lower()
        return hostname in _LOCALHOST_HOSTS

    def _anonymize_outbound_messages(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Mask PII in outbound message content fields for non-local providers."""
        if not messages or self._is_local_ollama(provider):
            return messages

        anonymizer = get_anonymizer()
        sanitized: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                sanitized.append(msg)
                continue
            new_msg = dict(msg)
            content = new_msg.get("content")
            if isinstance(content, str) and content:
                masked, _ = anonymizer.anonymize(content)
                new_msg["content"] = masked
            elif isinstance(content, list):
                new_blocks: list[Any] = []
                for block in content:
                    if isinstance(block, str):
                        masked, _ = anonymizer.anonymize(block)
                        new_blocks.append(masked)
                    elif isinstance(block, dict) and isinstance(block.get("text"), str):
                        new_block = dict(block)
                        masked, _ = anonymizer.anonymize(new_block["text"])
                        new_block["text"] = masked
                        new_blocks.append(new_block)
                    else:
                        new_blocks.append(block)
                new_msg["content"] = new_blocks
            sanitized.append(new_msg)
        return sanitized

    async def complete(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        provider_id: str | None = None,
        fallback: bool = True,
        anonymize_outbound: bool = True,
    ) -> str:
        """Execute a chat completion with circuit breaking and automatic provider fallback."""
        candidates = self._candidate_providers(provider_id=provider_id, fallback=fallback)
        if not candidates:
            raise InferenceError("No enabled inference providers available")

        errors: list[str] = []
        for idx, provider in enumerate(candidates):
            cb = get_circuit_breaker(f"inference:{provider.id}")
            target_model = self._resolve_provider_model(provider, model if idx == 0 else None)
            outbound_messages = (
                self._anonymize_outbound_messages(provider, messages)
                if anonymize_outbound
                else messages
            )
            try:
                return await cb.call(
                    self._complete_single,
                    provider,
                    outbound_messages,
                    target_model,
                    temperature,
                    max_tokens,
                )
            except CircuitBreakerOpenError as exc:
                logger.warning(f"Skipping provider '{provider.id}' (circuit open): {exc}")
                errors.append(f"{provider.id}: circuit open")
            except Exception as exc:
                logger.warning(f"Provider '{provider.id}' failed: {exc}")
                errors.append(f"{provider.id}: {exc}")

        raise InferenceError(f"All inference providers failed: {'; '.join(errors)}")

    async def stream(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        provider_id: str | None = None,
        fallback: bool = True,
        anonymize_outbound: bool = True,
    ) -> AsyncGenerator[str, None]:
        """Stream completion chunks with circuit breaking and pre-yield fallback."""
        candidates = self._candidate_providers(provider_id=provider_id, fallback=fallback)
        if not candidates:
            raise InferenceError("No enabled inference providers available")

        errors: list[str] = []
        for idx, provider in enumerate(candidates):
            cb = get_circuit_breaker(f"inference:{provider.id}")
            if not cb.is_available():
                errors.append(f"{provider.id}: circuit open")
                continue

            target_model = self._resolve_provider_model(provider, model if idx == 0 else None)
            outbound_messages = (
                self._anonymize_outbound_messages(provider, messages)
                if anonymize_outbound
                else messages
            )
            yielded_any = False
            try:
                async for chunk in self._stream_single(
                    provider,
                    outbound_messages,
                    target_model,
                    temperature,
                    max_tokens,
                ):
                    if chunk:
                        yielded_any = True
                        yield chunk
                await cb.record_success()
                return
            except Exception as exc:
                await cb.record_failure()
                errors.append(f"{provider.id}: {exc}")
                logger.warning(f"Streaming provider '{provider.id}' failed: {exc}")
                if yielded_any:
                    raise InferenceError(
                        f"Stream interrupted on provider '{provider.id}': {exc}"
                    ) from exc

        raise InferenceError(f"All streaming inference providers failed: {'; '.join(errors)}")

    async def _complete_single(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        """Dispatch a non-streaming completion for a specific provider protocol."""
        validate_provider_url(provider.base_url, provider.protocol, provider_id=provider.id)
        proto = provider.protocol
        if proto == InferenceProtocol.OLLAMA:
            return await self._complete_ollama(provider, messages, model, temperature, max_tokens)
        if proto == InferenceProtocol.OPENAI_COMPATIBLE:
            return await self._complete_openai(provider, messages, model, temperature, max_tokens)
        if proto == InferenceProtocol.ANTHROPIC:
            return await self._complete_anthropic(provider, messages, model, temperature, max_tokens)
        if proto == InferenceProtocol.GEMINI:
            return await self._complete_gemini(provider, messages, model, temperature, max_tokens)
        if proto == InferenceProtocol.CUSTOM_HTTP:
            return await self._complete_custom_http(provider, messages, model, temperature, max_tokens)
        raise InferenceError(f"Unsupported inference protocol: {proto}")

    async def _stream_single(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> AsyncGenerator[str, None]:
        """Dispatch a streaming completion for a specific provider protocol."""
        validate_provider_url(provider.base_url, provider.protocol, provider_id=provider.id)
        proto = provider.protocol
        if proto == InferenceProtocol.OLLAMA:
            async for chunk in self._stream_ollama(provider, messages, model, temperature, max_tokens):
                yield chunk
            return
        if proto == InferenceProtocol.OPENAI_COMPATIBLE:
            async for chunk in self._stream_openai(provider, messages, model, temperature, max_tokens):
                yield chunk
            return
        if proto == InferenceProtocol.ANTHROPIC:
            async for chunk in self._stream_anthropic(provider, messages, model, temperature, max_tokens):
                yield chunk
            return
        if proto == InferenceProtocol.GEMINI:
            async for chunk in self._stream_gemini(provider, messages, model, temperature, max_tokens):
                yield chunk
            return
        if proto == InferenceProtocol.CUSTOM_HTTP:
            text = await self._complete_custom_http(provider, messages, model, temperature, max_tokens)
            if text:
                yield text
            return
        raise InferenceError(f"Unsupported inference protocol: {proto}")

    # ------------------------------------------------------------------
    # Protocol implementations
    # ------------------------------------------------------------------

    async def _complete_ollama(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        headers = _format_headers(provider.headers, provider.api_key, model)
        if provider.api_key and "Authorization" not in headers:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
            **provider.extra_params,
        }
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            resp = await client.post(
                f"{provider.base_url}/api/chat",
                headers=headers or None,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            if "message" in data and "content" in data["message"]:
                return data["message"]["content"]
            if "response" in data:
                return data["response"]
            raise InferenceError(f"Unexpected Ollama response: {data}")

    async def _stream_ollama(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> AsyncGenerator[str, None]:
        headers = _format_headers(provider.headers, provider.api_key, model)
        if provider.api_key and "Authorization" not in headers:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature, "num_predict": max_tokens},
            **provider.extra_params,
        }
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            async with client.stream(
                "POST",
                f"{provider.base_url}/api/chat",
                headers=headers or None,
                json=payload,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    chunk = data.get("message", {}).get("content") or data.get("response", "")
                    if chunk:
                        yield chunk
                    if data.get("done"):
                        break

    async def _complete_openai(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        headers = {"Content-Type": "application/json"}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        headers.update(_format_headers(provider.headers, provider.api_key, model))

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
            **provider.extra_params,
        }
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            resp = await client.post(
                f"{provider.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices", [])
            if choices:
                msg = choices[0].get("message") or {}
                if "content" in msg and msg["content"] is not None:
                    return msg["content"]
                if "text" in choices[0]:
                    return choices[0]["text"]
            raise InferenceError(f"Unexpected OpenAI-compatible response: {data}")

    async def _stream_openai(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> AsyncGenerator[str, None]:
        headers = {"Content-Type": "application/json"}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        headers.update(_format_headers(provider.headers, provider.api_key, model))

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            **provider.extra_params,
        }
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            async with client.stream(
                "POST",
                f"{provider.base_url}/chat/completions",
                headers=headers,
                json=payload,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    stripped = line.strip()
                    if not stripped or not stripped.startswith("data:"):
                        continue
                    data_str = stripped[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk_data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk_data.get("choices", [])
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content") or choices[0].get("text") or ""
                    if text:
                        yield text

    def _build_anthropic_payload(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
        stream: bool,
    ) -> tuple[dict[str, str], dict[str, Any]]:
        base = provider.base_url or PROVIDER_PRESETS["anthropic"]["base_url"]
        _ = base  # used by caller
        system_prompt, non_system, prompt = _split_messages(messages)
        if not non_system:
            non_system = [{"role": "user", "content": prompt}]

        headers = {
            "Content-Type": "application/json",
            "x-api-key": provider.api_key,
            "anthropic-version": "2023-06-01",
        }
        headers.update(_format_headers(provider.headers, provider.api_key, model))

        payload: dict[str, Any] = {
            "model": model,
            "messages": non_system,
            "max_tokens": max_tokens,
            "temperature": temperature,
            **provider.extra_params,
        }
        if system_prompt:
            payload["system"] = system_prompt
        if stream:
            payload["stream"] = True
        return headers, payload

    async def _complete_anthropic(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        base_url = provider.base_url or PROVIDER_PRESETS["anthropic"]["base_url"]
        headers, payload = self._build_anthropic_payload(
            provider, messages, model, temperature, max_tokens, stream=False
        )
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            resp = await client.post(
                f"{base_url}/messages",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            blocks = data.get("content", [])
            texts = [
                b.get("text", "")
                for b in blocks
                if isinstance(b, dict) and b.get("type") == "text"
            ]
            if texts:
                return "".join(texts)
            raise InferenceError(f"Unexpected Anthropic response: {data}")

    async def _stream_anthropic(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> AsyncGenerator[str, None]:
        base_url = provider.base_url or PROVIDER_PRESETS["anthropic"]["base_url"]
        headers, payload = self._build_anthropic_payload(
            provider, messages, model, temperature, max_tokens, stream=True
        )
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            async with client.stream(
                "POST",
                f"{base_url}/messages",
                headers=headers,
                json=payload,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    stripped = line.strip()
                    if not stripped or not stripped.startswith("data:"):
                        continue
                    data_str = stripped[5:].strip()
                    try:
                        event = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    event_type = event.get("type")
                    if event_type == "content_block_delta":
                        text = event.get("delta", {}).get("text", "")
                        if text:
                            yield text
                    elif event_type == "message_stop":
                        break

    def _build_gemini_payload(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> tuple[dict[str, str], dict[str, Any]]:
        system_prompt, non_system, prompt = _split_messages(messages)
        if not non_system:
            non_system = [{"role": "user", "content": prompt}]

        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": str(m.get("content", ""))}],
            }
            for m in non_system
        ]

        headers = {"Content-Type": "application/json"}
        if provider.api_key:
            headers["x-goog-api-key"] = provider.api_key
        headers.update(_format_headers(provider.headers, provider.api_key, model))

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
            **provider.extra_params,
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        return headers, payload

    @staticmethod
    def _extract_gemini_text(data: dict[str, Any]) -> str:
        candidates = data.get("candidates", [])
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts if isinstance(p, dict))

    async def _complete_gemini(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        base_url = provider.base_url or PROVIDER_PRESETS["gemini"]["base_url"]
        headers, payload = self._build_gemini_payload(
            provider, messages, model, temperature, max_tokens
        )
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            resp = await client.post(
                f"{base_url}/models/{model}:generateContent",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            text = self._extract_gemini_text(data)
            if text or data.get("candidates"):
                return text
            raise InferenceError(f"Unexpected Gemini response: {data}")

    async def _stream_gemini(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> AsyncGenerator[str, None]:
        base_url = provider.base_url or PROVIDER_PRESETS["gemini"]["base_url"]
        headers, payload = self._build_gemini_payload(
            provider, messages, model, temperature, max_tokens
        )
        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            async with client.stream(
                "POST",
                f"{base_url}/models/{model}:streamGenerateContent?alt=sse",
                headers=headers,
                json=payload,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    if stripped.startswith("data:"):
                        stripped = stripped[5:].strip()
                    if stripped == "[DONE]":
                        break
                    try:
                        chunk_data = json.loads(stripped)
                    except json.JSONDecodeError:
                        continue
                    text = self._extract_gemini_text(chunk_data)
                    if text:
                        yield text

    async def _complete_custom_http(
        self,
        provider: InferenceProviderConfig,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        if not provider.base_url:
            raise InferenceError(f"Custom HTTP provider '{provider.id}' has no base_url configured")

        headers = {"Content-Type": "application/json"}
        if provider.api_key and not any(k.lower() == "authorization" for k in provider.headers):
            # Only inject Bearer if caller did not configure custom header placeholders
            has_key_placeholder = any("{api_key}" in str(v) for v in provider.headers.values())
            if not has_key_placeholder:
                headers["Authorization"] = f"Bearer {provider.api_key}"
        headers.update(_format_headers(provider.headers, provider.api_key, model))

        payload = _build_custom_payload(
            provider.request_template,
            messages,
            model,
            temperature,
            max_tokens,
            provider.extra_params,
        )

        async with httpx.AsyncClient(timeout=provider.timeout) as client:
            resp = await client.request(
                provider.http_method,
                provider.base_url,
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            try:
                data = resp.json()
            except ValueError:
                return resp.text
            return _extract_custom_response(data, provider.response_path)

    # ------------------------------------------------------------------
    # Model discovery & health probe
    # ------------------------------------------------------------------

    async def _probe_models(self, provider: InferenceProviderConfig) -> list[str]:
        """Attempt to fetch available models for protocols that expose a models endpoint."""
        headers = _format_headers(provider.headers, provider.api_key, provider.default_model)
        try:
            async with httpx.AsyncClient(timeout=min(provider.timeout, 10.0)) as client:
                if provider.protocol == InferenceProtocol.OLLAMA:
                    resp = await client.get(f"{provider.base_url}/api/tags", headers=headers or None)
                    resp.raise_for_status()
                    data = resp.json()
                    return [m["name"] for m in data.get("models", []) if "name" in m]
                if provider.protocol == InferenceProtocol.OPENAI_COMPATIBLE:
                    if provider.api_key and "Authorization" not in headers:
                        headers["Authorization"] = f"Bearer {provider.api_key}"
                    resp = await client.get(f"{provider.base_url}/models", headers=headers)
                    resp.raise_for_status()
                    data = resp.json()
                    return [m["id"] for m in data.get("data", []) if "id" in m]
        except Exception as exc:
            logger.debug(f"Model probe skipped/failed for '{provider.id}': {exc}")
        return list(provider.models)

    async def test_provider(
        self,
        provider_id_or_config: str | dict[str, Any] | InferenceProviderConfig,
    ) -> dict[str, Any]:
        """Probe a provider's model listing and short completion, returning latency & status."""
        start = time.perf_counter()
        models: list[str] = []
        sample_response: str | None = None

        try:
            if isinstance(provider_id_or_config, str):
                provider = self.get_provider(provider_id_or_config)
                if provider is None:
                    return {
                        "ok": False,
                        "latency_ms": round((time.perf_counter() - start) * 1000.0, 2),
                        "models": [],
                        "sample_response": None,
                        "error": f"Provider '{provider_id_or_config}' not found",
                    }
            elif isinstance(provider_id_or_config, dict):
                provider = InferenceProviderConfig(**provider_id_or_config)
            elif isinstance(provider_id_or_config, InferenceProviderConfig):
                provider = provider_id_or_config
            else:
                raise TypeError("Expected provider ID, dict, or InferenceProviderConfig")

            validate_provider_url(provider.base_url, provider.protocol, provider_id=provider.id)
            models = await self._probe_models(provider)
            target_model = self._resolve_provider_model(provider, None)
            sample_response = await self._complete_single(
                provider,
                [{"role": "user", "content": "Reply with OK"}],
                target_model,
                0.0,
                16,
            )
            return {
                "ok": True,
                "latency_ms": round((time.perf_counter() - start) * 1000.0, 2),
                "models": models,
                "sample_response": sample_response,
                "error": None,
            }
        except Exception as exc:
            return {
                "ok": False,
                "latency_ms": round((time.perf_counter() - start) * 1000.0, 2),
                "models": models,
                "sample_response": sample_response,
                "error": redact_secrets(str(exc)),
            }


_global_inference_manager: Optional[InferenceManager] = None


def get_inference_manager() -> InferenceManager:
    """Return global singleton InferenceManager."""
    global _global_inference_manager
    if _global_inference_manager is None:
        _global_inference_manager = InferenceManager()
    return _global_inference_manager


def reset_inference_manager() -> None:
    """Reset global InferenceManager singleton (useful in tests or config reloads)."""
    global _global_inference_manager
    _global_inference_manager = None


__all__ = [
    "InferenceError",
    "InferenceManager",
    "InferenceProtocol",
    "InferenceProviderConfig",
    "PROVIDER_PRESETS",
    "get_inference_manager",
    "mask_api_key",
    "reset_inference_manager",
]
