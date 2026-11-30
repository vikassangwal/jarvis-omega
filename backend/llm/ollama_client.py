"""
Ollama Client
=============
Local LLM inference via Ollama.
"""

import asyncio
import time
import json
from typing import AsyncGenerator, Optional
import httpx

from backend.llm.base import (
    LLMClient,
    LLMResponse,
    Message,
    ToolCall,
    ModelConfig,
    ModelType,
    RateLimitError,
    AuthenticationError,
    ModelNotFoundError,
    ContextWindowError,
)
from backend.llm.models import OLLAMA_MODELS


class OllamaClient(LLMClient):
    """Ollama local LLM client"""

    def __init__(
        self,
        config: ModelConfig,
        base_url: str = "http://localhost:11434",
        timeout: float = 120.0,
    ):
        super().__init__(config)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    @property
    def provider(self) -> str:
        return "ollama"

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _format_messages(self, messages: list[Message]) -> list[dict]:
        """Convert Message objects to Ollama format"""
        formatted = []
        for msg in messages:
            if msg.role == "tool":
                # Tool responses go as user messages with special prefix
                formatted.append({
                    "role": "user",
                    "content": f"[Tool Result: {msg.name}] {msg.content}"
                })
            else:
                formatted.append({
                    "role": msg.role,
                    "content": msg.content
                })
        return formatted

    def _format_tools(self, tools: list[dict]) -> list[dict]:
        """Convert OpenAI tool format to Ollama format"""
        ollama_tools = []
        for tool in tools:
            if tool.get("type") == "function":
                fn = tool["function"]
                ollama_tools.append({
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "parameters": fn.get("parameters", {})
                })
        return ollama_tools

    async def complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        stream: bool = False,
        **kwargs
    ) -> LLMResponse:
        """Generate completion via Ollama"""
        start_time = time.time()
        client = await self._get_client()

        ollama_messages = self._format_messages(messages)
        ollama_tools = self._format_tools(tools) if tools else None

        payload = {
            "model": self.config.name,
            "messages": ollama_messages,
            "stream": stream,
            "options": {
                "temperature": kwargs.get("temperature", self.config.temperature),
                "top_p": kwargs.get("top_p", self.config.top_p),
                "num_predict": kwargs.get("max_tokens", self.config.max_tokens),
            }
        }

        if ollama_tools:
            payload["tools"] = ollama_tools

        try:
            if stream:
                return await self._stream_complete(client, payload, start_time)

            response = await client.post("/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()

            return self._parse_response(data, time.time() - start_time)

        except httpx.HTTPStatusError as e:
            await self._handle_error(e)
        except httpx.RequestError as e:
            raise OllamaClientError(f"Connection failed: {e}", self.config.name)

    async def _stream_complete(
        self,
        client: httpx.AsyncClient,
        payload: dict,
        start_time: float
    ) -> LLMResponse:
        """Handle streaming response"""
        full_content = ""
        tool_calls = []

        async with client.stream("POST", "/api/chat", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                try:
                    data = json.loads(line)
                    chunk = self._parse_stream_chunk(data)
                    if chunk:
                        full_content += chunk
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

    def _parse_stream_chunk(self, data: dict) -> str:
        """Parse streaming chunk"""
        if "message" in data and "content" in data["message"]:
            return data["message"]["content"]
        return ""

    def _parse_response(self, data: dict, latency: float) -> LLMResponse:
        """Parse non-streaming response"""
        message = data.get("message", {})
        content = message.get("content", "")

        # Parse tool calls if present
        tool_calls = []
        if "tool_calls" in message:
            for tc in message["tool_calls"]:
                tool_calls.append(ToolCall(
                    id=tc.get("id", ""),
                    name=tc.get("function", {}).get("name", ""),
                    arguments=tc.get("function", {}).get("arguments", {})
                ))

        usage = {}
        if "prompt_eval_count" in data:
            usage["prompt_tokens"] = data["prompt_eval_count"]
        if "eval_count" in data:
            usage["completion_tokens"] = data["eval_count"]

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=self.config.name,
            usage=usage,
            finish_reason=data.get("done_reason", "stop"),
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

        ollama_messages = self._format_messages(messages)
        ollama_tools = self._format_tools(tools) if tools else None

        payload = {
            "model": self.config.name,
            "messages": ollama_messages,
            "stream": True,
            "options": {
                "temperature": kwargs.get("temperature", self.config.temperature),
                "top_p": kwargs.get("top_p", self.config.top_p),
                "num_predict": kwargs.get("max_tokens", self.config.max_tokens),
            }
        }

        if ollama_tools:
            payload["tools"] = ollama_tools

        try:
            async with client.stream("POST", "/api/chat", json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                        chunk_resp = self._parse_stream_response(data)
                        if chunk_resp:
                            yield chunk_resp
                    except json.JSONDecodeError:
                        continue
        except httpx.HTTPStatusError as e:
            await self._handle_error(e)

    def _parse_stream_response(self, data: dict) -> Optional[LLMResponse]:
        """Parse streaming response chunk"""
        if "message" not in data:
            return None

        message = data["message"]
        content = message.get("content", "")

        tool_calls = []
        if "tool_calls" in message:
            for tc in message["tool_calls"]:
                tool_calls.append(ToolCall(
                    id=tc.get("id", ""),
                    name=tc.get("function", {}).get("name", ""),
                    arguments=tc.get("function", {}).get("arguments", {})
                ))

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=self.config.name,
            finish_reason=data.get("done_reason", "stop") if data.get("done") else "streaming",
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings via Ollama"""
        client = await self._get_client()
        embeddings = []

        for text in texts:
            response = await client.post("/api/embeddings", json={
                "model": self.config.name,
                "prompt": text
            })
            response.raise_for_status()
            data = response.json()
            embeddings.append(data.get("embedding", []))

        return embeddings

    async def list_models(self) -> list[ModelConfig]:
        """List available Ollama models"""
        client = await self._get_client()
        response = await client.get("/api/tags")
        response.raise_for_status()
        data = response.json()

        models = []
        for m in data.get("models", []):
            name = m["name"]
            if name in OLLAMA_MODELS:
                models.append(OLLAMA_MODELS[name])
            else:
                # Unknown model - create basic config
                models.append(ModelConfig(
                    name=name,
                    type=ModelType.CHAT,
                    context_window=4096,
                    max_tokens=2048,
                ))
        return models

    async def health_check(self) -> bool:
        """Check if Ollama is running"""
        try:
            client = await self._get_client()
            response = await client.get("/api/tags", timeout=5.0)
            return response.status_code == 200
        except Exception:
            return False

    async def pull_model(self, model_name: str) -> bool:
        """Pull a model from Ollama registry"""
        client = await self._get_client()
        response = await client.post("/api/pull", json={"name": model_name}, timeout=300.0)
        return response.status_code == 200

    async def _handle_error(self, error: httpx.HTTPStatusError):
        """Handle HTTP errors"""
        status = error.response.status_code
        text = error.response.text

        if status == 401:
            raise AuthenticationError("Invalid API key", self.provider, self.config.name)
        elif status == 404:
            raise ModelNotFoundError(f"Model not found: {self.config.name}", self.provider, self.config.name)
        elif status == 429:
            raise RateLimitError("Rate limit exceeded", self.provider, self.config.name)
        elif status == 400 and "context" in text.lower():
            raise ContextWindowError("Context window exceeded", self.provider, self.config.name)
        else:
            raise OllamaClientError(f"HTTP {status}: {text}", self.config.name)


class OllamaClientError(Exception):
    """Ollama client error"""
    def __init__(self, message: str, model: str = ""):
        self.model = model
        super().__init__(f"[Ollama] {message}")