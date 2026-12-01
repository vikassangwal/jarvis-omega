"""
JARVIS OMEGA - Short-term Memory
=================================
Immediate context memory with TTL and LRU eviction.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Optional

from memory.memory_manager import MemoryEntry, MemoryTier

logger = logging.getLogger("jarvis.memory.short_term")


@dataclass
class ShortTermConfig:
    max_entries: int = 1000
    ttl: int = 3600  # 1 hour
    consolidate_after: int = 300  # 5 minutes


class ShortTermMemory:
    """
    Short-term memory with automatic expiration and LRU eviction.
    Used for immediate conversation context and recent interactions.
    """

    def __init__(self, config: dict | None = None):
        self.config = ShortTermConfig(**(config or {}))
        self._store: OrderedDict[str, Any] = OrderedDict()
        self._timestamps: dict[str, float] = {}
        self._initialized = False
        self._cleanup_task: asyncio.Task | None = None

    async def initialize(self) -> bool:
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        self._initialized = True
        logger.info("Short-term memory initialized")
        return True

    async def shutdown(self) -> None:
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
        logger.info("Short-term memory shutdown")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: Any) -> bool:
        """Store memory entry."""
        # Move to end (most recent)
        if entry.entry_id in self._store:
            self._store.move_to_end(entry.entry_id)

        self._store[entry.entry_id] = entry
        self._timestamps[entry.entry_id] = time.time()

        # Enforce max entries
        if len(self._store) > self.config.max_entries:
            await self._evict_lru()

        return True

    async def get_by_id(self, entry_id: str) -> Any | None:
        """Get entry by ID."""
        if entry_id in self._store:
            # Update access time
            self._store.move_to_end(entry_id)
            self._timestamps[entry_id] = time.time()
            entry = self._store[entry_id]
            entry.access_count += 1
            entry.last_accessed = time.time()
            return entry
        return None

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[Any]:
        """Search entries by content (simple text matching)."""
        results = []
        query_lower = query.lower()

        for entry in self._store.values():
            if entry.importance < min_importance:
                continue

            if tags and not any(tag in entry.tags for tag in tags):
                continue

            if query_lower in entry.content.lower():
                results.append(entry)

        # Sort by importance and recency
        results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return results[:limit]

    async def update(self, entry_id: str, updates: dict) -> bool:
        """Update entry."""
        if entry_id in self._store:
            entry = self._store[entry_id]
            for key, value in updates.items():
                if hasattr(entry, key):
                    setattr(entry, key, value)
            entry.last_accessed = time.time()
            return True
        return False

    async def delete(self, entry_id: str) -> bool:
        """Delete entry."""
        if entry_id in self._store:
            del self._store[entry_id]
            self._timestamps.pop(entry_id, None)
            return True
        return False

    async def get_recent(self, limit: int = 10) -> list[Any]:
        """Get most recent entries."""
        entries = list(self._store.values())[-limit:]
        entries.reverse()
        return entries

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[Any]:
        """Get candidates for promotion to working memory."""
        candidates = []

        for entry in self._store.values():
            if (entry.importance >= min_importance and
                entry.access_count > 2 and
                time.time() - entry.timestamp > self.config.consolidate_after):
                candidates.append(entry)

        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        return {
            "entry_count": len(self._store),
            "max_entries": self.config.max_entries,
            "ttl": self.config.ttl,
            "oldest_entry": min(self._timestamps.values()) if self._timestamps else None,
            "newest_entry": max(self._timestamps.values()) if self._timestamps else None,
        }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._store)}

    # -------------------------------------------------------------------------
    # INTERNAL METHODS
    # -------------------------------------------------------------------------

    async def _evict_lru(self) -> None:
        """Evict least recently used entries."""
        while len(self._store) > self.config.max_entries * 0.9:
            oldest_id = next(iter(self._store))
            del self._store[oldest_id]
            self._timestamps.pop(oldest_id, None)

    async def _cleanup_loop(self) -> None:
        """Periodic cleanup of expired entries."""
        while True:
            try:
                await asyncio.sleep(60)  # Check every minute
                await self._cleanup_expired()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Short-term cleanup error: {e}")

    async def _cleanup_expired(self) -> None:
        """Remove expired entries."""
        now = time.time()
        expired = []

        for entry_id, timestamp in self._timestamps.items():
            if now - timestamp > self.config.ttl:
                expired.append(entry_id)

        for entry_id in expired:
            self._store.pop(entry_id, None)
            self._timestamps.pop(entry_id, None)

        if expired:
            logger.debug(f"Cleaned up {len(expired)} expired short-term entries")


def get_short_term_memory(config: dict | None = None) -> ShortTermMemory:
    return ShortTermMemory(config)


__all__ = [
    "ShortTermMemory",
    "ShortTermConfig",
    "get_short_term_memory",
]