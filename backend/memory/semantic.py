"""
JARVIS OMEGA - Semantic Memory
===============================
Facts, knowledge, and concepts (ChromaDB-backed).
Persistent vector storage for semantic search.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any, Optional

from memory.memory_manager import MemoryEntry, MemoryTier

logger = logging.getLogger("jarvis.memory.semantic")


class SemanticMemory:
    """
    Semantic memory for facts and knowledge.
    - ChromaDB-backed vector storage
    - Embedding-based semantic search
    - Fact extraction and storage
    """

    def __init__(self, config: dict):
        self.config = config
        self.chroma_host = config.get("chroma_host", "localhost")
        self.chroma_port = config.get("chroma_port", 8000)
        self.collection_name = config.get("collection_name", "jarvis_semantic")
        self.max_entries = config.get("max_entries", 50000)
        self.embedding_model = config.get("embedding_model", "all-MiniLM-L6-v2")

        self._client = None
        self._collection = None
        self._embedding_fn = None
        self._initialized = False

    async def initialize(self) -> bool:
        try:
            import chromadb
            from chromadb.utils import embedding_functions

            # Connect to ChromaDB
            self._client = chromadb.HttpClient(
                host=self.chroma_host,
                port=self.chroma_port,
            )

            # Create embedding function
            self._embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name=self.embedding_model
            )

            # Get or create collection
            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                embedding_function=self._embedding_fn,
                metadata={"description": "JARVIS semantic memory"}
            )

            self._initialized = True
            logger.info(f"SemanticMemory initialized with ChromaDB at {self.chroma_host}:{self.chroma_port}")
            return True

        except Exception as e:
            logger.warning(f"ChromaDB not available, using fallback: {e}")
            # Fallback to in-memory
            self._store = {}
            self._initialized = True
            return True

    async def store(self, entry: MemoryEntry) -> None:
        entry.tier = MemoryTier.SEMANTIC

        if self._collection:
            try:
                self._collection.add(
                    ids=[entry.entry_id],
                    documents=[entry.content],
                    metadatas=[{
                        **entry.metadata,
                        "importance": entry.importance,
                        "timestamp": entry.timestamp,
                        "tags": ",".join(entry.tags),
                        "source": entry.source,
                    }]
                )
            except Exception as e:
                logger.error(f"ChromaDB store failed: {e}")
        else:
            # Fallback storage
            if not hasattr(self, '_store'):
                self._store = {}
            self._store[entry.entry_id] = entry

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[MemoryEntry]:
        if self._collection:
            try:
                results = self._collection.query(
                    query_texts=[query],
                    n_results=limit,
                    where={"importance": {"$gte": min_importance}} if min_importance > 0 else None,
                )

                entries = []
                if results["ids"]:
                    for i, eid in enumerate(results["ids"][0]):
                        metadata = results["metadatas"][0][i]
                        doc = results["documents"][0][i]
                        distance = results["distances"][0][i] if "distances" in results else 0

                        # Convert distance to importance (lower distance = higher relevance)
                        importance = max(0.0, 1.0 - distance)

                        entry = MemoryEntry(
                            entry_id=eid,
                            tier=MemoryTier.SEMANTIC,
                            content=doc,
                            metadata=metadata,
                            importance=importance,
                            timestamp=metadata.get("timestamp", time.time()),
                            tags=metadata.get("tags", "").split(",") if metadata.get("tags") else [],
                        )
                        entries.append(entry)

                return entries

            except Exception as e:
                logger.error(f"ChromaDB search failed: {e}")

        # Fallback search
        if hasattr(self, '_store'):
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

        return []

    async def get_by_id(self, entry_id: str) -> MemoryEntry | None:
        if self._collection:
            try:
                result = self._collection.get(ids=[entry_id])
                if result["ids"]:
                    metadata = result["metadatas"][0]
                    doc = result["documents"][0]
                    return MemoryEntry(
                        entry_id=entry_id,
                        tier=MemoryTier.SEMANTIC,
                        content=doc,
                        metadata=metadata,
                        importance=metadata.get("importance", 0.5),
                        timestamp=metadata.get("timestamp", time.time()),
                    )
            except Exception as e:
                logger.error(f"ChromaDB get failed: {e}")

        if hasattr(self, '_store'):
            return self._store.get(entry_id)

        return None

    async def update(self, entry_id: str, updates: dict) -> bool:
        # ChromaDB doesn't support direct update, need to delete and re-add
        if self._collection:
            try:
                # Get existing
                existing = await self.get_by_id(entry_id)
                if existing:
                    for key, value in updates.items():
                        if hasattr(existing, key):
                            setattr(existing, key, value)
                    # Delete and re-add
                    self._collection.delete(ids=[entry_id])
                    await self.store(existing)
                    return True
            except Exception as e:
                logger.error(f"ChromaDB update failed: {e}")

        if hasattr(self, '_store'):
            entry = self._store.get(entry_id)
            if entry:
                for key, value in updates.items():
                    if hasattr(entry, key):
                        setattr(entry, key, value)
                return True
        return False

    async def delete(self, entry_id: str) -> bool:
        if self._collection:
            try:
                self._collection.delete(ids=[entry_id])
                return True
            except Exception as e:
                logger.error(f"ChromaDB delete failed: {e}")

        if hasattr(self, '_store'):
            if entry_id in self._store:
                del self._store[entry_id]
                return True
        return False

    async def get_recent(self, limit: int = 10) -> list[MemoryEntry]:
        # ChromaDB doesn't have native ordering by timestamp
        # Would need to query and sort
        return []

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[MemoryEntry]:
        # Not typically consolidated from semantic
        return []

    async def get_stats(self) -> dict:
        if self._collection:
            try:
                count = self._collection.count()
                return {
                    "entry_count": count,
                    "max_entries": self.max_entries,
                    "collection": self.collection_name,
                    "embedding_model": self.embedding_model,
                }
            except Exception:
                pass
        return {"entry_count": len(getattr(self, '_store', {})), "fallback": True}

    async def health_check(self) -> dict:
        healthy = self._initialized and (self._collection is not None or hasattr(self, '_store'))
        return {"healthy": healthy, "chromadb": self._collection is not None}


__all__ = ["SemanticMemory"]