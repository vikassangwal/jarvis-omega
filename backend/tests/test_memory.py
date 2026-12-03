"""
JARVIS OMEGA - Memory Tests
============================
Tests for the 7-tier memory management system, CodeMemory, user isolation,
deduplication, retention/TTL, importance promotion, graph relations,
JSON/Markdown export, and full user deletion.
"""

import json
import time
import pytest

from backend.memory import (
    CodeMemory,
    MemoryEntry,
    MemoryManager,
    MemoryTier,
)


@pytest.fixture
async def memory_manager(tmp_path):
    """Create an isolated MemoryManager backed by tmp_path for each test."""
    mgr = MemoryManager({"storage_dir": str(tmp_path / "memory_data")})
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
    assert entry is not None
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

    # Should now be in working memory with preserved ID
    entry = await memory_manager.get_by_id(entry_id, tier=MemoryTier.WORKING)
    assert entry is not None
    assert entry.tier == MemoryTier.WORKING
    assert await memory_manager.get_by_id(entry_id, tier=MemoryTier.SHORT_TERM) is None


# =============================================================================
# NEW COMPREHENSIVE TESTS
# =============================================================================


@pytest.mark.asyncio
async def test_memory_entry_metadata_fields(memory_manager):
    """Verify user_id, provenance, created_by_agent, expires_at, and content_hash fields."""
    exp = time.time() + 3600
    eid = await memory_manager.store(
        content="Agent observation for Alice",
        tier=MemoryTier.WORKING,
        user_id="alice",
        provenance="agent_reasoning",
        created_by_agent="planner",
        expires_at=exp,
    )
    entry = await memory_manager.get_by_id(eid, tier=MemoryTier.WORKING, user_id="alice")
    assert entry is not None
    assert entry.user_id == "alice"
    assert entry.provenance == "agent_reasoning"
    assert entry.created_by_agent == "planner"
    assert entry.expires_at == exp
    assert len(entry.content_hash) == 64  # SHA-256 hex digest


@pytest.mark.asyncio
async def test_strict_user_isolation_across_all_tiers(memory_manager):
    """User A must never see, update, promote, or delete User B's memories across any tier."""
    user_a_ids: dict[MemoryTier, str] = {}
    user_b_ids: dict[MemoryTier, str] = {}

    for tier in MemoryTier:
        user_a_ids[tier] = await memory_manager.store(
            content=f"Shared secret keyword alpha in {tier.value}",
            tier=tier,
            metadata={"name": f"SharedNode_{tier.value}", "entity_type": "Concept"},
            user_id="user_a",
            importance=0.8,
            tags=["shared_tag"],
        )
        user_b_ids[tier] = await memory_manager.store(
            content=f"Shared secret keyword alpha in {tier.value}",
            tier=tier,
            metadata={"name": f"SharedNode_{tier.value}", "entity_type": "Concept"},
            user_id="user_b",
            importance=0.8,
            tags=["shared_tag"],
        )

    for tier in MemoryTier:
        a_id = user_a_ids[tier]
        b_id = user_b_ids[tier]
        assert a_id != b_id

        # Cross-user get_by_id blocked
        assert await memory_manager.get_by_id(b_id, tier=tier, user_id="user_a") is None
        assert await memory_manager.get_by_id(a_id, tier=tier, user_id="user_b") is None

        # Cross-user update blocked
        assert await memory_manager.update(b_id, tier, {"content": "tampered"}, user_id="user_a") is False
        b_entry = await memory_manager.get_by_id(b_id, tier=tier, user_id="user_b")
        assert b_entry is not None
        assert "tampered" not in b_entry.content

        # Cross-user delete blocked
        assert await memory_manager.delete(b_id, tier=tier, user_id="user_a") is False
        assert await memory_manager.get_by_id(b_id, tier=tier, user_id="user_b") is not None

        # Search isolation
        a_results = await memory_manager.retrieve("Shared secret", tier=tier, user_id="user_a")
        assert len(a_results) == 1
        assert a_results[0].user_id == "user_a"
        assert a_results[0].entry_id == a_id

    # Cross-user promote blocked
    assert await memory_manager.promote(
        user_b_ids[MemoryTier.SHORT_TERM],
        MemoryTier.SHORT_TERM,
        MemoryTier.WORKING,
        user_id="user_a",
    ) is False

    # High-level search/ingest isolation
    ingest_b = await memory_manager.ingest(
        content="Bob private note about deployment",
        tier="episodic",
        user_id="user_b",
    )
    assert ingest_b["user_id"] == "user_b"
    search_a = await memory_manager.search("deployment", tier="episodic", user_id="user_a")
    assert search_a["count"] == 0
    search_b = await memory_manager.search("deployment", tier="episodic", user_id="user_b")
    assert search_b["count"] == 1


