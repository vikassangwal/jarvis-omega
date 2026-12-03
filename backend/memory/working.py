"""
JARVIS OMEGA - Working Memory
==============================
Active task memory with larger capacity, longer TTL, and strict user_id isolation.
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

logger = logging.getLogger("jarvis.memory.working")


@dataclass
class WorkingConfig:
    max_entries: int = 5000
    ttl: int = 86400  # 24 hours
    consolidate_after: int = 3600  # 1 hour


class WorkingMemory:
    """
    Working memory for active tasks and intermediate reasoning.
    Larger capacity and longer retention than short-term, scoped per user_id.
    """

    def __init__(self, config: dict | None = None):
        valid_keys = {f.name for f in fields(WorkingConfig)}
        filtered = {k: v for k, v in (config or {}).items() if k in valid_keys}
        self.config = WorkingConfig(**filtered)
        self._store: OrderedDict[str, MemoryEntry] = OrderedDict()
        self._task_contexts: dict[str, list[str]] = {}
        self._initialized = False
        self._cleanup_task: asyncio.Task | None = None

    async def initialize(self) -> bool:
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        self._initialized = True
        logger.info("Working memory initialized")
        return True

    async def shutdown(self) -> None:
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
        logger.info("Working memory shutdown")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    def _is_entry_expired(self, entry: MemoryEntry, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        if entry.is_expired(current):
            return True
        return (current - entry.last_accessed) > self.config.ttl

    def _remove_from_task_contexts(self, entry_id: str) -> None:
        for task_entries in self._task_contexts.values():
            if entry_id in task_entries:
                task_entries.remove(entry_id)

    async def store(self, entry: MemoryEntry) -> bool:
        """Store memory entry."""
        entry.tier = MemoryTier.WORKING
        entry.user_id = normalize_user_id(getattr(entry, "user_id", "default"))
        if not entry.content_hash:
            entry.content_hash = compute_content_hash(entry.content)

        if entry.entry_id in self._store:
            self._store.move_to_end(entry.entry_id)

        self._store[entry.entry_id] = entry
        entry.last_accessed = time.time()

        task_id = entry.metadata.get("task_id")
        if task_id:
            scoped_task = f"{entry.user_id}:{task_id}"
            if scoped_task not in self._task_contexts:
                self._task_contexts[scoped_task] = []
            if entry.entry_id not in self._task_contexts[scoped_task]:
                self._task_contexts[scoped_task].append(entry.entry_id)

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
        self._remove_from_task_contexts(entry_id)
        return True

    async def delete_user_memories(self, user_id: str) -> int:
        """Remove all entries owned by user_id."""
        uid = normalize_user_id(user_id)
        to_delete = [eid for eid, e in self._store.items() if e.user_id == uid]
        for eid in to_delete:
            self._store.pop(eid, None)
            self._remove_from_task_contexts(eid)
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
            self._remove_from_task_contexts(eid)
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

    async def get_task_context(
        self,
        task_id: str,
        limit: int = 50,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Get all entries for a specific task within user_id."""
        uid = normalize_user_id(user_id)
        scoped_task = f"{uid}:{task_id}"
        entry_ids = self._task_contexts.get(scoped_task, [])
        entries: list[MemoryEntry] = []
        for eid in entry_ids[-limit:]:
            entry = self._store.get(eid)
            if entry and entry.user_id == uid and not self._is_entry_expired(entry):
                entries.append(entry)
        return entries

    async def clear_task_context(self, task_id: str, user_id: str = "default") -> int:
        """Clear all entries for a task within user_id."""
        uid = normalize_user_id(user_id)
        scoped_task = f"{uid}:{task_id}"
        entry_ids = self._task_contexts.pop(scoped_task, [])
        count = 0
        for eid in entry_ids:
            entry = self._store.get(eid)
            if entry and entry.user_id == uid:
                del self._store[eid]
                count += 1
        return count

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
        user_id: str | None = None,
    ) -> list[MemoryEntry]:
        """Get candidates for promotion to episodic/semantic memory."""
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
                and entry.access_count > 3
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
            "task_contexts": len(self._task_contexts),
            "total_task_entries": sum(len(v) for v in self._task_contexts.values()),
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
            self._remove_from_task_contexts(oldest_id)

    async def _cleanup_loop(self) -> None:
        """Periodic cleanup of expired entries."""
        while True:
            try:
                await asyncio.sleep(300)
                await self._cleanup_expired()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Working memory cleanup error: {e}")

    async def _cleanup_expired(self) -> None:
        """Remove expired entries."""
        removed = await self.purge_expired()
        if removed:
            logger.debug(f"Cleaned up {removed} expired working memory entries")


__all__ = [
    "WorkingMemory",
    "WorkingConfig",
]
