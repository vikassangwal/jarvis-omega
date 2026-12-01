"""
JARVIS OMEGA - Reflective Memory
=================================
Self-improvement logs, meta-cognition, and learning records.
Stores insights, patterns, mistakes, and optimization strategies.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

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
    Stores insights, patterns, mistakes, and optimization strategies.
    """

    def __init__(self, config: dict | None = None):
        self.config = ReflectiveConfig(**(config or {}))
        self._store: dict[str, Any] = {}
        self._pattern_index: dict[str, list[str]] = {}  # pattern_type -> entry_ids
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
                with open(store_file) as f:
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
            with open(store_file, "w") as f:
                json.dump(data, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save reflective store: {e}")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: Any) -> bool:
        """Store reflective entry."""
        entry_id = entry.entry_id

        reflective_data = {
            "entry_id": entry_id,
            "type": entry.metadata.get("reflection_type", "insight"),
            "title": entry.metadata.get("title", entry.content[:100]),
            "content": entry.content,
            "context": entry.metadata.get("context", {}),
            "trigger": entry.metadata.get("trigger", ""),
            "insight": entry.metadata.get("insight", ""),
            "action_taken": entry.metadata.get("action_taken", ""),
            "outcome": entry.metadata.get("outcome", ""),
            "confidence": entry.metadata.get("confidence", 0.5),
            "tags": entry.tags,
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

    async def get_by_id(self, entry_id: str) -> Any | None:
        """Get reflective entry by ID."""
        if entry_id in self._store:
            return self._reflective_to_entry(self._store[entry_id])
        return None

    def _reflective_to_entry(self, data: dict) -> Any:
        from memory.memory_manager import MemoryEntry
        return MemoryEntry(
            entry_id=data["entry_id"],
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
            timestamp=data["timestamp"],
            importance=data["importance"],
            tags=data["tags"],
        )

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[Any]:
        """Search reflective entries."""
        from memory.memory_manager import MemoryEntry

        query_lower = query.lower()
        results = []

        for entry_id, data in self._store.items():
            if data["importance"] < min_importance:
                continue

            if tags and not any(tag in data["tags"] for tag in tags):
                continue

            searchable = f"{data['title']} {data['content']} {data['insight']} {data['trigger']}".lower()
            if query_lower in searchable:
                results.append(self._reflective_to_entry(data))

        results.sort(key=lambda e: (e.importance, e.timestamp), reverse=True)
        return results[:limit]

    async def get_by_type(self, reflection_type: str, limit: int = 50) -> list[Any]:
        """Get entries by reflection type."""
        from memory.memory_manager import MemoryEntry

        entry_ids = self._pattern_index.get(reflection_type, [])
        entries = []
        for eid in entry_ids[-limit:]:
            if eid in self._store:
                entries.append(self._reflective_to_entry(self._store[eid]))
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
    ) -> str:
        """Add a new reflection entry."""
        entry_id = f"refl_{int(time.time() * 1000)}"

        reflective_data = {
            "entry_id": entry_id,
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

    async def update(self, entry_id: str, updates: dict) -> bool:
        """Update reflective entry."""
        if entry_id in self._store:
            self._store[entry_id].update(updates)
            await self._save_store()
            return True
        return False

    async def delete(self, entry_id: str) -> bool:
        """Delete reflective entry."""
        if entry_id in self._store:
            data = self._store[entry_id]
            pattern_type = data.get("type", "insight")
            if pattern_type in self._pattern_index:
                self._pattern_index[pattern_type] = [
                    e for e in self._pattern_index[pattern_type] if e != entry_id
                ]
            del self._store[entry_id]
            await self._save_store()
            return True
        return False

    async def link_entries(self, entry_id_1: str, entry_id_2: str) -> bool:
        """Link two reflective entries as related."""
        if entry_id_1 in self._store and entry_id_2 in self._store:
            rel1 = self._store[entry_id_1].get("related_entries", [])
            rel2 = self._store[entry_id_2].get("related_entries", [])

            if entry_id_2 not in rel1:
                rel1.append(entry_id_2)
            if entry_id_1 not in rel2:
                rel2.append(entry_id_1)

            await self._save_store()
            return True
        return False

    async def get_patterns(self, pattern_type: str | None = None) -> dict[str, int]:
        """Get pattern statistics."""
        if pattern_type:
            return {pattern_type: len(self._pattern_index.get(pattern_type, []))}
        return {ptype: len(eids) for ptype, eids in self._pattern_index.items()}

    async def analyze_patterns(self) -> dict:
        """Analyze patterns for self-improvement."""
        analysis = {
            "total_entries": len(self._store),
            "pattern_distribution": await self.get_patterns(),
            "common_triggers": {},
            "common_insights": {},
            "successful_actions": [],
            "failed_actions": [],
            "recommendations": [],
        }

        # Analyze triggers
        trigger_counts = {}
        for data in self._store.values():
            trigger = data.get("trigger", "")
            if trigger:
                trigger_counts[trigger] = trigger_counts.get(trigger, 0) + 1

        analysis["common_triggers"] = dict(
            sorted(trigger_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        )

        # Analyze outcomes
        successful = 0
        failed = 0
        for data in self._store.values():
            outcome = data.get("outcome", "").lower()
            if "success" in outcome or "worked" in outcome:
                successful += 1
            elif "fail" in outcome or "error" in outcome:
                failed += 1

        analysis["successful_actions"] = successful
        analysis["failed_actions"] = failed

        # Generate recommendations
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

    async def get_recent(self, limit: int = 10) -> list[Any]:
        entries = list(self._store.values())
        entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        return [self._reflective_to_entry(e) for e in entries[:limit]]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[Any]:
        candidates = []
        for data in self._store.values():
            if data["importance"] >= min_importance:
                candidates.append(self._reflective_to_entry(data))
        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        return {
            "total_entries": len(self._store),
            "pattern_distribution": await self.get_patterns(),
        }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "entries": len(self._store)}


__all__ = [
    "ReflectiveMemory",
    "ReflectiveConfig",
]