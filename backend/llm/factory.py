"""
JARVIS OMEGA - LLM Client Factory
Creates and manages LLM clients based on configuration
"""

import os
from typing import Optional
from enum import Enum

from .base import LLMClient, LLMConfig
from .ollama_client import OllamaClient
from .openai_client import OpenAIClient
from .anthropic_client import AnthropicClient
from .models import ModelRegistry, get_model_registry, ModelProvider, ModelCapability, ModelConfig


class LLMProvider(str, Enum):
    """Supported LLM providers"""
    OLLAMA = "ollama"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    AUTO = "auto"  # Auto-select best available


# Global client cache
_clients: dict[str, LLMClient] = {}
_default_client: Optional[LLMClient] = None


def get_llm_client(
    provider: LLMProvider | str = LLMProvider.AUTO,
    model: Optional[str] = None,
    config: Optional[LLMConfig] = None,
    **kwargs,
) -> LLMClient:
    """
    Get or create an LLM client.

    Args:
        provider: LLM provider (ollama, openai, anthropic, auto)
        model: Specific model name (optional, uses default for provider)
        config: Optional LLMConfig override
        **kwargs: Additional config parameters

    Returns:
        LLMClient instance
    """
    global _default_client

    # Normalize provider
    if isinstance(provider, str):
        provider = LLMProvider(provider.lower())

    # Create cache key
    cache_key = f"{provider.value}:{model or 'default'}"

    # Return cached client if exists
    if cache_key in _clients:
        return _clients[cache_key]

    # Get model registry for auto-selection
    registry = get_model_registry()

    # Determine model and provider
    if provider == LLMProvider.AUTO:
        # Try to find best available model
        preferred_model = _select_best_model(registry, model)
        if preferred_model:
            provider = preferred_model.provider
            model = preferred_model.name
        else:
            # Default to Ollama
            provider = LLMProvider.OLLAMA
            model = model or "llama3.3:latest"

    # Get model config for defaults
    model_config = registry.get(model) if model else None

    # Build config
    if config is None:
        config = LLMConfig(
            model=model or (model_config.name if model_config else "llama3.3:latest"),
            temperature=kwargs.get("temperature", 0.7),
            max_tokens=kwargs.get("max_tokens"),
            top_p=kwargs.get("top_p", 1.0),
            stream=kwargs.get("stream", False),
            timeout=kwargs.get("timeout", 120.0),
            max_retries=kwargs.get("max_retries", 3),
        )
    elif model:
        config.model = model

    # Create client based on provider
    if provider == LLMProvider.OLLAMA:
        client = OllamaClient(
            config=config,
            base_url=kwargs.get("base_url") or os.getenv("OLLAMA_HOST"),
        )
    elif provider == LLMProvider.OPENAI:
        client = OpenAIClient(
            config=config,
            api_key=kwargs.get("api_key") or os.getenv("OPENAI_API_KEY"),
            base_url=kwargs.get("base_url") or os.getenv("OPENAI_BASE_URL"),
        )
    elif provider == LLMProvider.ANTHROPIC:
        client = AnthropicClient(
            config=config,
            api_key=kwargs.get("api_key") or os.getenv("ANTHROPIC_API_KEY"),
            base_url=kwargs.get("base_url") or os.getenv("ANTHROPIC_BASE_URL"),
        )
    else:
        raise ValueError(f"Unknown provider: {provider}")

    # Cache and return
    _clients[cache_key] = client

    # Set as default if first client
    if _default_client is None:
        _default_client = client

    return client


def _select_best_model(
    registry: ModelRegistry,
    preferred_model: Optional[str] = None,
) -> Optional[ModelConfig]:
    """Select best available model based on what's running"""
    if preferred_model:
        model = registry.get(preferred_model)
        if model:
            return model

    # Check Ollama for available models
    import asyncio
    try:
        # Quick sync check - in practice would be async
        pass
    except Exception:
        pass

    # Default priority order
    for model_name in ["llama3.3:latest", "deepseek-r1:latest", "qwen2.5-coder:latest", "phi3.5:latest"]:
        model = registry.get(model_name)
        if model:
            return model

    return None


def get_default_client() -> Optional[LLMClient]:
    """Get the default cached client"""
    return _default_client


def set_default_client(client: LLMClient):
    """Set the default client"""
    global _default_client
    _default_client = client


def clear_client_cache():
    """Clear all cached clients"""
    global _clients, _default_client
    for client in _clients.values():
        # Can't await close here, would need async version
        pass
    _clients.clear()
    _default_client = None


async def close_all_clients():
    """Close all cached clients"""
    global _clients, _default_client
    for client in _clients.values():
        await client.close()
    _clients.clear()
    _default_client = None


# Convenience functions for common use cases
def get_chat_client(
    prefer_local: bool = True,
    **kwargs,
) -> LLMClient:
    """Get client optimized for chat"""
    registry = get_model_registry()
    model = registry.find_best_for_task("chat", prefer_local=prefer_local)
    if model:
        return get_llm_client(provider=model.provider, model=model.name, **kwargs)
    return get_llm_client(**kwargs)


def get_code_client(
    prefer_local: bool = True,
    **kwargs,
) -> LLMClient:
    """Get client optimized for code generation"""
    registry = get_model_registry()
    model = registry.find_best_for_task("code", prefer_local=prefer_local)
    if model:
        return get_llm_client(provider=model.provider, model=model.name, **kwargs)
    return get_llm_client(**kwargs)


def get_reasoning_client(
    prefer_local: bool = True,
    **kwargs,
) -> LLMClient:
    """Get client optimized for reasoning"""
    registry = get_model_registry()
    model = registry.find_best_for_task("reasoning", prefer_local=prefer_local)
    if model:
        return get_llm_client(provider=model.provider, model=model.name, **kwargs)
    return get_llm_client(**kwargs)


def get_embedding_client(
    prefer_local: bool = True,
    **kwargs,
) -> LLMClient:
    """Get client optimized for embeddings"""
    registry = get_model_registry()
    model = registry.get_embedding_model(prefer_local=prefer_local)
    if model:
        return get_llm_client(provider=model.provider, model=model.name, **kwargs)
    return get_llm_client(**kwargs)


def get_vision_client(
    prefer_local: bool = False,
    **kwargs,
) -> LLMClient:
    """Get client optimized for vision (usually cloud)"""
    registry = get_model_registry()
    model = registry.get_vision_model(prefer_local=prefer_local)
    if model:
        return get_llm_client(provider=model.provider, model=model.name, **kwargs)
    return get_llm_client(**kwargs)


def get_fast_client(
    prefer_local: bool = True,
    **kwargs,
) -> LLMClient:
    """Get fastest available client for simple tasks"""
    registry = get_model_registry()
    model = registry.get_fast_model(prefer_local=prefer_local)
    if model:
        return get_llm_client(provider=model.provider, model=model.name, **kwargs)
    return get_llm_client(**kwargs)