"""
JARVIS OMEGA - Pytest Configuration
====================================
Shared fixtures and configuration for tests.
"""

import asyncio
import sys
from pathlib import Path

import pytest

# Ensure backend directory is importable for top-level backend modules
backend_path = Path(__file__).resolve().parent.parent
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

# Singleton attributes to reset across both ``module`` and ``backend.module`` namespaces
_SINGLETON_TARGETS: tuple[tuple[str, str | None, tuple[str, ...]], ...] = (
    ("config", "ConfigManager", ("_instance", "_config")),
    ("core.event_bus", None, ("_global_event_bus",)),
    ("core.state_manager", None, ("_global_state_manager",)),
    ("core.task_queue", None, ("_global_task_queue",)),
    ("memory.memory_manager", None, ("_global_memory",)),
    ("tools.tool_registry", None, ("_global_registry",)),
    ("security.anonymizer", None, ("_default_anonymizer",)),
)


def _reset_target_singletons() -> None:
    """Reset singleton globals on whichever import prefix is currently loaded."""
    for module_name, class_name, attr_names in _SINGLETON_TARGETS:
        for candidate_name in (module_name, f"backend.{module_name}"):
            mod = sys.modules.get(candidate_name)
            if mod is None:
                continue
            target_obj = getattr(mod, class_name, None) if class_name else mod
            if target_obj is None:
                continue
            for attr in attr_names:
                if hasattr(target_obj, attr):
                    setattr(target_obj, attr, None)


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(autouse=True)
def reset_singletons():
    """Reset singleton instances before and after each test."""
    _reset_target_singletons()
    yield
    _reset_target_singletons()


# Pytest markers
def pytest_configure(config):
    """Configure pytest markers."""
    config.addinivalue_line("markers", "asyncio: mark test as async")
    config.addinivalue_line("markers", "integration: mark test as integration test")
    config.addinivalue_line("markers", "slow: mark test as slow")


# Async test support
pytest_plugins = ("pytest_asyncio",)
