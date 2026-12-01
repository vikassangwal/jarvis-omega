"""
JARVIS OMEGA - Anthropic Client
Anthropic Claude API client
"""

import os
from typing import Any, AsyncIterator, Optional

import httpx

from .base import LLMClient, LLMConfig, Message, MessageRole, CompletionResponse
from .models import ModelRegistry, get_model_registry, ModelCapability


class AnthropicClient(LLMClient):
    """Anthropic LLM client"""

    def __init__(
        self,
        config: LLMConfig,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ):
        super().__init__(config)
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError("Anthropic API key required. Set ANTHROPIC_API_KEY env var or pass api_key.")
        self.base_url = base_url or os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
        self._client: Optional[httpx.AsyncClient] = None
        self._registry = get_model_registry()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                timeout=httpx.Timeout(self.config.timeout),
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _convert_messages(self, messages: list[Message]) -> tuple[Optional[str], list[dict]]:
        """Convert Message objects to Anthropic format (system prompt separate)"""
        system = None
        converted = []
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                system = msg.content
            else:
                converted.append({
                    "role": msg.role.value,
                    "content": msg.content,
                })
        return system, converted

    def _convert_tools(self, tools: Optional[list[dict]]) -> Optional[list[dict]]:
        """Convert OpenAI-style tools to Anthropic format"""
        if not tools:
            return None
        anthropic_tools = []
        for tool in tools:
            if tool.get("type") == "function":
                fn = tool["function"]
                anthropic_tools.append({
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                })
        return anthropic_tools if anthropic_tools else None

    async def complete(
        self,
        messages: list[Message],
        config: Optional[LLMConfig] = None,
        tools: Optional[list[dict]] = None,
        tool_choice: Optional[str | dict] = None,
    ) -> CompletionResponse:
        """Generate completion via Anthropic"""
        merged_config = self._merge_config(config)
        client = await self._get_client()

        system, converted_messages = self._convert_messages(messages)
        anthropic_tools = self._convert_tools(tools)

        payload = {
            "model": merged_config.model,
            "messages": converted_messages,
            "max_tokens": merged_config.max_tokens or 4096,
            "temperature": merged_config.temperature,
            "top_p": merged_config.top_p,
            "stream": False,
        }

        if system:
            payload["system"] = system
        if anthropic_tools:
            payload["tools"] = anthropic_tools
            if tool_choice:
                if tool_choice == "auto":
                    payload["tool_choice"] = {"type": "auto"}
                elif tool_choice == "any":
                    payload["tool_choice"] = {"type": "any"}
                elif isinstance(tool_choice, dict) and tool_choice.get("type") == "function":
                    payload["tool_choice"] = {"type": "tool", "name": tool_choice["function"]["name"]}

        # Add extra params
        payload.update(merged_config.extra_params)

        for attempt in range(merged_config.max_retries):
            try:
                response = await client.post("/v1/messages", json=payload)
                response.raise_for_status()
                data = response.json()

                content_blocks = data.get("content", [])
                text_content = ""
                tool_calls = []

                for block in content_blocks:
                    if block["type"] == "text":
                        text_content += block["text"]
                    elif block["type"] == "tool_use":
                        tool_calls.append({
                            "id": block["id"],
                            "type": "function",
                            "function": {
                                "name": block["name"],
                                "arguments": json.dumps(block["input"]),
                            },
                        })

                usage = data.get("usage", {})
                usage_dict = {
                    "prompt_tokens": usage.get("input_tokens", 0),
                    "completion_tokens": usage.get("output_tokens", 0),
                    "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
                }

                return CompletionResponse(
                    content=text_content,
                    model=merged_config.model,
                    usage=usage_dict,
                    finish_reason=data.get("stop_reason"),
                    tool_calls=tool_calls if tool_calls else None,
                    raw_response=data,
                )

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    await asyncio.sleep(2 ** attempt * 2)
                    continue
                if e.response.status_code == 401:
                    raise ValueError("Invalid Anthropic API key")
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
        """Stream completion tokens from Anthropic"""
        merged_config = self._merge_config(config)
        client = await self._get_client()

        system, converted_messages = self._convert_messages(messages)
        anthropic_tools = self._convert_tools(tools)

        payload = {
            "model": merged_config.model,
            "messages": converted_messages,
            "max_tokens": merged_config.max_tokens or 4096,
            "temperature": merged_config.temperature,
            "top_p": merged_config.top_p,
            "stream": True,
        }

        if system:
            payload["system"] = system
        if anthropic_tools:
            payload["tools"] = anthropic_tools

        payload.update(merged_config.extra_params)

        async with client.stream("POST", "/v1/messages", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                if line.strip() == "data: [DONE]":
                    break
                try:
                    data = json.loads(line[6:])
                    if data.get("type") == "content_block_delta":
                        delta = data.get("delta", {})
                        if delta.get("type") == "text_delta":
                            text = delta.get("text", "")
                            if text:
                                yield text
                except json.JSONDecodeError:
                    continue

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings - Anthropic doesn't have embeddings API, use OpenAI-compatible or local"""
        # Fallback to registry embedding model
        best_embed = self._registry.get_embedding_model(prefer_local=True)
        if best_embed and best_embed.provider.value == "ollama":
            # Use Ollama for embeddings
            from .ollama_client import OllamaClient
            ollama_config = LLMConfig(model=best_embed.name)
            ollama = OllamaClient(ollama_config)
            try:
                return await ollama.embed(texts)
            finally:
                await ollama.close()

        # No embeddings available
        return [[] for _ in texts]

    async def health_check(self) -> bool:
        """Check if Anthropic API is accessible"""
        try:
            client = await self._get_client()
            response = await client.get("/v1/models", timeout=10.0)
            return response.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        """List available models from Anthropic"""
        try:
            client = await self._get_client()
            response = await client.get("/v1/models")
            response.raise_for_status()
            data = response.json()
            return [model["id"] for model in data.get("data", [])]
        except Exception:
            return []


# Import json for tool calls
import json
import asyncio