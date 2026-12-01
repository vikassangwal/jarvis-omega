"""
JARVIS OMEGA - Graph Memory
============================
Relationship knowledge graph using Neo4j + GraphRAG.
Stores entities, relationships, and enables graph-based reasoning.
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
    Graph memory for relationship knowledge using Neo4j + GraphRAG.
    Stores entities, relationships, and enables graph-based reasoning.
    """

    def __init__(self, config: dict | None = None):
        self.config = GraphConfig(**(config or {}))
        self._driver = None
        self._embedding_model = None
        self._fallback_store = {
            "nodes": {},
            "relationships": [],
        }
        self._fallback_path = Path(self.config.fallback_path)
        self._fallback_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialized = False

    async def initialize(self) -> bool:
        """Initialize Neo4j connection and GraphRAG."""
        try:
            # Try Neo4j
            await self._init_neo4j()

            # Initialize embedding model
            await self._init_embeddings()

            # Load fallback if needed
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

            # Verify connection
            async with self._driver.session(database=self.config.database) as session:
                await session.run("RETURN 1")

            # Create indexes
            await self._create_indexes()

            logger.info("Neo4j connection established")

        except ImportError:
            logger.warning("neo4j driver not installed, using fallback")
        except Exception as e:
            logger.warning(f"Neo4j init failed: {e}")

    async def _create_indexes(self) -> None:
        """Create Neo4j indexes for performance."""
        if not self._driver:
            return

        indexes = [
            "CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)",
            "CREATE INDEX entity_type IF NOT EXISTS FOR (e:Entity) ON (e.type)",
            "CREATE INDEX relationship_type IF NOT EXISTS FOR ()-[r:RELATES]->() ON (r.type)",
        ]

        async with self._driver.session(database=self.config.database) as session:
            for index in indexes:
                try:
                    await session.run(index)
                except Exception:
                    pass  # Index may already exist

    async def _init_embeddings(self) -> None:
        """Initialize embedding model."""
        try:
            from sentence_transformers import SentenceTransformer
            self._embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
            logger.info("Graph embedding model loaded")
        except ImportError:
            logger.warning("sentence-transformers not installed")
        except Exception as e:
            logger.warning(f"Embedding model init failed: {e}")

    async def _load_fallback(self) -> None:
        """Load fallback store."""
        if self._fallback_path.exists():
            try:
                with open(self._fallback_path) as f:
                    self._fallback_store = json.load(f)
            except Exception:
                pass

    async def _save_fallback(self) -> None:
        """Save fallback store."""
        try:
            with open(self._fallback_path, "w") as f:
                json.dump(self._fallback_store, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save graph fallback: {e}")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: Any) -> bool:
        """Store graph entry (entity or relationship)."""
        entry_id = entry.entry_id

        # Generate embedding if not provided
        if entry.embedding is None and self._embedding_model:
            try:
                entry.embedding = self._embedding_model.encode(entry.content).tolist()
            except Exception as e:
                logger.warning(f"Failed to generate embedding: {e}")

        # Store in Neo4j
        if self._driver:
            try:
                await self._store_neo4j(entry)
            except Exception as e:
                logger.warning(f"Neo4j store failed: {e}")

        # Always store in fallback
        self._store_fallback(entry)
        await self._save_fallback()

        return True

    async def _store_neo4j(self, entry: Any) -> None:
        """Store entry in Neo4j."""
        if not self._driver:
            return

        meta = entry.metadata
        entity_type = meta.get("entity_type", "Concept")
        name = meta.get("name", entry.content[:100])

        async with self._driver.session(database=self.config.database) as session:
            # Create or merge entity
            query = """
            MERGE (e:Entity {name: $name, type: $type})
            SET e.content = $content,
                e.entry_id = $entry_id,
                e.importance = $importance,
                e.timestamp = $timestamp,
                e.tags = $tags,
                e.embedding = $embedding
            RETURN e
            """
            await session.run(
                query,
                name=name,
                type=entity_type,
                content=entry.content,
                entry_id=entry.entry_id,
                importance=entry.importance,
                timestamp=entry.timestamp,
                tags=entry.tags,
                embedding=entry.embedding,
            )

            # Create relationships from metadata
            relationships = meta.get("relationships", [])
            for rel in relationships:
                rel_query = """
                MATCH (a:Entity {name: $source})
                MATCH (b:Entity {name: $target})
                MERGE (a)-[r:RELATES {type: $rel_type}]->(b)
                SET r.confidence = $confidence
                """
                await session.run(
                    rel_query,
                    source=name,
                    target=rel.get("target"),
                    rel_type=rel.get("type", "RELATED_TO"),
                    confidence=rel.get("confidence", 0.5),
                )

    def _store_fallback(self, entry: Any) -> None:
        """Store in fallback."""
        meta = entry.metadata
        entity_type = meta.get("entity_type", "Concept")
        name = meta.get("name", entry.content[:100])

        node_id = f"{entity_type}:{name}"
        self._fallback_store["nodes"][node_id] = {
            "id": node_id,
            "name": name,
            "type": entity_type,
            "content": entry.content,
            "entry_id": entry.entry_id,
            "importance": entry.importance,
            "timestamp": entry.timestamp,
            "tags": entry.tags,
            "embedding": entry.embedding,
        }

        # Store relationships
        for rel in meta.get("relationships", []):
            self._fallback_store["relationships"].append({
                "source": name,
                "target": rel.get("target"),
                "type": rel.get("type", "RELATED_TO"),
                "confidence": rel.get("confidence", 0.5),
            })

    async def get_by_id(self, entry_id: str) -> Any | None:
        """Get entry by ID."""
        # Search fallback
        for node_id, node in self._fallback_store["nodes"].items():
            if node.get("entry_id") == entry_id:
                return self._fallback_to_entry(node)

        # Neo4j lookup
        if self._driver:
            try:
                async with self._driver.session(database=self.config.database) as session:
                    result = await session.run(
                        "MATCH (e:Entity {entry_id: $id}) RETURN e",
                        id=entry_id,
                    )
                    record = await result.single()
                    if record:
                        return self._neo4j_to_entry(record["e"])
            except Exception:
                pass

        return None

    def _fallback_to_entry(self, node: dict) -> Any:
        from memory.memory_manager import MemoryEntry
        return MemoryEntry(
            entry_id=node.get("entry_id", ""),
            content=node.get("content", ""),
            metadata={
                "entity_type": node.get("type"),
                "name": node.get("name"),
            },
            embedding=node.get("embedding"),
            timestamp=node.get("timestamp", 0),
            importance=node.get("importance", 0.5),
            tags=node.get("tags", []),
        )

    def _neo4j_to_entry(self, node) -> Any:
        from memory.memory_manager import MemoryEntry
        props = dict(node)
        return MemoryEntry(
            entry_id=props.get("entry_id", ""),
            content=props.get("content", ""),
            metadata={"entity_type": props.get("type"), "name": props.get("name")},
            embedding=props.get("embedding"),
            timestamp=props.get("timestamp", 0),
            importance=props.get("importance", 0.5),
            tags=props.get("tags", []),
        )

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[Any]:
        """Search graph entities."""
        from memory.memory_manager import MemoryEntry

        # Neo4j vector search
        if self._driver and self._embedding_model:
            try:
                return await self._search_neo4j(query, limit, min_importance)
            except Exception as e:
                logger.warning(f"Neo4j search failed: {e}")

        # Fallback
        return await self._search_fallback(query, limit, min_importance, tags)

    async def _search_neo4j(
        self,
        query: str,
        limit: int,
        min_importance: float,
    ) -> list[Any]:
        """Search using Neo4j vector index."""
        if not self._embedding_model:
            return []

        query_embedding = self._embedding_model.encode(query).tolist()

        async with self._driver.session(database=self.config.database) as session:
            # Vector similarity search
            cypher = """
            CALL db.index.vector.queryNodes('entity_embeddings', $limit, $embedding)
            YIELD node, score
            WHERE node.importance >= $min_importance
            RETURN node, score
            ORDER BY score DESC
            LIMIT $limit
            """
            result = await session.run(
                cypher,
                limit=limit,
                embedding=query_embedding,
                min_importance=min_importance,
            )

            entries = []
            async for record in result:
                entries.append(self._neo4j_to_entry(record["node"]))

            return entries

    async def _search_fallback(
        self,
        query: str,
        limit: int,
        min_importance: float,
        tags: list[str] | None,
    ) -> list[Any]:
        """Search fallback store."""
        from memory.memory_manager import MemoryEntry
        import numpy as np

        if not self._embedding_model:
            return []

        query_embedding = self._embedding_model.encode(query)

        results = []
        for node_id, node in self._fallback_store["nodes"].items():
            if node.get("importance", 0) < min_importance:
                continue

            if tags and not any(tag in node.get("tags", []) for tag in tags):
                continue

            entry_embedding = node.get("embedding")
            if entry_embedding:
                sim = np.dot(query_embedding, entry_embedding) / (
                    np.linalg.norm(query_embedding) * np.linalg.norm(entry_embedding)
                )
                if sim > 0.3:
                    entry = MemoryEntry(
                        entry_id=node.get("entry_id", ""),
                        content=node.get("content", ""),
                        metadata={"entity_type": node.get("type"), "name": node.get("name")},
                        embedding=node.get("embedding"),
                        timestamp=node.get("timestamp", 0),
                        importance=node.get("importance", 0.5),
                        tags=node.get("tags", []),
                    )
                    results.append((sim, entry))

        results.sort(key=lambda x: x[0], reverse=True)
        return [e[1] for e in results[:limit]]

    async def add_relationship(
        self,
        source: str,
        target: str,
        rel_type: str,
        confidence: float = 0.5,
        metadata: dict | None = None,
    ) -> bool:
        """Add relationship between entities."""
        # Neo4j
        if self._driver:
            try:
                async with self._driver.session(database=self.config.database) as session:
                    await session.run(
                        """
                        MATCH (a:Entity {name: $source})
                        MATCH (b:Entity {name: $target})
                        MERGE (a)-[r:RELATES {type: $rel_type}]->(b)
                        SET r.confidence = $confidence, r.metadata = $metadata
                        """,
                        source=source,
                        target=target,
                        rel_type=rel_type,
                        confidence=confidence,
                        metadata=json.dumps(metadata or {}),
                    )
            except Exception as e:
                logger.warning(f"Neo4j relationship failed: {e}")

        # Fallback
        self._fallback_store["relationships"].append({
            "source": source,
            "target": target,
            "type": rel_type,
            "confidence": confidence,
            "metadata": metadata,
        })
        await self._save_fallback()

        return True

    async def get_neighbors(
        self,
        entity_name: str,
        depth: int = 1,
        rel_types: list[str] | None = None,
    ) -> list[dict]:
        """Get neighboring entities."""
        if self._driver:
            try:
                rel_filter = ""
                if rel_types:
                    rel_filter = f"AND r.type IN {rel_types}"

                cypher = f"""
                MATCH (e:Entity {{name: $name}})-[r:RELATES]->(neighbor)
                WHERE 1=1 {rel_filter}
                RETURN neighbor, r
                LIMIT 50
                """
                async with self._driver.session(database=self.config.database) as session:
                    result = await session.run(cypher, name=entity_name)
                    neighbors = []
                    async for record in result:
                        neighbors.append({
                            "entity": self._neo4j_to_entry(record["neighbor"]).__dict__,
                            "relationship": dict(record["r"]),
                        })
                    return neighbors
            except Exception as e:
                logger.warning(f"Neo4j neighbors failed: {e}")

        # Fallback
        neighbors = []
        for rel in self._fallback_store["relationships"]:
            if rel["source"] == entity_name:
                target = self._fallback_store["nodes"].get(f"Entity:{rel['target']}")
                if target:
                    neighbors.append({
                        "entity": self._fallback_to_entry(target).__dict__,
                        "relationship": rel,
                    })
        return neighbors[:50]

    async def update(self, entry_id: str, updates: dict) -> bool:
        """Update graph entry."""
        # Fallback
        for node_id, node in self._fallback_store["nodes"].items():
            if node.get("entry_id") == entry_id:
                node.update(updates)
                await self._save_fallback()
                return True
        return False

    async def delete(self, entry_id: str) -> bool:
        """Delete entity and its relationships."""
        # Neo4j
        if self._driver:
            try:
                async with self._driver.session(database=self.config.database) as session:
                    await session.run(
                        "MATCH (e:Entity {entry_id: $id}) DETACH DELETE e",
                        id=entry_id,
                    )
                    return True
            except Exception:
                pass

        # Fallback
        for node_id, node in list(self._fallback_store["nodes"].items()):
            if node.get("entry_id") == entry_id:
                # Remove relationships
                self._fallback_store["relationships"] = [
                    r for r in self._fallback_store["relationships"]
                    if r["source"] != node["name"] and r["target"] != node["name"]
                ]
                del self._fallback_store["nodes"][node_id]
                await self._save_fallback()
                return True
        return False

    async def get_recent(self, limit: int = 10) -> list[Any]:
        """Get recent entities."""
        nodes = list(self._fallback_store["nodes"].values())
        nodes.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        return [self._fallback_to_entry(n) for n in nodes[:limit]]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[Any]:
        """Get candidates for promotion."""
        candidates = []
        for node in self._fallback_store["nodes"].values():
            if node.get("importance", 0) >= min_importance:
                candidates.append(self._fallback_to_entry(node))
        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        return {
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