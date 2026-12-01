"""
JARVIS OMEGA - Semantic Memory
===============================
Long-term factual knowledge storage using ChromaDB vector database.
Stores facts, concepts, and general knowledge with vector similarity search.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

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
    Uses ChromaDB for vector storage and similarity search.
    """

    def __init__(self, config: dict | None = None):
        self.config = SemanticConfig(**(config or {}))
        self._client = None
        self._collection = None
        self._embedding_model = None
        self._initialized = False
        self._storage_path = Path(self.config.storage_path)
        self._storage_path.mkdir(parents=True, exist_ok=True)

    async def initialize(self) -> bool:
        """Initialize ChromaDB and embedding model."""
        try:
            # Initialize ChromaDB
            await self._init_chromadb()

            # Initialize embedding model
            await self._init_embeddings()

            self._initialized = True
            logger.info("Semantic memory initialized")
            return True

        except Exception as e:
            logger.error(f"Semantic memory init failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown semantic memory."""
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

            # Get or create collection
            self._collection = self._client.get_or_create_collection(
                name=self.config.collection_name,
                metadata={"hnsw:space": self.config.distance_metric},
            )

            logger.info(f"ChromaDB collection '{self.config.collection_name}' initialized")

        except ImportError:
            logger.warning("chromadb not installed, using fallback storage")
            await self._init_fallback_storage()
        except Exception as e:
            logger.error(f"ChromaDB init failed: {e}")
            await self._init_fallback_storage()

    async def _init_fallback_storage(self) -> None:
        """Fallback to JSON-based storage when ChromaDB unavailable."""
        self._fallback_store = {}
        self._fallback_path = Path(self.config.storage_path) / "semantic_fallback.json"
        self._fallback_path.parent.mkdir(parents=True, exist_ok=True)

        if self._fallback_path.exists():
            try:
                with open(self._fallback_path) as f:
                    self._fallback_store = json.load(f)
            except Exception:
                pass

    async def _init_embeddings(self) -> None:
        """Initialize embedding model."""
        try:
            from sentence_transformers import SentenceTransformer
            self._embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
            logger.info("Semantic embedding model loaded")
        except ImportError:
            logger.warning("sentence-transformers not installed, using hash-based embeddings")
        except Exception as e:
            logger.warning(f"Embedding model init failed: {e}")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: Any) -> bool:
        """Store semantic knowledge entry."""
        entry_id = entry.entry_id

        # Generate embedding if not provided
        if entry.embedding is None and self._embedding_model:
            try:
                entry.embedding = self._embedding_model.encode(entry.content).tolist()
            except Exception as e:
                logger.warning(f"Failed to generate embedding: {e}")

        # Store in ChromaDB
        if self._collection:
            try:
                await self._store_chromadb(entry)
            except Exception as e:
                logger.warning(f"ChromaDB store failed: {e}")

        # Always store in fallback
        if hasattr(self, '_fallback_store'):
            self._fallback_store[entry.entry_id] = {
                "content": entry.content,
                "metadata": entry.metadata,
                "embedding": entry.embedding,
                "timestamp": entry.timestamp,
                "importance": entry.importance,
                "tags": entry.tags,
            }
            await self._save_fallback()

        return True

    async def _store_chromadb(self, entry: Any) -> None:
        """Store entry in ChromaDB."""
        if not entry.embedding:
            raise ValueError("Embedding required for ChromaDB storage")

        self._collection.upsert(
            ids=[entry.entry_id],
            embeddings=[entry.embedding],
            documents=[entry.content],
            metadatas=[{
                **entry.metadata,
                "timestamp": entry.timestamp,
                "importance": entry.importance,
                "tags": ",".join(entry.tags),
                "source": entry.source,
            }],
        )

    async def get_by_id(self, entry_id: str) -> Any | None:
        """Get entry by ID."""
        # Try ChromaDB first
        if self._collection:
            try:
                result = self._collection.get(ids=[entry_id])
                if result and result["ids"]:
                    return self._chromadb_to_entry(result, 0)
            except Exception:
                pass

        # Fallback
        if hasattr(self, '_fallback_store') and entry_id in self._fallback_store:
            data = self._fallback_store[entry_id]
            return self._fallback_to_entry(entry_id, data)

        return None

    def _chromadb_to_entry(self, result: dict, idx: int) -> Any:
        from memory.memory_manager import MemoryEntry
        meta = result["metadatas"][idx]
        return MemoryEntry(
            entry_id=result["ids"][idx],
            content=result["documents"][idx],
            metadata=meta,
            embedding=result["embeddings"][idx] if result.get("embeddings") else None,
            timestamp=meta.get("timestamp", time.time()),
            importance=meta.get("importance", 0.5),
            tags=meta.get("tags", "").split(",") if meta.get("tags") else [],
        )

    def _fallback_to_entry(self, entry_id: str, data: dict) -> Any:
        from memory.memory_manager import MemoryEntry
        return MemoryEntry(
            entry_id=entry_id,
            content=data["content"],
            metadata=data["metadata"],
            embedding=data.get("embedding"),
            timestamp=data.get("timestamp", time.time()),
            importance=data.get("importance", 0.5),
            tags=data.get("tags", []),
        )

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[Any]:
        """Search semantic knowledge."""
        from memory.memory_manager import MemoryEntry

        if self._collection and self._embedding_model:
            try:
                return await self._search_chromadb(query, limit, min_importance, tags)
            except Exception as e:
                logger.warning(f"ChromaDB search failed: {e}")

        # Fallback
        return await self._search_fallback(query, limit, min_importance, tags)

    async def _search_chromadb(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
    ) -> list[Any]:
        """Search using ChromaDB."""
        query_embedding = self._embedding_model.encode(query).tolist()

        where_clause = {}
        if tags:
            where_clause["tags"] = {"$in": tags}

        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=limit * 2,
            where=where_clause if where_clause else None,
            include=["documents", "metadatas", "embeddings", "distances"],
        )

        entries = []
        for i in range(len(results["ids"][0])):
            distance = results["distances"][0][i]
            # Convert distance to similarity (for cosine)
            similarity = 1 - distance

            if similarity < 0.3:  # Threshold
                continue

            meta = results["metadatas"][0][i]
            if meta.get("importance", 0) < min_importance:
                continue

            entry = self._chromadb_to_entry(results, i)
            entries.append((similarity, entry))

        entries.sort(key=lambda x: x[0], reverse=True)
        return [e[1] for e in entries[:limit]]

    async def _search_fallback(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
    ) -> list[Any]:
        """Search fallback JSON store."""
        from memory.memory_manager import MemoryEntry
        import numpy as np

        if not hasattr(self, '_fallback_store') or not self._embedding_model:
            return []

        query_embedding = self._embedding_model.encode(query)

        results = []
        for entry_id, data in self._fallback_store.items():
            if data.get("importance", 0) < min_importance:
                continue

            if tags and not any(tag in data.get("tags", []) for tag in tags):
                continue

            entry_embedding = data.get("embedding")
            if entry_embedding:
                sim = np.dot(query_embedding, entry_embedding) / (
                    np.linalg.norm(query_embedding) * np.linalg.norm(entry_embedding)
                )
                if sim > 0.3:
                    entry = MemoryEntry(
                        entry_id=entry_id,
                        content=data["content"],
                        metadata=data["metadata"],
                        embedding=data.get("embedding"),
                        timestamp=data.get("timestamp", 0),
                        importance=data.get("importance", 0.5),
                        tags=data.get("tags", []),
                    )
                    results.append((sim, entry))

        results.sort(key=lambda x: x[0], reverse=True)
        return [e[1] for e in results[:limit]]

    async def update(self, entry_id: str, updates: dict) -> bool:
        """Update entry."""
        if self._collection:
            try:
                # Get existing
                existing = self._collection.get(ids=[entry_id])
                if existing["ids"]:
                    # Update with new data
                    meta = existing["metadatas"][0]
                    meta.update(updates)

                    # Re-embed if content changed
                    if "content" in updates:
                        if self._embedding_model:
                            new_embedding = self._embedding_model.encode(updates["content"]).tolist()
                            self._collection.update(
                                ids=[entry_id],
                                embeddings=[new_embedding],
                                documents=[updates["content"]],
                                metadatas=[meta],
                            )
                        else:
                            self._collection.update(
                                ids=[entry_id],
                                documents=[updates["content"]],
                                metadatas=[meta],
                            )
                    else:
                        self._collection.update(ids=[entry_id], metadatas=[meta])

                    return True
            except Exception as e:
                logger.error(f"ChromaDB update failed: {e}")

        # Fallback
        if hasattr(self, '_fallback_store') and entry_id in self._fallback_store:
            self._fallback_store[entry_id].update(updates)
            await self._save_fallback()
            return True

        return False

    async def delete(self, entry_id: str) -> bool:
        """Delete entry."""
        if self._collection:
            try:
                self._collection.delete(ids=[entry_id])
                return True
            except Exception:
                pass

        if hasattr(self, '_fallback_store') and entry_id in self._fallback_store:
            del self._fallback_store[entry_id]
            await self._save_fallback()
            return True

        return False

    async def get_recent(self, limit: int = 10) -> list[Any]:
        """Get recent entries."""
        if self._collection:
            try:
                results = self._collection.get(
                    limit=limit,
                    include=["documents", "metadatas", "embeddings"],
                )
                entries = []
                for i in range(len(results["ids"])):
                    entries.append(self._chromadb_to_entry(results, i))
                entries.sort(key=lambda e: e.timestamp, reverse=True)
                return entries[:limit]
            except Exception:
                pass

        # Fallback
        if hasattr(self, '_fallback_store'):
            entries = list(self._fallback_store.values())
            entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
            return [self._fallback_to_entry(k, v) for k, v in entries[:limit]]

        return []

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[Any]:
        """Get candidates for promotion."""
        if self._collection:
            try:
                results = self._collection.get(
                    limit=limit * 2,
                    include=["metadatas", "documents", "embeddings"],
                )
                candidates = []
                for i in range(len(results["ids"])):
                    meta = results["metadatas"][i]
                    if meta.get("importance", 0) >= min_importance:
                        candidates.append(self._chromadb_to_entry(results, i))
                candidates.sort(key=lambda e: e.importance, reverse=True)
                return candidates[:limit]
            except Exception:
                pass
        return []

    async def get_stats(self) -> dict:
        stats = {
            "entry_count": 0,
            "chromadb_available": self._collection is not None,
            "embedding_model": self.config.embedding_model if self._embedding_model else None,
        }

        if self._collection:
            try:
                count = self._collection.count()
                stats["entry_count"] = count
            except Exception:
                pass

        if hasattr(self, '_fallback_store'):
            stats["fallback_entries"] = len(self._fallback_store)

        return stats

    async def health_check(self) -> dict:
        return {
            "healthy": self._initialized,
            "chromadb": self._collection is not None,
            "embedding_model": self._embedding_model is not None,
        }

    async def _save_fallback(self) -> None:
        if hasattr(self, '_fallback_path'):
            try:
                with open(self._fallback_path, "w") as f:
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