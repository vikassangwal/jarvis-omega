"""
JARVIS OMEGA - Memory Manager
==============================
Unified 7-tier memory management system with strict per-user isolation,
content-hash deduplication, TTL/retention enforcement, importance-based
promotion, real entity/keyword graph relation extraction, and export/wipe.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

logger = logging.getLogger("jarvis.memory.manager")


# =============================================================================
# STOPWORDS & ENTITY EXTRACTION HELPERS
# =============================================================================

_STOPWORDS: frozenset[str] = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "done", "for", "from", "had", "has",
    "have", "he", "her", "here", "him", "his", "how", "i", "if", "in", "into",
    "is", "it", "its", "just", "me", "more", "most", "my", "no", "not", "now",
    "of", "on", "only", "or", "other", "our", "out", "over", "she", "should",
    "so", "some", "such", "than", "that", "the", "their", "them", "then",
    "there", "these", "they", "this", "those", "through", "to", "too", "under",
    "up", "use", "used", "using", "very", "was", "we", "were", "what", "when",
    "where", "which", "who", "will", "with", "would", "you", "your",
})


def compute_content_hash(content: str) -> str:
    """Compute a deterministic SHA-256 hash for memory content deduplication."""
    normalized = (content or "").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def normalize_user_id(user_id: str | None) -> str:
    """Normalize and enforce a non-empty user_id scope."""
    if user_id is None:
        return "default"
    cleaned = str(user_id).strip()
    return cleaned if cleaned else "default"


def extract_entities_and_keywords(
    content: str,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> list[tuple[str, str]]:
    """
    Extract (entity_name, entity_type) pairs from memory content, tags, and metadata.
    Uses lightweight deterministic NER/keyword extraction suitable for offline 8 GB hosts.
    """
    found: dict[str, str] = {}

    # 1. Explicit entities in metadata
    if metadata:
        raw_entities = metadata.get("entities")
        if isinstance(raw_entities, list):
            for ent in raw_entities:
                if isinstance(ent, dict) and ent.get("name"):
                    name = str(ent["name"]).strip()
                    etype = str(ent.get("type", "Entity")).strip() or "Entity"
                    if name:
                        found[name] = etype
                elif isinstance(ent, str) and ent.strip():
                    found[ent.strip()] = "Entity"

        for key in ("project", "topic", "subject", "tool", "language", "person"):
            val = metadata.get(key)
            if isinstance(val, str) and val.strip():
                found.setdefault(val.strip(), key.capitalize())

    # 2. Tags as Topic entities
    for tag in tags or []:
        t = str(tag).strip()
        if t and len(t) >= 2:
            found.setdefault(t, "Topic")

    if not content:
        return [(name, etype) for name, etype in found.items()]

    # 3. Capitalized multi-word phrases & proper nouns (e.g., "Project Alpha", "FastAPI")
    for match in re.finditer(r"\b([A-Z][a-zA-Z0-9_+-]*(?:\s+[A-Z][a-zA-Z0-9_+-]*){0,2})\b", content):
        phrase = match.group(1).strip()
        if len(phrase) < 2 or phrase.lower() in _STOPWORDS:
            continue
        found.setdefault(phrase, "Concept" if " " in phrase else "Entity")

    # 4. Technical identifiers (snake_case, CamelCase, acronyms)
    for match in re.finditer(r"\b([a-zA-Z][a-zA-Z0-9]*_[a-zA-Z0-9_]+|[A-Z]{2,}[a-zA-Z0-9]*)\b", content):
        ident = match.group(1).strip()
        if len(ident) >= 2 and ident.lower() not in _STOPWORDS:
            found.setdefault(ident, "Technology")

    # 5. High-signal lowercase keywords (if fewer than 5 entities found so far)
    tokens = re.findall(r"\b[a-zA-Z][a-zA-Z0-9_-]{3,}\b", content.lower())
    freq = Counter(t for t in tokens if t not in _STOPWORDS)
    for word, _ in freq.most_common(6):
        if not any(existing.lower() == word for existing in found):
            found[word] = "Keyword"

    return [(name, etype) for name, etype in found.items()]


# =============================================================================
# MEMORY TYPES
# =============================================================================

class MemoryTier(Enum):
    SHORT_TERM = "short_term"      # Immediate context (seconds-minutes)
    WORKING = "working"            # Active task memory (minutes-hours)
    EPISODIC = "episodic"          # Personal experiences (Mem0 / local)
    SEMANTIC = "semantic"          # Facts & knowledge (ChromaDB / local)
    GRAPH = "graph"                # Relationships (Neo4j / local Graph)
    PROCEDURAL = "procedural"      # Skills & procedures
    REFLECTIVE = "reflective"      # Self-improvement logs


def parse_memory_tier(value: Any, default: MemoryTier = MemoryTier.SHORT_TERM) -> MemoryTier:
    """Safely parse a MemoryTier from an enum, value string, or enum name."""
    if isinstance(value, MemoryTier):
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.startswith("MemoryTier."):
            cleaned = cleaned.split(".", 1)[1]
        lowered = cleaned.lower()
        for member in MemoryTier:
            if member.value == lowered or member.name.lower() == lowered:
                return member
    return default


@dataclass
class MemoryEntry:
    """Unified memory entry with strict user scoping, provenance, TTL, and content hash."""

    entry_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    tier: MemoryTier = MemoryTier.SHORT_TERM
    content: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    embedding: list[float] | None = None
    timestamp: float = field(default_factory=time.time)
    importance: float = 0.5  # 0-1
    access_count: int = 0
    last_accessed: float = field(default_factory=time.time)
    expires_at: float | None = None
    source: str = "user"
    tags: list[str] = field(default_factory=list)
    user_id: str = "default"
    provenance: str = "user_input"
    created_by_agent: str | None = None
    content_hash: str = ""

    def __post_init__(self) -> None:
        self.tier = parse_memory_tier(self.tier, MemoryTier.SHORT_TERM)
        self.user_id = normalize_user_id(self.user_id)
        self.provenance = (self.provenance or "user_input").strip() or "user_input"
        if self.metadata is None:
            self.metadata = {}
        if self.tags is None:
            self.tags = []
        if not self.content_hash:
            self.content_hash = compute_content_hash(self.content)

    def is_expired(self, now: float | None = None) -> bool:
        """Return True if this entry has an expires_at timestamp in the past."""
        if self.expires_at is None:
            return False
        current = time.time() if now is None else now
        return current >= float(self.expires_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "tier": self.tier.value,
            "content": self.content,
            "metadata": dict(self.metadata),
            "embedding": self.embedding,
            "timestamp": self.timestamp,
            "importance": self.importance,
            "access_count": self.access_count,
            "last_accessed": self.last_accessed,
            "expires_at": self.expires_at,
            "source": self.source,
            "tags": list(self.tags),
            "user_id": self.user_id,
            "provenance": self.provenance,
            "created_by_agent": self.created_by_agent,
            "content_hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MemoryEntry":
        return cls(
            entry_id=data.get("entry_id", str(uuid.uuid4())),
            tier=parse_memory_tier(data.get("tier", "short_term")),
            content=data.get("content", ""),
            metadata=dict(data.get("metadata") or {}),
            embedding=data.get("embedding"),
            timestamp=float(data.get("timestamp", time.time())),
            importance=float(data.get("importance", 0.5)),
            access_count=int(data.get("access_count", 0)),
            last_accessed=float(data.get("last_accessed", time.time())),
            expires_at=data.get("expires_at"),
            source=data.get("source", "user"),
            tags=list(data.get("tags") or []),
            user_id=normalize_user_id(data.get("user_id", "default")),
            provenance=data.get("provenance", "user_input"),
            created_by_agent=data.get("created_by_agent"),
            content_hash=data.get("content_hash", ""),
        )


# =============================================================================
# MEMORY MANAGER
# =============================================================================

class MemoryManager:
    """
    Unified 7-tier memory management system.
    Handles user-isolated storage, deduplication, retrieval, retention,
    importance-based promotion, graph relation building, export, and deletion.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._initialized = False

        # Tier configurations
        self.tier_configs: dict[MemoryTier, dict[str, Any]] = {
            MemoryTier.SHORT_TERM: {
                "max_entries": 1000,
                "ttl": 3600,  # 1 hour
                "consolidate_after": 300,  # 5 min
            },
            MemoryTier.WORKING: {
                "max_entries": 5000,
                "ttl": 86400,  # 24 hours
                "consolidate_after": 3600,  # 1 hour
            },
            MemoryTier.EPISODIC: {
                "max_entries": 100000,
                "ttl": None,  # Permanent unless expires_at set
                "consolidate_after": 86400,  # 1 day
            },
            MemoryTier.SEMANTIC: {
                "max_entries": 50000,
                "ttl": None,
                "consolidate_after": 86400,
            },
            MemoryTier.GRAPH: {
                "max_entries": 100000,
                "ttl": None,
                "consolidate_after": 86400,
            },
            MemoryTier.PROCEDURAL: {
                "max_entries": 10000,
                "ttl": None,
                "consolidate_after": 604800,  # 1 week
            },
            MemoryTier.REFLECTIVE: {
                "max_entries": 10000,
                "ttl": None,
                "consolidate_after": 604800,
            },
        }

        # Storage backends (initialized on demand)
        self._short_term = None
        self._working = None
        self._episodic = None
        self._semantic = None
        self._graph = None
        self._procedural = None
        self._reflective = None

        # Consolidation
        self._consolidation_task: asyncio.Task | None = None
        self._running = False

        # Stats
        self._stats: dict[str, Any] = {
            "total_entries": 0,
            "entries_by_tier": {t.value: 0 for t in MemoryTier},
            "queries": 0,
            "consolidations": 0,
            "deduplicated": 0,
            "expired_removed": 0,
        }

    async def initialize(self) -> bool:
        """Initialize all memory tiers."""
        try:
            await self._init_short_term()
            await self._init_working()
            await self._init_episodic()
            await self._init_semantic()
            await self._init_graph()
            await self._init_procedural()
            await self._init_reflective()

            self._running = True
            self._consolidation_task = asyncio.create_task(self._consolidation_loop())

            self._initialized = True
            logger.info("MemoryManager initialized with 7 tiers")
            return True

        except Exception as e:
            logger.exception(f"MemoryManager initialization failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown memory manager."""
        self._running = False

        if self._consolidation_task:
            self._consolidation_task.cancel()
            try:
                await self._consolidation_task
            except asyncio.CancelledError:
                pass

        for backend in [
            self._short_term,
            self._working,
            self._episodic,
            self._semantic,
            self._graph,
            self._procedural,
            self._reflective,
        ]:
            if backend and hasattr(backend, "shutdown"):
                await backend.shutdown()

        logger.info("MemoryManager shutdown")

    # -------------------------------------------------------------------------
    # TIER INITIALIZATION
    # -------------------------------------------------------------------------

    def _tier_cfg(self, tier: MemoryTier) -> dict[str, Any]:
        """Merge default tier config with user-supplied config and base storage_dir."""
        merged = dict(self.tier_configs.get(tier, {}))
        override = self.config.get(tier.value)
        if isinstance(override, dict):
            merged.update(override)
        base_dir = self.config.get("storage_dir")
        if base_dir and "storage_path" not in merged and tier in {
            MemoryTier.EPISODIC,
            MemoryTier.SEMANTIC,
            MemoryTier.PROCEDURAL,
            MemoryTier.REFLECTIVE,
        }:
            merged["storage_path"] = f"{str(base_dir).rstrip('/')}/{tier.value}"
        if base_dir and tier == MemoryTier.SEMANTIC and "persist_directory" not in merged:
            merged["persist_directory"] = f"{str(base_dir).rstrip('/')}/chroma"
        if base_dir and tier == MemoryTier.GRAPH and "fallback_path" not in merged:
            merged["fallback_path"] = f"{str(base_dir).rstrip('/')}/graph_fallback.json"
        return merged

    async def _init_short_term(self) -> None:
        from .short_term import ShortTermMemory
        self._short_term = ShortTermMemory(self._tier_cfg(MemoryTier.SHORT_TERM))
        await self._short_term.initialize()

    async def _init_working(self) -> None:
        from .working import WorkingMemory
        self._working = WorkingMemory(self._tier_cfg(MemoryTier.WORKING))
        await self._working.initialize()

    async def _init_episodic(self) -> None:
        try:
            from .episodic import EpisodicMemory
            self._episodic = EpisodicMemory(self._tier_cfg(MemoryTier.EPISODIC))
            await self._episodic.initialize()
        except Exception as e:
            logger.warning(f"Episodic memory init failed: {e}")

    async def _init_semantic(self) -> None:
        try:
            from .semantic import SemanticMemory
            self._semantic = SemanticMemory(self._tier_cfg(MemoryTier.SEMANTIC))
            await self._semantic.initialize()
        except Exception as e:
            logger.warning(f"Semantic memory init failed: {e}")

    async def _init_graph(self) -> None:
        try:
            from .graph import GraphMemory
            self._graph = GraphMemory(self._tier_cfg(MemoryTier.GRAPH))
            await self._graph.initialize()
        except Exception as e:
            logger.warning(f"Graph memory init failed: {e}")

    async def _init_procedural(self) -> None:
        from .procedural import ProceduralMemory
        self._procedural = ProceduralMemory(self._tier_cfg(MemoryTier.PROCEDURAL))
        await self._procedural.initialize()

    async def _init_reflective(self) -> None:
        from .reflective import ReflectiveMemory
        self._reflective = ReflectiveMemory(self._tier_cfg(MemoryTier.REFLECTIVE))
        await self._reflective.initialize()

    # -------------------------------------------------------------------------
    # CORE OPERATIONS (STRICTLY USER-ISOLATED)
    # -------------------------------------------------------------------------

    async def _find_duplicate(
        self,
        backend: Any,
        user_id: str,
        content_hash: str,
    ) -> MemoryEntry | None:
        """Find an existing non-expired entry with matching user_id and content_hash."""
        if not backend or not hasattr(backend, "find_by_content_hash"):
            return None
        try:
            existing = await backend.find_by_content_hash(content_hash, user_id=user_id)
            if existing is not None and not existing.is_expired():
                return existing
        except Exception as e:
            logger.debug(f"Dedup lookup failed: {e}")
        return None

    async def store(
        self,
        content: str,
        tier: MemoryTier = MemoryTier.SHORT_TERM,
        metadata: dict[str, Any] | None = None,
        embedding: list[float] | None = None,
        importance: float = 0.5,
        tags: list[str] | None = None,
        expires_at: float | None = None,
        source: str = "user",
        user_id: str = "default",
        provenance: str = "user_input",
        created_by_agent: str | None = None,
        entry_id: str | None = None,
        deduplicate: bool = True,
    ) -> str:
        """
        Store content in specified tier with user_id isolation and content-hash dedup.
        """
        uid = normalize_user_id(user_id)
        tier = parse_memory_tier(tier)
        c_hash = compute_content_hash(content)
        backend = self._get_backend(tier)

        if deduplicate and backend is not None and entry_id is None:
            existing = await self._find_duplicate(backend, uid, c_hash)
            if existing is not None:
                merged_tags = list(dict.fromkeys([*(existing.tags or []), *(tags or [])]))
                merged_meta = dict(existing.metadata or {})
                if metadata:
                    merged_meta.update(metadata)
                updates: dict[str, Any] = {
                    "last_accessed": time.time(),
                    "access_count": existing.access_count + 1,
                    "importance": max(existing.importance, importance),
                    "tags": merged_tags,
                    "metadata": merged_meta,
                }
                if expires_at is not None:
                    updates["expires_at"] = expires_at
                await backend.update(existing.entry_id, updates, user_id=uid)
                self._stats["deduplicated"] += 1
                return existing.entry_id

        entry = MemoryEntry(
            entry_id=entry_id or str(uuid.uuid4()),
            tier=tier,
            content=content,
            metadata=dict(metadata or {}),
            embedding=embedding,
            importance=importance,
            tags=list(tags or []),
            expires_at=expires_at,
            source=source,
            user_id=uid,
            provenance=provenance,
            created_by_agent=created_by_agent,
            content_hash=c_hash,
        )

        if backend:
            await backend.store(entry)

        self._stats["total_entries"] += 1
        self._stats["entries_by_tier"][tier.value] += 1

        return entry.entry_id

    async def retrieve(
        self,
        query: str,
        tier: MemoryTier | None = None,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Retrieve non-expired memories matching query strictly within user_id."""
        self._stats["queries"] += 1
        uid = normalize_user_id(user_id)
        resolved_tier = parse_memory_tier(tier) if tier is not None else None
        tiers = [resolved_tier] if resolved_tier else list(MemoryTier)
        all_results: list[MemoryEntry] = []

        for t in tiers:
            backend = self._get_backend(t)
            if backend:
                try:
                    results = await backend.search(
                        query=query,
                        limit=limit,
                        min_importance=min_importance,
                        tags=tags,
                        user_id=uid,
                    )
                    for item in results:
                        if item.user_id == uid and not item.is_expired():
                            all_results.append(item)
                except Exception as e:
                    logger.error(f"Search failed for {t.value}: {e}")

        all_results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return all_results[:limit]

    async def search(
        self,
        query: str,
        limit: int = 10,
        tier: str | MemoryTier | None = None,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
        user_id: str = "default",
    ) -> dict[str, Any]:
        """High-level search returning serializable results (used by REST API & agents)."""
        resolved_tier = parse_memory_tier(tier) if tier is not None else None
        entries = await self.retrieve(
            query=query,
            tier=resolved_tier,
            limit=limit,
            min_importance=min_importance,
            tags=tags,
            user_id=user_id,
        )
        return {
            "results": [e.to_dict() for e in entries],
            "count": len(entries),
            "user_id": normalize_user_id(user_id),
        }

    async def ingest(
        self,
        content: str,
        metadata: dict[str, Any] | None = None,
        tier: str | MemoryTier = MemoryTier.EPISODIC,
        importance: float = 0.5,
        tags: list[str] | None = None,
        source: str = "user",
        user_id: str = "default",
        provenance: str = "user_input",
        created_by_agent: str | None = None,
        expires_at: float | None = None,
    ) -> dict[str, Any]:
        """High-level ingest returning entry metadata (used by REST API & agents)."""
        resolved_tier = parse_memory_tier(tier, MemoryTier.EPISODIC)
        uid = normalize_user_id(user_id)
        entry_id = await self.store(
            content=content,
            tier=resolved_tier,
            metadata=metadata or {},
            importance=importance,
            tags=tags or [],
            expires_at=expires_at,
            source=source,
            user_id=uid,
            provenance=provenance,
            created_by_agent=created_by_agent,
        )
        return {
            "status": "stored",
            "entry_id": entry_id,
            "tier": resolved_tier.value,
            "user_id": uid,
        }

    async def get_by_id(
        self,
        entry_id: str,
        tier: MemoryTier | None = None,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Get memory entry by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        resolved_tier = parse_memory_tier(tier) if tier is not None else None
        tiers = [resolved_tier] if resolved_tier else list(MemoryTier)

        for t in tiers:
            backend = self._get_backend(t)
            if backend:
                try:
                    entry = await backend.get_by_id(entry_id, user_id=uid)
                    if entry and entry.user_id == uid and not entry.is_expired():
                        return entry
                except Exception as e:
                    logger.error(f"Get by ID failed for {t.value}: {e}")

        return None

    async def update(
        self,
        entry_id: str,
        tier: MemoryTier,
        updates: dict[str, Any],
        user_id: str = "default",
    ) -> bool:
        """Update memory entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        resolved_tier = parse_memory_tier(tier)
        backend = self._get_backend(resolved_tier)
        if not backend:
            return False

        safe_updates = {k: v for k, v in updates.items() if k != "user_id"}
        if "content" in safe_updates and isinstance(safe_updates["content"], str):
            safe_updates["content_hash"] = compute_content_hash(safe_updates["content"])

        return await backend.update(entry_id, safe_updates, user_id=uid)

    async def delete(
        self,
        entry_id: str,
        tier: MemoryTier | None = None,
        user_id: str = "default",
    ) -> bool:
        """Delete memory entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        resolved_tier = parse_memory_tier(tier) if tier is not None else None
        tiers = [resolved_tier] if resolved_tier else list(MemoryTier)

        for t in tiers:
            backend = self._get_backend(t)
            if backend:
                try:
                    if await backend.delete(entry_id, user_id=uid):
                        self._stats["total_entries"] = max(0, self._stats["total_entries"] - 1)
                        self._stats["entries_by_tier"][t.value] = max(
                            0, self._stats["entries_by_tier"][t.value] - 1
                        )
                        return True
                except Exception as e:
                    logger.error(f"Delete failed for {t.value}: {e}")

        return False

    # -------------------------------------------------------------------------
    # CROSS-TIER OPERATIONS, RETENTION, EXPORT & USER WIPE
    # -------------------------------------------------------------------------

    async def promote(
        self,
        entry_id: str,
        from_tier: MemoryTier,
        to_tier: MemoryTier,
        user_id: str = "default",
    ) -> bool:
        """Promote memory to higher tier while preserving entry_id and user_id."""
        uid = normalize_user_id(user_id)
        source_tier = parse_memory_tier(from_tier)
        target_tier = parse_memory_tier(to_tier)

        entry = await self.get_by_id(entry_id, source_tier, user_id=uid)
        if not entry or entry.user_id != uid:
            return False

        if source_tier == target_tier:
            return True

        await self.store(
            content=entry.content,
            tier=target_tier,
            metadata=entry.metadata,
            embedding=entry.embedding,
            importance=entry.importance,
            tags=entry.tags,
            expires_at=entry.expires_at,
            source=entry.source,
            user_id=uid,
            provenance=entry.provenance,
            created_by_agent=entry.created_by_agent,
            entry_id=entry.entry_id,
            deduplicate=False,
        )

        await self.delete(entry_id, source_tier, user_id=uid)
        return True

    async def promote_important_memories(
        self,
        min_importance: float = 0.75,
        user_id: str | None = None,
        limit: int = 50,
    ) -> dict[str, int]:
        """
        Promote high-importance memories across tiers:
        SHORT_TERM -> WORKING, and WORKING -> EPISODIC.
        Respects user_id isolation when provided or per-entry.
        """
        uid_filter = normalize_user_id(user_id) if user_id is not None else None
        promotions = [
            (MemoryTier.WORKING, MemoryTier.EPISODIC, "working_to_episodic"),
            (MemoryTier.SHORT_TERM, MemoryTier.WORKING, "short_to_working"),
        ]

        counts = {"short_to_working": 0, "working_to_episodic": 0, "promoted": 0}
        for from_tier, to_tier, key in promotions:
            backend = self._get_backend(from_tier)
            if not backend or not hasattr(backend, "get_all_entries"):
                continue

            entries = await backend.get_all_entries(user_id=uid_filter)
            eligible = [
                e for e in entries
                if not e.is_expired() and e.importance >= min_importance
            ]
            eligible.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)

            for entry in eligible[:limit]:
                if await self.promote(entry.entry_id, from_tier, to_tier, user_id=entry.user_id):
                    counts[key] += 1
                    counts["promoted"] += 1

        return counts

    async def enforce_retention(self, now: float | None = None) -> dict[str, Any]:
        """Purge expired entries across all tiers according to expires_at and tier TTLs."""
        current = time.time() if now is None else now
        by_tier: dict[str, int] = {}
        total_removed = 0

        for tier in MemoryTier:
            backend = self._get_backend(tier)
            removed = 0
            if backend and hasattr(backend, "purge_expired"):
                try:
                    removed = await backend.purge_expired(now=current)
                except Exception as e:
                    logger.error(f"Retention purge failed for {tier.value}: {e}")
            by_tier[tier.value] = removed
            total_removed += removed
            if removed > 0:
                self._stats["entries_by_tier"][tier.value] = max(
                    0, self._stats["entries_by_tier"][tier.value] - removed
                )

        if total_removed > 0:
            self._stats["total_entries"] = max(0, self._stats["total_entries"] - total_removed)
            self._stats["expired_removed"] += total_removed

        return {"expired_removed": total_removed, "by_tier": by_tier}

    async def export_memories(
        self,
        user_id: str = "default",
        format: str = "json",
        tiers: list[MemoryTier] | None = None,
    ) -> str:
        """
        Export all non-expired memories for a given user_id in JSON or Markdown format.
        Strictly enforces user_id isolation.
        """
        uid = normalize_user_id(user_id)
        fmt = format.strip().lower()
        if fmt not in ("json", "markdown", "md"):
            raise ValueError(f"Unsupported export format: {format}")

        target_tiers = tiers or list(MemoryTier)
        collected: list[MemoryEntry] = []

        for tier in target_tiers:
            backend = self._get_backend(tier)
            if not backend or not hasattr(backend, "get_all_entries"):
                continue
            entries = await backend.get_all_entries(user_id=uid)
            for entry in entries:
                if entry.user_id == uid and not entry.is_expired():
                    entry.tier = tier
                    collected.append(entry)

        collected.sort(key=lambda e: e.timestamp, reverse=True)

        if fmt == "json":
            payload = {
                "user_id": uid,
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "count": len(collected),
                "memories": [e.to_dict() for e in collected],
            }
            return json.dumps(payload, indent=2, default=str)

        # Markdown export
        lines = [
            f"# Memory Export for `{uid}`",
            "",
            f"- **Exported at:** {datetime.now(timezone.utc).isoformat()}",
            f"- **Total entries:** {len(collected)}",
            "",
        ]
        by_tier: dict[str, list[MemoryEntry]] = defaultdict(list)
        for entry in collected:
            by_tier[entry.tier.value].append(entry)

        if not collected:
            lines.append("_No memories found._")
        else:
            for tier_name, entries in by_tier.items():
                lines.append(f"## Tier: {tier_name} ({len(entries)})")
                lines.append("")
                for entry in entries:
                    ts_iso = datetime.fromtimestamp(entry.timestamp, tz=timezone.utc).isoformat()
                    tag_str = ", ".join(entry.tags) if entry.tags else "none"
                    lines.append(f"### `{entry.entry_id}`")
                    lines.append(
                        f"- **Timestamp:** {ts_iso} | **Importance:** {entry.importance:.2f} "
                        f"| **Provenance:** {entry.provenance} | **Tags:** {tag_str}"
                    )
                    lines.append("")
                    lines.append(entry.content)
                    lines.append("")

        return "\n".join(lines)

    async def delete_user_memories(self, user_id: str) -> dict[str, Any]:
        """Wipe all memories belonging to user_id across all tiers without affecting other users."""
        uid = normalize_user_id(user_id)
        by_tier: dict[str, int] = {}
        deleted_total = 0

        for tier in MemoryTier:
            backend = self._get_backend(tier)
            count = 0
            if backend and hasattr(backend, "delete_user_memories"):
                try:
                    count = await backend.delete_user_memories(uid)
                except Exception as e:
                    logger.error(f"Delete user memories failed for {tier.value}: {e}")
            by_tier[tier.value] = count
            deleted_total += count
            if count > 0:
                self._stats["entries_by_tier"][tier.value] = max(
                    0, self._stats["entries_by_tier"][tier.value] - count
                )

        if deleted_total > 0:
            self._stats["total_entries"] = max(0, self._stats["total_entries"] - deleted_total)

        return {
            "user_id": uid,
            "deleted_total": deleted_total,
            "by_tier": by_tier,
        }

    async def consolidate(self, force: bool = False) -> dict:
        """Run memory consolidation and retention enforcement across tiers."""
        results: dict[str, Any] = {}

        results["retention"] = await self.enforce_retention()

        results["short_to_working"] = await self._consolidate_tier(
            MemoryTier.SHORT_TERM, MemoryTier.WORKING, force
        )
        results["working_to_episodic"] = await self._consolidate_tier(
            MemoryTier.WORKING, MemoryTier.EPISODIC, force
        )
        results["working_to_semantic"] = await self._consolidate_tier(
            MemoryTier.WORKING, MemoryTier.SEMANTIC, force
        )

        results["graph_building"] = await self._build_graph_relations()

        self._stats["consolidations"] += 1
        return results

    async def _consolidate_tier(
        self,
        from_tier: MemoryTier,
        to_tier: MemoryTier,
        force: bool,
    ) -> dict:
        """Consolidate memories from one tier to another."""
        source = self._get_backend(from_tier)
        target = self._get_backend(to_tier)

        if not source or not target:
            return {"promoted": 0, "error": "Backend not available"}

        config = self.tier_configs[from_tier]
        if not force:
            stats = await source.get_stats()
            if stats.get("entry_count", 0) < config["max_entries"] * 0.8:
                return {"promoted": 0, "reason": "Not needed"}

        candidates = await source.get_consolidation_candidates(
            limit=config["max_entries"] // 10,
            min_importance=0.7,
        )

        promoted = 0
        for entry in candidates:
            try:
                if await self.promote(entry.entry_id, from_tier, to_tier, user_id=entry.user_id):
                    promoted += 1
            except Exception as e:
                logger.error(f"Promotion failed: {e}")

        return {"promoted": promoted, "candidates": len(candidates)}

    async def _build_graph_relations(self, user_id: str | None = None) -> dict[str, Any]:
        """
        Extract entities and keywords from episodic/semantic memories and build
        real co-occurrence nodes and edges in GraphMemory (strictly per-user).
        """
        if not self._graph:
            return {"relations": 0, "nodes_created": 0, "error": "Graph not available"}

        uid_filter = normalize_user_id(user_id) if user_id is not None else None
        source_entries: list[MemoryEntry] = []

        for tier in (MemoryTier.EPISODIC, MemoryTier.SEMANTIC):
            backend = self._get_backend(tier)
            if backend and hasattr(backend, "get_all_entries"):
                entries = await backend.get_all_entries(user_id=uid_filter)
                source_entries.extend(e for e in entries if not e.is_expired())

        if not source_entries:
            return {"relations": 0, "nodes_created": 0, "users_processed": 0, "status": "completed"}

        entries_by_user: dict[str, list[MemoryEntry]] = defaultdict(list)
        for entry in source_entries:
            entries_by_user[entry.user_id].append(entry)

        nodes_created = 0
        relations_created = 0

        for uid, user_entries in entries_by_user.items():
            entity_types: dict[str, str] = {}
            entity_counts: Counter[str] = Counter()
            entity_sources: dict[str, list[str]] = defaultdict(list)
            co_occurrences: Counter[tuple[str, str]] = Counter()
            pair_sources: dict[tuple[str, str], list[str]] = defaultdict(list)

            for entry in user_entries:
                extracted = extract_entities_and_keywords(
                    entry.content,
                    tags=entry.tags,
                    metadata=entry.metadata,
                )
                names_in_entry: list[str] = []
                for name, etype in extracted:
                    entity_types.setdefault(name, etype)
                    entity_counts[name] += 1
                    entity_sources[name].append(entry.entry_id)
                    if name not in names_in_entry:
                        names_in_entry.append(name)

                # Build pairwise co-occurrence edges within this memory entry
                for i in range(len(names_in_entry)):
                    for j in range(i + 1, len(names_in_entry)):
                        a, b = sorted((names_in_entry[i], names_in_entry[j]))
                        co_occurrences[(a, b)] += 1
                        pair_sources[(a, b)].append(entry.entry_id)

            # Upsert entity nodes into GraphMemory for this user
            for name, count in entity_counts.items():
                etype = entity_types[name]
                node_entry = MemoryEntry(
                    tier=MemoryTier.GRAPH,
                    content=f"{name} ({etype})",
                    metadata={
                        "name": name,
                        "entity_type": etype,
                        "mention_count": count,
                        "source_entry_ids": entity_sources[name],
                    },
                    importance=min(0.95, 0.4 + 0.1 * count),
                    tags=[etype.lower(), "auto_extracted"],
                    source="graph_builder",
                    user_id=uid,
                    provenance="graph_extraction",
                    created_by_agent="memory_manager",
                )
                await self._graph.store(node_entry)
                nodes_created += 1

            # Create co-occurrence relationships for this user
            for (src, dst), count in co_occurrences.items():
                confidence = min(0.95, 0.4 + 0.15 * count)
                ok = await self._graph.add_relationship(
                    source=src,
                    target=dst,
                    rel_type="CO_OCCURS_WITH",
                    confidence=confidence,
                    metadata={
                        "co_occurrence_count": count,
                        "source_entry_ids": pair_sources[(src, dst)],
                    },
                    user_id=uid,
                )
                if ok:
                    relations_created += 1

        return {
            "relations": relations_created,
            "nodes_created": nodes_created,
            "users_processed": len(entries_by_user),
            "status": "completed",
        }

    # -------------------------------------------------------------------------
    # CONSOLIDATION LOOP
    # -------------------------------------------------------------------------

    async def _consolidation_loop(self) -> None:
        """Periodic consolidation task."""
        while self._running:
            try:
                await asyncio.sleep(3600)
                if self._running:
                    await self.consolidate()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Consolidation loop error: {e}")
                await asyncio.sleep(60)

    # -------------------------------------------------------------------------
    # BACKEND ACCESS
    # -------------------------------------------------------------------------

    def _get_backend(self, tier: MemoryTier):
        """Get backend for tier."""
        backends = {
            MemoryTier.SHORT_TERM: self._short_term,
            MemoryTier.WORKING: self._working,
            MemoryTier.EPISODIC: self._episodic,
            MemoryTier.SEMANTIC: self._semantic,
            MemoryTier.GRAPH: self._graph,
            MemoryTier.PROCEDURAL: self._procedural,
            MemoryTier.REFLECTIVE: self._reflective,
        }
        return backends.get(tier)

    # -------------------------------------------------------------------------
    # QUERY HELPERS
    # -------------------------------------------------------------------------

    async def get_recent(
        self,
        tier: MemoryTier,
        limit: int = 10,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Get recent non-expired entries from tier for user_id."""
        uid = normalize_user_id(user_id)
        backend = self._get_backend(parse_memory_tier(tier))
        if backend:
            entries = await backend.get_recent(limit, user_id=uid)
            return [e for e in entries if e.user_id == uid and not e.is_expired()]
        return []

    async def get_stats(self) -> dict:
        """Get memory system statistics."""
        stats = dict(self._stats)

        for tier in MemoryTier:
            backend = self._get_backend(tier)
            if backend:
                try:
                    tier_stats = await backend.get_stats()
                    stats[f"{tier.value}_stats"] = tier_stats
                except Exception:
                    pass

        return stats

    async def health_check(self) -> dict:
        """Health check for all tiers."""
        health: dict[str, Any] = {"healthy": True, "tiers": {}}

        for tier in MemoryTier:
            backend = self._get_backend(tier)
            if backend:
                try:
                    if hasattr(backend, "health_check"):
                        tier_health = await backend.health_check()
                        health["tiers"][tier.value] = tier_health
                    else:
                        health["tiers"][tier.value] = {"healthy": True}
                except Exception as e:
                    health["tiers"][tier.value] = {"healthy": False, "error": str(e)}
                    health["healthy"] = False

        return health


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_memory: MemoryManager | None = None


def get_memory_manager(config: dict | None = None) -> MemoryManager:
    global _global_memory
    if _global_memory is None:
        _global_memory = MemoryManager(config)
    return _global_memory


async def init_memory_manager(config: dict | None = None) -> MemoryManager:
    manager = get_memory_manager(config)
    await manager.initialize()
    return manager


async def shutdown_memory_manager() -> None:
    global _global_memory
    if _global_memory:
        await _global_memory.shutdown()
        _global_memory = None


__all__ = [
    "MemoryManager",
    "MemoryTier",
    "MemoryEntry",
    "compute_content_hash",
    "normalize_user_id",
    "extract_entities_and_keywords",
    "get_memory_manager",
    "init_memory_manager",
    "shutdown_memory_manager",
]
