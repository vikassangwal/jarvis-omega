"""
JARVIS OMEGA - Episodic Memory
===============================
Personal experiences and autobiographical memory using Mem0 + local fallback.
Enforces strict user_id isolation, TTL/expiration, and keyword fallback search.
"""

from __future__ import annotations

import inspect
import json
import logging
import os
import time
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from .memory_manager import (
    MemoryEntry,
    MemoryTier,
    compute_content_hash,
    normalize_user_id,
)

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
    Uses Mem0 when configured with a local JSON + embedding/text fallback store.
    """

    def __init__(self, config: dict | None = None):
        valid_keys = {f.name for f in fields(EpisodicConfig)}
        filtered = {k: v for k, v in (config or {}).items() if k in valid_keys}
        self.config = EpisodicConfig(**filtered)
        self._mem0_client = None
        self._embedding_model = None
        self._local_store: dict[str, dict[str, Any]] = {}
        self._initialized = False
        self._storage_path = Path(self.config.storage_path)
        self._storage_path.mkdir(parents=True, exist_ok=True)

    async def initialize(self) -> bool:
        """Initialize episodic memory backends."""
        try:
            if self.config.use_mem0:
                await self._init_mem0()

            await self._init_embeddings()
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
                with open(store_file, encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self._local_store = data
                logger.info(f"Loaded {len(self._local_store)} episodic memories")
            except Exception as e:
                logger.error(f"Failed to load episodic store: {e}")

    async def _save_local_store(self) -> None:
        """Save local memory store to disk."""
        store_file = self._storage_path / "episodic_store.json"
        try:
            with open(store_file, "w", encoding="utf-8") as f:
                json.dump(self._local_store, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save episodic store: {e}")

    # -------------------------------------------------------------------------
    # CONVERSION HELPERS
    # -------------------------------------------------------------------------

    def _dict_to_entry(self, data: dict[str, Any]) -> MemoryEntry:
        entry = MemoryEntry.from_dict(data)
        entry.tier = MemoryTier.EPISODIC
        return entry

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: MemoryEntry) -> bool:
        """Store episodic memory entry."""
        entry.tier = MemoryTier.EPISODIC
        entry.user_id = normalize_user_id(getattr(entry, "user_id", "default"))
        if not entry.content_hash:
            entry.content_hash = compute_content_hash(entry.content)

        if entry.embedding is None and self._embedding_model:
            try:
                entry.embedding = self._embedding_model.encode(entry.content).tolist()
            except Exception as e:
                logger.warning(f"Failed to generate embedding: {e}")

        if self._mem0_client:
            try:
                await self._store_mem0(entry)
            except Exception as e:
                logger.warning(f"Mem0 store failed: {e}")

        self._local_store[entry.entry_id] = entry.to_dict()
        await self._save_local_store()
        return True

    async def _call_mem0(self, method_name: str, *args, **kwargs):
        """Invoke sync or async Mem0 client method safely."""
        fn = getattr(self._mem0_client, method_name)
        res = fn(*args, **kwargs)
        if inspect.isawaitable(res):
            return await res
        return res

    async def _store_mem0(self, entry: MemoryEntry) -> None:
        """Store entry in Mem0 scoped to user_id."""
        memory = {
            "content": entry.content,
            "user_id": entry.user_id,
            "metadata": {
                **entry.metadata,
                "entry_id": entry.entry_id,
                "user_id": entry.user_id,
                "timestamp": entry.timestamp,
                "importance": entry.importance,
                "tags": entry.tags,
                "provenance": entry.provenance,
                "created_by_agent": entry.created_by_agent,
                "expires_at": entry.expires_at,
                "content_hash": entry.content_hash,
            },
            "memory_type": "episodic",
        }
        await self._call_mem0("add", memory, user_id=entry.user_id)

    async def get_by_id(
        self,
        entry_id: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Get entry by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        if entry_id in self._local_store:
            entry = self._dict_to_entry(self._local_store[entry_id])
            if entry.user_id != uid:
                return None
            if entry.is_expired():
                await self.delete(entry_id, user_id=uid)
                return None
            return entry

        if self._mem0_client:
            try:
                memories = await self._call_mem0(
                    "search",
                    query=f"id:{entry_id}",
                    user_id=uid,
                    limit=1,
                )
                if memories:
                    entry = self._mem0_to_entry(memories[0], default_user_id=uid)
                    if entry.user_id == uid and not entry.is_expired():
                        return entry
            except Exception as e:
                logger.error(f"Mem0 get_by_id failed: {e}")

        return None

    async def find_by_content_hash(
        self,
        content_hash: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Find a non-expired entry by content_hash within user_id."""
        uid = normalize_user_id(user_id)
        for data in self._local_store.values():
            entry = self._dict_to_entry(data)
            if (
                entry.user_id == uid
                and entry.content_hash == content_hash
                and not entry.is_expired()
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
        """Search episodic memories strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        results: list[MemoryEntry] = []

        if self._mem0_client:
            try:
                memories = await self._call_mem0(
                    "search",
                    query=query,
                    user_id=uid,
                    limit=limit * 2,
                )
                for mem in memories:
                    entry = self._mem0_to_entry(mem, default_user_id=uid)
                    if (
                        entry
                        and entry.user_id == uid
                        and not entry.is_expired()
                        and entry.importance >= min_importance
                    ):
                        if not tags or any(tag in entry.tags for tag in tags):
                            results.append(entry)
            except Exception as e:
                logger.warning(f"Mem0 search failed: {e}")

        if len(results) < limit:
            local_results = await self._search_local(
                query,
                limit - len(results),
                min_importance,
                tags,
                user_id=uid,
            )
            results.extend(local_results)

        seen: set[str] = set()
        unique: list[MemoryEntry] = []
        for r in results:
            if r.entry_id not in seen and r.user_id == uid and not r.is_expired():
                seen.add(r.entry_id)
                unique.append(r)

        unique.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return unique[:limit]

    def _mem0_to_entry(self, mem: dict, default_user_id: str = "default") -> MemoryEntry:
        """Convert Mem0 memory to MemoryEntry."""
        meta = mem.get("metadata", {})
        return MemoryEntry(
            entry_id=meta.get("entry_id", mem.get("id", "")),
            tier=MemoryTier.EPISODIC,
            content=mem.get("content", ""),
            metadata=meta,
            embedding=mem.get("embedding"),
            timestamp=meta.get("timestamp", time.time()),
            importance=meta.get("importance", 0.5),
            tags=meta.get("tags", []),
            user_id=meta.get("user_id", default_user_id),
            provenance=meta.get("provenance", "mem0"),
            created_by_agent=meta.get("created_by_agent"),
            expires_at=meta.get("expires_at"),
            content_hash=meta.get("content_hash", ""),
        )

    async def _search_local(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Search local store using embeddings when available, or keyword fallback."""
        if not self._local_store:
            return []

        uid = normalize_user_id(user_id)
        query_lower = query.lower().strip()
        query_tokens = [tok for tok in query_lower.split() if tok]

        query_embedding = None
        if self._embedding_model:
            try:
                query_embedding = self._embedding_model.encode(query)
            except Exception:
                query_embedding = None

        scored: list[tuple[float, MemoryEntry]] = []
        for data in self._local_store.values():
            entry = self._dict_to_entry(data)
            if entry.user_id != uid or entry.is_expired():
                continue
            if entry.importance < min_importance:
                continue
            if tags and not any(tag in entry.tags for tag in tags):
                continue

            score = 0.0
            if query_embedding is not None and entry.embedding:
                import numpy as np
                denom = np.linalg.norm(query_embedding) * np.linalg.norm(entry.embedding)
                if denom > 0:
                    sim = float(np.dot(query_embedding, entry.embedding) / denom)
                    if sim > 0.5:
                        score = sim
            else:
                content_lower = entry.content.lower()
                if not query_lower:
                    score = 0.5
                elif query_lower in content_lower:
                    score = 1.0
                elif query_tokens:
                    hits = sum(1 for tok in query_tokens if tok in content_lower)
                    if hits > 0:
                        score = hits / len(query_tokens)

            if score > 0.0:
                scored.append((score, entry))

        scored.sort(key=lambda x: (x[0], x[1].importance, x[1].timestamp), reverse=True)
        return [r[1] for r in scored[:limit]]

    async def update(
        self,
        entry_id: str,
        updates: dict,
        user_id: str = "default",
    ) -> bool:
        """Update entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        if entry_id not in self._local_store:
            return False

        record = self._local_store[entry_id]
        if normalize_user_id(record.get("user_id", "default")) != uid:
            return False

        safe_updates = {k: v for k, v in updates.items() if k != "user_id"}
        record.update(safe_updates)
        if "content" in safe_updates and isinstance(safe_updates["content"], str):
            record["content_hash"] = compute_content_hash(safe_updates["content"])
        record["last_accessed"] = time.time()
        await self._save_local_store()
        return True

    async def delete(self, entry_id: str, user_id: str = "default") -> bool:
        """Delete entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        if entry_id not in self._local_store:
            return False
        record = self._local_store[entry_id]
        if normalize_user_id(record.get("user_id", "default")) != uid:
            return False

        del self._local_store[entry_id]
        await self._save_local_store()
        return True

    async def delete_user_memories(self, user_id: str) -> int:
        """Delete all local episodic entries belonging to user_id."""
        uid = normalize_user_id(user_id)
        to_delete = [
            eid for eid, data in self._local_store.items()
            if normalize_user_id(data.get("user_id", "default")) == uid
        ]
        for eid in to_delete:
            del self._local_store[eid]
        if to_delete:
            await self._save_local_store()
        return len(to_delete)

    async def purge_expired(self, now: float | None = None) -> int:
        """Remove all expired episodic entries."""
        current = time.time() if now is None else now
        expired = [
            eid for eid, data in self._local_store.items()
            if self._dict_to_entry(data).is_expired(current)
        ]
        for eid in expired:
            del self._local_store[eid]
        if expired:
            await self._save_local_store()
        return len(expired)

    async def get_all_entries(self, user_id: str | None = None) -> list[MemoryEntry]:
        """Return all non-expired entries (optionally filtered by user_id)."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        entries: list[MemoryEntry] = []
        for data in self._local_store.values():
            entry = self._dict_to_entry(data)
            if entry.is_expired():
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
            self._dict_to_entry(e) for e in self._local_store.values()
        ]
        entries = [e for e in entries if e.user_id == uid and not e.is_expired()]
        entries.sort(key=lambda x: x.timestamp, reverse=True)
        return entries[:limit]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
        user_id: str | None = None,
    ) -> list[MemoryEntry]:
        """Get candidates for promotion."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        candidates: list[MemoryEntry] = []

        for data in self._local_store.values():
            entry = self._dict_to_entry(data)
            if entry.is_expired():
                continue
            if uid is not None and entry.user_id != uid:
                continue
            if entry.importance >= min_importance and entry.access_count > 5:
                candidates.append(entry)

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
