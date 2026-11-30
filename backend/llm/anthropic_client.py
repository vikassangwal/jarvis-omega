"""
Anthropic Client
================
Anthropic API client for Claude models.
"""

import asyncio
import time
import json
import os
from typing import AsyncGenerator, Optional
import httpx

from backend.llm.base import (
    LLMClient,
    LLMResponse,
    Message,
    ToolCall,
    ModelConfig,
    RateLimitError,
    AuthenticationError,
    ModelNotFoundError,
    ContextWindowError,
)
from backend.llm.models import ANTHROPIC_MODELS


class AnthropicClient(LLMClient):
    """Anthropic API client"""

    def __init__(
        self,
        config: ModelConfig,
        api_key: Optional[str] = None,
        base_url: str = "https://api.anthropic.com/v1",
        timeout: float = 120.0,
    ):
        super().__init__(config)
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    @property
    def provider(self) -> str:
        return "anthropic"

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            headers = {
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }

            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=httpx.Timeout(self.timeout),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _format_messages(self, messages: list[Message]) -> tuple[str, list[dict]]:
        """Convert Message objects to Anthropic format (system prompt + messages)"""
        system_prompt = ""
        formatted = []

        for msg in messages:
            if msg.role == "system":
                system_prompt = msg.content
            elif msg.role == "tool":
                # Tool results as user messages
                formatted.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": msg.tool_call_id,
                            "content": msg.content
                        }
                    ]
                })
            else:
                content = msg.content
                if msg.tool_calls:
                    # Assistant with tool calls
                    tool_use_content = []
                    for tc in msg.tool_calls:
                        tool_use_content.append({
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.name,
                            "input": tc.arguments
                        })
                    formatted.append({
                        "role": "assistant",
                        "content": tool_use_content
                    })
                else:
                    formatted.append({
                        "role": msg.role,
                        "content": content
                    })

        return system_prompt, formatted

    def _format_tools(self, tools: list[dict]) -> list[dict]:
        """Convert OpenAI tool format to Anthropic format"""
        anthropic_tools = []
        for tool in tools:
            if tool.get("type") == "function":
                fn = tool["function"]
                anthropic_tools.append({
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {})
                })
        return anthropic_tools

    async def complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        stream: bool = False,
        **kwargs
    ) -> LLMResponse:
        """Generate completion via Anthropic"""
        start_time = time.time()
        client = await self._get_client()

        system_prompt, anthropic_messages = self._format_messages(messages)
        anthropic_tools = self._format_tools(tools) if tools else None

        payload = {
            "model": self.config.name,
            "messages": anthropic_messages,
            "max_tokens": kwargs.get("max_tokens", self.config.max_tokens),
            "temperature": kwargs.get("temperature", self.config.temperature),
            "top_p": kwargs.get("top_p", self.config.top_p),
        }

        if system_prompt:
            payload["system"] = system_prompt

        if anthropic_tools:
            payload["tools"] = anthropic_tools

        try:
            if stream:
                return await self._stream_complete(client, payload, start_time)

            response = await client.post("/messages", json=payload)
            response.raise_for_status()
            data = response.json()

            return self._parse_response(data, time.time() - start_time)

        except httpx.HTTPStatusError as e:
            await self._handle_error(e)
        except httpx.RequestError as e:
            raise AnthropicClientError(f"Connection failed: {e}", self.config.name)

    async def _stream_complete(
        self,
        client: httpx.AsyncClient,
        payload: dict,
        start_time: float
    ) -> LLMResponse:
        """Handle streaming response (collect all chunks)"""
        full_content = ""
        tool_calls: list[ToolCall] = []
        current_tool: Optional[dict] = None

        payload["stream"] = True

        async with client.stream("POST", "/messages", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip() or not line.startswith("data: "):
                    continue

                try:
                    data = json.loads(line[6:])
                    chunk = self._parse_stream_chunk(data)
                    if chunk:
                        full_content += chunk.content
                        if chunk.tool_calls:
                            tool_calls.extend(chunk.tool_calls)
                except json.JSONDecodeError:
                    continue

        latency = time.time() - start_time
        return LLMResponse(
            content=full_content,
            tool_calls=tool_calls,
            model=self.config.name,
            latency_ms=latency * 1000,
            finish_reason="stop"
        )

    def _parse_stream_chunk(self, data: dict) -> Optional[LLMResponse]:
        """Parse streaming chunk"""
        event_type = data.get("type", "")

        if event_type == "content_block_delta":
            delta = data.get("delta", {})
            if delta.get("type") == "text_delta":
                return LLMResponse(
                    content=delta.get("text", ""),
                    model=self.config.name,
                )
            elif delta.get("type") == "input_json_delta":
                # Tool call argument streaming
                pass

        elif event_type == "content_block_start":
            content_block = data.get("content_block", {})
            if content_block.get("type") == "tool_use":
                return LLMResponse(
                    content="",
                    tool_calls=[ToolCall(
                        id=content_block.get("id", ""),
                        name=content_block.get("name", ""),
                        arguments=content_block.get("input", {})
                    )],
                    model=self.config.name,
                )

        elif event_type == "message_stop":
            return LLMResponse(
                content="",
                model=self.config.name,
                finish_reason="stop"
            )

        return None

    def _parse_response(self, data: dict, latency: float) -> LLMResponse:
        """Parse non-streaming response"""
        content_blocks = data.get("content", [])
        text_content = ""
        tool_calls = []

        for block in content_blocks:
            if block.get("type") == "text":
                text_content += block.get("text", "")
            elif block.get("type") == "tool_use":
                tool_calls.append(ToolCall(
                    id=block.get("id", ""),
                    name=block.get("name", ""),
                    arguments=block.get("input", {})
                ))

        usage = data.get("usage", {})

        return LLMResponse(
            content=text_content,
            tool_calls=tool_calls,
            model=self.config.name,
            usage={
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
            },
            finish_reason=data.get("stop_reason", "stop"),
            latency_ms=latency * 1000,
        )

    async def stream_complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        **kwargs
    ) -> AsyncGenerator[LLMResponse, None]:
        """Stream completion chunks"""
        client = await self._get_client()

        system_prompt, anthropic_messages = self._format_messages(messages)
        anthropic_tools = self._format_tools(tools) if tools else None

        payload = {
            "model": self.config.name,
            "messages": anthropic_messages,
            "max_tokens": kwargs.get("max_tokens", self.config.max_tokens),
            "temperature": kwargs.get("temperature", self.config.temperature),
            "top_p": kwargs.get("top_p", self.config.top_p),
            "stream": True,
        }

        if system_prompt:
            payload["system"] = system_prompt

        if anthropic_tools:
            payload["tools"] = anthropic_tools

        try:
            async with client.stream("POST", "/messages", json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip() or not line.startswith("data: "):
                        continue

                    try:
                        data = json.loads(line[6:])
                        chunk = self._parse_stream_chunk(data)
                        if chunk:
                            yield chunk
                    except json.JSONDecodeError:
                        continue
        except httpx.HTTPStatusError as e:
            await self._handle_error(e)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Anthropic doesn't support embeddings directly"""
        raise NotImplementedError("Anthropic does not provide embeddings API. Use OpenAI or Ollama for embeddings.")

    async def list_models(self) -> list[ModelConfig]:
        """Anthropic doesn't have a list models endpoint"""
        return list(ANTHROPIC_MODELS.values())

    async def health_check(self) -> bool:
        """Check if Anthropic API is accessible"""
        try:
            # Anthropic doesn't have a simple health endpoint
            # Try a minimal request
            client = await self._get_client()
            response = await client.post("/messages", json={
                "model": self.config.name,
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 1
            }, timeout=10.0)
            return response.status_code in (200, 400)  # 400 = valid auth but bad request
        except httpx.HTTPStatusError as e:
            return e.response.status_code == 400  # Valid auth
        except Exception:
            return False

    async def _handle_error(self, error: httpx.HTTPStatusError):
        """Handle HTTP errors"""
        status = error.response.status_code
        try:
            error_data = error.response.json()
            message = error_data.get("error", {}).get("message", error.response.text)
        except Exception:
            message = error.response.text

        if status == 401:
            raise AuthenticationError(message, self.provider, self.config.name)
        elif status == 404:
            raise ModelNotFoundError(message, self.provider, self.config.name)
        elif status == 429:
            raise RateLimitError(message, self.provider, self.config.name)
        elif status == 400 and "context" in message.lower():
            raise ContextWindowError(message, self.provider, self.config.name)
        else:
            raise AnthropicClientError(f"HTTP {status}: {message}", self.config.name)


class AnthropicClientError(Exception):
    """Anthropic client error"""
    def __init__(self, message: str, model: str = ""):
        self.model = model
        super().__init__(f"[Anthropic] {message}")