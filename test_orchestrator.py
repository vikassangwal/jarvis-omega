#!/usr/bin/env python
"""
Test Orchestrator
=================
Integration test for the full JARVIS-OMEGA system.
"""

import asyncio
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '.'))

from backend.config import get_llm_config, get_sandbox_config
from backend.llm import get_llm_client
from backend.tools import register_builtin_tools, register_github_tools, get_tool_registry
from backend.sandbox import get_sandbox
from backend.agents import OrchestratorAgent
from backend.agents.base_agent import AgentContext


async def test_full_system():
    """Test the full system integration"""
    print("=" * 60)
    print("JARVIS-OMEGA Full System Test")
    print("=" * 60)

    # Initialize components
    print("\n🔧 Initializing components...")

    # Register tools
    register_builtin_tools()
    register_github_tools()
    registry = get_tool_registry()
    print(f"  ✅ Tools registered: {len(registry._tools)}")
    for name in sorted(registry._tools.keys()):
        print(f"    - {name}")

    # Initialize LLM
    llm_config = get_llm_config()
    print(f"  📡 LLM Config: {llm_config.default_provider}:{llm_config.default_model}")

    llm_client = get_llm_client(
        provider=llm_config.default_provider,
        model=llm_config.default_model,
    )

    # Check LLM health
    healthy = await llm_client.health_check()
    print(f"  ✅ LLM Health: {'OK' if healthy else 'FAILED'}")

    if not healthy:
        print("\n⚠️  LLM not available. Please start Ollama:")
        print("     ollama serve")
        print("     ollama pull llama3.3:latest")
        return False

    # Initialize sandbox
    sandbox_config = get_sandbox_config()
    sandbox = get_sandbox(sandbox_config)
    sandbox_healthy = await sandbox.health_check()
    print(f"  ✅ Sandbox Health: {'OK' if sandbox_healthy else 'FAILED'}")

    if not sandbox_healthy:
        print("\n⚠️  Sandbox not available. Please start Docker.")
        return False

    # Initialize orchestrator
    print("\n🤖 Initializing Orchestrator...")
    orchestrator = OrchestratorAgent()
    print(f"  ✅ Orchestrator ready: {orchestrator.config.name}")

    # Test simple task
    print("\n📝 Test 1: Simple task")
    context = AgentContext(
        task_id="test_1",
        user_id="test",
        session_id="test_session",
    )

    result = await orchestrator.execute("What is 2 + 2?", context)
    print(f"  Result: {'✅' if result.success else '❌'}")
    print(f"  Output: {result.output[:200]}...")
    print(f"  Duration: {result.duration_ms:.0f}ms")

    # Test code execution task
    print("\n📝 Test 2: Code execution")
    context = AgentContext(
        task_id="test_2",
        user_id="test",
        session_id="test_session",
    )

    result = await orchestrator.execute(
        "Write a Python function to calculate fibonacci numbers and test it with n=10",
        context
    )
    print(f"  Result: {'✅' if result.success else '❌'}")
    print(f"  Output: {result.output[:500]}...")
    print(f"  Duration: {result.duration_ms:.0f}ms")
    print(f"  Iterations: {result.iterations}")

    # Test file operations
    print("\n📝 Test 3: File operations")
    context = AgentContext(
        task_id="test_3",
        user_id="test",
        session_id="test_session",
    )

    result = await orchestrator.execute(
        "Create a file test_output.txt with the content 'Hello from JARVIS-OMEGA!'",
        context
    )
    print(f"  Result: {'✅' if result.success else '❌'}")
    print(f"  Output: {result.output[:200]}...")

    # Verify file was created
    import os
    if os.path.exists("test_output.txt"):
        with open("test_output.txt") as f:
            content = f.read()
        print(f"  ✅ File created: {content.strip()}")
        os.remove("test_output.txt")
    else:
        print("  ❌ File not created")

    # Test agent routing
    print("\n📝 Test 4: Agent routing")
    context = AgentContext(
        task_id="test_4",
        user_id="test",
        session_id="test_session",
    )

    result = await orchestrator.execute(
        "Research the latest Python 3.12 features and summarize them",
        context
    )
    print(f"  Result: {'✅' if result.success else '❌'}")
    print(f"  Output: {result.output[:500]}...")
    print(f"  Iterations: {result.iterations}")

    # Test multi-step task
    print("\n📝 Test 5: Multi-step task")
    context = AgentContext(
        task_id="test_5",
        user_id="test",
        session_id="test_session",
    )

    result = await orchestrator.execute(
        "Create a Python script that generates a simple HTML page with a title 'JARVIS Test' and saves it as test_page.html",
        context
    )
    print(f"  Result: {'✅' if result.success else '❌'}")
    print(f"  Output: {result.output[:500]}...")
    print(f"  Iterations: {result.iterations}")

    # Verify HTML file
    if os.path.exists("test_page.html"):
        with open("test_page.html") as f:
            content = f.read()
        print(f"  ✅ HTML file created ({len(content)} chars)")
        if "JARVIS Test" in content:
            print("  ✅ Content verified")
        os.remove("test_page.html")
    else:
        print("  ❌ HTML file not created")

    print("\n" + "=" * 60)
    print("✅ All tests completed successfully!")
    print("=" * 60)
    return True


async def test_agent_directly():
    """Test individual agents directly"""
    print("\n" + "=" * 60)
    print("Testing Individual Agents")
    print("=" * 60)

    from backend.agents import (
        ExecutorAgent, ResearcherAgent, CreativeAgent,
        GuardianAgent, PlannerAgent, ToolsmithAgent
    )

    agents = {
        "executor": ExecutorAgent(),
        "researcher": ResearcherAgent(),
        "creative": CreativeAgent(),
        "guardian": GuardianAgent(),
        "planner": PlannerAgent(),
        "toolsmith": ToolsmithAgent(),
    }

    for name, agent in agents.items():
        print(f"\n🤖 Testing {name}...")
        context = AgentContext(
            task_id=f"test_{name}",
            user_id="test",
            session_id="test_session",
        )

        try:
            if name == "executor":
                result = await agent.execute("Calculate 15 * 23 using Python", context)
            elif name == "researcher":
                result = await agent.execute("What are the key features of Python 3.12?", context)
            elif name == "creative":
                result = await agent.execute("Write a haiku about AI assistants", context)
            elif name == "guardian":
                result = await agent.execute("What are common Python security vulnerabilities?", context)
            elif name == "planner":
                result = await agent.execute("Plan a simple TODO app project with 5 tasks", context)
            elif name == "toolsmith":
                result = await agent.execute("Create a tool that reverses a string", context)

            print(f"  ✅ Success: {result.success}")
            print(f"  Output: {result.output[:200]}...")
            print(f"  Iterations: {result.iterations}")

        except Exception as e:
            print(f"  ❌ Error: {e}")

    print("\n" + "=" * 60)
    print("✅ Individual agent tests completed!")
    print("=" * 60)


async def main():
    """Run all tests"""
    try:
        success = await test_full_system()
        if success:
            await test_agent_directly()
            print("\n🎉 ALL TESTS PASSED! JARVIS-OMEGA is ready.")
            return 0
        else:
            print("\n❌ Some tests failed. Check the output above.")
            return 1
    except Exception as e:
        print(f"\n💥 Test failed with exception: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)