@pytest.mark.asyncio
async def test_code_memory_user_isolation(tmp_path):
    """CodeMemory enforces strict per-user isolation."""
    cm = CodeMemory(collection_name="test_code", persist_dir=str(tmp_path / "code_db"))
    await cm.initialize()

    id_a = await cm.add_code_element(
        file_path="app.py",
        content="def compute_secret(): return 42",
        language="python",
        element_type="function",
        name="compute_secret",
        user_id="alice",
    )
    id_b = await cm.add_code_element(
        file_path="app.py",
        content="def compute_secret(): return 99",
        language="python",
        element_type="function",
        name="compute_secret",
        user_id="bob",
    )

    assert id_a != id_b
    assert await cm.get_element(id_b, user_id="alice") is None
    assert await cm.update_element(id_b, user_id="alice", docstring="hacked") is False
    assert await cm.delete_element(id_b, user_id="alice") is False

    alice_hits = await cm.search("compute_secret", user_id="alice")
    assert len(alice_hits) == 1
    assert alice_hits[0].user_id == "alice"

    deleted_b = await cm.delete_user_memories("bob")
    assert deleted_b == 1
    assert await cm.get_element(id_b, user_id="bob") is None
    assert await cm.get_element(id_a, user_id="alice") is not None
    await cm.close()


@pytest.mark.asyncio
async def test_content_hash_deduplication(memory_manager):
    """Storing identical content for the same user deduplicates and merges metadata/tags."""
    id1 = await memory_manager.store(
        content="User prefers dark mode IDE",
        tier=MemoryTier.SEMANTIC,
        importance=0.4,
        tags=["ui"],
        user_id="alice",
    )
    id2 = await memory_manager.store(
        content="  User prefers dark mode IDE  ",
        tier=MemoryTier.SEMANTIC,
        importance=0.9,
        tags=["preferences"],
        user_id="alice",
    )
    # Different user with same content must NOT deduplicate
    id_bob = await memory_manager.store(
        content="User prefers dark mode IDE",
        tier=MemoryTier.SEMANTIC,
        importance=0.5,
        user_id="bob",
    )

    assert id1 == id2
    assert id_bob != id1

    entry = await memory_manager.get_by_id(id1, tier=MemoryTier.SEMANTIC, user_id="alice")
    assert entry is not None
    assert entry.importance == 0.9
    assert entry.access_count >= 1
    assert set(entry.tags) == {"ui", "preferences"}


@pytest.mark.asyncio
async def test_importance_based_promotion(memory_manager):
    """promote_important_memories promotes high-importance entries along tier hierarchy."""
    high_st = await memory_manager.store(
        content="Critical architecture decision",
        tier=MemoryTier.SHORT_TERM,
        importance=0.92,
        user_id="alice",
    )
    low_st = await memory_manager.store(
        content="Ephemeral greeting",
        tier=MemoryTier.SHORT_TERM,
        importance=0.2,
        user_id="alice",
    )
    high_wk = await memory_manager.store(
        content="Long-term user goal",
        tier=MemoryTier.WORKING,
        importance=0.88,
        user_id="alice",
    )

    summary = await memory_manager.promote_important_memories(
        min_importance=0.75,
        user_id="alice",
    )
    assert summary["short_to_working"] == 1
    assert summary["working_to_episodic"] == 1
    assert summary["promoted"] == 2

    assert await memory_manager.get_by_id(high_st, tier=MemoryTier.WORKING, user_id="alice") is not None
    assert await memory_manager.get_by_id(high_st, tier=MemoryTier.SHORT_TERM, user_id="alice") is None
    assert await memory_manager.get_by_id(low_st, tier=MemoryTier.SHORT_TERM, user_id="alice") is not None
    assert await memory_manager.get_by_id(high_wk, tier=MemoryTier.EPISODIC, user_id="alice") is not None


