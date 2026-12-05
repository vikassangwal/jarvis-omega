"""
JARVIS OMEGA - Procedural Memory
=================================
Skills, procedures, and learned behaviors storage with strict user_id isolation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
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

logger = logging.getLogger("jarvis.memory.procedural")


@dataclass
class ProceduralConfig:
    storage_path: str = "./data/procedural"
    max_entries: int = 10000
    auto_compile: bool = True
    ttl: int | None = None
    consolidate_after: int = 604800


class ProceduralMemory:
    """
    Procedural memory for skills, procedures, and learned behaviors.
    Stores executable knowledge scoped per user_id.
    """

    def __init__(self, config: dict | None = None):
        valid_keys = {f.name for f in fields(ProceduralConfig)}
        filtered = {k: v for k, v in (config or {}).items() if k in valid_keys}
        self.config = ProceduralConfig(**filtered)
        self._store: dict[str, dict[str, Any]] = {}
        self._skill_index: dict[str, list[str]] = {}  # category -> skill_ids
        self._storage_path = Path(self.config.storage_path)
        self._storage_path.mkdir(parents=True, exist_ok=True)
        self._initialized = False

    async def initialize(self) -> bool:
        """Initialize procedural memory."""
        try:
            await self._load_store()
            self._initialized = True
            logger.info("Procedural memory initialized")
            return True
        except Exception as e:
            logger.error(f"Procedural memory init failed: {e}")
            return False

    async def shutdown(self) -> None:
        await self._save_store()
        logger.info("Procedural memory shutdown")

    async def _load_store(self) -> None:
        store_file = self._storage_path / "procedural_store.json"
        if store_file.exists():
            try:
                with open(store_file, encoding="utf-8") as f:
                    data = json.load(f)
                    self._store = data.get("skills", {})
                    self._skill_index = data.get("index", {})
                logger.info(f"Loaded {len(self._store)} procedural skills")
            except Exception as e:
                logger.error(f"Failed to load procedural store: {e}")

    async def _save_store(self) -> None:
        store_file = self._storage_path / "procedural_store.json"
        try:
            data = {
                "skills": self._store,
                "index": self._skill_index,
                "saved_at": time.time(),
            }
            with open(store_file, "w", encoding="utf-8") as f:
                json.dump(data, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save procedural store: {e}")

    # -------------------------------------------------------------------------
    # CONVERSION HELPERS
    # -------------------------------------------------------------------------

    def _skill_to_entry(self, skill: dict[str, Any]) -> MemoryEntry:
        return MemoryEntry(
            entry_id=skill["entry_id"],
            tier=MemoryTier.PROCEDURAL,
            content=skill["description"],
            metadata={
                "skill_name": skill["name"],
                "category": skill["category"],
                "steps": skill["steps"],
                "parameters": skill["parameters"],
                "preconditions": skill["preconditions"],
                "postconditions": skill["postconditions"],
                "tools_required": skill["tools_required"],
                "code": skill["code"],
                "language": skill["language"],
                "examples": skill["examples"],
                "version": skill["version"],
            },
            timestamp=float(skill.get("timestamp", time.time())),
            importance=float(skill.get("importance", 0.5)),
            access_count=int(skill.get("access_count", 0)),
            last_accessed=float(skill.get("last_accessed", skill.get("timestamp", time.time()))),
            expires_at=skill.get("expires_at"),
            source=skill.get("source", "user"),
            tags=list(skill.get("tags", [])),
            user_id=normalize_user_id(skill.get("user_id", "default")),
            provenance=skill.get("provenance", "user_input"),
            created_by_agent=skill.get("created_by_agent"),
            content_hash=skill.get("content_hash", ""),
        )

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: MemoryEntry) -> bool:
        """Store procedural skill."""
        entry.tier = MemoryTier.PROCEDURAL
        entry.user_id = normalize_user_id(getattr(entry, "user_id", "default"))
        if not entry.content_hash:
            entry.content_hash = compute_content_hash(entry.content)

        skill_id = entry.entry_id
        skill_data = {
            "entry_id": skill_id,
            "user_id": entry.user_id,
            "provenance": entry.provenance,
            "created_by_agent": entry.created_by_agent,
            "expires_at": entry.expires_at,
            "content_hash": entry.content_hash,
            "source": entry.source,
            "access_count": entry.access_count,
            "last_accessed": entry.last_accessed,
            "name": entry.metadata.get("skill_name", entry.content[:50]),
            "description": entry.content,
            "category": entry.metadata.get("category", "general"),
            "steps": entry.metadata.get("steps", []),
            "parameters": entry.metadata.get("parameters", {}),
            "preconditions": entry.metadata.get("preconditions", []),
            "postconditions": entry.metadata.get("postconditions", []),
            "tools_required": entry.metadata.get("tools_required", []),
            "code": entry.metadata.get("code", ""),
            "language": entry.metadata.get("language", "python"),
            "examples": entry.metadata.get("examples", []),
            "version": entry.metadata.get("version", "1.0"),
            "author": entry.metadata.get("author", "system"),
            "importance": entry.importance,
            "tags": list(entry.tags),
            "timestamp": entry.timestamp,
            "updated_at": time.time(),
            "execution_count": 0,
            "success_count": 0,
            "success_rate": 0.0,
        }

        self._store[skill_id] = skill_data
        self._update_index(skill_id, skill_data["category"])

        await self._save_store()
        return True

    def _update_index(self, skill_id: str, category: str) -> None:
        if category not in self._skill_index:
            self._skill_index[category] = []
        if skill_id not in self._skill_index[category]:
            self._skill_index[category].append(skill_id)

    async def get_by_id(
        self,
        entry_id: str,
        user_id: str = "default",
    ) -> MemoryEntry | None:
        """Get skill by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        if entry_id in self._store:
            entry = self._skill_to_entry(self._store[entry_id])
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
        """Find a non-expired skill by content_hash within user_id."""
        uid = normalize_user_id(user_id)
        for skill in self._store.values():
            entry = self._skill_to_entry(skill)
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
        """Search skills strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        query_lower = query.lower()
        results: list[MemoryEntry] = []

        for skill in self._store.values():
            entry = self._skill_to_entry(skill)
            if entry.user_id != uid or entry.is_expired():
                continue
            if entry.importance < min_importance:
                continue
            if tags and not any(tag in entry.tags for tag in tags):
                continue

            searchable = f"{skill['name']} {skill['description']} {skill['category']}".lower()
            if not query_lower or query_lower in searchable:
                results.append(entry)

        results.sort(
            key=lambda e: (
                query_lower in e.metadata.get("skill_name", "").lower(),
                e.importance,
            ),
            reverse=True,
        )
        return results[:limit]

    async def get_by_category(
        self,
        category: str,
        limit: int = 50,
        user_id: str = "default",
    ) -> list[MemoryEntry]:
        """Get all skills in a category for user_id."""
        uid = normalize_user_id(user_id)
        skill_ids = self._skill_index.get(category, [])
        skills: list[MemoryEntry] = []
        for sid in skill_ids:
            if sid in self._store:
                entry = self._skill_to_entry(self._store[sid])
                if entry.user_id == uid and not entry.is_expired():
                    skills.append(entry)
                    if len(skills) >= limit:
                        break
        return skills

    async def update(
        self,
        entry_id: str,
        updates: dict,
        user_id: str = "default",
    ) -> bool:
        """Update skill strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        if entry_id not in self._store:
            return False

        skill = self._store[entry_id]
        if normalize_user_id(skill.get("user_id", "default")) != uid:
            return False

        old_category = skill["category"]
        new_category = updates.get("category", old_category)

        for key, value in updates.items():
            if key == "user_id":
                continue
            if key == "content":
                skill["description"] = value
                skill["content_hash"] = compute_content_hash(str(value))
            elif key in skill or key in ["name", "description", "category", "steps", "parameters", "code"]:
                skill[key] = value

        if new_category != old_category:
            if entry_id in self._skill_index.get(old_category, []):
                self._skill_index[old_category].remove(entry_id)
            self._update_index(entry_id, new_category)

        skill["updated_at"] = time.time()
        skill["last_accessed"] = time.time()
        await self._save_store()
        return True

    async def delete(self, entry_id: str, user_id: str = "default") -> bool:
        """Delete skill strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        if entry_id not in self._store:
            return False

        skill = self._store[entry_id]
        if normalize_user_id(skill.get("user_id", "default")) != uid:
            return False

        category = skill["category"]
        if category in self._skill_index:
            self._skill_index[category] = [s for s in self._skill_index[category] if s != entry_id]
        del self._store[entry_id]
        await self._save_store()
        return True

    async def delete_user_memories(self, user_id: str) -> int:
        """Delete all procedural skills owned by user_id."""
        uid = normalize_user_id(user_id)
        to_delete = [
            eid for eid, skill in self._store.items()
            if normalize_user_id(skill.get("user_id", "default")) == uid
        ]
        for eid in to_delete:
            skill = self._store.pop(eid)
            cat = skill.get("category", "general")
            if cat in self._skill_index:
                self._skill_index[cat] = [s for s in self._skill_index[cat] if s != eid]
        if to_delete:
            await self._save_store()
        return len(to_delete)

    async def purge_expired(self, now: float | None = None) -> int:
        """Remove all expired procedural entries."""
        current = time.time() if now is None else now
        expired = [
            eid for eid, skill in self._store.items()
            if self._skill_to_entry(skill).is_expired(current)
        ]
        for eid in expired:
            skill = self._store.pop(eid)
            cat = skill.get("category", "general")
            if cat in self._skill_index:
                self._skill_index[cat] = [s for s in self._skill_index[cat] if s != eid]
        if expired:
            await self._save_store()
        return len(expired)

    async def get_all_entries(self, user_id: str | None = None) -> list[MemoryEntry]:
        """Return all non-expired entries (optionally filtered by user_id)."""
        uid = normalize_user_id(user_id) if user_id is not None else None
        entries: list[MemoryEntry] = []
        for skill in self._store.values():
            entry = self._skill_to_entry(skill)
            if entry.is_expired():
                continue
            if uid is not None and entry.user_id != uid:
                continue
            entries.append(entry)
        return entries

    async def execute_skill(
        self,
        skill_id: str,
        parameters: dict | None = None,
        context: dict | None = None,
        user_id: str = "default",
    ) -> dict:
        """Execute a stored skill owned by user_id."""
        uid = normalize_user_id(user_id)
        skill = self._store.get(skill_id)
        if not skill or normalize_user_id(skill.get("user_id", "default")) != uid:
            return {"success": False, "error": "Skill not found"}

        skill["execution_count"] = skill.get("execution_count", 0) + 1
        exec_params = {**skill["parameters"], **(parameters or {})}
        exec_context = {**(context or {}), "skill": skill["name"]}

        for precondition in skill.get("preconditions", []):
            if not self._check_precondition(precondition, exec_context):
                return {"success": False, "error": f"Precondition failed: {precondition}"}

        result = {"success": False, "output": None, "error": None}
        try:
            if skill["language"] == "python" and skill["code"]:
                result = await self._execute_python(skill["code"], exec_params, exec_context)
            elif skill["language"] == "javascript" and skill["code"]:
                result = await self._execute_javascript(skill["code"], exec_params, exec_context)
            elif skill["steps"]:
                result = await self._execute_steps(skill["steps"], exec_params, exec_context, user_id=uid)
            else:
                result = {"success": False, "error": "No executable code or steps"}
        except Exception as e:
            result = {"success": False, "error": str(e)}

        if result["success"]:
            skill["success_count"] = skill.get("success_count", 0) + 1
        skill["success_rate"] = skill.get("success_count", 0) / max(1, skill.get("execution_count", 1))

        await self._save_store()
        return result

    def _check_precondition(self, precondition: str, context: dict) -> bool:
        """Safely evaluate simple boolean/comparison expressions without eval() RCE."""
        import ast
        import operator

        ops = {
            ast.Eq: operator.eq,
            ast.NotEq: operator.ne,
            ast.Lt: operator.lt,
            ast.LtE: operator.le,
            ast.Gt: operator.gt,
            ast.GtE: operator.ge,
            ast.In: lambda a, b: a in b,
            ast.NotIn: lambda a, b: a not in b,
            ast.Is: operator.is_,
            ast.IsNot: operator.is_not,
        }

        def _eval_node(node: ast.AST) -> Any:
            if isinstance(node, ast.Expression):
                return _eval_node(node.body)
            if isinstance(node, ast.Constant):
                return node.value
            if isinstance(node, ast.Name):
                if node.id == "True":
                    return True
                if node.id == "False":
                    return False
                if node.id == "None":
                    return None
                if node.id in context:
                    return context[node.id]
                raise KeyError(node.id)
            if isinstance(node, (ast.List, ast.Tuple)):
                return [_eval_node(elt) for elt in node.elts]
            if isinstance(node, ast.Set):
                return {_eval_node(elt) for elt in node.elts}
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                return not bool(_eval_node(node.operand))
            if isinstance(node, ast.BoolOp):
                if isinstance(node.op, ast.And):
                    return all(bool(_eval_node(v)) for v in node.values)
                if isinstance(node.op, ast.Or):
                    return any(bool(_eval_node(v)) for v in node.values)
            if isinstance(node, ast.Compare):
                left = _eval_node(node.left)
                for op_node, comparator in zip(node.ops, node.comparators):
                    fn = ops.get(type(op_node))
                    if fn is None:
                        raise ValueError("Unsupported comparison operator")
                    right = _eval_node(comparator)
                    if not fn(left, right):
                        return False
                    left = right
                return True
            raise ValueError(f"Disallowed expression node: {type(node).__name__}")

        try:
            tree = ast.parse(precondition, mode="eval")
            return bool(_eval_node(tree))
        except Exception:
            return False

    async def _execute_python(
        self,
        code: str,
        params: dict,
        context: dict,
    ) -> dict:
        import tempfile

        script = f"""
