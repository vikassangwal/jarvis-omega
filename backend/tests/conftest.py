"""
JARVIS OMEGA - Pytest Configuration
====================================
Shared fixtures and configuration for tests.
"""

import pytest
import asyncio
import sys
from pathlib import Path

# Add backend to path
backend_path = Path(__file__).parent.parent
sys.path.insert(0, str(backend_path))


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(autouse=True)
def reset_singletons():
    """Reset singleton instances between tests."""
    # Reset config manager
    from backend.config import ConfigManager
    ConfigManager._instance = None
    ConfigManager._config = None

    # Reset event bus
    from backend.core.event_bus import _global_event_bus
    import backend.core.event_bus
    backend.core.event_bus._global_event_bus = None

    # Reset state manager
    from backend.core.state_manager import _global_state_manager
    import backend.core.state_manager
    backend.core.state_manager._global_state_manager = None

    # Reset task queue
    from backend.core.task_queue import _global_task_queue
    import backend.core.task_queue
    backend.core.task_queue._global_task_queue = None

    # Reset memory manager
    from backend.memory.memory_manager import _global_memory
    import backend.memory.memory_manager
    backend.memory.memory_manager._global_memory = None

    # Reset tool registry
    from backend.tools.tool_registry import _global_registry
    import backend.tools.tool_registry
    backend.tools.tool_registry._global_registry = None

    # Reset anonymizer
    from backend.security.anonymizer import _default_anonymizer
    import backend.security.anonymizer
    backend.security.anonymizer._default_anonymizer = None

    yield

    # Cleanup after test
    pass


# Pytest markers
def pytest_configure(config):
    """Configure pytest markers."""
    config.addinivalue_line("markers", "asyncio: mark test as async")
    config.addinivalue_line("markers", "integration: mark test as integration test")
    config.addinivalue_line("markers", "slow: mark test as slow")


# Async test support
pytest_plugins = ("pytest_asyncio",)