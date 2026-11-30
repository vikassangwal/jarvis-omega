#!/usr/bin/env python
"""
Test LLM Client
===============
Quick test to verify LLM client integration works.
"""

import asyncio
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '.'))

from backend.llm import get_llm_client, get_best_client_for_task
from backend.config import get_llm_config


async def test_ollama():
    """Test Ollama client"""
    print("🧪 Testing Ollama client...")
    try:
        client = get_llm_client("ollama", "llama3.3:latest")

        # Health check
        healthy = await client.health_check()
        print(f"  Health check: {'✅' if healthy else '❌'}")

        if not healthy:
            print("  ⚠️  Ollama not running. Start with: ollama serve")
            return False

        # List models
        models = await client.list_models()
        print(f"  Available models: {[m.name for m in models]}")

        # Simple completion
        response = await client.complete([
            {"role": "user", "content": "Say hello in one sentence."}
        ])
        print(f"  Response: {response.content[:100]}...")
        print(f"  Latency: {response.latency_ms:.0f}ms")
        print(f"  Model: {response.model}")

        return True
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


async def test_openai():
    """Test OpenAI client (if API key available)"""
    print("\n🧪 Testing OpenAI client...")
    import os
    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        print("  ⚠️  OPENAI_API_KEY not set, skipping")
        return True

    try:
        client = get_llm_client("openai", "gpt-4o-mini")

        response = await client.complete([
            {"role": "user", "content": "Say hello in one sentence."}
        ])
        print(f"  Response: {response.content[:100]}...")
        print(f"  Latency: {response.latency_ms:.0f}ms")
        print(f"  Usage: {response.usage}")

        return True
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


async def test_anthropic():
    """Test Anthropic client (if API key available)"""
    print("\n🧪 Testing Anthropic client...")
    import os
    api_key = os.getenv("ANTHROPIC_API_KEY")

    if not api_key:
        print("  ⚠️  ANTHROPIC_API_KEY not set, skipping")
        return True

    try:
        client = get_llm_client("anthropic", "claude-3-5-haiku-20241022")

        response = await client.complete([
            {"role": "user", "content": "Say hello in one sentence."}
        ])
        print(f"  Response: {response.content[:100]}...")
        print(f"  Latency: {response.latency_ms:.0f}ms")
        print(f"  Usage: {response.usage}")

        return True
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


async def test_model_registry():
    """Test model registry"""
    print("\n🧪 Testing Model Registry...")
    from backend.llm.models import registry

    # Find best for coding
    code_model = registry.find_best_for_task("code", prefer_local=True)
    print(f"  Best code model: {code_model.name if code_model else 'None'}")

    # Find best for reasoning
    reason_model = registry.find_best_for_task("reasoning", prefer_local=True)
    print(f"  Best reasoning model: {reason_model.name if reason_model else 'None'}")

    # Find best for embedding
    embed_model = registry.find_best_for_task("embedding", prefer_local=True)
    print(f"  Best embedding model: {embed_model.name if embed_model else 'None'}")

    return True


async def test_best_client():
    """Test best client selection"""
    print("\n🧪 Testing Best Client Selection...")
    try:
        client = get_best_client_for_task("code", prefer_local=True)
        print(f"  Selected: {client.provider}:{client.config.name}")
        return True
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


async def test_streaming():
    """Test streaming completion"""
    print("\n🧪 Testing Streaming...")
    try:
        client = get_llm_client("ollama", "llama3.3:latest")

        healthy = await client.health_check()
        if not healthy:
            print("  ⚠️  Ollama not running, skipping streaming test")
            return True

        print("  Streaming: ", end="", flush=True)
        full = ""
        async for chunk in client.stream_complete([
            {"role": "user", "content": "Count from 1 to 5."}
        ]):
            print(chunk.content, end="", flush=True)
            full += chunk.content
        print()
        print(f"  Complete: {len(full)} chars")
        return True
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


async def test_embeddings():
    """Test embeddings"""
    print("\n🧪 Testing Embeddings...")
    try:
        client = get_llm_client("ollama", "nomic-embed-text:latest")

        healthy = await client.health_check()
        if not healthy:
            print("  ⚠️  Ollama not running, skipping embeddings test")
            return True

        embeddings = await client.embed(["hello world", "test embedding"])
        print(f"  Generated {len(embeddings)} embeddings")
        print(f"  Dimension: {len(embeddings[0]) if embeddings else 0}")
        return True
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


async def main():
    """Run all tests"""
    print("=" * 50)
    print("JARVIS-OMEGA LLM Client Tests")
    print("=" * 50)

    results = []

    results.append(await test_model_registry())
    results.append(await test_best_client())
    results.append(await test_ollama())
    results.append(await test_openai())
    results.append(await test_anthropic())
    results.append(await test_streaming())
    results.append(await test_embeddings())

    print("\n" + "=" * 50)
    passed = sum(results)
    total = len(results)
    print(f"Results: {passed}/{total} tests passed")

    if passed == total:
        print("✅ All tests passed!")
        return 0
    else:
        print("❌ Some tests failed")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)