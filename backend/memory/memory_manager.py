"""
JARVIS OMEGA - Memory Manager
==============================
Unified 7-tier memory management with automatic consolidation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("jarvis.memory.manager")


# =============================================================================
# MEMORY TYPES
# =============================================================================

class MemoryTier(Enum):
    SHORT_TERM = "short_term"      # Immediate context (seconds-minutes)
    WORKING = "working"            # Active task memory (minutes-hours)
    EPISODIC = "episodic"          # Personal experiences (Mem0)
    SEMANTIC = "semantic"          # Facts & knowledge (ChromaDB)
    GRAPH = "graph"                # Relationships (Neo4j + GraphRAG)
    PROCEDURAL = "procedural"      # Skills & procedures
    REFLECTIVE = "reflective"      # Self-improvement logs


@dataclass
class MemoryEntry:
    """Unified memory entry."""
    entry_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    tier: MemoryTier = MemoryTier.SHORT_TERM
    content: str = ""
    metadata: dict = field(default_factory=dict)
    embedding: list[float] | None = None
    timestamp: float = field(default_factory=time.time)
    importance: float = 0.5  # 0-1
    access_count: int = 0
    last_accessed: float = field(default_factory=time.time)
    expires_at: float | None = None
    source: str = "user"
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "entry_id": self.entry_id,
            "tier": self.tier.value,
            "content": self.content,
            "metadata": self.metadata,
            "embedding": self.embedding,
            "timestamp": self.timestamp,
            "importance": self.importance,
            "access_count": self.access_count,
            "last_accessed": self.last_accessed,
            "expires_at": self.expires_at,
            "source": self.source,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MemoryEntry":
        return cls(
            entry_id=data.get("entry_id", str(uuid.uuid4())),
            tier=MemoryTier(data.get("tier", "short_term")),
            content=data.get("content", ""),
            metadata=data.get("metadata", {}),
            embedding=data.get("embedding"),
            timestamp=data.get("timestamp", time.time()),
            importance=data.get("importance", 0.5),
            access_count=data.get("access_count", 0),
            last_accessed=data.get("last_accessed", time.time()),
            expires_at=data.get("expires_at"),
            source=data.get("source", "user"),
            tags=data.get("tags", []),
        )


# =============================================================================
# MEMORY MANAGER
# =============================================================================

class MemoryManager:
    """
    Unified 7-tier memory management system.
    Handles storage, retrieval, consolidation, and cross-tier operations.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._initialized = False

        # Tier configurations
        self.tier_configs = {
            MemoryTier.SHORT_TERM: {
                "max_entries": 1000,
                "ttl": 3600,  # 1 hour
                "consolidate_after": 300,  # 5 min
            },
            MemoryTier.WORKING: {
                "max_entries": 5000,
                "ttl": 86400,  # 24 hours
                "consolidate_after": 3600,  # 1 hour
            },
            MemoryTier.EPISODIC: {
                "max_entries": 100000,
                "ttl": None,  # Permanent
                "consolidate_after": 86400,  # 1 day
            },
            MemoryTier.SEMANTIC: {
                "max_entries": 50000,
                "ttl": None,
                "consolidate_after": 86400,
            },
            MemoryTier.GRAPH: {
                "max_entries": 100000,
                "ttl": None,
                "consolidate_after": 86400,
            },
            MemoryTier.PROCEDURAL: {
                "max_entries": 10000,
                "ttl": None,
                "consolidate_after": 604800,  # 1 week
            },
            MemoryTier.REFLECTIVE: {
                "max_entries": 10000,
                "ttl": None,
                "consolidate_after": 604800,
            },
        }

        # Storage backends (initialized on demand)
        self._short_term = None
        self._working = None
        self._episodic = None
        self._semantic = None
        self._graph = None
        self._procedural = None
        self._reflective = None

        # Consolidation
        self._consolidation_task: asyncio.Task | None = None
        self._running = False

        # Stats
        self._stats = {
            "total_entries": 0,
            "entries_by_tier": {t.value: 0 for t in MemoryTier},
            "queries": 0,
            "consolidations": 0,
        }

    async def initialize(self) -> bool:
        """Initialize all memory tiers."""
        try:
            # Initialize core tiers
            await self._init_short_term()
            await self._init_working()

            # Initialize persistent tiers
            await self._init_episodic()
            await self._init_semantic()
            await self._init_graph()

            # Initialize specialized tiers
            await self._init_procedural()
            await self._init_reflective()

            # Start consolidation loop
            self._running = True
            self._consolidation_task = asyncio.create_task(self._consolidation_loop())

            self._initialized = True
            logger.info("MemoryManager initialized with 7 tiers")
            return True

        except Exception as e:
            logger.exception(f"MemoryManager initialization failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown memory manager."""
        self._running = False

        if self._consolidation_task:
            self._consolidation_task.cancel()
            try:
                await self._consolidation_task
            except asyncio.CancelledError:
                pass

        # Shutdown backends
        for backend in [
            self._short_term,
            self._working,
            self._episodic,
            self._semantic,
            self._graph,
            self._procedural,
            self._reflective,
        ]:
            if backend and hasattr(backend, 'shutdown'):
                await backend.shutdown()

        logger.info("MemoryManager shutdown")

    # -------------------------------------------------------------------------
    # TIER INITIALIZATION
    # -------------------------------------------------------------------------

    async def _init_short_term(self) -> None:
        from .short_term import ShortTermMemory
        self._short_term = ShortTermMemory(self.tier_configs[MemoryTier.SHORT_TERM])
        await self._short_term.initialize()

    async def _init_working(self) -> None:
        from .working import WorkingMemory
        self._working = WorkingMemory(self.tier_configs[MemoryTier.WORKING])
        await self._working.initialize()

    async def _init_episodic(self) -> None:
        try:
            from .episodic import EpisodicMemory
            self._episodic = EpisodicMemory(self.config.get("episodic", {}))
            await self._episodic.initialize()
        except Exception as e:
            logger.warning(f"Episodic memory init failed: {e}")

    async def _init_semantic(self) -> None:
        try:
            from .semantic import SemanticMemory
            self._semantic = SemanticMemory(self.config.get("semantic", {}))
            await self._semantic.initialize()
        except Exception as e:
            logger.warning(f"Semantic memory init failed: {e}")

    async def _init_graph(self) -> None:
        try:
            from .graph import GraphMemory
            self._graph = GraphMemory(self.config.get("graph", {}))
            await self._graph.initialize()
        except Exception as e:
            logger.warning(f"Graph memory init failed: {e}")

    async def _init_procedural(self) -> None:
        from .procedural import ProceduralMemory
        self._procedural = ProceduralMemory(self.tier_configs[MemoryTier.PROCEDURAL])
        await self._procedural.initialize()

    async def _init_reflective(self) -> None:
        from .reflective import ReflectiveMemory
        self._reflective = ReflectiveMemory(self.tier_configs[MemoryTier.REFLECTIVE])
        await self._reflective.initialize()

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(
        self,
        content: str,
        tier: MemoryTier = MemoryTier.SHORT_TERM,
        metadata: dict | None = None,
        embedding: list[float] | None = None,
        importance: float = 0.5,
        tags: list[str] | None = None,
        expires_at: float | None = None,
        source: str = "user",
    ) -> str:
        """Store content in specified tier."""
        entry = MemoryEntry(
            tier=tier,
            content=content,
            metadata=metadata or {},
            embedding=embedding,
            importance=importance,
            tags=tags or [],
            expires_at=expires_at,
            source=source,
        )

        backend = self._get_backend(tier)
        if backend:
            await backend.store(entry)

        self._stats["total_entries"] += 1
        self._stats["entries_by_tier"][tier.value] += 1

        return entry.entry_id

    async def retrieve(
        self,
        query: str,
        tier: MemoryTier | None = None,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[MemoryEntry]:
        """Retrieve memories matching query."""
        self._stats["queries"] += 1

        tiers = [tier] if tier else list(MemoryTier)
        all_results = []

        for t in tiers:
            backend = self._get_backend(t)
            if backend:
                try:
                    results = await backend.search(
                        query=query,
                        limit=limit,
                        min_importance=min_importance,
                        tags=tags,
                    )
                    all_results.extend(results)
                except Exception as e:
                    logger.error(f"Search failed for {t.value}: {e}")

        # Sort by importance and recency
        all_results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return all_results[:limit]

    async def search(
        self,
        query: str,
        limit: int = 10,
        tier: str | MemoryTier | None = None,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """High-level search returning serializable results (used by REST API & agents)."""
        resolved_tier = MemoryTier(tier) if isinstance(tier, str) else tier
        entries = await self.retrieve(
            query=query,
            tier=resolved_tier,
            limit=limit,
            min_importance=min_importance,
            tags=tags,
        )
        return {
            "results": [e.to_dict() for e in entries],
            "count": len(entries),
        }

    async def ingest(
        self,
        content: str,
        metadata: dict | None = None,
        tier: str | MemoryTier = MemoryTier.EPISODIC,
        importance: float = 0.5,
        tags: list[str] | None = None,
        source: str = "user",
    ) -> dict[str, Any]:
        """High-level ingest returning entry metadata (used by REST API & agents)."""
        resolved_tier = MemoryTier(tier) if isinstance(tier, str) else tier
        entry_id = await self.store(
            content=content,
            tier=resolved_tier,
            metadata=metadata or {},
            importance=importance,
            tags=tags or [],
            source=source,
        )
        return {
            "status": "stored",
            "entry_id": entry_id,
            "tier": resolved_tier.value,
        }

    async def get_by_id(self, entry_id: str, tier: MemoryTier | None = None) -> MemoryEntry | None:
        """Get memory entry by ID."""
        tiers = [tier] if tier else list(MemoryTier)

        for t in tiers:
            backend = self._get_backend(t)
            if backend:
                try:
                    entry = await backend.get_by_id(entry_id)
                    if entry:
                        return entry
                except Exception as e:
                    logger.error(f"Get by ID failed for {t.value}: {e}")

        return None

    async def update(
        self,
        entry_id: str,
        tier: MemoryTier,
        updates: dict,
    ) -> bool:
        """Update memory entry."""
        backend = self._get_backend(tier)
        if backend:
            return await backend.update(entry_id, updates)
        return False

    async def delete(self, entry_id: str, tier: MemoryTier | None = None) -> bool:
        """Delete memory entry."""
        tiers = [tier] if tier else list(MemoryTier)

        for t in tiers:
            backend = self._get_backend(t)
            if backend:
                try:
                    if await backend.delete(entry_id):
                        self._stats["total_entries"] -= 1
                        self._stats["entries_by_tier"][t.value] -= 1
                        return True
                except Exception as e:
                    logger.error(f"Delete failed for {t.value}: {e}")

        return False

    # -------------------------------------------------------------------------
    # CROSS-TIER OPERATIONS
    # -------------------------------------------------------------------------

    async def promote(self, entry_id: str, from_tier: MemoryTier, to_tier: MemoryTier) -> bool:
        """Promote memory to higher tier."""
        entry = await self.get_by_id(entry_id, from_tier)
        if not entry:
            return False

        # Store in target tier
        new_id = await self.store(
            content=entry.content,
            tier=to_tier,
            metadata=entry.metadata,
            embedding=entry.embedding,
            importance=entry.importance,
            tags=entry.tags,
            source=entry.source,
        )

        # Delete from source tier
        await self.delete(entry_id, from_tier)
        return True

    async def consolidate(self, force: bool = False) -> dict:
        """Run memory consolidation across tiers."""
        results = {}

        # Short-term -> Working
        results["short_to_working"] = await self._consolidate_tier(
            MemoryTier.SHORT_TERM, MemoryTier.WORKING, force
        )

        # Working -> Episodic/Semantic
        results["working_to_episodic"] = await self._consolidate_tier(
            MemoryTier.WORKING, MemoryTier.EPISODIC, force
        )
        results["working_to_semantic"] = await self._consolidate_tier(
            MemoryTier.WORKING, MemoryTier.SEMANTIC, force
        )

        # Build graph relationships
        results["graph_building"] = await self._build_graph_relations()

        self._stats["consolidations"] += 1
        return results

    async def _consolidate_tier(
        self,
        from_tier: MemoryTier,
        to_tier: MemoryTier,
        force: bool,
    ) -> dict:
        """Consolidate memories from one tier to another."""
        source = self._get_backend(from_tier)
        target = self._get_backend(to_tier)

        if not source or not target:
            return {"promoted": 0, "error": "Backend not available"}

        config = self.tier_configs[from_tier]
        if not force:
            # Check if consolidation is needed
            stats = await source.get_stats()
            if stats.get("entry_count", 0) < config["max_entries"] * 0.8:
                return {"promoted": 0, "reason": "Not needed"}

        # Get candidates for promotion
        candidates = await source.get_consolidation_candidates(
            limit=config["max_entries"] // 10,
            min_importance=0.7,
        )

        promoted = 0
        for entry in candidates:
            try:
                await target.store(entry)
                await source.delete(entry.entry_id)
                promoted += 1
            except Exception as e:
                logger.error(f"Promotion failed: {e}")

        return {"promoted": promoted, "candidates": len(candidates)}

    async def _build_graph_relations(self) -> dict:
        """Build graph relationships from episodic/semantic memories."""
        if not self._graph:
            return {"relations": 0, "error": "Graph not available"}

        # This would extract entities and relationships from memories
        # and create graph nodes/edges
        return {"relations": 0, "status": "placeholder"}

    # -------------------------------------------------------------------------
    # CONSOLIDATION LOOP
    # -------------------------------------------------------------------------

    async def _consolidation_loop(self) -> None:
        """Periodic consolidation task."""
        while self._running:
            try:
                await asyncio.sleep(3600)  # Run every hour
                if self._running:
                    await self.consolidate()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Consolidation loop error: {e}")
                await asyncio.sleep(60)

    # -------------------------------------------------------------------------
    # BACKEND ACCESS
    # -------------------------------------------------------------------------

    def _get_backend(self, tier: MemoryTier):
        """Get backend for tier."""
        backends = {
            MemoryTier.SHORT_TERM: self._short_term,
            MemoryTier.WORKING: self._working,
            MemoryTier.EPISODIC: self._episodic,
            MemoryTier.SEMANTIC: self._semantic,
            MemoryTier.GRAPH: self._graph,
            MemoryTier.PROCEDURAL: self._procedural,
            MemoryTier.REFLECTIVE: self._reflective,
        }
        return backends.get(tier)

    # -------------------------------------------------------------------------
    # QUERY HELPERS
    # -------------------------------------------------------------------------

    async def get_recent(self, tier: MemoryTier, limit: int = 10) -> list[MemoryEntry]:
        """Get recent entries from tier."""
        backend = self._get_backend(tier)
        if backend:
            return await backend.get_recent(limit)
        return []

    async def get_stats(self) -> dict:
        """Get memory system statistics."""
        stats = dict(self._stats)

        # Add per-tier stats
        for tier in MemoryTier:
            backend = self._get_backend(tier)
            if backend:
                try:
                    tier_stats = await backend.get_stats()
                    stats[f"{tier.value}_stats"] = tier_stats
                except Exception:
                    pass

        return stats

    async def health_check(self) -> dict:
        """Health check for all tiers."""
        health = {"healthy": True, "tiers": {}}

        for tier in MemoryTier:
            backend = self._get_backend(tier)
            if backend:
                try:
                    if hasattr(backend, 'health_check'):
                        tier_health = await backend.health_check()
                        health["tiers"][tier.value] = tier_health
                    else:
                        health["tiers"][tier.value] = {"healthy": True}
                except Exception as e:
                    health["tiers"][tier.value] = {"healthy": False, "error": str(e)}
                    health["healthy"] = False

        return health


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_memory: MemoryManager | None = None


def get_memory_manager(config: dict | None = None) -> MemoryManager:
    global _global_memory
    if _global_memory is None:
        _global_memory = MemoryManager(config)
    return _global_memory


async def init_memory_manager(config: dict | None = None) -> MemoryManager:
    manager = get_memory_manager(config)
    await manager.initialize()
    return manager


async def shutdown_memory_manager() -> None:
    global _global_memory
    if _global_memory:
        await _global_memory.shutdown()
        _global_memory = None


__all__ = [
    "MemoryManager",
    "MemoryTier",
    "MemoryEntry",
    "get_memory_manager",
    "init_memory_manager",
    "shutdown_memory_manager",
]