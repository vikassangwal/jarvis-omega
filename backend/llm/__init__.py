"""
JARVIS-OMEGA LLM Client Package
===============================
Unified interface for multiple LLM providers (Ollama, OpenAI, Anthropic)
"""

from backend.llm.base import LLMClient, LLMResponse, Message, ToolCall
from backend.llm.ollama_client import OllamaClient
from backend.llm.openai_client import OpenAIClient
from backend.llm.anthropic_client import AnthropicClient
from backend.llm.factory import get_llm_client, LLMFactory
from backend.llm.models import ModelConfig, ModelRegistry, ModelType

__all__ = [
    "LLMClient",
    "LLMResponse",
    "Message",
    "ToolCall",
    "OllamaClient",
    "OpenAIClient",
    "AnthropicClient",
    "get_llm_client",
    "LLMFactory",
    "ModelConfig",
    "ModelRegistry",
    "ModelType",
]