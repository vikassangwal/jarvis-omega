"""
JARVIS OMEGA - Working Memory
==============================
Active task memory (minutes to hours).
In-memory with longer TTL and task-based organization.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any, Optional

from memory.memory_manager import MemoryEntry, MemoryTier

logger = logging.getLogger("jarvis.memory.working")


class WorkingMemory:
    """
    Working memory for active tasks.
    - Organized by task/conversation
    - Longer TTL than short-term
    - Supports task context switching
    """

    def __init__(self, config: dict):
        self.config = config
        self.max_entries = config.get("max_entries", 5000)
        self.ttl = config.get("ttl", 86400)  # 24 hours
        self.consolidate_after = config.get("consolidate_after", 3600)  # 1 hour

        # Storage organized by task_id
        self._store: dict[str, dict[str, MemoryEntry]] = defaultdict(dict)  # task_id -> {entry_id: entry}
        self._all_entries: dict[str, MemoryEntry] = {}  # entry_id -> entry
        self._lock = asyncio.Lock()
        self._initialized = False

    async def initialize(self) -> bool:
        self._initialized = True
        logger.info("WorkingMemory initialized")
        return True

    async def store(self, entry: MemoryEntry) -> None:
        async with self._lock:
            entry.tier = MemoryTier.WORKING
            entry.expires_at = time.time() + self.ttl

            # Store in global index
            self._all_entries[entry.entry_id] = entry

            # Store in task context
            task_id = entry.metadata.get("task_id", entry.metadata.get("conversation_id", "default"))
            self._store[task_id][entry.entry_id] = entry

            # Evict if over capacity
            if len(self._all_entries) > self.max_entries:
                await self._evict_lru()

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
        task_id: str | None = None,
    ) -> list[MemoryEntry]:
        async with self._lock:
            self._cleanup_expired()

            results = []
            query_lower = query.lower()

            # Search in specific task or all
            search_pool = self._store.get(task_id, self._all_entries) if task_id else self._all_entries
            if isinstance(search_pool, dict):
                entries = search_pool.values()
            else:
                entries = search_pool

            for entry in entries:
                if entry.importance < min_importance:
                    continue
                if tags and not any(tag in entry.tags for tag in tags):
                    continue
                if query_lower in entry.content.lower():
                    results.append(entry)
                    if len(results) >= limit:
                        break

            # Sort by relevance (importance + recency)
            results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
            return results[:limit]

    async def get_by_id(self, entry_id: str) -> MemoryEntry | None:
        async with self._lock:
            entry = self._all_entries.get(entry_id)
            if entry:
                if entry.expires_at and time.time() > entry.expires_at:
                    await self.delete(entry_id)
                    return None
                entry.access_count += 1
                entry.last_accessed = time.time()
            return entry

    async def update(self, entry_id: str, updates: dict) -> bool:
        async with self._lock:
            entry = self._all_entries.get(entry_id)
            if not entry:
                return False
            for key, value in updates.items():
                if hasattr(entry, key):
                    setattr(entry, key, value)
            entry.last_accessed = time.time()
            return True

    async def delete(self, entry_id: str) -> bool:
        async with self._lock:
            if entry_id in self._all_entries:
                entry = self._all_entries.pop(entry_id)
                # Remove from task store
                for task_store in self._store.values():
                    task_store.pop(entry_id, None)
                return True
            return False

    async def get_recent(self, limit: int = 10, task_id: str | None = None) -> list[MemoryEntry]:
        async with self._lock:
            self._cleanup_expired()
            if task_id:
                entries = list(self._store.get(task_id, {}).values())
            else:
                entries = list(self._all_entries.values())
            entries.sort(key=lambda e: e.timestamp, reverse=True)
            return entries[:limit]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[MemoryEntry]:
        async with self._lock:
            self._cleanup_expired()
            candidates = [
                entry for entry in self._all_entries.values()
                if entry.importance >= min_importance
                and entry.access_count > 2
                and (time.time() - entry.timestamp) > self.consolidate_after
            ]
            candidates.sort(key=lambda e: (e.importance, e.access_count), reverse=True)
            return candidates[:limit]

    async def get_task_context(self, task_id: str) -> list[MemoryEntry]:
        """Get all entries for a specific task."""
        async with self._lock:
            return list(self._store.get(task_id, {}).values())

    async def clear_task(self, task_id: str) -> int:
        """Clear all entries for a task."""
        async with self._lock:
            if task_id in self._store:
                count = len(self._store[task_id])
                for entry_id in self._store[task_id]:
                    self._all_entries.pop(entry_id, None)
                del self._store[task_id]
                return count
            return 0

    async def get_stats(self) -> dict:
        async with self._lock:
            self._cleanup_expired()
            return {
                "entry_count": len(self._all_entries),
                "task_contexts": len(self._store),
                "max_entries": self.max_entries,
                "ttl": self.ttl,
            }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._all_entries)}

    def _cleanup_expired(self) -> None:
        now = time.time()
        expired = [
            eid for eid, entry in self._all_entries.items()
            if entry.expires_at and now > entry.expires_at
        ]
        for eid in expired:
            entry = self._all_entries.pop(eid)
            for task_store in self._store.values():
                task_store.pop(eid, None)

    async def _evict_lru(self) -> None:
        """Evict least recently used entries."""
        if not self._all_entries:
            return
        # Sort by last_accessed
        sorted_entries = sorted(
            self._all_entries.items(),
            key=lambda x: x[1].last_accessed
        )
        # Remove oldest 10%
        remove_count = max(1, len(sorted_entries) // 10)
        for eid, _ in sorted_entries[:remove_count]:
            await self.delete(eid)


__all__ = ["WorkingMemory"]