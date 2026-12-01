# ADR 001: LLM Abstraction Layer

## Status
Accepted

## Context
JARVIS OMEGA needs to support multiple LLM providers (Ollama for local, OpenAI, Anthropic for cloud) with a unified interface. Different providers have different APIs, authentication methods, and capabilities.

## Decision
Create an abstract `LLMClient` base class with provider-specific implementations (`OllamaClient`, `OpenAIClient`, `AnthropicClient`). Use a factory pattern (`get_llm_client`) for instantiation. Include a model registry for capability-based routing.

## Consequences
- **Positive**: Easy to add new providers, consistent interface, automatic model selection based on task type
- **Negative**: Additional abstraction layer, must maintain compatibility with provider API changes

## Implementation
- `backend/llm/base.py` - Abstract base class
- `backend/llm/ollama_client.py` - Ollama implementation
- `backend/llm/openai_client.py` - OpenAI implementation
- `backend/llm/anthropic_client.py` - Anthropic implementation
- `backend/llm/factory.py` - Factory and convenience functions
- `backend/llm/models.py` - Model registry with capabilities