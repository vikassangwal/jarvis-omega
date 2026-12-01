"""
JARVIS OMEGA - LLM Client (Ollama + OpenAI-Compatible)
======================================================
Provides async completion, chat, and streaming interfaces for Ollama
with automatic model alias resolution and optional OpenAI-compatible fallback.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, AsyncGenerator, Optional

import httpx

from config import get_settings

logger = logging.getLogger("jarvis.core.llm_client")


class LLMClientError(RuntimeError):
    """Raised when an LLM request cannot be completed."""


class OllamaClient:
    """Async Ollama client supporting chat, generate, streaming, and model resolution."""

    def __init__(
        self,
        host: str | None = None,
        default_model: str | None = None,
        timeout: float | None = None,
        openai_api_key: str | None = None,
        openai_base_url: str | None = None,
    ):
        cfg = get_settings()
        self.host = (host or cfg.ollama.host).rstrip("/")
        self.default_model = default_model or cfg.ollama.default_model
        self.timeout = timeout if timeout is not None else float(cfg.ollama.timeout)
        self.openai_api_key = openai_api_key or cfg.openai_api_key or os.getenv("OPENAI_API_KEY", "")
        self.openai_base_url = (openai_base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self._available_models_cache: list[str] = []

    def resolve_model(self, model: str | None) -> str:
        """Resolve logical agent model aliases (e.g. 'orchestrator', 'default') to actual model names."""
        cfg = get_settings()
        if not model or model == "default":
            target = self.default_model
        elif model in cfg.agents:
            target = cfg.agents[model].get("model") or self.default_model
        else:
            target = model

        if self._available_models_cache and target not in self._available_models_cache:
            # Check prefix match (e.g., 'llama3.2:latest' vs 'llama3.2:1b')
            base = target.split(":")[0]
            for m in self._available_models_cache:
                if m.split(":")[0] == base:
                    return m
            return self._available_models_cache[0]
        return target

    async def list_models(self) -> list[str]:
        """List locally available models from Ollama."""
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{self.host}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                models = [m["name"] for m in data.get("models", []) if "name" in m]
                self._available_models_cache = models
                return models
        except Exception as e:
            logger.debug(f"Could not list Ollama models at {self.host}: {e}")
            return []

    async def health_check(self) -> bool:
        """Check whether Ollama server is reachable."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.host}/api/tags")
                return resp.status_code == 200
        except Exception:
            return False

    async def generate(
        self,
        prompt: str,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        system: str | None = None,
    ) -> str:
        """Single-prompt text generation."""
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return await self.chat(
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def chat(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> str:
        """Non-streaming chat completion via Ollama (with optional OpenAI fallback)."""
        if not self._available_models_cache:
            await self.list_models()
        resolved_model = self.resolve_model(model)

        payload = {
            "model": resolved_model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(f"{self.host}/api/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()
                if "message" in data and "content" in data["message"]:
                    return data["message"]["content"]
                if "response" in data:
                    return data["response"]
                raise LLMClientError(f"Unexpected Ollama response format: {data}")
        except Exception as ollama_err:
            cfg = get_settings()
            if self.openai_api_key and cfg.security.cloud_api_allowed:
                return await self._openai_chat(messages, resolved_model, temperature, max_tokens)
            raise LLMClientError(
                f"Ollama request failed ({self.host}, model={resolved_model}): {ollama_err}"
            ) from ollama_err

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncGenerator[str, None]:
        """Streaming chat completion via Ollama."""
        if not self._available_models_cache:
            await self.list_models()
        resolved_model = self.resolve_model(model)

        payload = {
            "model": resolved_model,
            "messages": messages,
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", f"{self.host}/api/chat", json=payload) as resp:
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
        except Exception as ollama_err:
            cfg = get_settings()
            if self.openai_api_key and cfg.security.cloud_api_allowed:
                text = await self._openai_chat(messages, resolved_model, temperature, max_tokens)
                yield text
                return
            raise LLMClientError(
                f"Ollama stream failed ({self.host}, model={resolved_model}): {ollama_err}"
            ) from ollama_err

    async def generate_stream(
        self,
        prompt: str,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        system: str | None = None,
    ) -> AsyncGenerator[str, None]:
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        async for chunk in self.chat_stream(
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        ):
            yield chunk

    async def _openai_chat(
        self,
        messages: list[dict[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{self.openai_base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.openai_api_key}"},
                json={
                    "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]


_global_llm_client: Optional[OllamaClient] = None


def get_llm_client() -> OllamaClient:
    """Return global singleton OllamaClient."""
    global _global_llm_client
    if _global_llm_client is None:
        _global_llm_client = OllamaClient()
    return _global_llm_client


def reset_llm_client() -> None:
    """Reset singleton LLM client (useful when config changes or in tests)."""
    global _global_llm_client
    _global_llm_client = None


__all__ = [
    "OllamaClient",
    "LLMClientError",
    "get_llm_client",
    "reset_llm_client",
]
