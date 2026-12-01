"""
JARVIS OMEGA - Episodic Memory
===============================
Personal experiences and autobiographical memory using Mem0.
Long-term storage of user interactions, events, and experiences.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("jarvis.memory.episodic")


@dataclass
class EpisodicConfig:
    storage_path: str = "./data/episodic"
    max_entries: int = 100000
    embedding_model: str = "all-MiniLM-L6-v2"
    use_mem0: bool = True


class EpisodicMemory:
    """
    Episodic memory for personal experiences and autobiographical events.
    Uses Mem0 for intelligent memory management with automatic consolidation.
    """

    def __init__(self, config: dict | None = None):
        self.config = EpisodicConfig(**(config or {}))
        self._mem0_client = None
        self._embedding_model = None
        self._local_store: dict[str, Any] = {}
        self._initialized = False
        self._storage_path = Path(self.config.storage_path)
        self._storage_path.mkdir(parents=True, exist_ok=True)

    async def initialize(self) -> bool:
        """Initialize episodic memory backends."""
        try:
            # Try to initialize Mem0
            if self.config.use_mem0:
                await self._init_mem0()

            # Initialize local embedding model as fallback
            await self._init_embeddings()

            # Load existing local store
            await self._load_local_store()

            self._initialized = True
            logger.info("Episodic memory initialized")
            return True

        except Exception as e:
            logger.error(f"Episodic memory init failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown and persist."""
        await self._save_local_store()
        logger.info("Episodic memory shutdown")

    # -------------------------------------------------------------------------
    # INITIALIZATION
    # -------------------------------------------------------------------------

    async def _init_mem0(self) -> None:
        """Initialize Mem0 client."""
        try:
            from mem0 import MemoryClient
            api_key = os.getenv("MEM0_API_KEY")
            if api_key:
                self._mem0_client = MemoryClient(api_key=api_key)
                logger.info("Mem0 client initialized")
            else:
                logger.warning("MEM0_API_KEY not set, using local storage only")
        except ImportError:
            logger.warning("mem0 not installed, using local storage only")
        except Exception as e:
            logger.warning(f"Mem0 init failed: {e}")

    async def _init_embeddings(self) -> None:
        """Initialize local embedding model."""
        try:
            from sentence_transformers import SentenceTransformer
            self._embedding_model = SentenceTransformer(self.config.embedding_model)
            logger.info(f"Embedding model loaded: {self.config.embedding_model}")
        except ImportError:
            logger.warning("sentence-transformers not installed")
        except Exception as e:
            logger.warning(f"Embedding model init failed: {e}")

    async def _load_local_store(self) -> None:
        """Load local memory store from disk."""
        store_file = self._storage_path / "episodic_store.json"
        if store_file.exists():
            try:
                with open(store_file) as f:
                    data = json.load(f)
                    self._local_store = data
                logger.info(f"Loaded {len(self._local_store)} episodic memories")
            except Exception as e:
                logger.error(f"Failed to load episodic store: {e}")

    async def _save_local_store(self) -> None:
        """Save local memory store to disk."""
        store_file = self._storage_path / "episodic_store.json"
        try:
            with open(store_file, "w") as f:
                json.dump(self._local_store, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save episodic store: {e}")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: Any) -> bool:
        """Store episodic memory entry."""
        entry_id = entry.entry_id

        # Generate embedding if not provided
        if entry.embedding is None and self._embedding_model:
            try:
                entry.embedding = self._embedding_model.encode(entry.content).tolist()
            except Exception as e:
                logger.warning(f"Failed to generate embedding: {e}")

        # Store in Mem0 if available
        if self._mem0_client:
            try:
                await self._store_mem0(entry)
            except Exception as e:
                logger.warning(f"Mem0 store failed: {e}")

        # Always store locally as backup
        self._local_store[entry_id] = entry.__dict__ if hasattr(entry, '__dict__') else entry
        await self._save_local_store()

        return True

    async def _call_mem0(self, method_name: str, *args, **kwargs):
        """Invoke sync or async Mem0 client method safely."""
        import inspect
        fn = getattr(self._mem0_client, method_name)
        res = fn(*args, **kwargs)
        if inspect.isawaitable(res):
            return await res
        return res

    async def _store_mem0(self, entry: Any) -> None:
        """Store entry in Mem0."""
        # Mem0 expects specific format
        memory = {
            "content": entry.content,
            "metadata": {
                **entry.metadata,
                "entry_id": entry.entry_id,
                "timestamp": entry.timestamp,
                "importance": entry.importance,
                "tags": entry.tags,
            },
            "memory_type": "episodic",
        }
        await self._call_mem0("add", memory)

    async def get_by_id(self, entry_id: str) -> Any | None:
        """Get entry by ID."""
        # Try local store first
        if entry_id in self._local_store:
            data = self._local_store[entry_id]
            # Convert back to entry object
            from memory.memory_manager import MemoryEntry
            return MemoryEntry(**data)

        # Try Mem0
        if self._mem0_client:
            try:
                memories = await self._call_mem0(
                    "search",
                    query=f"id:{entry_id}",
                    limit=1,
                )
                if memories:
                    return self._mem0_to_entry(memories[0])
            except Exception as e:
                logger.error(f"Mem0 get_by_id failed: {e}")

        return None

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[Any]:
        """Search episodic memories."""
        from memory.memory_manager import MemoryEntry

        results = []

        # Search Mem0 first
        if self._mem0_client:
            try:
                memories = await self._call_mem0(
                    "search",
                    query=query,
                    limit=limit * 2,
                )
                for mem in memories:
                    entry = self._mem0_to_entry(mem)
                    if entry and entry.importance >= min_importance:
                        if not tags or any(tag in entry.tags for tag in tags):
                            results.append(entry)
            except Exception as e:
                logger.warning(f"Mem0 search failed: {e}")

        # Fallback to local store
        if len(results) < limit:
            local_results = await self._search_local(query, limit - len(results), min_importance, tags)
            results.extend(local_results)

        # Sort and deduplicate
        seen = set()
        unique = []
        for r in results:
            if r.entry_id not in seen:
                seen.add(r.entry_id)
                unique.append(r)

        unique.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return unique[:limit]

    def _mem0_to_entry(self, mem: dict) -> Any:
        """Convert Mem0 memory to MemoryEntry."""
        from memory.memory_manager import MemoryEntry
        meta = mem.get("metadata", {})
        return MemoryEntry(
            entry_id=meta.get("entry_id", mem.get("id", "")),
            content=mem.get("content", ""),
            metadata=meta,
            embedding=mem.get("embedding"),
            timestamp=meta.get("timestamp", time.time()),
            importance=meta.get("importance", 0.5),
            tags=meta.get("tags", []),
        )

    async def _search_local(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
    ) -> list[Any]:
        """Search local store using embeddings."""
        from memory.memory_manager import MemoryEntry
        import numpy as np

        if not self._embedding_model or not self._local_store:
            return []

        try:
            query_embedding = self._embedding_model.encode(query)
        except Exception:
            return []

        results = []
        for entry_id, data in self._local_store.items():
            if data.get("importance", 0) < min_importance:
                continue

            if tags and not any(tag in data.get("tags", []) for tag in tags):
                continue

            entry_embedding = data.get("embedding")
            if entry_embedding:
                similarity = np.dot(query_embedding, entry_embedding) / (
                    np.linalg.norm(query_embedding) * np.linalg.norm(entry_embedding)
                )
                if similarity > 0.5:
                    entry = MemoryEntry(**data)
                    results.append((similarity, entry))

        results.sort(key=lambda x: x[0], reverse=True)
        return [r[1] for r in results[:limit]]

    async def update(self, entry_id: str, updates: dict) -> bool:
        """Update entry."""
        if entry_id in self._local_store:
            self._local_store[entry_id].update(updates)
            self._local_store[entry_id]["last_accessed"] = time.time()
            await self._save_local_store()
            return True
        return False

    async def delete(self, entry_id: str) -> bool:
        """Delete entry."""
        if entry_id in self._local_store:
            del self._local_store[entry_id]
            await self._save_local_store()
            return True
        return False

    async def get_recent(self, limit: int = 10) -> list[Any]:
        """Get most recent entries."""
        from memory.memory_manager import MemoryEntry
        entries = list(self._local_store.values())
        entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        return [MemoryEntry(**e) for e in entries[:limit]]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[Any]:
        """Get candidates for promotion."""
        from memory.memory_manager import MemoryEntry
        candidates = []

        for data in self._local_store.values():
            if (data.get("importance", 0) >= min_importance and
                data.get("access_count", 0) > 5):
                candidates.append(MemoryEntry(**data))

        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        return {
            "entry_count": len(self._local_store),
            "mem0_available": self._mem0_client is not None,
            "embedding_model": self.config.embedding_model if self._embedding_model else None,
        }

    async def health_check(self) -> dict:
        return {
            "healthy": self._initialized,
            "entries": len(self._local_store),
            "mem0": self._mem0_client is not None,
        }


_global_episodic: EpisodicMemory | None = None


def get_episodic_memory(config: dict | None = None) -> EpisodicMemory:
    global _global_episodic
    if _global_episodic is None:
        _global_episodic = EpisodicMemory(config)
    return _global_episodic


__all__ = [
    "EpisodicMemory",
    "EpisodicConfig",
    "get_episodic_memory",
]