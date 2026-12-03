"""
JARVIS OMEGA - State Manager Tests
===================================
Tests for the state management system.
"""

import pytest
import pytest_asyncio
from core.state_manager import StateManager


@pytest_asyncio.fixture
async def state_manager(tmp_path):
    """Create state manager for tests using an isolated temporary directory."""
    mgr = StateManager(persistence_path=str(tmp_path / "test_state"))
    await mgr.initialize()
    try:
        yield mgr
    finally:
        await mgr.shutdown()


@pytest.mark.asyncio
async def test_state_set_get(state_manager):
    """Test basic set/get operations."""
    state_manager.set("test.key", "value")
    assert state_manager.get("test.key") == "value"


@pytest.mark.asyncio
async def test_state_nested_keys(state_manager):
    """Test nested dot-notation keys."""
    state_manager.set("agent.executor.status", "running")
    state_manager.set("agent.executor.tasks", 5)

    assert state_manager.get("agent.executor.status") == "running"
    assert state_manager.get("agent.executor.tasks") == 5
    assert state_manager.get("agent.executor") == {"status": "running", "tasks": 5}


@pytest.mark.asyncio
async def test_state_delete(state_manager):
    """Test key deletion."""
    state_manager.set("test.key", "value")
    assert state_manager.exists("test.key")

    state_manager.delete("test.key")
    assert not state_manager.exists("test.key")
    assert state_manager.get("test.key") is None


@pytest.mark.asyncio
async def test_state_increment(state_manager):
    """Test atomic increment."""
    state_manager.set("counter", 0)
    state_manager.increment("counter")
    state_manager.increment("counter", 5)

    assert state_manager.get("counter") == 6


@pytest.mark.asyncio
async def test_state_subscribe(state_manager):
    """Test subscription to key changes."""
    changes = []

    def callback(new_val, old_val):
        changes.append((new_val, old_val))

    unsubscribe = state_manager.subscribe("test.key", callback)

    state_manager.set("test.key", "value1")
    state_manager.set("test.key", "value2")

    assert len(changes) == 2
    assert changes[0] == ("value1", None)
    assert changes[1] == ("value2", "value1")

    unsubscribe()
    state_manager.set("test.key", "value3")
    assert len(changes) == 2  # No more notifications


@pytest.mark.asyncio
async def test_state_snapshots(state_manager):
    """Test state snapshots and snapshot immutability after restore."""
    state_manager.set("key1", "value1")
    state_manager.set("nested.item", "initial")

    snapshot_id = state_manager.create_snapshot("test snapshot")

    state_manager.set("key1", "modified")
    state_manager.set("key3", "value3")

    assert state_manager.get("key1") == "modified"

    assert state_manager.restore_snapshot(snapshot_id) is True

    assert state_manager.get("key1") == "value1"
    assert state_manager.get("nested.item") == "initial"
    assert state_manager.get("key3") is None

    # Mutating state after restore must not corrupt the stored snapshot
    state_manager.set("nested.item", "corrupted")
    assert state_manager.restore_snapshot(snapshot_id) is True
    assert state_manager.get("nested.item") == "initial"


@pytest.mark.asyncio
async def test_state_locks(state_manager):
    """Test distributed locks."""
    acquired = await state_manager.acquire_lock("test_lock", timeout=1.0)
    assert acquired

    # Try to acquire again (should fail/timeout)
    acquired2 = await state_manager.acquire_lock("test_lock", timeout=0.1)
    assert not acquired2

    state_manager.release_lock("test_lock")

    acquired3 = await state_manager.acquire_lock("test_lock", timeout=0.1)
    assert acquired3

    state_manager.release_lock("test_lock")


@pytest.mark.asyncio
async def test_state_lock_context_manager(state_manager):
    """Test lock context manager."""
    async with state_manager.lock("ctx_lock") as acquired:
        assert acquired


@pytest.mark.asyncio
async def test_state_stats(state_manager):
    """Test state statistics."""
    state_manager.set("a", 1)
    state_manager.set("b", 2)
    state_manager.set("c", 3)

    stats = state_manager.get_stats()
    assert stats["keys_count"] >= 3
    assert stats["version"] > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
