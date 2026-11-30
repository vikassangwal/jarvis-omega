"""
JARVIS OMEGA - Memory Tests
============================
Tests for the memory management system.
"""

import pytest
import asyncio
from backend.memory import MemoryManager, MemoryTier, MemoryEntry


@pytest.fixture
async def memory_manager():
    """Create memory manager for tests."""
    mgr = MemoryManager()
    await mgr.initialize()
    yield mgr
    await mgr.shutdown()


@pytest.mark.asyncio
async def test_memory_store_retrieve(memory_manager):
    """Test basic store and retrieve."""
    entry_id = await memory_manager.store(
        content="Test memory content",
        tier=MemoryTier.SHORT_TERM,
        importance=0.8,
        tags=["test"],
    )

    assert entry_id is not None

    results = await memory_manager.retrieve("Test memory", tier=MemoryTier.SHORT_TERM, limit=5)
    assert len(results) > 0
    assert "Test memory" in results[0].content


@pytest.mark.asyncio
async def test_memory_tiers(memory_manager):
    """Test storing in different tiers."""
    for tier in MemoryTier:
        entry_id = await memory_manager.store(
            content=f"Content for {tier.value}",
            tier=tier,
            importance=0.5,
        )
        assert entry_id is not None


@pytest.mark.asyncio
async def test_memory_get_by_id(memory_manager):
    """Test retrieving by ID."""
    entry_id = await memory_manager.store(
        content="Specific content",
        tier=MemoryTier.WORKING,
    )

    entry = await memory_manager.get_by_id(entry_id, tier=MemoryTier.WORKING)
    assert entry is not None
    assert entry.content == "Specific content"
    assert entry.tier == MemoryTier.WORKING


@pytest.mark.asyncio
async def test_memory_update(memory_manager):
    """Test updating memory entry."""
    entry_id = await memory_manager.store(
        content="Original content",
        tier=MemoryTier.EPISODIC,
        importance=0.5,
    )

    success = await memory_manager.update(
        entry_id,
        MemoryTier.EPISODIC,
        {"importance": 0.9, "tags": ["updated"]},
    )
    assert success

    entry = await memory_manager.get_by_id(entry_id, tier=MemoryTier.EPISODIC)
    assert entry.importance == 0.9
    assert "updated" in entry.tags


@pytest.mark.asyncio
async def test_memory_delete(memory_manager):
    """Test deleting memory entry."""
    entry_id = await memory_manager.store(
        content="To be deleted",
        tier=MemoryTier.SEMANTIC,
    )

    success = await memory_manager.delete(entry_id, tier=MemoryTier.SEMANTIC)
    assert success

    entry = await memory_manager.get_by_id(entry_id, tier=MemoryTier.SEMANTIC)
    assert entry is None


@pytest.mark.asyncio
async def test_memory_search_with_filters(memory_manager):
    """Test search with importance and tag filters."""
    await memory_manager.store(
        content="High importance memory",
        tier=MemoryTier.EPISODIC,
        importance=0.9,
        tags=["important", "test"],
    )
    await memory_manager.store(
        content="Low importance memory",
        tier=MemoryTier.EPISODIC,
        importance=0.2,
        tags=["test"],
    )

    # Search with min_importance filter
    results = await memory_manager.retrieve(
        "memory",
        tier=MemoryTier.EPISODIC,
        min_importance=0.5,
    )
    assert len(results) == 1
    assert results[0].importance == 0.9

    # Search with tag filter
    results = await memory_manager.retrieve(
        "memory",
        tier=MemoryTier.EPISODIC,
        tags=["important"],
    )
    assert len(results) == 1


@pytest.mark.asyncio
async def test_memory_stats(memory_manager):
    """Test memory statistics."""
    stats = await memory_manager.get_stats()
    assert "total_entries" in stats
    assert "entries_by_tier" in stats
    assert "queries" in stats


@pytest.mark.asyncio
async def test_memory_health_check(memory_manager):
    """Test health check."""
    health = await memory_manager.health_check()
    assert "healthy" in health
    assert "tiers" in health


@pytest.mark.asyncio
async def test_memory_promotion(memory_manager):
    """Test promoting memory between tiers."""
    entry_id = await memory_manager.store(
        content="Promote me",
        tier=MemoryTier.SHORT_TERM,
        importance=0.8,
    )

    success = await memory_manager.promote(entry_id, MemoryTier.SHORT_TERM, MemoryTier.WORKING)
    assert success

    # Should now be in working memory
    entry = await memory_manager.get_by_id(entry_id, tier=MemoryTier.WORKING)
    assert entry is not None
    assert entry.tier == MemoryTier.WORKING


if __name__ == "__main__":
    pytest.main([__file__, "-v"])