import json
import sys

params = {json.dumps(params)}
context = {json.dumps(context)}

result = {{"success": False, "output": None, "error": None}}

try:
{chr(10).join('    ' + line for line in code.split(chr(10)))}

    if 'result' not in locals():
        result = {{"success": True, "output": "Code executed"}}
except Exception as e:
    result = {{"success": False, "error": str(e)}}

print(json.dumps(result))
"""

        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write(script)
            script_path = f.name

        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)

            if proc.returncode == 0:
                output = stdout.decode().strip()
                last_line = output.split("\n")[-1]
                try:
                    return json.loads(last_line)
                except json.JSONDecodeError:
                    return {"success": True, "output": output}
            return {"success": False, "error": stderr.decode()}

        except asyncio.TimeoutError:
            return {"success": False, "error": "Execution timeout"}
        except Exception as e:
            return {"success": False, "error": str(e)}
        finally:
            try:
                os.unlink(script_path)
            except Exception:
                pass

    async def _execute_javascript(self, code: str, params: dict, context: dict) -> dict:
        import tempfile

        script = f"""
const params = {json.dumps(params)};
const context = {json.dumps(context)};

let result = {{success: false, output: null, error: null}};

try {{
{chr(10).join('    ' + line for line in code.split(chr(10)))}
    if (!result) result = {{success: true, output: "Code executed"}};
}} catch (e) {{
    result = {{success: false, error: e.message}};
}}

