"""
LLM Client Factory
==================
Factory for creating and managing LLM clients.
"""

import os
from typing import Optional
from backend.llm.base import LLMClient, ModelConfig, ModelType
from backend.llm.ollama_client import OllamaClient
from backend.llm.openai_client import OpenAIClient
from backend.llm.anthropic_client import AnthropicClient
from backend.llm.models import ModelRegistry, registry, OLLAMA_MODELS, OPENAI_MODELS, ANTHROPIC_MODELS


class LLMFactory:
    """Factory for creating LLM clients"""

    def __init__(self):
        self._clients: dict[str, LLMClient] = {}
        self._default_provider = os.getenv("LLM_DEFAULT_PROVIDER", "ollama")
        self._default_model = os.getenv("LLM_DEFAULT_MODEL", "llama3.3:latest")

    def create_client(
        self,
        provider: str,
        model_name: str,
        **kwargs
    ) -> LLMClient:
        """Create a new LLM client"""
        key = f"{provider}:{model_name}"

        # Return cached client if exists
        if key in self._clients:
            return self._clients[key]

        # Get model config
        config = registry.get(key)
        if not config:
            # Try provider-specific registry
            if provider == "ollama":
                config = OLLAMA_MODELS.get(model_name)
            elif provider == "openai":
                config = OPENAI_MODELS.get(model_name)
            elif provider == "anthropic":
                config = ANTHROPIC_MODELS.get(model_name)

            if not config:
                # Create default config
                config = ModelConfig(
                    name=model_name,
                    type=ModelType.CHAT,
                )

        # Create client based on provider
        client = self._create_provider_client(provider, config, **kwargs)
        self._clients[key] = client
        return client

    def _create_provider_client(
        self,
        provider: str,
        config: ModelConfig,
        **kwargs
    ) -> LLMClient:
        """Create client for specific provider"""
        if provider == "ollama":
            return OllamaClient(
                config,
                base_url=kwargs.get("base_url", "http://localhost:11434"),
                timeout=kwargs.get("timeout", 120.0),
            )
        elif provider == "openai":
            return OpenAIClient(
                config,
                api_key=kwargs.get("api_key"),
                base_url=kwargs.get("base_url", "https://api.openai.com/v1"),
                timeout=kwargs.get("timeout", 120.0),
                organization=kwargs.get("organization"),
            )
        elif provider == "anthropic":
            return AnthropicClient(
                config,
                api_key=kwargs.get("api_key"),
                base_url=kwargs.get("base_url", "https://api.anthropic.com/v1"),
                timeout=kwargs.get("timeout", 120.0),
            )
        else:
            raise ValueError(f"Unknown provider: {provider}")

    def get_client(self, key: str) -> Optional[LLMClient]:
        """Get cached client by key"""
        return self._clients.get(key)

    def get_default_client(self) -> LLMClient:
        """Get default client"""
        return self.create_client(self._default_provider, self._default_model)

    def set_default(self, provider: str, model_name: str):
        """Set default provider and model"""
        self._default_provider = provider
        self._default_model = model_name

    async def close_all(self):
        """Close all clients"""
        for client in self._clients.values():
            await client.close()
        self._clients.clear()


# Global factory instance
_factory: Optional[LLMFactory] = None


def get_llm_factory() -> LLMFactory:
    """Get global factory instance"""
    global _factory
    if _factory is None:
        _factory = LLMFactory()
    return _factory


def get_llm_client(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    **kwargs
) -> LLMClient:
    """
    Get LLM client - main entry point.

    Args:
        provider: Provider name (ollama, openai, anthropic)
        model: Model name
        **kwargs: Additional client options

    Returns:
        LLMClient instance
    """
    factory = get_llm_factory()

    if provider and model:
        return factory.create_client(provider, model, **kwargs)

    # Use defaults
    return factory.get_default_client()


async def close_all_clients():
    """Close all LLM clients"""
    factory = get_llm_factory()
    await factory.close_all()


# Convenience functions for common use cases
def get_ollama_client(model: str = "llama3.3:latest", **kwargs) -> LLMClient:
    """Get Ollama client"""
    return get_llm_client("ollama", model, **kwargs)


def get_openai_client(model: str = "gpt-4o-mini", **kwargs) -> LLMClient:
    """Get OpenAI client"""
    return get_llm_client("openai", model, **kwargs)


def get_anthropic_client(model: str = "claude-3-5-sonnet-20241022", **kwargs) -> LLMClient:
    """Get Anthropic client"""
    return get_llm_client("anthropic", model, **kwargs)


def get_best_client_for_task(
    task_type: str,
    prefer_local: bool = True,
    **kwargs
) -> LLMClient:
    """
    Get best client for a specific task type.

    Args:
        task_type: chat, code, reasoning, embedding, vision
        prefer_local: Prefer local models
        **kwargs: Client options

    Returns:
        Best matching LLMClient
    """
    config = registry.find_best_for_task(
        task_type=task_type,
        prefer_local=prefer_local,
        requires_tools=task_type in ("code", "reasoning"),
        requires_vision=task_type == "vision",
    )

    if not config:
        # Fallback to default
        return get_llm_client(**kwargs)

    # Determine provider from model name
    for provider, models in {"ollama": OLLAMA_MODELS, "openai": OPENAI_MODELS, "anthropic": ANTHROPIC_MODELS}.items():
        if config.name in models:
            return get_llm_client(provider, config.name, **kwargs)

    return get_llm_client(**kwargs)