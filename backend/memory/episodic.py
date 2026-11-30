"""
JARVIS OMEGA - Episodic Memory
===============================
Personal experiences and events (Mem0-style).
Persistent storage with vector search capability.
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

logger = logging.getLogger("jarvis.memory.episodic")


class EpisodicMemory:
    """
    Episodic memory for personal experiences.
    - Persistent storage (JSONL files)
    - Vector embeddings for semantic search
    - Integration with Mem0 if available
    """

    def __init__(self, config: dict):
        self.config = config
        self.storage_path = Path(config.get("storage_path", "~/.jarvis-omega/memory/episodic")).expanduser()
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.max_entries = config.get("max_entries", 100000)
        self._store: dict[str, MemoryEntry] = {}
        self._lock = asyncio.Lock()
        self._initialized = False
        self._mem0_client = None

    async def initialize(self) -> bool:
        try:
            # Try to initialize Mem0
            try:
                from mem0 import Memory
                self._mem0_client = Memory()
                logger.info("Mem0 client initialized")
            except ImportError:
                logger.info("Mem0 not available, using local storage")

            # Load existing entries
            await self._load_entries()
            self._initialized = True
            logger.info(f"EpisodicMemory initialized with {len(self._store)} entries")
            return True
        except Exception as e:
            logger.exception(f"EpisodicMemory init failed: {e}")
            return False

    async def _load_entries(self) -> None:
        """Load entries from storage files."""
        for file_path in self.storage_path.glob("*.jsonl"):
            try:
                with open(file_path) as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            data = json.loads(line)
                            entry = MemoryEntry.from_dict(data)
                            self._store[entry.entry_id] = entry
            except Exception as e:
                logger.error(f"Failed to load {file_path}: {e}")

    async def _save_entry(self, entry: MemoryEntry) -> None:
        """Append entry to daily storage file."""
        date_str = time.strftime("%Y%m%d")
        file_path = self.storage_path / f"episodic_{date_str}.jsonl"
        with open(file_path, "a") as f:
            f.write(json.dumps(entry.to_dict(), default=str) + "\n")

    async def store(self, entry: MemoryEntry) -> None:
        async with self._lock:
            entry.tier = MemoryTier.EPISODIC
            if not entry.expires_at:
                entry.expires_at = None  # Permanent

            self._store[entry.entry_id] = entry
            await self._save_entry(entry)

            # Also store in Mem0 if available
            if self._mem0_client:
                try:
                    await asyncio.get_event_loop().run_in_executor(
                        None,
                        lambda: self._mem0_client.add(
                            entry.content,
                            user_id=entry.metadata.get("user_id", "default"),
                            metadata=entry.metadata,
                        )
                    )
                except Exception as e:
                    logger.warning(f"Mem0 store failed: {e}")

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[MemoryEntry]:
        async with self._lock:
            results = []

            # Use Mem0 for semantic search if available
            if self._mem0_client:
                try:
                    mem0_results = await asyncio.get_event_loop().run_in_executor(
                        None,
                        lambda: self._mem0_client.search(
                            query,
                            user_id="default",
                            limit=limit,
                        )
                    )
                    # Convert Mem0 results to MemoryEntry
                    for r in mem0_results.get("results", []):
                        entry = MemoryEntry(
                            entry_id=r.get("id", str(uuid.uuid4())),
                            tier=MemoryTier.EPISODIC,
                            content=r.get("memory", ""),
                            metadata=r.get("metadata", {}),
                            importance=r.get("score", 0.5),
                            timestamp=r.get("created_at", time.time()),
                        )
                        results.append(entry)
                except Exception as e:
                    logger.warning(f"Mem0 search failed: {e}")

            # Fallback to local search
            if not results:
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
            # Re-save
            await self._save_entry(entry)
            return True

    async def delete(self, entry_id: str) -> bool:
        async with self._lock:
            if entry_id in self._store:
                del self._store[entry_id]
                # Note: Mem0 deletion would require separate call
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
                "max_entries": self.max_entries,
                "mem0_available": self._mem0_client is not None,
                "storage_path": str(self.storage_path),
            }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._store)}

    async def shutdown(self) -> None:
        pass


__all__ = ["EpisodicMemory"]