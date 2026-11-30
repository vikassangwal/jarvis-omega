"""
JARVIS OMEGA - Graph Memory
============================
Relationships and knowledge graph (Neo4j + GraphRAG).
Entity-relationship storage and traversal.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any, Optional

from memory.memory_manager import MemoryEntry, MemoryTier

logger = logging.getLogger("jarvis.memory.graph")


class GraphMemory:
    """
    Graph memory for relationships and knowledge graphs.
    - Neo4j-backed graph storage
    - Entity extraction and relationship building
    - GraphRAG for complex queries
    """

    def __init__(self, config: dict):
        self.config = config
        self.neo4j_uri = config.get("neo4j_uri", "bolt://localhost:7687")
        self.neo4j_user = config.get("neo4j_user", "neo4j")
        self.neo4j_password = config.get("neo4j_password", "password")
        self.max_entries = config.get("max_entries", 100000)

        self._driver = None
        self._initialized = False

    async def initialize(self) -> bool:
        try:
            from neo4j import AsyncGraphDatabase

            self._driver = AsyncGraphDatabase.driver(
                self.neo4j_uri,
                auth=(self.neo4j_user, self.neo4j_password),
            )

            # Verify connection
            async with self._driver.session() as session:
                await session.run("RETURN 1")

            # Create constraints and indexes
            await self._setup_schema()

            self._initialized = True
            logger.info(f"GraphMemory initialized with Neo4j at {self.neo4j_uri}")
            return True

        except Exception as e:
            logger.warning(f"Neo4j not available, using fallback: {e}")
            self._nodes = {}
            self._edges = {}
            self._initialized = True
            return True

    async def _setup_schema(self) -> None:
        """Create constraints and indexes in Neo4j."""
        constraints = [
            "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE",
            "CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)",
            "CREATE INDEX entity_type IF NOT EXISTS FOR (e:Entity) ON (e.type)",
        ]

        async with self._driver.session() as session:
            for constraint in constraints:
                try:
                    await session.run(constraint)
                except Exception as e:
                    logger.debug(f"Schema setup (may already exist): {e}")

    async def store(self, entry: MemoryEntry) -> None:
        entry.tier = MemoryTier.GRAPH

        if self._driver:
            try:
                async with self._driver.session() as session:
                    # Extract entities from content
                    entities = await self._extract_entities(entry.content)

                    for entity in entities:
                        # Create/merge entity
                        await session.run(
                            """
                            MERGE (e:Entity {id: $id})
                            SET e.name = $name, e.type = $type, e.content = $content,
                                e.importance = $importance, e.timestamp = $timestamp,
                                e.tags = $tags, e.source = $source
                            """,
                            id=entity["id"],
                            name=entity["name"],
                            type=entity["type"],
                            content=entry.content,
                            importance=entry.importance,
                            timestamp=entry.timestamp,
                            tags=entry.tags,
                            source=entry.source,
                        )

                    # Create relationships between entities in same entry
                    for i, e1 in enumerate(entities):
                        for e2 in entities[i+1:]:
                            await session.run(
                                """
                                MATCH (a:Entity {id: $id1}), (b:Entity {id: $id2})
                                MERGE (a)-[r:RELATED_TO]->(b)
                                SET r.weight = COALESCE(r.weight, 0) + 1,
                                    r.context = $context
                                """,
                                id1=e1["id"],
                                id2=e2["id"],
                                context=entry.content[:500],
                            )

            except Exception as e:
                logger.error(f"Neo4j store failed: {e}")
        else:
            # Fallback: simple in-memory graph
            if not hasattr(self, '_nodes'):
                self._nodes = {}
                self._edges = {}
            self._nodes[entry.entry_id] = entry.to_dict()

    async def _extract_entities(self, text: str) -> list[dict]:
        """Extract entities from text (simplified)."""
        # In production, would use NER (spaCy, etc.)
        # For now, simple keyword extraction
        import re
        words = re.findall(r'\b[A-Z][a-z]+\b', text)
        entities = []
        for word in set(words):
            if len(word) > 2:
                entities.append({
                    "id": f"entity_{uuid.uuid4().hex[:8]}",
                    "name": word,
                    "type": "CONCEPT",
                })
        return entities[:10]  # Limit

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[MemoryEntry]:
        if self._driver:
            try:
                async with self._driver.session() as session:
                    # Search for entities matching query
                    result = await session.run(
                        """
                        MATCH (e:Entity)
                        WHERE e.name CONTAINS $query OR e.content CONTAINS $query
                        AND e.importance >= $min_importance
                        RETURN e
                        ORDER BY e.importance DESC
                        LIMIT $limit
                        """,
                        query=query,
                        min_importance=min_importance,
                        limit=limit,
                    )

                    entries = []
                    async for record in result:
                        node = record["e"]
                        entry = MemoryEntry(
                            entry_id=node["id"],
                            tier=MemoryTier.GRAPH,
                            content=node["content"],
                            metadata={
                                "name": node["name"],
                                "type": node["type"],
                            },
                            importance=node["importance"],
                            timestamp=node["timestamp"],
                            tags=node["tags"] if node["tags"] else [],
                            source=node["source"],
                        )
                        entries.append(entry)
                    return entries

            except Exception as e:
                logger.error(f"Neo4j search failed: {e}")

        # Fallback
        if hasattr(self, '_nodes'):
            query_lower = query.lower()
            results = []
            for node_data in self._nodes.values():
                if query_lower in node_data.get("content", "").lower():
                    entry = MemoryEntry.from_dict(node_data)
                    entry.tier = MemoryTier.GRAPH
                    results.append(entry)
            results.sort(key=lambda e: e.importance, reverse=True)
            return results[:limit]

        return []

    async def get_by_id(self, entry_id: str) -> MemoryEntry | None:
        if self._driver:
            try:
                async with self._driver.session() as session:
                    result = await session.run(
                        "MATCH (e:Entity {id: $id}) RETURN e",
                        id=entry_id,
                    )
                    record = await result.single()
                    if record:
                        node = record["e"]
                        return MemoryEntry(
                            entry_id=node["id"],
                            tier=MemoryTier.GRAPH,
                            content=node["content"],
                            metadata={"name": node["name"], "type": node["type"]},
                            importance=node["importance"],
                            timestamp=node["timestamp"],
                        )
            except Exception as e:
                logger.error(f"Neo4j get failed: {e}")

        if hasattr(self, '_nodes'):
            node_data = self._nodes.get(entry_id)
            if node_data:
                return MemoryEntry.from_dict(node_data)

        return None

    async def get_related(self, entry_id: str, depth: int = 1, limit: int = 20) -> list[MemoryEntry]:
        """Get related entities in graph."""
        if not self._driver:
            return []

        try:
            async with self._driver.session() as session:
                result = await session.run(
                    f"""
                    MATCH (e:Entity {{id: $id}})-[:RELATED_TO*1..{depth}]-(related:Entity)
                    RETURN DISTINCT related
                    ORDER BY related.importance DESC
                    LIMIT $limit
                    """,
                    id=entry_id,
                    limit=limit,
                )

                entries = []
                async for record in result:
                    node = record["related"]
                    entry = MemoryEntry(
                        entry_id=node["id"],
                        tier=MemoryTier.GRAPH,
                        content=node["content"],
                        metadata={"name": node["name"], "type": node["type"]},
                        importance=node["importance"],
                        timestamp=node["timestamp"],
                    )
                    entries.append(entry)
                return entries

        except Exception as e:
            logger.error(f"Neo4j get_related failed: {e}")

        return []

    async def update(self, entry_id: str, updates: dict) -> bool:
        if self._driver:
            try:
                set_clauses = []
                params = {"id": entry_id}
                for key, value in updates.items():
                    if key in ["name", "type", "content", "importance", "tags", "source"]:
                        set_clauses.append(f"e.{key} = ${key}")
                        params[key] = value

                if set_clauses:
                    async with self._driver.session() as session:
                        await session.run(
                            f"MATCH (e:Entity {{id: $id}}) SET {', '.join(set_clauses)}",
                            **params,
                        )
                    return True
            except Exception as e:
                logger.error(f"Neo4j update failed: {e}")

        return False

    async def delete(self, entry_id: str) -> bool:
        if self._driver:
            try:
                async with self._driver.session() as session:
                    await session.run(
                        "MATCH (e:Entity {id: $id}) DETACH DELETE e",
                        id=entry_id,
                    )
                return True
            except Exception as e:
                logger.error(f"Neo4j delete failed: {e}")

        if hasattr(self, '_nodes'):
            if entry_id in self._nodes:
                del self._nodes[entry_id]
                return True
        return False

    async def get_recent(self, limit: int = 10) -> list[MemoryEntry]:
        if self._driver:
            try:
                async with self._driver.session() as session:
                    result = await session.run(
                        "MATCH (e:Entity) RETURN e ORDER BY e.timestamp DESC LIMIT $limit",
                        limit=limit,
                    )
                    entries = []
                    async for record in result:
                        node = record["e"]
                        entries.append(MemoryEntry(
                            entry_id=node["id"],
                            tier=MemoryTier.GRAPH,
                            content=node["content"],
                            metadata={"name": node["name"], "type": node["type"]},
                            importance=node["importance"],
                            timestamp=node["timestamp"],
                        ))
                    return entries
            except Exception as e:
                logger.error(f"Neo4j get_recent failed: {e}")
        return []

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[MemoryEntry]:
        return []

    async def get_stats(self) -> dict:
        if self._driver:
            try:
                async with self._driver.session() as session:
                    result = await session.run("MATCH (e:Entity) RETURN count(e) as count")
                    record = await result.single()
                    return {
                        "entry_count": record["count"],
                        "max_entries": self.max_entries,
                        "neo4j": self.neo4j_uri,
                    }
            except Exception:
                pass
        return {"entry_count": len(getattr(self, '_nodes', {})), "fallback": True}

    async def health_check(self) -> dict:
        healthy = self._initialized and self._driver is not None
        return {"healthy": healthy, "neo4j": self._driver is not None}

    async def shutdown(self) -> None:
        if self._driver:
            await self._driver.close()


__all__ = ["GraphMemory"]