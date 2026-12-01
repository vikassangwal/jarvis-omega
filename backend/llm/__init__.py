"""
JARVIS OMEGA - LLM Client Package
Provides unified interface for multiple LLM providers (Ollama, OpenAI, Anthropic)
"""

from .base import LLMClient, LLMConfig, Message, MessageRole, CompletionResponse
from .ollama_client import OllamaClient
from .openai_client import OpenAIClient
from .anthropic_client import AnthropicClient
from .factory import get_llm_client, LLMProvider
from .models import ModelConfig, ModelRegistry, ModelCapability

__all__ = [
    "LLMClient",
    "LLMConfig",
    "Message",
    "MessageRole",
    "CompletionResponse",
    "OllamaClient",
    "OpenAIClient",
    "AnthropicClient",
    "get_llm_client",
    "LLMProvider",
    "ModelConfig",
    "ModelRegistry",
    "ModelCapability",
]