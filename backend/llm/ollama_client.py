"""
JARVIS OMEGA - Ollama Client
Local LLM client for Ollama (primary provider)
"""

import asyncio
import json
import os
from typing import Any, AsyncIterator, Optional

import httpx

from .base import LLMClient, LLMConfig, Message, CompletionResponse
from .models import ModelRegistry, get_model_registry


class OllamaClient(LLMClient):
    """Ollama LLM client for local models"""

    def __init__(self, config: LLMConfig, base_url: Optional[str] = None):
        super().__init__(config)
        self.base_url = base_url or os.getenv("OLLAMA_HOST", "http://localhost:11434")
        self._client: Optional[httpx.AsyncClient] = None
        self._registry = get_model_registry()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.config.timeout),
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """Convert Message objects to Ollama format"""
        return [msg.to_dict() for msg in messages]

    def _convert_tools(self, tools: Optional[list[dict]]) -> Optional[list[dict]]:
        """Convert OpenAI-style tools to Ollama format"""
        if not tools:
            return None
        # Ollama uses the same format as OpenAI for function calling
        return tools

    async def complete(
        self,
        messages: list[Message],
        config: Optional[LLMConfig] = None,
        tools: Optional[list[dict]] = None,
        tool_choice: Optional[str | dict] = None,
    ) -> CompletionResponse:
        """Generate completion via Ollama"""
        merged_config = self._merge_config(config)
        client = await self._get_client()

        payload = {
            "model": merged_config.model,
            "messages": self._convert_messages(messages),
            "stream": False,
            "options": {
                "temperature": merged_config.temperature,
                "top_p": merged_config.top_p,
                "num_predict": merged_config.max_tokens or -1,
                "stop": merged_config.stop or [],
            },
        }

        if tools:
            payload["tools"] = self._convert_tools(tools)
            if tool_choice:
                payload["tool_choice"] = tool_choice

        for attempt in range(merged_config.max_retries):
            try:
                response = await client.post("/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()

                message = data.get("message", {})
                content = message.get("content", "")
                tool_calls = message.get("tool_calls")

                usage = {
                    "prompt_tokens": data.get("prompt_eval_count", 0),
                    "completion_tokens": data.get("eval_count", 0),
                    "total_tokens": data.get("prompt_eval_count", 0) + data.get("eval_count", 0),
                }

                return CompletionResponse(
                    content=content,
                    model=merged_config.model,
                    usage=usage,
                    finish_reason=data.get("done_reason", "stop"),
                    tool_calls=tool_calls,
                    raw_response=data,
                )

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise ValueError(f"Model '{merged_config.model}' not found in Ollama. Run: ollama pull {merged_config.model}")
                if attempt == merged_config.max_retries - 1:
                    raise
                await asyncio.sleep(2 ** attempt)
            except Exception as e:
                if attempt == merged_config.max_retries - 1:
                    raise
                await asyncio.sleep(2 ** attempt)

        raise RuntimeError("Max retries exceeded")

    async def stream_complete(
        self,
        messages: list[Message],
        config: Optional[LLMConfig] = None,
        tools: Optional[list[dict]] = None,
        tool_choice: Optional[str | dict] = None,
    ) -> AsyncIterator[str]:
        """Stream completion tokens from Ollama"""
        merged_config = self._merge_config(config)
        client = await self._get_client()

        payload = {
            "model": merged_config.model,
            "messages": self._convert_messages(messages),
            "stream": True,
            "options": {
                "temperature": merged_config.temperature,
                "top_p": merged_config.top_p,
                "num_predict": merged_config.max_tokens or -1,
                "stop": merged_config.stop or [],
            },
        }

        if tools:
            payload["tools"] = self._convert_tools(tools)
            if tool_choice:
                payload["tool_choice"] = tool_choice

        async with client.stream("POST", "/api/chat", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    message = data.get("message", {})
                    content = message.get("content", "")
                    if content:
                        yield content
                    if data.get("done"):
                        break
                except json.JSONDecodeError:
                    continue

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings using Ollama"""
        client = await self._get_client()

        # Use embedding model if current model doesn't support embeddings
        model_config = self._registry.get(self.config.model)
        embed_model = self.config.model
        if model_config and not model_config.supports(ModelCapability.EMBEDDING):
            # Try to find an embedding model
            best_embed = self._registry.get_embedding_model(prefer_local=True)
            if best_embed:
                embed_model = best_embed.name

        embeddings = []
        for text in texts:
            payload = {"model": embed_model, "prompt": text}
            response = await client.post("/api/embeddings", json=payload)
            response.raise_for_status()
            data = response.json()
            embeddings.append(data.get("embedding", []))

        return embeddings

    async def health_check(self) -> bool:
        """Check if Ollama is running"""
        try:
            client = await self._get_client()
            response = await client.get("/api/tags", timeout=5.0)
            return response.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        """List available models in Ollama"""
        try:
            client = await self._get_client()
            response = await client.get("/api/tags")
            response.raise_for_status()
            data = response.json()
            return [model["name"] for model in data.get("models", [])]
        except Exception:
            return []

    async def pull_model(self, model_name: str) -> bool:
        """Pull a model from Ollama registry"""
        try:
            client = await self._get_client()
            response = await client.post("/api/pull", json={"name": model_name}, timeout=None)
            response.raise_for_status()
            return True
        except Exception:
            return False

    async def get_model_info(self, model_name: str) -> Optional[dict]:
        """Get model information from Ollama"""
        try:
            client = await self._get_client()
            response = await client.post("/api/show", json={"name": model_name})
            response.raise_for_status()
            return response.json()
        except Exception:
            return None