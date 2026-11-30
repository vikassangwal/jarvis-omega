"""
JARVIS OMEGA - Procedural Memory
=================================
Skills, procedures, and learned behaviors.
Persistent storage for reusable workflows and skills.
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

logger = logging.getLogger("jarvis.memory.procedural")


class ProceduralMemory:
    """
    Procedural memory for skills and procedures.
    - JSONL file storage
    - Skill versioning and execution tracking
    - Procedure chaining and composition
    """

    def __init__(self, config: dict):
        self.config = config
        self.storage_path = Path(config.get("storage_path", "~/.jarvis-omega/memory/procedural")).expanduser()
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.max_entries = config.get("max_entries", 10000)
        self.consolidate_after = config.get("consolidate_after", 604800)  # 1 week

        self._store: dict[str, MemoryEntry] = {}
        self._skills_index: dict[str, list[str]] = {}  # skill_name -> [entry_ids]
        self._lock = asyncio.Lock()
        self._initialized = False

    async def initialize(self) -> bool:
        try:
            await self._load_entries()
            self._initialized = True
            logger.info(f"ProceduralMemory initialized with {len(self._store)} entries")
            return True
        except Exception as e:
            logger.exception(f"ProceduralMemory init failed: {e}")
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
                            # Index by skill name
                            skill_name = entry.metadata.get("skill_name", "unknown")
                            if skill_name not in self._skills_index:
                                self._skills_index[skill_name] = []
                            self._skills_index[skill_name].append(entry.entry_id)
            except Exception as e:
                logger.error(f"Failed to load {file_path}: {e}")

    async def _save_entry(self, entry: MemoryEntry) -> None:
        date_str = time.strftime("%Y%m%d")
        file_path = self.storage_path / f"procedural_{date_str}.jsonl"
        with open(file_path, "a") as f:
            f.write(json.dumps(entry.to_dict(), default=str) + "\n")

    async def store(self, entry: MemoryEntry) -> None:
        async with self._lock:
            entry.tier = MemoryTier.PROCEDURAL
            if not entry.expires_at:
                entry.expires_at = None  # Permanent

            self._store[entry.entry_id] = entry

            # Index by skill name
            skill_name = entry.metadata.get("skill_name", "unknown")
            if skill_name not in self._skills_index:
                self._skills_index[skill_name] = []
            if entry.entry_id not in self._skills_index[skill_name]:
                self._skills_index[skill_name].append(entry.entry_id)

            await self._save_entry(entry)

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

                # Search in content and metadata
                searchable = (
                    entry.content.lower() + " " +
                    entry.metadata.get("skill_name", "").lower() + " " +
                    entry.metadata.get("description", "").lower()
                )

                if query_lower in searchable:
                    results.append(entry)

            results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
            return results[:limit]

    async def get_skill(self, skill_name: str) -> list[MemoryEntry]:
        """Get all versions of a skill."""
        async with self._lock:
            entry_ids = self._skills_index.get(skill_name, [])
            entries = [self._store[eid] for eid in entry_ids if eid in self._store]
            entries.sort(key=lambda e: e.timestamp, reverse=True)
            return entries

    async def get_latest_skill(self, skill_name: str) -> MemoryEntry | None:
        """Get the most recent version of a skill."""
        skills = await self.get_skill(skill_name)
        return skills[0] if skills else None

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
            entry.last_accessed = time.time()
            await self._save_entry(entry)
            return True

    async def delete(self, entry_id: str) -> bool:
        async with self._lock:
            if entry_id in self._store:
                entry = self._store.pop(entry_id)
                # Remove from index
                skill_name = entry.metadata.get("skill_name", "unknown")
                if skill_name in self._skills_index:
                    self._skills_index[skill_name] = [
                        eid for eid in self._skills_index[skill_name] if eid != entry_id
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
                "skill_count": len(self._skills_index),
                "max_entries": self.max_entries,
                "storage_path": str(self.storage_path),
            }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._store)}

    async def shutdown(self) -> None:
        pass


__all__ = ["ProceduralMemory"]