@pytest.mark.asyncio
async def test_ttl_retention_enforcement(memory_manager):
    """Expired entries are excluded from retrieval and purged by enforce_retention."""
    now = time.time()
    expired_id = await memory_manager.store(
        content="Temporary OTP token",
        tier=MemoryTier.EPISODIC,
        expires_at=now - 10.0,
        user_id="alice",
    )
    active_id = await memory_manager.store(
        content="Permanent user preference",
        tier=MemoryTier.EPISODIC,
        expires_at=now + 3600.0,
        user_id="alice",
    )

    # Expired entry is invisible to search/get_by_id
    results = await memory_manager.retrieve("OTP", tier=MemoryTier.EPISODIC, user_id="alice")
    assert results == []

    # Add another expired entry in working tier and run enforce_retention
    expired_wk = await memory_manager.store(
        content="Stale working scratchpad",
        tier=MemoryTier.WORKING,
        expires_at=now - 5.0,
        user_id="alice",
    )
    purge_result = await memory_manager.enforce_retention(now=now)
    assert purge_result["expired_removed"] >= 1
    assert await memory_manager.get_by_id(expired_id, tier=MemoryTier.EPISODIC, user_id="alice") is None
    assert await memory_manager.get_by_id(expired_wk, tier=MemoryTier.WORKING, user_id="alice") is None
    assert await memory_manager.get_by_id(active_id, tier=MemoryTier.EPISODIC, user_id="alice") is not None


@pytest.mark.asyncio
async def test_real_build_graph_relations(memory_manager):
    """_build_graph_relations extracts real entities/keywords and creates co-occurrence edges."""
    await memory_manager.store(
        content="Alice built JarvisOmega using FastAPI and ChromaDB for vector search.",
        tier=MemoryTier.EPISODIC,
        tags=["architecture", "python"],
        user_id="alice",
        importance=0.85,
    )
    await memory_manager.store(
        content="FastAPI integrates cleanly with ChromaDB and Neo4j.",
        tier=MemoryTier.SEMANTIC,
        tags=["architecture"],
        user_id="alice",
        importance=0.9,
    )
    await memory_manager.store(
        content="Bob uses Django and Postgres.",
        tier=MemoryTier.EPISODIC,
        tags=["backend"],
        user_id="bob",
        importance=0.8,
    )

    report = await memory_manager._build_graph_relations()
    assert report.get("status") == "completed"
    assert report["relations"] > 0
    assert report["nodes_created"] > 0

    # Verify real nodes & edges exist in GraphMemory strictly scoped per user
    alice_neighbors = await memory_manager._graph.get_neighbors("FastAPI", user_id="alice")
    neighbor_names = {n["entity"]["metadata"]["name"] for n in alice_neighbors}
    assert "ChromaDB" in neighbor_names
    assert "Django" not in neighbor_names

    bob_neighbors = await memory_manager._graph.get_neighbors("Django", user_id="bob")
    bob_neighbor_names = {n["entity"]["metadata"]["name"] for n in bob_neighbors}
    assert "Postgres" in bob_neighbor_names
    assert "FastAPI" not in bob_neighbor_names


@pytest.mark.asyncio
async def test_export_memories_json_and_markdown(memory_manager):
    """export_memories exports strictly user-scoped memories in JSON and Markdown."""
    await memory_manager.store(
        content="Alice semantic fact about Python",
        tier=MemoryTier.SEMANTIC,
        tags=["python"],
        user_id="alice",
        importance=0.8,
    )
    await memory_manager.store(
        content="Bob private secret",
        tier=MemoryTier.SEMANTIC,
        tags=["secret"],
        user_id="bob",
        importance=0.9,
    )

    json_out = await memory_manager.export_memories(user_id="alice", format="json")
    parsed = json.loads(json_out)
    assert parsed["user_id"] == "alice"
    assert parsed["count"] == 1
    assert parsed["memories"][0]["content"] == "Alice semantic fact about Python"

    md_out = await memory_manager.export_memories(user_id="alice", format="markdown")
    assert "# Memory Export for `alice`" in md_out
    assert "Alice semantic fact about Python" in md_out
    assert "Bob private secret" not in md_out

    with pytest.raises(ValueError):
        await memory_manager.export_memories(user_id="alice", format="xml")


@pytest.mark.asyncio
async def test_delete_user_memories_wipes_all_tiers_only_for_target_user(memory_manager):
    """delete_user_memories wipes all tiers for User A without affecting User B."""
    for tier in MemoryTier:
        await memory_manager.store(
            content=f"Alice data in {tier.value}",
            tier=tier,
            metadata={"name": f"AliceNode_{tier.value}"},
            user_id="alice",
        )
        await memory_manager.store(
            content=f"Bob data in {tier.value}",
            tier=tier,
            metadata={"name": f"BobNode_{tier.value}"},
            user_id="bob",
        )

    res = await memory_manager.delete_user_memories("alice")
    assert res["user_id"] == "alice"
    assert res["deleted_total"] == len(list(MemoryTier))

    # Alice has 0 memories across all tiers
    alice_export = json.loads(await memory_manager.export_memories(user_id="alice", format="json"))
    assert alice_export["count"] == 0

    # Bob still has all memories intact
    bob_export = json.loads(await memory_manager.export_memories(user_id="bob", format="json"))
    assert bob_export["count"] == len(list(MemoryTier))


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
