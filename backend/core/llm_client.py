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
from .inference_providers import InferenceManager, get_inference_manager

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
        local_only: bool = False,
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
            local_only=local_only,
        )

    def _resolve_manager_model(self, model: str | None) -> str | None:
        """Resolve model alias for non-Ollama InferenceManager providers."""
        if not model or model == "default":
            return None
        cfg = get_settings()
        local_defaults = {
            cfg.ollama.default_model,
            "llama3.2:latest",
            "llama3.2:3b",
            "qwen2.5:14b",
            "codellama:latest",
        }
        if model in cfg.agents:
            agent_model = cfg.agents[model].get("model")
            if agent_model and agent_model not in local_defaults:
                return agent_model
            return None
        return model

    def _should_route_via_manager(self, local_only: bool) -> tuple[InferenceManager | None, bool]:
        """Determine whether the request should route through InferenceManager."""
        if local_only:
            return None, False
        manager = get_inference_manager()
        active_id = getattr(manager, "active_provider_id", None)
        active_provider = manager.get_active_provider()
        if active_id and active_id != "ollama":
            return manager, True
        if active_provider is not None and active_provider.id != "ollama" and active_provider.enabled:
            return manager, True
        return manager, False

    @staticmethod
    def _first_non_ollama_provider(manager: InferenceManager) -> str | None:
        """Return the highest-priority enabled non-Ollama provider ID, if any."""
        for info in manager.list_providers(include_status=False):
            if info.get("id") != "ollama" and info.get("enabled", True):
                return info["id"]
        return None

    async def chat(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        local_only: bool = False,
    ) -> str:
        """Non-streaming chat completion via active provider or local Ollama with fallback."""
        manager, route_via_manager = self._should_route_via_manager(local_only)
        mgr_err: Exception | None = None
        if route_via_manager and manager is not None:
            try:
                return await manager.complete(
                    messages,
                    model=self._resolve_manager_model(model),
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            except Exception as err:
                mgr_err = err
                logger.warning(f"Active provider '{manager.active_provider_id}' failed, falling back to Ollama: {mgr_err}")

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
            if not local_only and manager is not None and not route_via_manager:
                fallback_id = self._first_non_ollama_provider(manager)
                if fallback_id:
                    try:
                        return await manager.complete(
                            messages,
                            model=self._resolve_manager_model(model),
                            temperature=temperature,
                            max_tokens=max_tokens,
                            provider_id=fallback_id,
                        )
                    except Exception as fb_err:
                        logger.warning(f"InferenceManager fallback '{fallback_id}' failed: {fb_err}")

            cfg = get_settings()
            if self.openai_api_key and cfg.security.cloud_api_allowed:
                return await self._openai_chat(messages, resolved_model, temperature, max_tokens)
            active_msg = f"Active provider '{manager.active_provider_id}' error: {mgr_err}; " if mgr_err else ""
            raise LLMClientError(
                f"{active_msg}Ollama fallback failed ({self.host}, model={resolved_model}): {ollama_err}"
            ) from ollama_err

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        local_only: bool = False,
    ) -> AsyncGenerator[str, None]:
        """Streaming chat completion via active provider or local Ollama with fallback."""
        manager, route_via_manager = self._should_route_via_manager(local_only)
        mgr_err: Exception | None = None
        if route_via_manager and manager is not None:
            yielded = False
            try:
                async for chunk in manager.stream(
                    messages,
                    model=self._resolve_manager_model(model),
                    temperature=temperature,
                    max_tokens=max_tokens,
                ):
                    yielded = True
                    yield chunk
                return
            except Exception as err:
                mgr_err = err
                if yielded:
                    raise LLMClientError(f"Provider stream interrupted: {mgr_err}") from mgr_err
                logger.warning(f"Active streaming provider '{manager.active_provider_id}' failed, falling back to Ollama: {mgr_err}")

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
            if not local_only and manager is not None and not route_via_manager:
                fallback_id = self._first_non_ollama_provider(manager)
                if fallback_id:
                    yielded_fb = False
                    try:
                        async for chunk in manager.stream(
                            messages,
                            model=self._resolve_manager_model(model),
                            temperature=temperature,
                            max_tokens=max_tokens,
                            provider_id=fallback_id,
                        ):
                            yielded_fb = True
                            yield chunk
                        return
                    except Exception as fb_err:
                        if yielded_fb:
                            raise LLMClientError(f"Fallback stream interrupted: {fb_err}") from fb_err
                        logger.warning(f"InferenceManager stream fallback '{fallback_id}' failed: {fb_err}")

            cfg = get_settings()
            if self.openai_api_key and cfg.security.cloud_api_allowed:
                text = await self._openai_chat(messages, resolved_model, temperature, max_tokens)
                yield text
                return
            active_msg = f"Active provider '{manager.active_provider_id}' error: {mgr_err}; " if mgr_err else ""
            raise LLMClientError(
                f"{active_msg}Ollama stream fallback failed ({self.host}, model={resolved_model}): {ollama_err}"
            ) from ollama_err

    async def generate_stream(
        self,
        prompt: str,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        system: str | None = None,
        local_only: bool = False,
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
            local_only=local_only,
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
