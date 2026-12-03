"""
JARVIS OMEGA - Reflective Memory
=================================
Self-improvement logs, meta-cognition, and learning records with strict user_id isolation.
"""

from __future__ import annotations

import asyncio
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

logger = logging.getLogger("jarvis.memory.reflective")


@dataclass
class ReflectiveConfig:
    storage_path: str = "./data/reflective"
    max_entries: int = 10000
    auto_analyze: bool = True
    ttl: int | None = None
    consolidate_after: int = 604800


class ReflectiveMemory:
    """
    Reflective memory for self-improvement and meta-cognition.
    Stores insights, patterns, mistakes, and optimization strategies scoped per user_id.
    """

    def __init__(self, config: dict | None = None):
        valid_keys = {f.name for f in fields(ReflectiveConfig)}
        filtered = {k: v for k, v in (config or {}).items() if k in valid_keys}
        self.config = ReflectiveConfig(**filtered)
        self._store: dict[str, dict[str, Any]] = {}
        self._pattern_index: dict[str, list[str]] = {}
        self._storage_path = Path(self.config.storage_path)
        self._storage_path.mkdir(parents=True, exist_ok=True)
        self._initialized = False
        self._analysis_task: asyncio.Task | None = None

    async def initialize(self) -> bool:
        """Initialize reflective memory."""
        try:
            await self._load_store()
            self._initialized = True
            logger.info("Reflective memory initialized")
            return True
        except Exception as e:
            logger.error(f"Reflective memory init failed: {e}")
            return False

    async def shutdown(self) -> None:
        if self._analysis_task:
            self._analysis_task.cancel()
            try:
                await self._analysis_task
            except asyncio.CancelledError:
                pass
        await self._save_store()
        logger.info("Reflective memory shutdown")

    async def _load_store(self) -> None:
        store_file = self._storage_path / "reflective_store.json"
        if store_file.exists():
            try:
                with open(store_file, encoding="utf-8") as f:
                    data = json.load(f)
                    self._store = data.get("entries", {})
                    self._pattern_index = data.get("patterns", {})
                logger.info(f"Loaded {len(self._store)} reflective entries")
            except Exception as e:
                logger.error(f"Failed to load reflective store: {e}")

    async def _save_store(self) -> None:
        store_file = self._storage_path / "reflective_store.json"
        try:
            data = {
                "entries": self._store,
                "patterns": self._pattern_index,
                "saved_at": time.time(),
            }
            with open(store_file, "w", encoding="utf-8") as f:
                json.dump(data, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save reflective store: {e}")

    # -------------------------------------------------------------------------
    # CONVERSION HELPERS
    # -------------------------------------------------------------------------

    def _reflective_to_entry(self, data: dict[str, Any]) -> MemoryEntry:
        return MemoryEntry(
            entry_id=data["entry_id"],
            tier=MemoryTier.REFLECTIVE,
            content=data["content"],
            metadata={
                "reflection_type": data["type"],
                "title": data["title"],
                "context": data["context"],
                "trigger": data["trigger"],
                "insight": data["insight"],
                "action_taken": data["action_taken"],
                "outcome": data["outcome"],
                "confidence": data["confidence"],
            },
            timestamp=float(data.get("timestamp", time.time())),
            importance=float(data.get("importance", 0.5)),
            access_count=int(data.get("access_count", 0)),
            last_accessed=float(data.get("last_accessed", data.get("timestamp", time.time()))),
            expires_at=data.get("expires_at"),
            source=data.get("source", "user"),
            tags=list(data.get("tags", [])),
            user_id=normalize_user_id(data.get("user_id", "default")),
            provenance=data.get("provenance", "user_input"),
            created_by_agent=data.get("created_by_agent"),
            content_hash=data.get("content_hash", ""),
        )

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: MemoryEntry) -> bool:
        """Store reflective entry."""
        entry.tier = MemoryTier.REFLECTIVE
        entry.user_id = normalize_user_id(getattr(entry, "user_id", "default"))
        if not entry.content_hash:
            entry.content_hash = compute_content_hash(entry.content)

        entry_id = entry.entry_id
        reflective_data = {
            "entry_id": entry_id,
            "user_id": entry.user_id,
            "provenance": entry.provenance,
            "created_by_agent": entry.created_by_agent,
            "expires_at": entry.expires_at,
            "content_hash": entry.content_hash,
            "source": entry.source,
            "access_count": entry.access_count,
            "last_accessed": entry.last_accessed,
            "type": entry.metadata.get("reflection_type", "insight"),
            "title": entry.metadata.get("title", entry.content[:100]),
            "content": entry.content,
            "context": entry.metadata.get("context", {}),
            "trigger": entry.metadata.get("trigger", ""),
            "insight": entry.metadata.get("insight", ""),
            "action_taken": entry.metadata.get("action_taken", ""),
            "outcome": entry.metadata.get("outcome", ""),
            "confidence": entry.metadata.get("confidence", 0.5),
            "tags": list(entry.tags),
            "timestamp": entry.timestamp,
            "importance": entry.importance,
            "related_entries": entry.metadata.get("related_entries", []),
        }

        self._store[entry_id] = reflective_data
        self._update_pattern_index(entry_id, reflective_data)

        await self._save_store()
        return True

    def _update_pattern_index(self, entry_id: str, data: dict) -> None:
        pattern_type = data.get("type", "insight")
        if pattern_type not in self._pattern_index:
            self._pattern_index[pattern_type] = []
        if entry_id not in self._pattern_index[pattern_type]:
            self._pattern_index[pattern_type].append(entry_id)

    async def get_by_id(
        self,
        entry_id: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Get reflective entry by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        if entry_id in self._store:
            entry = self._reflective_to_entry(self._store[entry_id])
            if entry.user_id != uid:
                return None
            if entry.is_expired():
                await self.delete(entry_id, user_id=uid)
                return None
            return entry
        return None

    async def find_by_content_hash(
        self,
        content_hash: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Find a non-expired reflective entry by content_hash within user_id."""
        uid = normalize_user_id(user_id)
        for data in self._store.values():
            entry = self._reflective_to_entry(data)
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
        """Search reflective entries strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        query_lower = query.lower()
        results: list[MemoryEntry] = []

        for data in self._store.values():
            entry = self._reflective_to_entry(data)
            if entry.user_id != uid or entry.is_expired():
                continue
            if entry.importance < min_importance:
                continue
            if tags and not any(tag in entry.tags for tag in tags):
                continue

            searchable = f"{data['title']} {data['content']} {data['insight']} {data['trigger']}".lower()
            if not query_lower or query_lower in searchable:
                results.append(entry)

        results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return results[:limit]

    async def get_by_type(
        self,
        reflection_type: str,
        limit: int = 50,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Get entries by reflection type strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        entry_ids = self._pattern_index.get(reflection_type, [])
        entries: list[MemoryEntry] = []
        for eid in reversed(entry_ids):
            if eid in self._store:
                entry = self._reflective_to_entry(self._store[eid])
                if entry.user_id == uid and not entry.is_expired():
                    entries.append(entry)
                    if len(entries) >= limit:
                        break
        entries.reverse()
        return entries

    async def add_reflection(
        self,
        reflection_type: str,
        title: str,
        content: str,
        context: dict | None = None,
        trigger: str = "",
        insight: str = "",
        action_taken: str = "",
        outcome: str = "",
        confidence: float = 0.5,
        importance: float = 0.5,
        tags: list[str] | None = None,
        user_id: str = "default",
        provenance: str = "reflection",
        created_by_agent: str | None = None,
    ) -> str:
        """Add a new reflection entry scoped to user_id."""
        uid = normalize_user_id(user_id)
        entry_id = f"refl_{int(time.time() * 1000)}_{len(self._store)}"

        reflective_data = {
            "entry_id": entry_id,
            "user_id": uid,
            "provenance": provenance,
            "created_by_agent": created_by_agent,
            "expires_at": None,
            "content_hash": compute_content_hash(content),
            "source": "agent" if created_by_agent else "user",
            "access_count": 0,
            "last_accessed": time.time(),
            "type": reflection_type,
            "title": title,
            "content": content,
            "context": context or {},
            "trigger": trigger,
            "insight": insight,
            "action_taken": action_taken,
            "outcome": outcome,
            "confidence": confidence,
            "tags": tags or [],
            "timestamp": time.time(),
            "importance": importance,
            "related_entries": [],
        }

        self._store[entry_id] = reflective_data
        self._update_pattern_index(entry_id, reflective_data)

        await self._save_store()
        return entry_id

    async def update(
        self,
        entry_id: str,
        updates: dict,
        user_id: str = "default",
    ) -> bool:
        """Update reflective entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        if entry_id not in self._store:
            return False

        record = self._store[entry_id]
        if normalize_user_id(record.get("user_id", "default")) != uid:
            return False

        safe_updates = {k: v for k, v in updates.items() if k != "user_id"}
        record.update(safe_updates)
        if "content" in safe_updates and isinstance(safe_updates["content"], str):
            record["content_hash"] = compute_content_hash(safe_updates["content"])
        record["last_accessed"] = time.time()
        await self._save_store()
        return True

    async def delete(self, entry_id: str, user_id: str = "default") -> bool:
        """Delete reflective entry strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        if entry_id not in self._store:
            return False

        data = self._store[entry_id]
        if normalize_user_id(data.get("user_id", "default")) != uid:
            return False

        pattern_type = data.get("type", "insight")
        if pattern_type in self._pattern_index:
            self._pattern_index[pattern_type] = [
                e for e in self._pattern_index[pattern_type] if e != entry_id
            ]
        del self._store[entry_id]
        await self._save_store()
        return True

    async def delete_user_memories(self, user_id: str) -> int:
        """Delete all reflective entries owned by user_id."""
        uid = normalize_user_id(user_id)
        to_delete = [
            eid for eid, data in self._store.items()
            if normalize_user_id(data.get("user_id", "default")) == uid
        ]
        for eid in to_delete:
            data = self._store.pop(eid)
            ptype = data.get("type", "insight")
            if ptype in self._pattern_index:
                self._pattern_index[ptype] = [e for e in self._pattern_index[ptype] if e != eid]
        if to_delete:
            await self._save_store()
        return len(to_delete)

    async def purge_expired(self, now: float | None = None) -> int:
        """Remove all expired reflective entries."""
        current = time.time() if now is None else now
        expired = [
            eid for eid, data in self._store.items()
            if self._reflective_to_entry(data).is_expired(current)
        ]
        for eid in expired:
            data = self._store.pop(eid)
            ptype = data.get("type", "insight")
            if ptype in self._pattern_index:
                self._pattern_index[ptype] = [e for e in self._pattern_index[ptype] if e != eid]
        if expired:
            await self._save_store()
        return len(expired)

    async def get_all_entries(self, user_id: str | None = None) -> list[MemoryEntry]:
        """Return all non-expired entries (optionally filtered by user_id)."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        entries: list[MemoryEntry] = []
        for data in self._store.values():
            entry = self._reflective_to_entry(data)
            if entry.is_expired():
                continue
            if uid is not None and entry.user_id != uid:
                continue
            entries.append(entry)
        return entries

    async def link_entries(
        self,
        entry_id_1: str,
        entry_id_2: str,
        user_id: str = "default",
    ) -> bool:
        """Link two reflective entries owned by the same user_id."""
        uid = normalize_user_id(user_id)
        if entry_id_1 in self._store and entry_id_2 in self._store:
            d1 = self._store[entry_id_1]
            d2 = self._store[entry_id_2]
            if (
                normalize_user_id(d1.get("user_id", "default")) != uid
                or normalize_user_id(d2.get("user_id", "default")) != uid
            ):
                return False

            rel1 = d1.get("related_entries", [])
            rel2 = d2.get("related_entries", [])

            if entry_id_2 not in rel1:
                rel1.append(entry_id_2)
            if entry_id_1 not in rel2:
                rel2.append(entry_id_1)

            await self._save_store()
            return True
        return False

    async def get_patterns(self, pattern_type: str | None = None) -> dict[str, int]:
        if pattern_type:
            return {pattern_type: len(self._pattern_index.get(pattern_type, []))}
        return {ptype: len(eids) for ptype, eids in self._pattern_index.items()}

    async def analyze_patterns(self, user_id: str | None = None) -> dict:
        """Analyze patterns for self-improvement (optionally scoped to user_id)."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        scoped = [
            d for d in self._store.values()
            if uid is None or normalize_user_id(d.get("user_id", "default")) == uid
        ]

        analysis: dict[str, Any] = {
            "total_entries": len(scoped),
            "pattern_distribution": await self.get_patterns(),
            "common_triggers": {},
            "common_insights": {},
            "successful_actions": 0,
            "failed_actions": 0,
            "recommendations": [],
        }

        trigger_counts: dict[str, int] = {}
        for data in scoped:
            trigger = data.get("trigger", "")
            if trigger:
                trigger_counts[trigger] = trigger_counts.get(trigger, 0) + 1

        analysis["common_triggers"] = dict(
            sorted(trigger_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        )

        successful = 0
        failed = 0
        for data in scoped:
            outcome = data.get("outcome", "").lower()
            if "success" in outcome or "worked" in outcome:
                successful += 1
            elif "fail" in outcome or "error" in outcome:
                failed += 1

        analysis["successful_actions"] = successful
        analysis["failed_actions"] = failed

        if failed > successful:
            analysis["recommendations"].append(
                "High failure rate detected. Review error patterns and improve error handling."
            )
        if trigger_counts:
            top_trigger = max(trigger_counts, key=trigger_counts.get)
            analysis["recommendations"].append(
                f"Most common trigger: '{top_trigger}'. Consider proactive handling."
            )

        return analysis

    async def get_recent(
        self,
        limit: int = 10,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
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
        uid = normalize_user_id(user_id) if user_id is not None else None
        candidates = [
            e for e in await self.get_all_entries(user_id=uid)
            if e.importance >= min_importance
        ]
        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        return {
            "entry_count": len(self._store),
            "total_entries": len(self._store),
            "pattern_distribution": await self.get_patterns(),
        }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._store)}


__all__ = [
    "ReflectiveMemory",
    "ReflectiveConfig",
]
