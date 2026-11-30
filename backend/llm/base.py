"""
Base LLM Client Abstract Class
==============================
Defines the interface all LLM providers must implement.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Optional
from enum import Enum
import json


class ModelType(str, Enum):
    """Supported model types"""
    CHAT = "chat"
    COMPLETION = "completion"
    EMBEDDING = "embedding"
    VISION = "vision"
    TOOL_USE = "tool_use"


@dataclass
class Message:
    """Chat message"""
    role: str  # system, user, assistant, tool
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None
    tool_calls: Optional[list["ToolCall"]] = None

    def to_dict(self) -> dict:
        d = {"role": self.role, "content": self.content}
        if self.name:
            d["name"] = self.name
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.tool_calls:
            d["tool_calls"] = [tc.to_dict() for tc in self.tool_calls]
        return d

    @classmethod
    def system(cls, content: str) -> "Message":
        return cls(role="system", content=content)

    @classmethod
    def user(cls, content: str) -> "Message":
        return cls(role="user", content=content)

    @classmethod
    def assistant(cls, content: str, tool_calls: Optional[list["ToolCall"]] = None) -> "Message":
        return cls(role="assistant", content=content, tool_calls=tool_calls)

    @classmethod
    def tool(cls, content: str, tool_call_id: str, name: str) -> "Message":
        return cls(role="tool", content=content, tool_call_id=tool_call_id, name=name)


@dataclass
class ToolCall:
    """Tool/function call"""
    id: str
    name: str
    arguments: dict

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": "function",
            "function": {
                "name": self.name,
                "arguments": json.dumps(self.arguments)
            }
        }


@dataclass
class LLMResponse:
    """Standardized LLM response"""
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    usage: dict = field(default_factory=dict)
    finish_reason: str = "stop"
    latency_ms: float = 0.0

    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


@dataclass
class ModelConfig:
    """Model configuration"""
    name: str
    type: ModelType = ModelType.CHAT
    context_window: int = 4096
    max_tokens: int = 2048
    temperature: float = 0.7
    top_p: float = 0.9
    supports_tools: bool = False
    supports_vision: bool = False
    supports_streaming: bool = True
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0
    metadata: dict = field(default_factory=dict)


class LLMClient(ABC):
    """Abstract base class for LLM clients"""

    def __init__(self, config: ModelConfig):
        self.config = config
        self._model = config.name

    @property
    @abstractmethod
    def provider(self) -> str:
        """Provider name (ollama, openai, anthropic)"""
        pass

    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        stream: bool = False,
        **kwargs
    ) -> LLMResponse:
        """
        Generate completion from messages.

        Args:
            messages: List of messages
            tools: Optional tool definitions (OpenAI format)
            stream: Whether to stream response
            **kwargs: Provider-specific options

        Returns:
            LLMResponse with content and optional tool calls
        """
        pass

    @abstractmethod
    async def stream_complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        **kwargs
    ) -> AsyncGenerator[LLMResponse, None]:
        """Stream completion chunks"""
        pass

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for texts"""
        pass

    @abstractmethod
    async def list_models(self) -> list[ModelConfig]:
        """List available models"""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check if service is available"""
        pass

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Estimate cost in USD"""
        return (
            (input_tokens / 1000) * self.config.cost_per_1k_input +
            (output_tokens / 1000) * self.config.cost_per_1k_output
        )

    def format_tools(self, tools: list[dict]) -> list[dict]:
        """Format tools for provider (override if needed)"""
        return tools


class LLMError(Exception):
    """Base LLM error"""
    def __init__(self, message: str, provider: str, model: str = ""):
        self.provider = provider
        self.model = model
        super().__init__(f"[{provider}] {message}")


class RateLimitError(LLMError):
    """Rate limit exceeded"""
    def __init__(self, message: str, provider: str, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(message, provider)


class AuthenticationError(LLMError):
    """Authentication failed"""
    pass


class ModelNotFoundError(LLMError):
    """Model not available"""
    pass


class ContextWindowError(LLMError):
    """Context window exceeded"""
    pass