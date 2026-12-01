"""
JARVIS OMEGA - Model Registry & Configuration
Manages model metadata, capabilities, and routing logic
"""

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum
from pathlib import Path
import json


class ModelCapability(str, Enum):
    """Model capabilities"""
    CHAT = "chat"
    COMPLETION = "completion"
    EMBEDDING = "embedding"
    FUNCTION_CALLING = "function_calling"
    VISION = "vision"
    CODE = "code"
    REASONING = "reasoning"
    STREAMING = "streaming"
    LONG_CONTEXT = "long_context"


class ModelProvider(str, Enum):
    """Model providers"""
    OLLAMA = "ollama"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    LOCAL = "local"


@dataclass
class ModelConfig:
    """Model configuration with capabilities and routing hints"""
    name: str
    provider: ModelProvider
    capabilities: list[ModelCapability] = field(default_factory=list)
    context_window: int = 4096
    max_output_tokens: int = 2048
    cost_per_1k_input: float = 0.0  # USD
    cost_per_1k_output: float = 0.0  # USD
    speed_tier: str = "medium"  # fast, medium, slow
    quality_tier: str = "medium"  # low, medium, high, premium
    description: str = ""
    tags: list[str] = field(default_factory=list)
    api_base: Optional[str] = None  # For OpenAI-compatible endpoints
    api_key_env: Optional[str] = None  # Environment variable for API key

    def supports(self, capability: ModelCapability) -> bool:
        return capability in self.capabilities

    def estimated_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Estimate cost in USD"""
        return (input_tokens / 1000) * self.cost_per_1k_input + (output_tokens / 1000) * self.cost_per_1k_output


class ModelRegistry:
    """Registry of all known models with capabilities and routing"""

    # Built-in model definitions
    BUILTIN_MODELS = [
        # Ollama models (local, free)
        ModelConfig(
            name="llama3.3:latest",
            provider=ModelProvider.OLLAMA,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.CODE,
                ModelCapability.REASONING, ModelCapability.STREAMING
            ],
            context_window=128000,
            max_output_tokens=4096,
            speed_tier="medium",
            quality_tier="high",
            description="Meta Llama 3.3 - General purpose, strong reasoning",
            tags=["general", "reasoning", "code"],
        ),
        ModelConfig(
            name="deepseek-r1:latest",
            provider=ModelProvider.OLLAMA,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.REASONING, ModelCapability.CODE,
                ModelCapability.STREAMING
            ],
            context_window=128000,
            max_output_tokens=8192,
            speed_tier="slow",
            quality_tier="premium",
            description="DeepSeek R1 - Advanced reasoning, math, code",
            tags=["reasoning", "math", "code", "complex"],
        ),
        ModelConfig(
            name="qwen2.5-coder:latest",
            provider=ModelProvider.OLLAMA,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.CODE,
                ModelCapability.STREAMING
            ],
            context_window=32768,
            max_output_tokens=4096,
            speed_tier="fast",
            quality_tier="high",
            description="Qwen 2.5 Coder - Specialized for code generation",
            tags=["code", "function_calling", "fast"],
        ),
        ModelConfig(
            name="phi3.5:latest",
            provider=ModelProvider.OLLAMA,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.CODE, ModelCapability.STREAMING
            ],
            context_window=128000,
            max_output_tokens=4096,
            speed_tier="fast",
            quality_tier="medium",
            description="Microsoft Phi 3.5 - Small, fast, capable",
            tags=["fast", "lightweight", "code"],
        ),
        ModelConfig(
            name="mistral-nemo:latest",
            provider=ModelProvider.OLLAMA,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT, ModelCapability.STREAMING
            ],
            context_window=128000,
            max_output_tokens=4096,
            speed_tier="medium",
            quality_tier="high",
            description="Mistral Nemo - 12B, long context, multilingual",
            tags=["multilingual", "long_context", "function_calling"],
        ),
        ModelConfig(
            name="nomic-embed-text:latest",
            provider=ModelProvider.OLLAMA,
            capabilities=[ModelCapability.EMBEDDING],
            context_window=8192,
            max_output_tokens=0,
            speed_tier="fast",
            quality_tier="high",
            description="Nomic Embed Text - High-quality embeddings",
            tags=["embedding", "semantic_search"],
        ),

        # OpenAI models
        ModelConfig(
            name="gpt-4o",
            provider=ModelProvider.OPENAI,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.VISION,
                ModelCapability.CODE, ModelCapability.REASONING,
                ModelCapability.STREAMING, ModelCapability.LONG_CONTEXT
            ],
            context_window=128000,
            max_output_tokens=16384,
            cost_per_1k_input=0.005,
            cost_per_1k_output=0.015,
            speed_tier="medium",
            quality_tier="premium",
            description="GPT-4o - Multimodal, fast, high quality",
            tags=["multimodal", "vision", "premium", "general"],
            api_key_env="OPENAI_API_KEY",
        ),
        ModelConfig(
            name="gpt-4o-mini",
            provider=ModelProvider.OPENAI,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.VISION,
                ModelCapability.CODE, ModelCapability.STREAMING
            ],
            context_window=128000,
            max_output_tokens=16384,
            cost_per_1k_input=0.00015,
            cost_per_1k_output=0.0006,
            speed_tier="fast",
            quality_tier="high",
            description="GPT-4o Mini - Fast, cheap, capable",
            tags=["fast", "cheap", "vision", "general"],
            api_key_env="OPENAI_API_KEY",
        ),
        ModelConfig(
            name="gpt-4-turbo",
            provider=ModelProvider.OPENAI,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.VISION,
                ModelCapability.CODE, ModelCapability.REASONING,
                ModelCapability.STREAMING, ModelCapability.LONG_CONTEXT
            ],
            context_window=128000,
            max_output_tokens=4096,
            cost_per_1k_input=0.01,
            cost_per_1k_output=0.03,
            speed_tier="medium",
            quality_tier="premium",
            description="GPT-4 Turbo - High quality, vision",
            tags=["vision", "premium", "reasoning"],
            api_key_env="OPENAI_API_KEY",
        ),
        ModelConfig(
            name="text-embedding-3-large",
            provider=ModelProvider.OPENAI,
            capabilities=[ModelCapability.EMBEDDING],
            context_window=8191,
            max_output_tokens=0,
            cost_per_1k_input=0.00013,
            cost_per_1k_output=0.0,
            speed_tier="fast",
            quality_tier="premium",
            description="OpenAI Embeddings v3 Large",
            tags=["embedding", "semantic_search"],
            api_key_env="OPENAI_API_KEY",
        ),
        ModelConfig(
            name="text-embedding-3-small",
            provider=ModelProvider.OPENAI,
            capabilities=[ModelCapability.EMBEDDING],
            context_window=8191,
            max_output_tokens=0,
            cost_per_1k_input=0.00002,
            cost_per_1k_output=0.0,
            speed_tier="fast",
            quality_tier="high",
            description="OpenAI Embeddings v3 Small",
            tags=["embedding", "semantic_search", "cheap"],
            api_key_env="OPENAI_API_KEY",
        ),

        # Anthropic models
        ModelConfig(
            name="claude-3-5-sonnet-20241022",
            provider=ModelProvider.ANTHROPIC,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.VISION,
                ModelCapability.CODE, ModelCapability.REASONING,
                ModelCapability.STREAMING, ModelCapability.LONG_CONTEXT
            ],
            context_window=200000,
            max_output_tokens=8192,
            cost_per_1k_input=0.003,
            cost_per_1k_output=0.015,
            speed_tier="medium",
            quality_tier="premium",
            description="Claude 3.5 Sonnet - Best for coding and reasoning",
            tags=["coding", "reasoning", "vision", "premium", "long_context"],
            api_key_env="ANTHROPIC_API_KEY",
        ),
        ModelConfig(
            name="claude-3-5-haiku-20241022",
            provider=ModelProvider.ANTHROPIC,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.VISION,
                ModelCapability.CODE, ModelCapability.STREAMING
            ],
            context_window=200000,
            max_output_tokens=8192,
            cost_per_1k_input=0.001,
            cost_per_1k_output=0.005,
            speed_tier="fast",
            quality_tier="high",
            description="Claude 3.5 Haiku - Fast, efficient",
            tags=["fast", "efficient", "vision"],
            api_key_env="ANTHROPIC_API_KEY",
        ),
        ModelConfig(
            name="claude-3-opus-20240229",
            provider=ModelProvider.ANTHROPIC,
            capabilities=[
                ModelCapability.CHAT, ModelCapability.COMPLETION,
                ModelCapability.FUNCTION_CALLING, ModelCapability.VISION,
                ModelCapability.CODE, ModelCapability.REASONING,
                ModelCapability.STREAMING, ModelCapability.LONG_CONTEXT
            ],
            context_window=200000,
            max_output_tokens=4096,
            cost_per_1k_input=0.015,
            cost_per_1k_output=0.075,
            speed_tier="slow",
            quality_tier="premium",
            description="Claude 3 Opus - Most capable",
            tags=["most_capable", "reasoning", "vision", "premium"],
            api_key_env="ANTHROPIC_API_KEY",
        ),
    ]

    def __init__(self, custom_models_file: Optional[Path] = None):
        self._models: dict[str, ModelConfig] = {}
        self._load_builtin()
        if custom_models_file and custom_models_file.exists():
            self._load_custom(custom_models_file)

    def _load_builtin(self):
        for model in self.BUILTIN_MODELS:
            self._models[model.name] = model

    def _load_custom(self, path: Path):
        with open(path) as f:
            data = json.load(f)
        for item in data:
            model = ModelConfig(
                name=item["name"],
                provider=ModelProvider(item["provider"]),
                capabilities=[ModelCapability(c) for c in item.get("capabilities", [])],
                context_window=item.get("context_window", 4096),
                max_output_tokens=item.get("max_output_tokens", 2048),
                cost_per_1k_input=item.get("cost_per_1k_input", 0.0),
                cost_per_1k_output=item.get("cost_per_1k_output", 0.0),
                speed_tier=item.get("speed_tier", "medium"),
                quality_tier=item.get("quality_tier", "medium"),
                description=item.get("description", ""),
                tags=item.get("tags", []),
                api_base=item.get("api_base"),
                api_key_env=item.get("api_key_env"),
            )
            self._models[model.name] = model

    def get(self, name: str) -> Optional[ModelConfig]:
        return self._models.get(name)

    def list_all(self) -> list[ModelConfig]:
        return list(self._models.values())

    def list_by_provider(self, provider: ModelProvider) -> list[ModelConfig]:
        return [m for m in self._models.values() if m.provider == provider]

    def list_by_capability(self, capability: ModelCapability) -> list[ModelConfig]:
        return [m for m in self._models.values() if m.supports(capability)]

    def find_best_for_task(
        self,
        task_type: str,
        prefer_local: bool = True,
        max_cost: Optional[float] = None,
        required_capabilities: Optional[list[ModelCapability]] = None,
    ) -> Optional[ModelConfig]:
        """
        Find the best model for a task.

        Args:
            task_type: Type of task (chat, code, reasoning, embedding, vision, etc.)
            prefer_local: Prefer local (Ollama) models
            max_cost: Maximum cost per 1k tokens (USD)
            required_capabilities: Required capabilities

        Returns:
            Best matching ModelConfig or None
        """
        candidates = list(self._models.values())

        # Filter by capabilities
        if required_capabilities:
            candidates = [m for m in candidates if all(m.supports(c) for c in required_capabilities)]

        # Filter by cost
        if max_cost is not None:
            candidates = [m for m in candidates if m.cost_per_1k_input <= max_cost and m.cost_per_1k_output <= max_cost]

        # Filter by task type
        task_capability_map = {
            "chat": ModelCapability.CHAT,
            "code": ModelCapability.CODE,
            "reasoning": ModelCapability.REASONING,
            "embedding": ModelCapability.EMBEDDING,
            "vision": ModelCapability.VISION,
            "function_calling": ModelCapability.FUNCTION_CALLING,
            "long_context": ModelCapability.LONG_CONTEXT,
        }
        if task_type in task_capability_map:
            candidates = [m for m in candidates if m.supports(task_capability_map[task_type])]

        if not candidates:
            return None

        # Sort by preference
        def score(model: ModelConfig) -> tuple:
            # Higher quality tier first
            quality_order = {"premium": 4, "high": 3, "medium": 2, "low": 1}
            # Local first if preferred
            local_bonus = 10 if prefer_local and model.provider == ModelProvider.OLLAMA else 0
            # Speed bonus
            speed_order = {"fast": 3, "medium": 2, "slow": 1}
            return (
                local_bonus,
                quality_order.get(model.quality_tier, 0),
                speed_order.get(model.speed_tier, 0),
                -model.cost_per_1k_input,  # Lower cost first
            )

        candidates.sort(key=score, reverse=True)
        return candidates[0]

    def get_embedding_model(self, prefer_local: bool = True) -> Optional[ModelConfig]:
        """Get best embedding model"""
        return self.find_best_for_task("embedding", prefer_local=prefer_local)

    def get_code_model(self, prefer_local: bool = True) -> Optional[ModelConfig]:
        """Get best code model"""
        return self.find_best_for_task("code", prefer_local=prefer_local)

    def get_reasoning_model(self, prefer_local: bool = True) -> Optional[ModelConfig]:
        """Get best reasoning model"""
        return self.find_best_for_task("reasoning", prefer_local=prefer_local)

    def get_vision_model(self, prefer_local: bool = False) -> Optional[ModelConfig]:
        """Get best vision model (usually cloud)"""
        return self.find_best_for_task("vision", prefer_local=prefer_local)

    def get_fast_model(self, prefer_local: bool = True) -> Optional[ModelConfig]:
        """Get fastest model for simple tasks"""
        candidates = self.list_by_capability(ModelCapability.CHAT)
        candidates = [m for m in candidates if m.speed_tier == "fast"]
        if prefer_local:
            candidates = [m for m in candidates if m.provider == ModelProvider.OLLAMA]
        if not candidates:
            return None
        candidates.sort(key=lambda m: m.cost_per_1k_input)
        return candidates[0]


# Global registry instance
_registry: Optional[ModelRegistry] = None


def get_model_registry(custom_models_file: Optional[Path] = None) -> ModelRegistry:
    global _registry
    if _registry is None:
        _registry = ModelRegistry(custom_models_file)
    return _registry