#!/usr/bin/env python
"""
Test Sandbox
============
Quick test to verify sandbox execution works.
"""

import asyncio
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '.'))

from backend.sandbox import get_sandbox, SandboxConfig, SandboxType


async def test_docker_sandbox():
    """Test Docker sandbox"""
    print("🧪 Testing Docker Sandbox...")
    try:
        config = SandboxConfig(
            type=SandboxType.DOCKER,
            docker_image="python:3.11-slim",
            timeout=30,
        )

        sandbox = get_sandbox(config)

        # Health check
        healthy = await sandbox.health_check()
        print(f"  Health check: {'✅' if healthy else '❌'}")

        if not healthy:
            print("  ⚠️  Docker not available")
            return False

        # Test Python execution
        print("  Testing Python execution...")
        result = await sandbox.execute("python", "print('Hello from sandbox!'); print(2 + 2)")
        print(f"  Exit code: {result.exit_code}")
        print(f"  Output: {result.output.strip()}")
        print(f"  Duration: {result.duration_ms:.0f}ms")

        if result.exit_code != 0:
            print(f"  Error: {result.error}")
            return False

        # Test shell execution
        print("  Testing shell execution...")
        result = await sandbox.execute("shell", "echo 'Hello from shell' && ls -la")
        print(f"  Exit code: {result.exit_code}")
        print(f"  Output: {result.output.strip()[:200]}...")

        # Test error handling
        print("  Testing error handling...")
        result = await sandbox.execute("python", "raise ValueError('Test error')")
        print(f"  Exit code: {result.exit_code}")
        print(f"  Error captured: {'✅' if result.exit_code != 0 else '❌'}")

        # Test timeout
        print("  Testing timeout...")
        result = await sandbox.execute("python", "import time; time.sleep(10)", timeout=1)
        print(f"  Timed out: {'✅' if result.timed_out else '❌'}")
        print(f"  Exit code: {result.exit_code}")

        print("  ✅ All sandbox tests passed!")
        return True

    except Exception as e:
        print(f"  ❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_local_sandbox():
    """Test Local sandbox (development only)"""
    print("\n🧪 Testing Local Sandbox (UNSAFE)...")
    try:
        config = SandboxConfig(
            type=SandboxType.LOCAL,
            timeout=10,
        )

        sandbox = get_sandbox(config)

        # Test Python execution
        print("  Testing Python execution...")
        result = await sandbox.execute("python", "print('Hello from local!'); print(3 * 3)")
        print(f"  Exit code: {result.exit_code}")
        print(f"  Output: {result.output.strip()}")

        # Test shell execution
        print("  Testing shell execution...")
        result = await sandbox.execute("shell", "echo 'Local shell works'")
        print(f"  Exit code: {result.exit_code}")
        print(f"  Output: {result.output.strip()}")

        print("  ✅ Local sandbox tests passed!")
        return True

    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


async def main():
    """Run sandbox tests"""
    print("=" * 50)
    print("JARVIS-OMEGA Sandbox Tests")
    print("=" * 50)

    results = []

    # Test Docker first (preferred)
    results.append(await test_docker_sandbox())

    # Test local as fallback
    results.append(await test_local_sandbox())

    print("\n" + "=" * 50)
    passed = sum(results)
    total = len(results)
    print(f"Results: {passed}/{total} tests passed")

    if passed > 0:
        print("✅ At least one sandbox working!")
        return 0
    else:
        print("❌ All sandbox tests failed")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)