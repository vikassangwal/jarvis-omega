"""
JARVIS OMEGA - Base LLM Client Interface
Abstract base class defining the contract for all LLM providers
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional, AsyncIterator
from enum import Enum


class MessageRole(str, Enum):
    """Message roles in conversation"""
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class Message:
    """Chat message"""
    role: MessageRole
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None
    tool_calls: Optional[list[dict]] = None

    @classmethod
    def system(cls, content: str) -> "Message":
        return cls(role=MessageRole.SYSTEM, content=content)

    @classmethod
    def user(cls, content: str) -> "Message":
        return cls(role=MessageRole.USER, content=content)

    @classmethod
    def assistant(cls, content: str, tool_calls: Optional[list[dict]] = None) -> "Message":
        return cls(role=MessageRole.ASSISTANT, content=content, tool_calls=tool_calls)

    @classmethod
    def tool(cls, content: str, tool_call_id: str, name: Optional[str] = None) -> "Message":
        return cls(role=MessageRole.TOOL, content=content, tool_call_id=tool_call_id, name=name)

    def to_dict(self) -> dict:
        """Convert to provider-agnostic dict"""
        d = {"role": self.role.value, "content": self.content}
        if self.name:
            d["name"] = self.name
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.tool_calls:
            d["tool_calls"] = self.tool_calls
        return d


@dataclass
class CompletionResponse:
    """LLM completion response"""
    content: str
    model: str
    usage: dict = field(default_factory=dict)  # prompt_tokens, completion_tokens, total_tokens
    finish_reason: Optional[str] = None
    tool_calls: Optional[list[dict]] = None
    raw_response: Optional[Any] = None

    def to_dict(self) -> dict:
        return {
            "content": self.content,
            "model": self.model,
            "usage": self.usage,
            "finish_reason": self.finish_reason,
            "tool_calls": self.tool_calls,
        }


@dataclass
class LLMConfig:
    """LLM client configuration"""
    model: str
    temperature: float = 0.7
    max_tokens: Optional[int] = None
    top_p: float = 1.0
    frequency_penalty: float = 0.0
    presence_penalty: float = 0.0
    stop: Optional[list[str]] = None
    stream: bool = False
    timeout: float = 120.0
    max_retries: int = 3
    extra_params: dict = field(default_factory=dict)


class LLMClient(ABC):
    """Abstract base class for LLM clients"""

    def __init__(self, config: LLMConfig):
        self.config = config
        self._model = config.model

    @property
    def model(self) -> str:
        return self._model

    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        config: Optional[LLMConfig] = None,
        tools: Optional[list[dict]] = None,
        tool_choice: Optional[str | dict] = None,
    ) -> CompletionResponse:
        """
        Generate a completion for the given messages.

        Args:
            messages: List of messages in conversation
            config: Optional override config
            tools: Available tools (OpenAI function calling format)
            tool_choice: Tool selection strategy

        Returns:
            CompletionResponse with content and metadata
        """
        pass

    @abstractmethod
    async def stream_complete(
        self,
        messages: list[Message],
        config: Optional[LLMConfig] = None,
        tools: Optional[list[dict]] = None,
        tool_choice: Optional[str | dict] = None,
    ) -> AsyncIterator[str]:
        """
        Stream completion tokens.

        Yields:
            Content chunks as they arrive
        """
        pass

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """
        Generate embeddings for texts.

        Args:
            texts: List of texts to embed

        Returns:
            List of embedding vectors
        """
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check if the LLM service is available"""
        pass

    @abstractmethod
    async def list_models(self) -> list[str]:
        """List available models"""
        pass

    def _merge_config(self, override: Optional[LLMConfig]) -> LLMConfig:
        """Merge override config with base config"""
        if override is None:
            return self.config
        # Create new config with overrides
        merged = LLMConfig(
            model=override.model or self.config.model,
            temperature=override.temperature if override.temperature != 0.7 else self.config.temperature,
            max_tokens=override.max_tokens if override.max_tokens is not None else self.config.max_tokens,
            top_p=override.top_p if override.top_p != 1.0 else self.config.top_p,
            frequency_penalty=override.frequency_penalty if override.frequency_penalty != 0.0 else self.config.frequency_penalty,
            presence_penalty=override.presence_penalty if override.presence_penalty != 0.0 else self.config.presence_penalty,
            stop=override.stop if override.stop is not None else self.config.stop,
            stream=override.stream if override.stream != False else self.config.stream,
            timeout=override.timeout if override.timeout != 120.0 else self.config.timeout,
            max_retries=override.max_retries if override.max_retries != 3 else self.config.max_retries,
            extra_params={**self.config.extra_params, **override.extra_params},
        )
        return merged