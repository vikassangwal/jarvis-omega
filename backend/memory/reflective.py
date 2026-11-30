"""
JARVIS OMEGA - Reflective Memory
=================================
Self-improvement logs, meta-cognition, and learning records.
Persistent storage for agent self-reflection and evolution.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from memory.memory_manager import MemoryEntry, MemoryTier

logger = logging.getLogger("jarvis.memory.reflective")


class ReflectiveMemory:
    """
    Reflective memory for self-improvement and meta-cognition.
    - JSONL file storage
    - Reflection cycles and learning records
    - Performance tracking and optimization logs
    """

    def __init__(self, config: dict):
        self.config = config
        self.storage_path = Path(config.get("storage_path", "~/.jarvis-omega/memory/reflective")).expanduser()
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.max_entries = config.get("max_entries", 10000)
        self.consolidate_after = config.get("consolidate_after", 604800)  # 1 week

        self._store: dict[str, MemoryEntry] = {}
        self._reflection_index: dict[str, list[str]] = {}  # reflection_type -> [entry_ids]
        self._lock = asyncio.Lock()
        self._initialized = False

    async def initialize(self) -> bool:
        try:
            await self._load_entries()
            self._initialized = True
            logger.info(f"ReflectiveMemory initialized with {len(self._store)} entries")
            return True
        except Exception as e:
            logger.exception(f"ReflectiveMemory init failed: {e}")
            return False

    async def _load_entries(self) -> None:
        for file_path in self.storage_path.glob("*.jsonl"):
            try:
                with open(file_path) as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            data = json.loads(line)
                            entry = MemoryEntry.from_dict(data)
                            self._store[entry.entry_id] = entry
                            # Index by reflection type
                            rtype = entry.metadata.get("reflection_type", "general")
                            if rtype not in self._reflection_index:
                                self._reflection_index[rtype] = []
                            self._reflection_index[rtype].append(entry.entry_id)
            except Exception as e:
                logger.error(f"Failed to load {file_path}: {e}")

    async def _save_entry(self, entry: MemoryEntry) -> None:
        date_str = time.strftime("%Y%m%d")
        file_path = self.storage_path / f"reflective_{date_str}.jsonl"
        with open(file_path, "a") as f:
            f.write(json.dumps(entry.to_dict(), default=str) + "\n")

    async def store(self, entry: MemoryEntry) -> None:
        async with self._lock:
            entry.tier = MemoryTier.REFLECTIVE
            if not entry.expires_at:
                entry.expires_at = None  # Permanent

            self._store[entry.entry_id] = entry

            # Index by reflection type
            rtype = entry.metadata.get("reflection_type", "general")
            if rtype not in self._reflection_index:
                self._reflection_index[rtype] = []
            if entry.entry_id not in self._reflection_index[rtype]:
                self._reflection_index[rtype].append(entry.entry_id)

            await self._save_entry(entry)

    async def log_reflection(
        self,
        agent_name: str,
        reflection_type: str,
        content: str,
        metrics: dict | None = None,
        insights: list[str] | None = None,
        actions: list[str] | None = None,
    ) -> str:
        """Log a self-reflection entry."""
        entry = MemoryEntry(
            entry_id=str(uuid.uuid4()),
            tier=MemoryTier.REFLECTIVE,
            content=content,
            metadata={
                "agent": agent_name,
                "reflection_type": reflection_type,
                "metrics": metrics or {},
                "insights": insights or [],
                "actions": actions or [],
            },
            importance=0.8,
            tags=["reflection", reflection_type, agent_name],
            source="self",
        )
        await self.store(entry)
        return entry.entry_id

    async def get_reflections(
        self,
        agent_name: str | None = None,
        reflection_type: str | None = None,
        limit: int = 50,
    ) -> list[MemoryEntry]:
        async with self._lock:
            results = []

            for entry in self._store.values():
                if agent_name and entry.metadata.get("agent") != agent_name:
                    continue
                if reflection_type and entry.metadata.get("reflection_type") != reflection_type:
                    continue
                results.append(entry)

            results.sort(key=lambda e: e.timestamp, reverse=True)
            return results[:limit]

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[MemoryEntry]:
        async with self._lock:
            query_lower = query.lower()
            results = []

            for entry in self._store.values():
                if entry.importance < min_importance:
                    continue
                if tags and not any(tag in entry.tags for tag in tags):
                    continue
                if query_lower in entry.content.lower():
                    results.append(entry)

            results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
            return results[:limit]

    async def get_by_id(self, entry_id: str) -> MemoryEntry | None:
        async with self._lock:
            return self._store.get(entry_id)

    async def update(self, entry_id: str, updates: dict) -> bool:
        async with self._lock:
            entry = self._store.get(entry_id)
            if not entry:
                return False
            for key, value in updates.items():
                if hasattr(entry, key):
                    setattr(entry, key, value)
            await self._save_entry(entry)
            return True

    async def delete(self, entry_id: str) -> bool:
        async with self._lock:
            if entry_id in self._store:
                entry = self._store.pop(entry_id)
                rtype = entry.metadata.get("reflection_type", "general")
                if rtype in self._reflection_index:
                    self._reflection_index[rtype] = [
                        eid for eid in self._reflection_index[rtype] if eid != entry_id
                    ]
                return True
            return False

    async def get_recent(self, limit: int = 10) -> list[MemoryEntry]:
        async with self._lock:
            entries = sorted(self._store.values(), key=lambda e: e.timestamp, reverse=True)
            return entries[:limit]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[MemoryEntry]:
        async with self._lock:
            candidates = [
                entry for entry in self._store.values()
                if entry.importance >= min_importance
            ]
            candidates.sort(key=lambda e: e.importance, reverse=True)
            return candidates[:limit]

    async def get_stats(self) -> dict:
        async with self._lock:
            return {
                "entry_count": len(self._store),
                "reflection_types": list(self._reflection_index.keys()),
                "max_entries": self.max_entries,
                "storage_path": str(self.storage_path),
            }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._store)}

    async def shutdown(self) -> None:
        pass


__all__ = ["ReflectiveMemory"]