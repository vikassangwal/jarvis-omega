"""
JARVIS OMEGA - Short-term Memory
=================================
Immediate context memory with TTL, LRU eviction, and strict user_id isolation.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass, fields
from typing import Any

from .memory_manager import (
    MemoryEntry,
    MemoryTier,
    compute_content_hash,
    normalize_user_id,
)

logger = logging.getLogger("jarvis.memory.short_term")


@dataclass
class ShortTermConfig:
    max_entries: int = 1000
    ttl: int = 3600  # 1 hour
    consolidate_after: int = 300  # 5 minutes


class ShortTermMemory:
    """
    Short-term memory with automatic expiration, LRU eviction, and user_id scoping.
    Used for immediate conversation context and recent interactions.
    """

    def __init__(self, config: dict | None = None):
        valid_keys = {f.name for f in fields(ShortTermConfig)}
        filtered = {k: v for k, v in (config or {}).items() if k in valid_keys}
        self.config = ShortTermConfig(**filtered)
        self._store: OrderedDict[str, MemoryEntry] = OrderedDict()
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

    def _is_entry_expired(self, entry: MemoryEntry, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        if entry.is_expired(current):
            return True
        ts = self._timestamps.get(entry.entry_id, entry.timestamp)
        return (current - ts) > self.config.ttl

    async def store(self, entry: MemoryEntry) -> bool:
        """Store memory entry."""
        entry.tier = MemoryTier.SHORT_TERM
        entry.user_id = normalize_user_id(getattr(entry, "user_id", "default"))
        if not entry.content_hash:
            entry.content_hash = compute_content_hash(entry.content)

        if entry.entry_id in self._store:
            self._store.move_to_end(entry.entry_id)

        self._store[entry.entry_id] = entry
        self._timestamps[entry.entry_id] = time.time()

        if len(self._store) > self.config.max_entries:
            await self._evict_lru()

        return True

    async def get_by_id(
        self,
        entry_id: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Get entry by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        entry = self._store.get(entry_id)
        if entry is None or entry.user_id != uid:
            return None
        if self._is_entry_expired(entry):
            await self.delete(entry_id, user_id=uid)
            return None

        self._store.move_to_end(entry_id)
        self._timestamps[entry_id] = time.time()
        entry.access_count += 1
        entry.last_accessed = time.time()
        return entry

    async def find_by_content_hash(
        self,
        content_hash: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Find a non-expired entry by content_hash within user_id."""
        uid = normalize_user_id(user_id)
        for entry in self._store.values():
            if (
                entry.user_id == uid
                and entry.content_hash == content_hash
                and not self._is_entry_expired(entry)
            ):
                return entry
        return None

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Search entries by content strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        results: list[MemoryEntry] = []
        query_lower = query.lower()

        for entry in self._store.values():
            if entry.user_id != uid or self._is_entry_expired(entry):
                continue
            if entry.importance < min_importance:
                continue
            if tags and not any(tag in entry.tags for tag in tags):
                continue
            if not query_lower or query_lower in entry.content.lower():
                results.append(entry)

        results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return results[:limit]

    async def update(
        self,
        entry_id: str,
        updates: dict,
        user_id: str = "default",
    ) -> bool:
        """Update entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        entry = self._store.get(entry_id)
        if entry is None or entry.user_id != uid:
            return False

        for key, value in updates.items():
            if key == "user_id":
                continue
            if hasattr(entry, key):
                setattr(entry, key, value)
        if "content" in updates:
            entry.content_hash = compute_content_hash(entry.content)
        entry.last_accessed = time.time()
        return True

    async def delete(self, entry_id: str, user_id: str = "default") -> bool:
        """Delete entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        entry = self._store.get(entry_id)
        if entry is None or entry.user_id != uid:
            return False

        del self._store[entry_id]
        self._timestamps.pop(entry_id, None)
        return True

    async def delete_user_memories(self, user_id: str) -> int:
        """Remove all entries owned by user_id."""
        uid = normalize_user_id(user_id)
        to_delete = [eid for eid, e in self._store.items() if e.user_id == uid]
        for eid in to_delete:
            self._store.pop(eid, None)
            self._timestamps.pop(eid, None)
        return len(to_delete)

    async def purge_expired(self, now: float | None = None) -> int:
        """Remove all expired entries."""
        current = time.time() if now is None else now
        expired = [
            eid for eid, entry in self._store.items()
            if self._is_entry_expired(entry, current)
        ]
        for eid in expired:
            self._store.pop(eid, None)
            self._timestamps.pop(eid, None)
        return len(expired)

    async def get_all_entries(self, user_id: str | None = None) -> list[MemoryEntry]:
        """Return all non-expired entries (optionally filtered by user_id)."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        entries: list[MemoryEntry] = []
        for entry in self._store.values():
            if self._is_entry_expired(entry):
                continue
            if uid is not None and entry.user_id != uid:
                continue
            entries.append(entry)
        return entries

    async def get_recent(
        self,
        limit: int = 10,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Get most recent non-expired entries for user_id."""
        uid = normalize_user_id(user_id)
        entries = [
            e for e in self._store.values()
            if e.user_id == uid and not self._is_entry_expired(e)
        ][-limit:]
        entries.reverse()
        return entries

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
        user_id: str | None = None,
    ) -> list[MemoryEntry]:
        """Get candidates for promotion to working memory."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        now = time.time()
        candidates: list[MemoryEntry] = []

        for entry in self._store.values():
            if self._is_entry_expired(entry, now):
                continue
            if uid is not None and entry.user_id != uid:
                continue
            if (
                entry.importance >= min_importance
                and entry.access_count > 2
                and now - entry.timestamp > self.config.consolidate_after
            ):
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
                await asyncio.sleep(60)
                await self._cleanup_expired()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Short-term cleanup error: {e}")

    async def _cleanup_expired(self) -> None:
        """Remove expired entries."""
        removed = await self.purge_expired()
        if removed:
            logger.debug(f"Cleaned up {removed} expired short-term entries")


def get_short_term_memory(config: dict | None = None) -> ShortTermMemory:
    return ShortTermMemory(config)


__all__ = [
    "ShortTermMemory",
    "ShortTermConfig",
    "get_short_term_memory",
]
