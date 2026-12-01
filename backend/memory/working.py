"""
JARVIS OMEGA - Working Memory
==============================
Active task memory with larger capacity and longer TTL than short-term.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Optional

from memory.memory_manager import MemoryEntry, MemoryTier

logger = logging.getLogger("jarvis.memory.working")


@dataclass
class WorkingConfig:
    max_entries: int = 5000
    ttl: int = 86400  # 24 hours
    consolidate_after: int = 3600  # 1 hour


class WorkingMemory:
    """
    Working memory for active tasks and intermediate reasoning.
    Larger capacity and longer retention than short-term.
    """

    def __init__(self, config: dict | None = None):
        self.config = WorkingConfig(**(config or {}))
        self._store: OrderedDict[str, Any] = OrderedDict()
        self._task_contexts: dict[str, list[str]] = {}  # task_id -> entry_ids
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

    async def store(self, entry: Any) -> bool:
        """Store memory entry."""
        if entry.entry_id in self._store:
            self._store.move_to_end(entry.entry_id)

        self._store[entry.entry_id] = entry
        entry.last_accessed = time.time()

        # Track task context
        task_id = entry.metadata.get("task_id")
        if task_id:
            if task_id not in self._task_contexts:
                self._task_contexts[task_id] = []
            self._task_contexts[task_id].append(entry.entry_id)

        # Enforce max entries
        if len(self._store) > self.config.max_entries:
            await self._evict_lru()

        return True

    async def get_by_id(self, entry_id: str) -> Any | None:
        """Get entry by ID."""
        if entry_id in self._store:
            self._store.move_to_end(entry_id)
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
        """Search entries by content."""
        results = []
        query_lower = query.lower()

        for entry in self._store.values():
            if entry.importance < min_importance:
                continue

            if tags and not any(tag in entry.tags for tag in tags):
                continue

            if query_lower in entry.content.lower():
                results.append(entry)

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
            # Clean up task contexts
            for task_entries in self._task_contexts.values():
                if entry_id in task_entries:
                    task_entries.remove(entry_id)
            return True
        return False

    async def get_recent(self, limit: int = 10) -> list[Any]:
        """Get most recent entries."""
        entries = list(self._store.values())[-limit:]
        entries.reverse()
        return entries

    async def get_task_context(self, task_id: str, limit: int = 50) -> list[Any]:
        """Get all entries for a specific task."""
        entry_ids = self._task_contexts.get(task_id, [])
        entries = []
        for eid in entry_ids[-limit:]:
            entry = self._store.get(eid)
            if entry:
                entries.append(entry)
        return entries

    async def clear_task_context(self, task_id: str) -> int:
        """Clear all entries for a task."""
        entry_ids = self._task_contexts.pop(task_id, [])
        count = 0
        for eid in entry_ids:
            if eid in self._store:
                del self._store[eid]
                count += 1
        return count

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[Any]:
        """Get candidates for promotion to episodic/semantic memory."""
        candidates = []

        for entry in self._store.values():
            if (entry.importance >= min_importance and
                entry.access_count > 3 and
                time.time() - entry.timestamp > self.config.consolidate_after):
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
            # Clean up task contexts
            for task_entries in self._task_contexts.values():
                if oldest_id in task_entries:
                    task_entries.remove(oldest_id)

    async def _cleanup_loop(self) -> None:
        """Periodic cleanup of expired entries."""
        while True:
            try:
                await asyncio.sleep(300)  # Check every 5 minutes
                await self._cleanup_expired()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Working memory cleanup error: {e}")

    async def _cleanup_expired(self) -> None:
        """Remove expired entries."""
        now = time.time()
        expired = []

        for entry_id, entry in self._store.items():
            if now - entry.last_accessed > self.config.ttl:
                expired.append(entry_id)

        for entry_id in expired:
            self._store.pop(entry_id, None)
            # Clean up task contexts
            for task_entries in self._task_contexts.values():
                if entry_id in task_entries:
                    task_entries.remove(entry_id)

        if expired:
            logger.debug(f"Cleaned up {len(expired)} expired working memory entries")


__all__ = [
    "WorkingMemory",
    "WorkingConfig",
]