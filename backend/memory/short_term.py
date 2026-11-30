"""
JARVIS OMEGA - Short-Term Memory
=================================
Immediate context memory (seconds to minutes).
In-memory storage with TTL and LRU eviction.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import OrderedDict
from typing import Any, Optional

from memory.memory_manager import MemoryEntry, MemoryTier

logger = logging.getLogger("jarvis.memory.short_term")


class ShortTermMemory:
    """
    Short-term memory with fast in-memory access.
    - TTL-based expiration
    - LRU eviction when capacity reached
    - Thread-safe operations
    """

    def __init__(self, config: dict):
        self.config = config
        self.max_entries = config.get("max_entries", 1000)
        self.ttl = config.get("ttl", 3600)  # 1 hour default
        self.consolidate_after = config.get("consolidate_after", 300)  # 5 min

        # Storage: OrderedDict for LRU
        self._store: OrderedDict[str, MemoryEntry] = OrderedDict()
        self._lock = asyncio.Lock()
        self._initialized = False

    async def initialize(self) -> bool:
        """Initialize short-term memory."""
        self._initialized = True
        logger.info("ShortTermMemory initialized")
        return True

    async def store(self, entry: MemoryEntry) -> None:
        """Store entry in short-term memory."""
        async with self._lock:
            # Ensure tier is set
            entry.tier = MemoryTier.SHORT_TERM
            entry.expires_at = time.time() + self.ttl

            # LRU eviction if at capacity
            if len(self._store) >= self.max_entries:
                self._store.popitem(last=False)  # Remove oldest

            self._store[entry.entry_id] = entry
            # Move to end (most recent)
            self._store.move_to_end(entry.entry_id)

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[MemoryEntry]:
        """Search entries (simple text matching)."""
        async with self._lock:
            self._cleanup_expired()

            results = []
            query_lower = query.lower()

            for entry in reversed(self._store.values()):  # Most recent first
                if entry.importance < min_importance:
                    continue
                if tags and not any(tag in entry.tags for tag in tags):
                    continue
                if query_lower in entry.content.lower():
                    results.append(entry)
                    if len(results) >= limit:
                        break

            # Update access time for found entries
            for entry in results:
                entry.access_count += 1
                entry.last_accessed = time.time()
                self._store.move_to_end(entry.entry_id)

            return results

    async def get_by_id(self, entry_id: str) -> MemoryEntry | None:
        """Get entry by ID."""
        async with self._lock:
            entry = self._store.get(entry_id)
            if entry:
                # Check expiration
                if entry.expires_at and time.time() > entry.expires_at:
                    del self._store[entry_id]
                    return None
                entry.access_count += 1
                entry.last_accessed = time.time()
                self._store.move_to_end(entry_id)
            return entry

    async def update(self, entry_id: str, updates: dict) -> bool:
        """Update entry."""
        async with self._lock:
            entry = self._store.get(entry_id)
            if not entry:
                return False

            for key, value in updates.items():
                if hasattr(entry, key):
                    setattr(entry, key, value)

            entry.last_accessed = time.time()
            self._store.move_to_end(entry_id)
            return True

    async def delete(self, entry_id: str) -> bool:
        """Delete entry."""
        async with self._lock:
            if entry_id in self._store:
                del self._store[entry_id]
                return True
            return False

    async def get_recent(self, limit: int = 10) -> list[MemoryEntry]:
        """Get most recent entries."""
        async with self._lock:
            self._cleanup_expired()
            return list(reversed(list(self._store.values())))[:limit]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[MemoryEntry]:
        """Get entries ready for consolidation to working memory."""
        async with self._lock:
            self._cleanup_expired()
            candidates = [
                entry for entry in self._store.values()
                if entry.importance >= min_importance
                and entry.access_count > 1
            ]
            # Sort by importance and access count
            candidates.sort(key=lambda e: (e.importance, e.access_count), reverse=True)
            return candidates[:limit]

    async def get_stats(self) -> dict:
        """Get memory statistics."""
        async with self._lock:
            self._cleanup_expired()
            return {
                "entry_count": len(self._store),
                "max_entries": self.max_entries,
                "ttl": self.ttl,
                "utilization": len(self._store) / self.max_entries if self.max_entries > 0 else 0,
            }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._store)}

    def _cleanup_expired(self) -> None:
        """Remove expired entries."""
        now = time.time()
        expired = [
            eid for eid, entry in self._store.items()
            if entry.expires_at and now > entry.expires_at
        ]
        for eid in expired:
            del self._store[eid]


__all__ = ["ShortTermMemory"]