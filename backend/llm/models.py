"""
Model Registry & Configuration
==============================
Centralized model definitions and registry.
"""

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum
from backend.llm.base import ModelConfig, ModelType


# Predefined model configurations
OLLAMA_MODELS = {
    "llama3.3:latest": ModelConfig(
        name="llama3.3:latest",
        type=ModelType.CHAT,
        context_window=128000,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "llama3.2:latest": ModelConfig(
        name="llama3.2:latest",
        type=ModelType.CHAT,
        context_window=128000,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "deepseek-r1:latest": ModelConfig(
        name="deepseek-r1:latest",
        type=ModelType.CHAT,
        context_window=128000,
        max_tokens=8192,
        temperature=0.6,
        supports_tools=True,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "qwen2.5-coder:latest": ModelConfig(
        name="qwen2.5-coder:latest",
        type=ModelType.CHAT,
        context_window=32768,
        max_tokens=4096,
        temperature=0.2,
        supports_tools=True,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "codellama:latest": ModelConfig(
        name="codellama:latest",
        type=ModelType.CHAT,
        context_window=16384,
        max_tokens=4096,
        temperature=0.2,
        supports_tools=True,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "mistral:latest": ModelConfig(
        name="mistral:latest",
        type=ModelType.CHAT,
        context_window=32768,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "phi3.5:latest": ModelConfig(
        name="phi3.5:latest",
        type=ModelType.CHAT,
        context_window=128000,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=False,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "nomic-embed-text:latest": ModelConfig(
        name="nomic-embed-text:latest",
        type=ModelType.EMBEDDING,
        context_window=8192,
        max_tokens=512,
        temperature=0.0,
        supports_tools=False,
        supports_streaming=False,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
    "llava:latest": ModelConfig(
        name="llava:latest",
        type=ModelType.VISION,
        context_window=16384,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=False,
        supports_vision=True,
        supports_streaming=True,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
    ),
}

OPENAI_MODELS = {
    "gpt-4o": ModelConfig(
        name="gpt-4o",
        type=ModelType.CHAT,
        context_window=128000,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_vision=True,
        supports_streaming=True,
        cost_per_1k_input=0.0025,
        cost_per_1k_output=0.01,
    ),
    "gpt-4o-mini": ModelConfig(
        name="gpt-4o-mini",
        type=ModelType.CHAT,
        context_window=128000,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_vision=True,
        supports_streaming=True,
        cost_per_1k_input=0.00015,
        cost_per_1k_output=0.0006,
    ),
    "gpt-4-turbo": ModelConfig(
        name="gpt-4-turbo",
        type=ModelType.CHAT,
        context_window=128000,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_vision=True,
        supports_streaming=True,
        cost_per_1k_input=0.01,
        cost_per_1k_output=0.03,
    ),
    "gpt-3.5-turbo": ModelConfig(
        name="gpt-3.5-turbo",
        type=ModelType.CHAT,
        context_window=16384,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_streaming=True,
        cost_per_1k_input=0.0005,
        cost_per_1k_output=0.0015,
    ),
    "text-embedding-3-small": ModelConfig(
        name="text-embedding-3-small",
        type=ModelType.EMBEDDING,
        context_window=8192,
        max_tokens=512,
        temperature=0.0,
        supports_streaming=False,
        cost_per_1k_input=0.00002,
        cost_per_1k_output=0.0,
    ),
    "text-embedding-3-large": ModelConfig(
        name="text-embedding-3-large",
        type=ModelType.EMBEDDING,
        context_window=8192,
        max_tokens=512,
        temperature=0.0,
        supports_streaming=False,
        cost_per_1k_input=0.00013,
        cost_per_1k_output=0.0,
    ),
}

ANTHROPIC_MODELS = {
    "claude-3-5-sonnet-20241022": ModelConfig(
        name="claude-3-5-sonnet-20241022",
        type=ModelType.CHAT,
        context_window=200000,
        max_tokens=8192,
        temperature=0.7,
        supports_tools=True,
        supports_vision=True,
        supports_streaming=True,
        cost_per_1k_input=0.003,
        cost_per_1k_output=0.015,
    ),
    "claude-3-5-haiku-20241022": ModelConfig(
        name="claude-3-5-haiku-20241022",
        type=ModelType.CHAT,
        context_window=200000,
        max_tokens=8192,
        temperature=0.7,
        supports_tools=True,
        supports_vision=True,
        supports_streaming=True,
        cost_per_1k_input=0.0008,
        cost_per_1k_output=0.004,
    ),
    "claude-3-opus-20240229": ModelConfig(
        name="claude-3-opus-20240229",
        type=ModelType.CHAT,
        context_window=200000,
        max_tokens=4096,
        temperature=0.7,
        supports_tools=True,
        supports_vision=True,
        supports_streaming=True,
        cost_per_1k_input=0.015,
        cost_per_1k_output=0.075,
    ),
}


class ModelRegistry:
    """Central model registry for all providers"""

    def __init__(self):
        self._models: dict[str, ModelConfig] = {}
        self._provider_models: dict[str, dict[str, ModelConfig]] = {
            "ollama": OLLAMA_MODELS,
            "openai": OPENAI_MODELS,
            "anthropic": ANTHROPIC_MODELS,
        }
        self._load_all()

    def _load_all(self):
        for provider, models in self._provider_models.items():
            for name, config in models.items():
                key = f"{provider}:{name}"
                self._models[key] = config

    def get(self, model_key: str) -> Optional[ModelConfig]:
        """Get model config by key (provider:model_name)"""
        return self._models.get(model_key)

    def get_by_provider(self, provider: str) -> dict[str, ModelConfig]:
        """Get all models for a provider"""
        return self._provider_models.get(provider, {}).copy()

    def list_all(self) -> list[ModelConfig]:
        """List all registered models"""
        return list(self._models.values())

    def find_best_for_task(
        self,
        task_type: str,
        prefer_local: bool = True,
        max_cost: Optional[float] = None,
        requires_tools: bool = False,
        requires_vision: bool = False,
    ) -> Optional[ModelConfig]:
        """
        Find best model for a task.

        Args:
            task_type: Type of task (chat, code, reasoning, embedding, vision)
            prefer_local: Prefer local (Ollama) models
            max_cost: Maximum cost per 1k tokens (USD)
            requires_tools: Must support tool calling
            requires_vision: Must support vision

        Returns:
            Best matching ModelConfig or None
        """
        candidates = []

        for model in self._models.values():
            if requires_tools and not model.supports_tools:
                continue
            if requires_vision and not model.supports_vision:
                continue
            if max_cost and model.cost_per_1k_input > max_cost:
                continue

            # Score based on task type
            score = 0
            if task_type == "code" and "coder" in model.name.lower():
                score += 10
            elif task_type == "reasoning" and "r1" in model.name.lower():
                score += 10
            elif task_type == "embedding" and model.type == ModelType.EMBEDDING:
                score += 10
            elif task_type == "vision" and model.type == ModelType.VISION:
                score += 10
            elif task_type == "chat" and model.type == ModelType.CHAT:
                score += 5

            # Prefer local
            if prefer_local and model.cost_per_1k_input == 0:
                score += 5

            candidates.append((score, model))

        if not candidates:
            return None

        candidates.sort(key=lambda x: -x[0])
        return candidates[0][1]

    def register(self, provider: str, model: ModelConfig):
        """Register a new model"""
        key = f"{provider}:{model.name}"
        self._models[key] = model
        if provider not in self._provider_models:
            self._provider_models[provider] = {}
        self._provider_models[provider][model.name] = model


# Global registry instance
registry = ModelRegistry()