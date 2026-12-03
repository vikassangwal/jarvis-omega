"""
JARVIS OMEGA - Graph Memory
============================
Relationship knowledge graph using Neo4j + local JSON fallback.
Stores entities and relationships with strict user_id isolation and TTL enforcement.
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

logger = logging.getLogger("jarvis.memory.graph")


@dataclass
class GraphConfig:
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "password"
    database: str = "neo4j"
    embedding_model: str = "all-MiniLM-L6-v2"
    use_graphrag: bool = True
    fallback_path: str = "./data/graph_fallback.json"


class GraphMemory:
    """
    Graph memory for relationship knowledge using Neo4j + local JSON fallback.
    Stores entities, relationships, and enables user-isolated graph reasoning.
    """

    def __init__(self, config: dict | None = None):
        valid_keys = {f.name for f in fields(GraphConfig)}
        filtered = {k: v for k, v in (config or {}).items() if k in valid_keys}
        self.config = GraphConfig(**filtered)
        self._driver = None
        self._embedding_model = None
        self._fallback_store: dict[str, Any] = {
            "nodes": {},
            "relationships": [],
        }
        self._fallback_path = Path(self.config.fallback_path)
        self._fallback_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialized = False

    async def initialize(self) -> bool:
        """Initialize Neo4j connection, fallback store, and optional embedding model."""
        try:
            await self._init_neo4j()
            await self._init_embeddings()
            await self._load_fallback()

            self._initialized = True
            logger.info("Graph memory initialized")
            return True

        except Exception as e:
            logger.error(f"Graph memory init failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown graph memory."""
        if self._driver:
            await self._driver.close()
        await self._save_fallback()
        logger.info("Graph memory shutdown")

    # -------------------------------------------------------------------------
    # INITIALIZATION
    # -------------------------------------------------------------------------

    async def _init_neo4j(self) -> None:
        """Initialize Neo4j driver."""
        try:
            from neo4j import AsyncGraphDatabase
            self._driver = AsyncGraphDatabase.driver(
                self.config.neo4j_uri,
                auth=(self.config.neo4j_user, self.config.neo4j_password),
            )

            async with self._driver.session(database=self.config.database) as session:
                await session.run("RETURN 1")

            await self._create_indexes()
            logger.info("Neo4j connection established")

        except ImportError:
            logger.warning("neo4j driver not installed, using fallback")
        except Exception as e:
            logger.warning(f"Neo4j init failed: {e}")
            self._driver = None

    async def _create_indexes(self) -> None:
        """Create Neo4j indexes for performance."""
        if not self._driver:
            return

        indexes = [
            "CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)",
            "CREATE INDEX entity_type IF NOT EXISTS FOR (e:Entity) ON (e.type)",
            "CREATE INDEX entity_user IF NOT EXISTS FOR (e:Entity) ON (e.user_id)",
            "CREATE INDEX relationship_type IF NOT EXISTS FOR ()-[r:RELATES]->() ON (r.type)",
        ]

        async with self._driver.session(database=self.config.database) as session:
            for index in indexes:
                try:
                    await session.run(index)
                except Exception:
                    pass

    async def _init_embeddings(self) -> None:
        """Initialize embedding model."""
        try:
            from sentence_transformers import SentenceTransformer
            self._embedding_model = SentenceTransformer(self.config.embedding_model)
            logger.info("Graph embedding model loaded")
        except ImportError:
            logger.warning("sentence-transformers not installed")
        except Exception as e:
            logger.warning(f"Embedding model init failed: {e}")

    async def _load_fallback(self) -> None:
        """Load fallback store."""
        if self._fallback_path.exists():
            try:
                with open(self._fallback_path, encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self._fallback_store = {
                            "nodes": data.get("nodes", {}),
                            "relationships": data.get("relationships", []),
                        }
            except Exception:
                pass

    async def _save_fallback(self) -> None:
        """Save fallback store."""
        try:
            with open(self._fallback_path, "w", encoding="utf-8") as f:
                json.dump(self._fallback_store, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save graph fallback: {e}")

    # -------------------------------------------------------------------------
    # CONVERSION HELPERS
    # -------------------------------------------------------------------------

    def _fallback_to_entry(self, node: dict[str, Any]) -> MemoryEntry:
        return MemoryEntry(
            entry_id=node.get("entry_id", ""),
            tier=MemoryTier.GRAPH,
            content=node.get("content", ""),
            metadata={
                "entity_type": node.get("type", "Concept"),
                "name": node.get("name", ""),
                **(node.get("extra_metadata") or {}),
            },
            embedding=node.get("embedding"),
            timestamp=float(node.get("timestamp", 0.0)),
            importance=float(node.get("importance", 0.5)),
            access_count=int(node.get("access_count", 0)),
            last_accessed=float(node.get("last_accessed", node.get("timestamp", 0.0))),
            expires_at=node.get("expires_at"),
            source=node.get("source", "user"),
            tags=list(node.get("tags", [])),
            user_id=normalize_user_id(node.get("user_id", "default")),
            provenance=node.get("provenance", "user_input"),
            created_by_agent=node.get("created_by_agent"),
            content_hash=node.get("content_hash", ""),
        )

    def _neo4j_to_entry(self, node) -> MemoryEntry:
        props = dict(node)
        return MemoryEntry(
            entry_id=props.get("entry_id", ""),
            tier=MemoryTier.GRAPH,
            content=props.get("content", ""),
            metadata={"entity_type": props.get("type"), "name": props.get("name")},
            embedding=props.get("embedding"),
            timestamp=float(props.get("timestamp", 0.0)),
            importance=float(props.get("importance", 0.5)),
            expires_at=props.get("expires_at"),
            source=props.get("source", "user"),
            tags=list(props.get("tags") or []),
            user_id=normalize_user_id(props.get("user_id", "default")),
            provenance=props.get("provenance", "user_input"),
            created_by_agent=props.get("created_by_agent"),
            content_hash=props.get("content_hash", ""),
        )

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: MemoryEntry) -> bool:
        """Store graph entry (entity and optional relationships) scoped to user_id."""
        entry.tier = MemoryTier.GRAPH
        entry.user_id = normalize_user_id(getattr(entry, "user_id", "default"))
        if not entry.content_hash:
            entry.content_hash = compute_content_hash(entry.content)

        if entry.embedding is None and self._embedding_model:
            try:
                entry.embedding = self._embedding_model.encode(entry.content).tolist()
            except Exception as e:
                logger.warning(f"Failed to generate embedding: {e}")

        if self._driver:
            try:
                await self._store_neo4j(entry)
            except Exception as e:
                logger.warning(f"Neo4j store failed: {e}")

        self._store_fallback(entry)
        await self._save_fallback()
        return True

    async def _store_neo4j(self, entry: MemoryEntry) -> None:
        """Store entry in Neo4j scoped to user_id."""
        if not self._driver:
            return

        meta = entry.metadata or {}
        entity_type = meta.get("entity_type", "Concept")
        name = meta.get("name", entry.content[:100])

        async with self._driver.session(database=self.config.database) as session:
            query = """
            MERGE (e:Entity {name: $name, type: $type, user_id: $user_id})
            SET e.content = $content,
                e.entry_id = $entry_id,
                e.importance = $importance,
                e.timestamp = $timestamp,
                e.tags = $tags,
                e.embedding = $embedding,
                e.provenance = $provenance,
                e.created_by_agent = $created_by_agent,
                e.expires_at = $expires_at,
                e.content_hash = $content_hash
            RETURN e
            """
            await session.run(
                query,
                name=name,
                type=entity_type,
                user_id=entry.user_id,
                content=entry.content,
                entry_id=entry.entry_id,
                importance=entry.importance,
                timestamp=entry.timestamp,
                tags=entry.tags,
                embedding=entry.embedding,
                provenance=entry.provenance,
                created_by_agent=entry.created_by_agent,
                expires_at=entry.expires_at,
                content_hash=entry.content_hash,
            )

            for rel in meta.get("relationships", []):
                rel_query = """
                MATCH (a:Entity {name: $source, user_id: $user_id})
                MATCH (b:Entity {name: $target, user_id: $user_id})
                MERGE (a)-[r:RELATES {type: $rel_type, user_id: $user_id}]->(b)
                SET r.confidence = $confidence
                """
                await session.run(
                    rel_query,
                    source=name,
                    target=rel.get("target"),
                    user_id=entry.user_id,
                    rel_type=rel.get("type", "RELATED_TO"),
                    confidence=rel.get("confidence", 0.5),
                )

    def _store_fallback(self, entry: MemoryEntry) -> None:
        """Store node and relationships in fallback store scoped by user_id."""
        meta = entry.metadata or {}
        entity_type = meta.get("entity_type", "Concept")
        name = meta.get("name", entry.content[:100])
        uid = entry.user_id

        extra_meta = {
            k: v for k, v in meta.items()
            if k not in ("entity_type", "name", "relationships")
        }

        node_id = f"{uid}:{entity_type}:{name}"
        self._fallback_store["nodes"][node_id] = {
            "id": node_id,
            "user_id": uid,
            "name": name,
            "type": entity_type,
            "content": entry.content,
            "entry_id": entry.entry_id,
            "importance": entry.importance,
            "timestamp": entry.timestamp,
            "access_count": entry.access_count,
            "last_accessed": entry.last_accessed,
            "expires_at": entry.expires_at,
            "source": entry.source,
            "tags": list(entry.tags),
            "embedding": entry.embedding,
            "provenance": entry.provenance,
            "created_by_agent": entry.created_by_agent,
            "content_hash": entry.content_hash,
            "extra_metadata": extra_meta,
        }

        for rel in meta.get("relationships", []):
            self._upsert_fallback_relationship(
                source=name,
                target=rel.get("target"),
                rel_type=rel.get("type", "RELATED_TO"),
                confidence=rel.get("confidence", 0.5),
                metadata=rel.get("metadata"),
                user_id=uid,
            )

    def _upsert_fallback_relationship(
        self,
        source: str,
        target: str,
        rel_type: str,
        confidence: float,
        metadata: dict | None,
        user_id: str,
    ) -> None:
        uid = normalize_user_id(user_id)
        for existing in self._fallback_store["relationships"]:
            if (
                existing.get("user_id", "default") == uid
                and existing.get("source") == source
                and existing.get("target") == target
                and existing.get("type") == rel_type
            ):
                existing["confidence"] = confidence
                existing["metadata"] = metadata
                return

        self._fallback_store["relationships"].append({
            "user_id": uid,
            "source": source,
            "target": target,
            "type": rel_type,
            "confidence": confidence,
            "metadata": metadata,
        })

    async def get_by_id(
        self,
        entry_id: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Get entry by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        for node in self._fallback_store["nodes"].values():
            if node.get("entry_id") == entry_id:
                entry = self._fallback_to_entry(node)
                if entry.user_id != uid:
                    return None
                if entry.is_expired():
                    await self.delete(entry_id, user_id=uid)
                    return None
                return entry

        if self._driver:
            try:
                async with self._driver.session(database=self.config.database) as session:
                    result = await session.run(
                        "MATCH (e:Entity {entry_id: $id, user_id: $user_id}) RETURN e",
                        id=entry_id,
                        user_id=uid,
                    )
                    record = await result.single()
                    if record:
                        entry = self._neo4j_to_entry(record["e"])
                        if entry.user_id == uid and not entry.is_expired():
                            return entry
            except Exception:
                pass

        return None

    async def find_by_content_hash(
        self,
        content_hash: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Find a non-expired graph entry by content_hash within user_id."""
        uid = normalize_user_id(user_id)
        for node in self._fallback_store["nodes"].values():
            entry = self._fallback_to_entry(node)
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
        """Search graph entities strictly scoped to user_id."""
        uid = normalize_user_id(user_id)

        if self._driver and self._embedding_model:
            try:
                return await self._search_neo4j(query, limit, min_importance, user_id=uid)
            except Exception as e:
                logger.warning(f"Neo4j search failed: {e}")

        return await self._search_fallback(query, limit, min_importance, tags, user_id=uid)

    async def _search_neo4j(
        self,
        query: str,
        limit: int,
        min_importance: float,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Search using Neo4j vector index scoped to user_id."""
        if not self._embedding_model:
            return []

        uid = normalize_user_id(user_id)
        query_embedding = self._embedding_model.encode(query).tolist()

        async with self._driver.session(database=self.config.database) as session:
            cypher = """
            CALL db.index.vector.queryNodes('entity_embeddings', $limit, $embedding)
            YIELD node, score
            WHERE node.user_id = $user_id AND node.importance >= $min_importance
            RETURN node, score
            ORDER BY score DESC
            LIMIT $limit
            """
            result = await session.run(
                cypher,
                limit=limit,
                embedding=query_embedding,
                user_id=uid,
                min_importance=min_importance,
            )

            entries: list[MemoryEntry] = []
            async for record in result:
                entry = self._neo4j_to_entry(record["node"])
                if entry.user_id == uid and not entry.is_expired():
                    entries.append(entry)
            return entries

    async def _search_fallback(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Search fallback store using embeddings or keyword fallback."""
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
        for node in self._fallback_store["nodes"].values():
            entry = self._fallback_to_entry(node)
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
                searchable = f"{node.get('name', '')} {entry.content} {' '.join(entry.tags)}".lower()
                if not query_lower:
                    score = 0.5
                elif query_lower in searchable:
                    score = 1.0
                elif query_tokens:
                    hits = sum(1 for tok in query_tokens if tok in searchable)
                    if hits > 0:
                        score = hits / len(query_tokens)

            if score > 0.0:
                scored.append((score, entry))

        scored.sort(key=lambda x: (x[0], x[1].importance, x[1].timestamp), reverse=True)
        return [e[1] for e in scored[:limit]]

    async def add_relationship(
        self,
        source: str,
        target: str,
        rel_type: str,
        confidence: float = 0.5,
        metadata: dict | None = None,
        user_id: str = "default",
    ) -> bool:
        """Add relationship between entities scoped to user_id."""
        uid = normalize_user_id(user_id)
        if self._driver:
            try:
                async with self._driver.session(database=self.config.database) as session:
                    await session.run(
                        """
                        MATCH (a:Entity {name: $source, user_id: $user_id})
                        MATCH (b:Entity {name: $target, user_id: $user_id})
                        MERGE (a)-[r:RELATES {type: $rel_type, user_id: $user_id}]->(b)
                        SET r.confidence = $confidence, r.metadata = $metadata
                        """,
                        source=source,
                        target=target,
                        user_id=uid,
                        rel_type=rel_type,
                        confidence=confidence,
                        metadata=json.dumps(metadata or {}),
                    )
            except Exception as e:
                logger.warning(f"Neo4j relationship failed: {e}")

        self._upsert_fallback_relationship(
            source=source,
            target=target,
            rel_type=rel_type,
            confidence=confidence,
            metadata=metadata,
            user_id=uid,
        )
        await self._save_fallback()
        return True

    async def get_neighbors(
        self,
        entity_name: str,
        depth: int = 1,
        rel_types: list[str] | None = None,
        user_id: str = "default",
    ) -> list[dict]:
        """Get neighboring entities strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        if self._driver:
            try:
                rel_filter = "AND r.type IN $rel_types" if rel_types else ""
                cypher = f"""
                MATCH (e:Entity {{name: $name, user_id: $user_id}})-[r:RELATES]->(neighbor)
                WHERE neighbor.user_id = $user_id {rel_filter}
                RETURN neighbor, r
                LIMIT 50
                """
                async with self._driver.session(database=self.config.database) as session:
                    result = await session.run(
                        cypher,
                        name=entity_name,
                        user_id=uid,
                        rel_types=rel_types or [],
                    )
                    neighbors = []
                    async for record in result:
                        neighbors.append({
                            "entity": self._neo4j_to_entry(record["neighbor"]).to_dict(),
                            "relationship": dict(record["r"]),
                        })
                    return neighbors
            except Exception as e:
                logger.warning(f"Neo4j neighbors failed: {e}")

        # Fallback: match outgoing or undirected relationships for uid
        nodes_by_name: dict[str, dict[str, Any]] = {}
        for node in self._fallback_store["nodes"].values():
            if normalize_user_id(node.get("user_id", "default")) == uid:
                nodes_by_name[node.get("name", "")] = node

        neighbors: list[dict[str, Any]] = []
        for rel in self._fallback_store["relationships"]:
            if normalize_user_id(rel.get("user_id", "default")) != uid:
                continue
            if rel_types and rel.get("type") not in rel_types:
                continue
            target_name: str | None = None
            if rel.get("source") == entity_name:
                target_name = rel.get("target")
            elif rel.get("target") == entity_name:
                target_name = rel.get("source")
            if target_name and target_name in nodes_by_name:
                neighbors.append({
                    "entity": self._fallback_to_entry(nodes_by_name[target_name]).to_dict(),
                    "relationship": rel,
                })
        return neighbors[:50]

    async def update(
        self,
        entry_id: str,
        updates: dict,
        user_id: str = "default",
    ) -> bool:
        """Update graph entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        safe_updates = {k: v for k, v in updates.items() if k != "user_id"}
        for node in self._fallback_store["nodes"].values():
            if node.get("entry_id") == entry_id:
                if normalize_user_id(node.get("user_id", "default")) != uid:
                    return False
                node.update(safe_updates)
                if "content" in safe_updates and isinstance(safe_updates["content"], str):
                    node["content_hash"] = compute_content_hash(safe_updates["content"])
                node["last_accessed"] = time.time()
                await self._save_fallback()
                return True
        return False

    async def delete(self, entry_id: str, user_id: str = "default") -> bool:
        """Delete entity and its relationships strictly owned by user_id."""
        uid = normalize_user_id(user_id)

        for node_id, node in list(self._fallback_store["nodes"].items()):
            if node.get("entry_id") == entry_id:
                if normalize_user_id(node.get("user_id", "default")) != uid:
                    return False
                node_name = node["name"]
                self._fallback_store["relationships"] = [
                    r for r in self._fallback_store["relationships"]
                    if not (
                        normalize_user_id(r.get("user_id", "default")) == uid
                        and (r["source"] == node_name or r["target"] == node_name)
                    )
                ]
                del self._fallback_store["nodes"][node_id]
                await self._save_fallback()

                if self._driver:
                    try:
                        async with self._driver.session(database=self.config.database) as session:
                            await session.run(
                                "MATCH (e:Entity {entry_id: $id, user_id: $user_id}) DETACH DELETE e",
                                id=entry_id,
                                user_id=uid,
                            )
                    except Exception:
                        pass
                return True
        return False

    async def delete_user_memories(self, user_id: str) -> int:
        """Delete all graph nodes and relationships owned by user_id."""
        uid = normalize_user_id(user_id)
        to_delete = [
            nid for nid, node in self._fallback_store["nodes"].items()
            if normalize_user_id(node.get("user_id", "default")) == uid
        ]
        for nid in to_delete:
            del self._fallback_store["nodes"][nid]

        self._fallback_store["relationships"] = [
            r for r in self._fallback_store["relationships"]
            if normalize_user_id(r.get("user_id", "default")) != uid
        ]

        if to_delete:
            await self._save_fallback()

        if self._driver:
            try:
                async with self._driver.session(database=self.config.database) as session:
                    await session.run(
                        "MATCH (e:Entity {user_id: $user_id}) DETACH DELETE e",
                        user_id=uid,
                    )
            except Exception:
                pass

        return len(to_delete)

    async def purge_expired(self, now: float | None = None) -> int:
        """Remove all expired graph nodes."""
        current = time.time() if now is None else now
        expired_ids = [
            nid for nid, node in self._fallback_store["nodes"].items()
            if self._fallback_to_entry(node).is_expired(current)
        ]
        for nid in expired_ids:
            node = self._fallback_store["nodes"].pop(nid)
            uid = normalize_user_id(node.get("user_id", "default"))
            node_name = node.get("name")
            self._fallback_store["relationships"] = [
                r for r in self._fallback_store["relationships"]
                if not (
                    normalize_user_id(r.get("user_id", "default")) == uid
                    and (r["source"] == node_name or r["target"] == node_name)
                )
            ]
        if expired_ids:
            await self._save_fallback()
        return len(expired_ids)

    async def get_all_entries(self, user_id: str | None = None) -> list[MemoryEntry]:
        """Return all non-expired graph nodes (optionally filtered by user_id)."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        entries: list[MemoryEntry] = []
        for node in self._fallback_store["nodes"].values():
            entry = self._fallback_to_entry(node)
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
        """Get recent non-expired entities for user_id."""
        uid = normalize_user_id(user_id)
        entries = await self.get_all_entries(user_id=uid)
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
        candidates = [
            e for e in await self.get_all_entries(user_id=uid)
            if e.importance >= min_importance
        ]
        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        return {
            "entry_count": len(self._fallback_store["nodes"]),
            "nodes": len(self._fallback_store["nodes"]),
            "relationships": len(self._fallback_store["relationships"]),
            "neo4j_available": self._driver is not None,
            "embedding_model": self.config.embedding_model if self._embedding_model else None,
        }

    async def health_check(self) -> dict:
        health = {
            "healthy": self._initialized,
            "neo4j": self._driver is not None,
            "nodes": len(self._fallback_store["nodes"]),
            "relationships": len(self._fallback_store["relationships"]),
        }

        if self._driver:
            try:
                async with self._driver.session(database=self.config.database) as session:
                    await session.run("RETURN 1")
                health["neo4j_connected"] = True
            except Exception:
                health["neo4j_connected"] = False

        return health


_global_graph: GraphMemory | None = None


def get_graph_memory(config: dict | None = None) -> GraphMemory:
    global _global_graph
    if _global_graph is None:
        _global_graph = GraphMemory(config)
    return _global_graph


__all__ = [
    "GraphMemory",
    "GraphConfig",
    "get_graph_memory",
]
