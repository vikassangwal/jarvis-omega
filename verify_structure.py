#!/usr/bin/env python
"""
Verify Project Structure
========================
Check that all required files exist.
"""

import os
import sys
from pathlib import Path


def check_file(path: str, description: str) -> bool:
    """Check if file exists"""
    full_path = Path(path)
    exists = full_path.exists()
    status = "✅" if exists else "❌"
    print(f"  {status} {description}: {path}")
    return exists


def main():
    """Verify project structure"""
    print("=" * 60)
    print("JARVIS-OMEGA Structure Verification")
    print("=" * 60)

    base = Path(__file__).parent

    # Core files
    core_files = [
        ("requirements.txt", "Dependencies"),
        (".env.example", "Environment template"),
        ("README.md", "Documentation"),
        ("Dockerfile", "Docker build"),
        ("docker-compose.yml", "Docker compose"),
    ]

    # Backend structure
    backend_files = [
        ("backend/__init__.py", "Backend package"),
        ("backend/config.py", "Configuration"),
        ("backend/main.py", "FastAPI entry point"),
    ]

    # LLM layer
    llm_files = [
        ("backend/llm/__init__.py", "LLM package"),
        ("backend/llm/base.py", "LLM base classes"),
        ("backend/llm/models.py", "Model registry"),
        ("backend/llm/ollama_client.py", "Ollama client"),
        ("backend/llm/openai_client.py", "OpenAI client"),
        ("backend/llm/anthropic_client.py", "Anthropic client"),
        ("backend/llm/factory.py", "LLM factory"),
    ]

    # Agents
    agent_files = [
        ("backend/agents/__init__.py", "Agents package"),
        ("backend/agents/base_agent.py", "Base agent"),
        ("backend/agents/orchestrator.py", "Orchestrator"),
        ("backend/agents/executor.py", "Executor"),
        ("backend/agents/researcher.py", "Researcher"),
        ("backend/agents/creative.py", "Creative"),
        ("backend/agents/guardian.py", "Guardian"),
        ("backend/agents/planner.py", "Planner"),
        ("backend/agents/toolsmith.py", "Toolsmith"),
    ]

    # Tools
    tool_files = [
        ("backend/tools/__init__.py", "Tools package"),
        ("backend/tools/base.py", "Tool base classes"),
        ("backend/tools/builtin.py", "Builtin tools"),
        ("backend/tools/registry.py", "Tool registry"),
        ("backend/tools/code_embedder.py", "Code embedder tool"),
        ("backend/tools/ast_analyzer.py", "AST analyzer tool"),
        ("backend/tools/dependency_graph.py", "Dependency graph tool"),
        ("backend/tools/github/__init__.py", "GitHub tools package"),
        ("backend/tools/github/client.py", "GitHub client"),
        ("backend/tools/github/tools.py", "GitHub tools"),
        ("backend/tools/github/models.py", "GitHub models"),
        ("backend/tools/github/webhook.py", "GitHub webhook"),
    ]

    # Sandbox
    sandbox_files = [
        ("backend/sandbox/__init__.py", "Sandbox package"),
        ("backend/sandbox/base.py", "Sandbox base"),
        ("backend/sandbox/docker_sandbox.py", "Docker sandbox"),
        ("backend/sandbox/local_sandbox.py", "Local sandbox"),
        ("backend/sandbox/factory.py", "Sandbox factory"),
        ("backend/sandbox/models.py", "Sandbox models"),
        ("backend/sandbox/security.py", "Sandbox security"),
    ]

    # Memory
    memory_files = [
        ("backend/memory/__init__.py", "Memory package"),
        ("backend/memory/code_memory.py", "Code memory"),
        ("backend/memory/manager.py", "Memory manager"),
    ]

    # Monitoring
    monitoring_files = [
        ("monitoring/prometheus.yml", "Prometheus config"),
        ("monitoring/grafana/datasources/datasources.yml", "Grafana datasources"),
        ("monitoring/grafana/dashboards/jarvis-dashboard.json", "Grafana dashboard"),
    ]

    # Tests
    test_files = [
        ("test_llm_client.py", "LLM client test"),
        ("test_sandbox.py", "Sandbox test"),
        ("test_orchestrator.py", "Orchestrator test"),
        ("test_code_memory.py", "Code memory test"),
        ("test_ast_analysis.py", "AST analysis test"),
        ("verify_structure.py", "Structure verification"),
    ]

    all_categories = [
        ("Core", core_files),
        ("Backend", backend_files),
        ("LLM Layer", llm_files),
        ("Agents", agent_files),
        ("Tools", tool_files),
        ("Sandbox", sandbox_files),
        ("Memory", memory_files),
        ("Monitoring", monitoring_files),
        ("Tests", test_files),
    ]

    total = 0
    passed = 0

    for category, files in all_categories:
        print(f"\n📁 {category}:")
        for path, desc in files:
            total += 1
            if check_file(base / path, desc):
                passed += 1

    print("\n" + "=" * 60)
    print(f"Results: {passed}/{total} files present")

    if passed == total:
        print("✅ All files present! Structure is complete.")
        return 0
    else:
        print(f"❌ {total - passed} files missing")
        return 1


if __name__ == "__main__":
    sys.exit(main())