"""
OpenAI Client
=============
OpenAI API client for GPT models.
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
from backend.llm.models import OPENAI_MODELS


class OpenAIClient(LLMClient):
    """OpenAI API client"""

    def __init__(
        self,
        config: ModelConfig,
        api_key: Optional[str] = None,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 120.0,
        organization: Optional[str] = None,
    ):
        super().__init__(config)
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.organization = organization or os.getenv("OPENAI_ORG_ID")
        self._client: Optional[httpx.AsyncClient] = None

    @property
    def provider(self) -> str:
        return "openai"

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            if self.organization:
                headers["OpenAI-Organization"] = self.organization

            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=httpx.Timeout(self.timeout),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _format_messages(self, messages: list[Message]) -> list[dict]:
        """Convert Message objects to OpenAI format"""
        return [msg.to_dict() for msg in messages]

    async def complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        stream: bool = False,
        **kwargs
    ) -> LLMResponse:
        """Generate completion via OpenAI"""
        start_time = time.time()
        client = await self._get_client()

        openai_messages = self._format_messages(messages)

        payload = {
            "model": self.config.name,
            "messages": openai_messages,
            "stream": stream,
            "temperature": kwargs.get("temperature", self.config.temperature),
            "top_p": kwargs.get("top_p", self.config.top_p),
            "max_tokens": kwargs.get("max_tokens", self.config.max_tokens),
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = kwargs.get("tool_choice", "auto")

        try:
            if stream:
                return await self._stream_complete(client, payload, start_time)

            response = await client.post("/chat/completions", json=payload)
            response.raise_for_status()
            data = response.json()

            return self._parse_response(data, time.time() - start_time)

        except httpx.HTTPStatusError as e:
            await self._handle_error(e)
        except httpx.RequestError as e:
            raise OpenAIClientError(f"Connection failed: {e}", self.config.name)

    async def _stream_complete(
        self,
        client: httpx.AsyncClient,
        payload: dict,
        start_time: float
    ) -> LLMResponse:
        """Handle streaming response (collect all chunks)"""
        full_content = ""
        tool_calls: list[ToolCall] = []
        tool_calls_buffer: dict[int, dict] = {}

        async with client.stream("POST", "/chat/completions", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip() or not line.startswith("data: "):
                    continue
                if line.strip() == "data: [DONE]":
                    break

                try:
                    data = json.loads(line[6:])
                    chunk = self._parse_stream_chunk(data)
                    if chunk:
                        full_content += chunk.content
                        if chunk.tool_calls:
                            for tc in chunk.tool_calls:
                                tool_calls.append(tc)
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
        choices = data.get("choices", [])
        if not choices:
            return None

        delta = choices[0].get("delta", {})
        content = delta.get("content", "")

        tool_calls = []
        if "tool_calls" in delta:
            for tc in delta["tool_calls"]:
                index = tc.get("index", 0)
                if index not in tool_calls_buffer:
                    tool_calls_buffer[index] = {"id": "", "name": "", "arguments": ""}

                if "id" in tc:
                    tool_calls_buffer[index]["id"] = tc["id"]
                if "function" in tc:
                    fn = tc["function"]
                    if "name" in fn:
                        tool_calls_buffer[index]["name"] = fn["name"]
                    if "arguments" in fn:
                        tool_calls_buffer[index]["arguments"] += fn["arguments"]

        # Check if tool calls are complete
        if choices[0].get("finish_reason") == "tool_calls":
            for buf in tool_calls_buffer.values():
                try:
                    args = json.loads(buf["arguments"]) if buf["arguments"] else {}
                except json.JSONDecodeError:
                    args = {}
                tool_calls.append(ToolCall(
                    id=buf["id"],
                    name=buf["name"],
                    arguments=args
                ))

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=self.config.name,
        )

    def _parse_response(self, data: dict, latency: float) -> LLMResponse:
        """Parse non-streaming response"""
        choices = data.get("choices", [])
        if not choices:
            return LLMResponse(content="", model=self.config.name)

        message = choices[0].get("message", {})
        content = message.get("content", "") or ""

        # Parse tool calls
        tool_calls = []
        for tc in message.get("tool_calls", []):
            try:
                args = json.loads(tc["function"]["arguments"])
            except (json.JSONDecodeError, KeyError):
                args = {}
            tool_calls.append(ToolCall(
                id=tc["id"],
                name=tc["function"]["name"],
                arguments=args
            ))

        usage = data.get("usage", {})

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=self.config.name,
            usage=usage,
            finish_reason=choices[0].get("finish_reason", "stop"),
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

        openai_messages = self._format_messages(messages)

        payload = {
            "model": self.config.name,
            "messages": openai_messages,
            "stream": True,
            "temperature": kwargs.get("temperature", self.config.temperature),
            "top_p": kwargs.get("top_p", self.config.top_p),
            "max_tokens": kwargs.get("max_tokens", self.config.max_tokens),
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = kwargs.get("tool_choice", "auto")

        try:
            async with client.stream("POST", "/chat/completions", json=payload) as response:
                response.raise_for_status()
                tool_calls_buffer: dict[int, dict] = {}

                async for line in response.aiter_lines():
                    if not line.strip() or not line.startswith("data: "):
                        continue
                    if line.strip() == "data: [DONE]":
                        break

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
        """Generate embeddings via OpenAI"""
        client = await self._get_client()

        response = await client.post("/embeddings", json={
            "model": self.config.name,
            "input": texts
        })
        response.raise_for_status()
        data = response.json()

        return [item["embedding"] for item in data.get("data", [])]

    async def list_models(self) -> list[ModelConfig]:
        """List available OpenAI models"""
        client = await self._get_client()
        response = await client.get("/models")
        response.raise_for_status()
        data = response.json()

        models = []
        for m in data.get("data", []):
            name = m["id"]
            if name in OPENAI_MODELS:
                models.append(OPENAI_MODELS[name])
        return models

    async def health_check(self) -> bool:
        """Check if OpenAI API is accessible"""
        try:
            client = await self._get_client()
            response = await client.get("/models", timeout=10.0)
            return response.status_code == 200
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
            raise OpenAIClientError(f"HTTP {status}: {message}", self.config.name)


class OpenAIClientError(Exception):
    """OpenAI client error"""
    def __init__(self, message: str, model: str = ""):
        self.model = model
        super().__init__(f"[OpenAI] {message}")