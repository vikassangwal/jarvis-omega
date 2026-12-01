"""
JARVIS OMEGA - OpenAI Client
OpenAI and OpenAI-compatible API client
"""

import os
from typing import Any, AsyncIterator, Optional

import httpx

from .base import LLMClient, LLMConfig, Message, CompletionResponse
from .models import ModelRegistry, get_model_registry, ModelCapability


class OpenAIClient(LLMClient):
    """OpenAI LLM client"""

    def __init__(
        self,
        config: LLMConfig,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ):
        super().__init__(config)
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError("OpenAI API key required. Set OPENAI_API_KEY env var or pass api_key.")
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self._client: Optional[httpx.AsyncClient] = None
        self._registry = get_model_registry()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=httpx.Timeout(self.config.timeout),
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """Convert Message objects to OpenAI format"""
        return [msg.to_dict() for msg in messages]

    async def complete(
        self,
        messages: list[Message],
        config: Optional[LLMConfig] = None,
        tools: Optional[list[dict]] = None,
        tool_choice: Optional[str | dict] = None,
    ) -> CompletionResponse:
        """Generate completion via OpenAI"""
        merged_config = self._merge_config(config)
        client = await self._get_client()

        payload = {
            "model": merged_config.model,
            "messages": self._convert_messages(messages),
            "temperature": merged_config.temperature,
            "top_p": merged_config.top_p,
            "max_tokens": merged_config.max_tokens,
            "stream": False,
        }

        if merged_config.stop:
            payload["stop"] = merged_config.stop
        if merged_config.frequency_penalty != 0:
            payload["frequency_penalty"] = merged_config.frequency_penalty
        if merged_config.presence_penalty != 0:
            payload["presence_penalty"] = merged_config.presence_penalty
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice

        # Add extra params
        payload.update(merged_config.extra_params)

        for attempt in range(merged_config.max_retries):
            try:
                response = await client.post("/chat/completions", json=payload)
                response.raise_for_status()
                data = response.json()

                choice = data["choices"][0]
                message = choice["message"]
                content = message.get("content", "") or ""
                tool_calls = message.get("tool_calls")

                usage = data.get("usage", {})
                usage_dict = {
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                }

                return CompletionResponse(
                    content=content,
                    model=merged_config.model,
                    usage=usage_dict,
                    finish_reason=choice.get("finish_reason"),
                    tool_calls=tool_calls,
                    raw_response=data,
                )

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:  # Rate limit
                    await asyncio.sleep(2 ** attempt * 2)
                    continue
                if e.response.status_code == 401:
                    raise ValueError("Invalid OpenAI API key")
                if e.response.status_code == 404:
                    raise ValueError(f"Model '{merged_config.model}' not found")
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
        """Stream completion tokens from OpenAI"""
        merged_config = self._merge_config(config)
        client = await self._get_client()

        payload = {
            "model": merged_config.model,
            "messages": self._convert_messages(messages),
            "temperature": merged_config.temperature,
            "top_p": merged_config.top_p,
            "max_tokens": merged_config.max_tokens,
            "stream": True,
        }

        if merged_config.stop:
            payload["stop"] = merged_config.stop
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice

        payload.update(merged_config.extra_params)

        async with client.stream("POST", "/chat/completions", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                if line.strip() == "data: [DONE]":
                    break
                try:
                    data = json.loads(line[6:])
                    delta = data["choices"][0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        yield content
                except json.JSONDecodeError:
                    continue

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings using OpenAI"""
        client = await self._get_client()

        # Use embedding model if current model doesn't support embeddings
        model_config = self._registry.get(self.config.model)
        embed_model = self.config.model
        if model_config and not model_config.supports(ModelCapability.EMBEDDING):
            best_embed = self._registry.get_embedding_model(prefer_local=False)
            if best_embed:
                embed_model = best_embed.name

        # OpenAI supports batch embeddings
        payload = {"model": embed_model, "input": texts}
        response = await client.post("/embeddings", json=payload)
        response.raise_for_status()
        data = response.json()

        return [item["embedding"] for item in data["data"]]

    async def health_check(self) -> bool:
        """Check if OpenAI API is accessible"""
        try:
            client = await self._get_client()
            response = await client.get("/models", timeout=10.0)
            return response.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        """List available models from OpenAI"""
        try:
            client = await self._get_client()
            response = await client.get("/models")
            response.raise_for_status()
            data = response.json()
            return [model["id"] for model in data.get("data", [])]
        except Exception:
            return []


# Import json for stream parsing
import json
import asyncio