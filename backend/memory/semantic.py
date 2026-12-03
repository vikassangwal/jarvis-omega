"""
JARVIS OMEGA - Semantic Memory
===============================
Long-term factual knowledge storage using ChromaDB with local JSON + text fallback.
Enforces strict user_id isolation, TTL/expiration, and content-hash lookup.
"""

from __future__ import annotations

import json
import logging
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

logger = logging.getLogger("jarvis.memory.semantic")


@dataclass
class SemanticConfig:
    storage_path: str = "./data/semantic"
    collection_name: str = "semantic_knowledge"
    embedding_model: str = "all-MiniLM-L6-v2"
    distance_metric: str = "cosine"
    persist_directory: str = "./data/chroma"


class SemanticMemory:
    """
    Semantic memory for facts, concepts, and general knowledge.
    Uses ChromaDB when available with a persistent JSON + keyword/embedding fallback.
    """

    def __init__(self, config: dict | None = None):
        valid_keys = {f.name for f in fields(SemanticConfig)}
        filtered = {k: v for k, v in (config or {}).items() if k in valid_keys}
        self.config = SemanticConfig(**filtered)
        self._client = None
        self._collection = None
        self._embedding_model = None
        self._initialized = False
        self._storage_path = Path(self.config.storage_path)
        self._storage_path.mkdir(parents=True, exist_ok=True)
        self._fallback_store: dict[str, dict[str, Any]] = {}
        self._fallback_path = self._storage_path / "semantic_fallback.json"

    async def initialize(self) -> bool:
        """Initialize ChromaDB, fallback storage, and optional embedding model."""
        try:
            await self._init_fallback_storage()
            await self._init_chromadb()
            await self._init_embeddings()

            self._initialized = True
            logger.info("Semantic memory initialized")
            return True

        except Exception as e:
            logger.error(f"Semantic memory init failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown semantic memory."""
        await self._save_fallback()
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
        logger.info("Semantic memory shutdown")

    # -------------------------------------------------------------------------
    # INITIALIZATION
    # -------------------------------------------------------------------------

    async def _init_chromadb(self) -> None:
        """Initialize ChromaDB client and collection."""
        try:
            import chromadb
            from chromadb.config import Settings

            self._client = chromadb.PersistentClient(
                path=self.config.persist_directory,
                settings=Settings(
                    anonymized_telemetry=False,
                    allow_reset=True,
                ),
            )
            self._collection = self._client.get_or_create_collection(
                name=self.config.collection_name,
                metadata={"hnsw:space": self.config.distance_metric},
            )
            logger.info(f"ChromaDB collection '{self.config.collection_name}' initialized")

        except ImportError:
            logger.warning("chromadb not installed, using fallback storage")
        except Exception as e:
            logger.error(f"ChromaDB init failed: {e}")

    async def _init_fallback_storage(self) -> None:
        """Initialize JSON-based fallback storage."""
        self._fallback_path.parent.mkdir(parents=True, exist_ok=True)
        if self._fallback_path.exists():
            try:
                with open(self._fallback_path, encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self._fallback_store = data
            except Exception:
                pass

    async def _init_embeddings(self) -> None:
        """Initialize embedding model."""
        try:
            from sentence_transformers import SentenceTransformer
            self._embedding_model = SentenceTransformer(self.config.embedding_model)
            logger.info("Semantic embedding model loaded")
        except ImportError:
            logger.warning("sentence-transformers not installed, using hash-based embeddings")
        except Exception as e:
            logger.warning(f"Embedding model init failed: {e}")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: MemoryEntry) -> bool:
        """Store semantic knowledge entry."""
        entry.tier = MemoryTier.SEMANTIC
        entry.user_id = normalize_user_id(getattr(entry, "user_id", "default"))
        if not entry.content_hash:
            entry.content_hash = compute_content_hash(entry.content)

        if entry.embedding is None and self._embedding_model:
            try:
                entry.embedding = self._embedding_model.encode(entry.content).tolist()
            except Exception as e:
                logger.warning(f"Failed to generate embedding: {e}")

        if self._collection and entry.embedding:
            try:
                await self._store_chromadb(entry)
            except Exception as e:
                logger.warning(f"ChromaDB store failed: {e}")

        self._fallback_store[entry.entry_id] = entry.to_dict()
        await self._save_fallback()
        return True

    async def _store_chromadb(self, entry: MemoryEntry) -> None:
        """Store entry in ChromaDB."""
        if not entry.embedding:
            raise ValueError("Embedding required for ChromaDB storage")

        chroma_meta = {
            **entry.metadata,
            "timestamp": entry.timestamp,
            "importance": entry.importance,
            "tags": ",".join(entry.tags),
            "source": entry.source,
            "user_id": entry.user_id,
            "provenance": entry.provenance,
            "created_by_agent": entry.created_by_agent or "",
            "expires_at": entry.expires_at if entry.expires_at is not None else -1.0,
            "content_hash": entry.content_hash,
        }
        self._collection.upsert(
            ids=[entry.entry_id],
            embeddings=[entry.embedding],
            documents=[entry.content],
            metadatas=[chroma_meta],
        )

    async def get_by_id(
        self,
        entry_id: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Get entry by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)

        if entry_id in self._fallback_store:
            entry = self._fallback_to_entry(entry_id, self._fallback_store[entry_id])
            if entry.user_id != uid:
                return None
            if entry.is_expired():
                await self.delete(entry_id, user_id=uid)
                return None
            return entry

        if self._collection:
            try:
                result = self._collection.get(ids=[entry_id])
                if result and result["ids"]:
                    entry = self._chromadb_to_entry(result, 0)
                    if entry.user_id != uid:
                        return None
                    if entry.is_expired():
                        await self.delete(entry_id, user_id=uid)
                        return None
                    return entry
            except Exception:
                pass

        return None

    async def find_by_content_hash(
        self,
        content_hash: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Find a non-expired entry by content_hash within user_id."""
        uid = normalize_user_id(user_id)
        for eid, data in self._fallback_store.items():
            entry = self._fallback_to_entry(eid, data)
            if (
                entry.user_id == uid
                and entry.content_hash == content_hash
                and not entry.is_expired()
            ):
                return entry
        return None

    def _chromadb_to_entry(self, result: dict, idx: int) -> MemoryEntry:
        meta = dict(result["metadatas"][idx] or {})
        raw_expires = meta.get("expires_at")
        expires_at = None if (raw_expires is None or raw_expires == -1.0) else float(raw_expires)
        raw_tags = meta.get("tags", "")
        tags = [t for t in raw_tags.split(",") if t] if isinstance(raw_tags, str) else list(raw_tags or [])
        return MemoryEntry(
            entry_id=result["ids"][idx],
            tier=MemoryTier.SEMANTIC,
            content=result["documents"][idx],
            metadata=meta,
            embedding=result["embeddings"][idx] if result.get("embeddings") else None,
            timestamp=float(meta.get("timestamp", time.time())),
            importance=float(meta.get("importance", 0.5)),
            tags=tags,
            source=str(meta.get("source", "user")),
            user_id=normalize_user_id(meta.get("user_id", "default")),
            provenance=str(meta.get("provenance", "user_input")),
            created_by_agent=meta.get("created_by_agent") or None,
            expires_at=expires_at,
            content_hash=str(meta.get("content_hash", "")),
        )

    def _fallback_to_entry(self, entry_id: str, data: dict[str, Any]) -> MemoryEntry:
        payload = dict(data)
        payload.setdefault("entry_id", entry_id)
        payload["tier"] = MemoryTier.SEMANTIC.value
        return MemoryEntry.from_dict(payload)

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Search semantic knowledge strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        if self._collection and self._embedding_model:
            try:
                return await self._search_chromadb(query, limit, min_importance, tags, user_id=uid)
            except Exception as e:
                logger.warning(f"ChromaDB search failed: {e}")

        return await self._search_fallback(query, limit, min_importance, tags, user_id=uid)

    async def _search_chromadb(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Search using ChromaDB filtered by user_id."""
        uid = normalize_user_id(user_id)
        query_embedding = self._embedding_model.encode(query).tolist()

        where_clause: dict[str, Any] = {"user_id": uid}
        if tags:
            where_clause = {"$and": [{"user_id": uid}, {"tags": {"$in": tags}}]}

        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=limit * 2,
            where=where_clause,
            include=["documents", "metadatas", "embeddings", "distances"],
        )

        entries: list[tuple[float, MemoryEntry]] = []
        for i in range(len(results["ids"][0])):
            distance = results["distances"][0][i]
            similarity = 1 - distance
            if similarity < 0.3:
                continue

            entry = self._chromadb_to_entry(results, i)
            if entry.user_id != uid or entry.is_expired():
                continue
            if entry.importance < min_importance:
                continue
            entries.append((similarity, entry))

        entries.sort(key=lambda x: x[0], reverse=True)
        return [e[1] for e in entries[:limit]]

    async def _search_fallback(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Search fallback JSON store using embeddings or keyword matching."""
        if not self._fallback_store:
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
        for entry_id, data in self._fallback_store.items():
            entry = self._fallback_to_entry(entry_id, data)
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
                    if sim > 0.3:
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
        return [e[1] for e in scored[:limit]]

    async def update(
        self,
        entry_id: str,
        updates: dict,
        user_id: str = "default",
    ) -> bool:
        """Update entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        safe_updates = {k: v for k, v in updates.items() if k != "user_id"}

        if entry_id in self._fallback_store:
            existing = self._fallback_to_entry(entry_id, self._fallback_store[entry_id])
            if existing.user_id != uid:
                return False

            record = self._fallback_store[entry_id]
            record.update(safe_updates)
            if "content" in safe_updates and isinstance(safe_updates["content"], str):
                record["content_hash"] = compute_content_hash(safe_updates["content"])
            record["last_accessed"] = time.time()
            await self._save_fallback()

            if self._collection:
                try:
                    chroma_res = self._collection.get(ids=[entry_id])
                    if chroma_res and chroma_res["ids"]:
                        meta = dict(chroma_res["metadatas"][0] or {})
                        for k, v in safe_updates.items():
                            if isinstance(v, (str, int, float, bool)):
                                meta[k] = v
                            elif k == "tags" and isinstance(v, list):
                                meta["tags"] = ",".join(v)
                        if "content" in safe_updates and self._embedding_model:
                            new_emb = self._embedding_model.encode(safe_updates["content"]).tolist()
                            self._collection.update(
                                ids=[entry_id],
                                embeddings=[new_emb],
                                documents=[safe_updates["content"]],
                                metadatas=[meta],
                            )
                        else:
                            self._collection.update(ids=[entry_id], metadatas=[meta])
                except Exception as e:
                    logger.warning(f"ChromaDB update failed: {e}")

            return True

        return False

    async def delete(self, entry_id: str, user_id: str = "default") -> bool:
        """Delete entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        deleted = False

        if entry_id in self._fallback_store:
            existing = self._fallback_to_entry(entry_id, self._fallback_store[entry_id])
            if existing.user_id != uid:
                return False
            del self._fallback_store[entry_id]
            await self._save_fallback()
            deleted = True

        if self._collection:
            try:
                existing = self._collection.get(ids=[entry_id])
                if existing and existing["ids"]:
                    meta = existing["metadatas"][0] or {}
                    if normalize_user_id(meta.get("user_id", "default")) == uid:
                        self._collection.delete(ids=[entry_id])
                        deleted = True
            except Exception:
                pass

        return deleted

    async def delete_user_memories(self, user_id: str) -> int:
        """Delete all semantic entries owned by user_id."""
        uid = normalize_user_id(user_id)
        to_delete = [
            eid for eid, data in self._fallback_store.items()
            if self._fallback_to_entry(eid, data).user_id == uid
        ]
        for eid in to_delete:
            del self._fallback_store[eid]
        if to_delete:
            await self._save_fallback()

        if self._collection:
            try:
                self._collection.delete(where={"user_id": uid})
            except Exception:
                pass

        return len(to_delete)

    async def purge_expired(self, now: float | None = None) -> int:
        """Remove all expired semantic entries."""
        current = time.time() if now is None else now
        expired = [
            eid for eid, data in self._fallback_store.items()
            if self._fallback_to_entry(eid, data).is_expired(current)
        ]
        for eid in expired:
            del self._fallback_store[eid]
        if expired:
            await self._save_fallback()
            if self._collection:
                try:
                    self._collection.delete(ids=expired)
                except Exception:
                    pass
        return len(expired)

    async def get_all_entries(self, user_id: str | None = None) -> list[MemoryEntry]:
        """Return all non-expired entries (optionally filtered by user_id)."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        entries: list[MemoryEntry] = []
        for eid, data in self._fallback_store.items():
            entry = self._fallback_to_entry(eid, data)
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
        """Get recent non-expired entries for user_id."""
        uid = normalize_user_id(user_id)
        entries = [
            self._fallback_to_entry(k, v)
            for k, v in self._fallback_store.items()
        ]
        entries = [e for e in entries if e.user_id == uid and not e.is_expired()]
        entries.sort(key=lambda e: e.timestamp, reverse=True)
        return entries[:limit]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
        user_id: str | None = None,
    ) -> list[MemoryEntry]:
        """Get candidates for promotion."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        candidates = [
            e for e in await self.get_all_entries(user_id=uid)
            if e.importance >= min_importance
        ]
        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        stats = {
            "entry_count": len(self._fallback_store),
            "chromadb_available": self._collection is not None,
            "embedding_model": self.config.embedding_model if self._embedding_model else None,
        }
        if self._collection:
            try:
                stats["entry_count"] = self._collection.count()
            except Exception:
                pass
        stats["fallback_entries"] = len(self._fallback_store)
        return stats

    async def health_check(self) -> dict:
        return {
            "healthy": self._initialized,
            "chromadb": self._collection is not None,
            "embedding_model": self._embedding_model is not None,
        }

    async def _save_fallback(self) -> None:
        try:
            with open(self._fallback_path, "w", encoding="utf-8") as f:
                json.dump(self._fallback_store, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save fallback store: {e}")


_global_semantic: SemanticMemory | None = None


def get_semantic_memory(config: dict | None = None) -> SemanticMemory:
    global _global_semantic
    if _global_semantic is None:
        _global_semantic = SemanticMemory(config)
    return _global_semantic


__all__ = [
    "SemanticMemory",
    "SemanticConfig",
    "get_semantic_memory",
]