console.log(JSON.stringify(result));
"""

        with tempfile.NamedTemporaryFile(mode="w", suffix=".js", delete=False) as f:
            f.write(script)
            script_path = f.name

        try:
            proc = await asyncio.create_subprocess_exec(
                "node",
                script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)

            if proc.returncode == 0:
                output = stdout.decode().strip()
                last_line = output.split("\n")[-1]
                try:
                    return json.loads(last_line)
                except json.JSONDecodeError:
                    return {"success": True, "output": output}
            return {"success": False, "error": stderr.decode()}

        except asyncio.TimeoutError:
            return {"success": False, "error": "Execution timeout"}
        except Exception as e:
            return {"success": False, "error": str(e)}
        finally:
            try:
                os.unlink(script_path)
            except Exception:
                pass

    async def _execute_steps(
        self,
        steps: list[dict],
        params: dict,
        context: dict,
        user_id: str = "default",
    ) -> dict:
        results = []
        for i, step in enumerate(steps):
            action = step.get("action")
            step_params = {**params, **step.get("parameters", {})}
            if action == "call_skill":
                sub_result = await self.execute_skill(
                    step["skill_id"], step_params, context, user_id=user_id
                )
                results.append(sub_result)
                if not sub_result["success"]:
                    return {
                        "success": False,
                        "error": f"Step {i+1} failed: {sub_result.get('error')}",
                        "step_results": results,
                    }
        return {"success": True, "output": results}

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
            "total_skills": len(self._store),
            "categories": len(self._skill_index),
            "skills_by_category": {k: len(v) for k, v in self._skill_index.items()},
            "total_executions": sum(s.get("execution_count", 0) for s in self._store.values()),
            "total_successes": sum(s.get("success_count", 0) for s in self._store.values()),
        }

    async def health_check(self) -> dict:
        return {"healthy": self._initialized, "skills": len(self._store)}


__all__ = [
    "ProceduralMemory",
    "ProceduralConfig",
]
