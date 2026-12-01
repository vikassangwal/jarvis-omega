"""
JARVIS OMEGA - Procedural Memory
=================================
Skills, procedures, and learned behaviors storage.
Stores executable knowledge: how to perform tasks, use tools, workflows.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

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
    Stores executable knowledge: how to perform tasks, use tools, workflows.
    """

    def __init__(self, config: dict | None = None):
        self.config = ProceduralConfig(**(config or {}))
        self._store: dict[str, Any] = {}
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
                with open(store_file) as f:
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
            with open(store_file, "w") as f:
                json.dump(data, f, default=str)
        except Exception as e:
            logger.error(f"Failed to save procedural store: {e}")

    # -------------------------------------------------------------------------
    # CORE OPERATIONS
    # -------------------------------------------------------------------------

    async def store(self, entry: Any) -> bool:
        """Store procedural skill."""
        skill_id = entry.entry_id

        skill_data = {
            "entry_id": skill_id,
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
            "tags": entry.tags,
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

    async def get_by_id(self, entry_id: str) -> Any | None:
        """Get skill by ID."""
        if entry_id in self._store:
            skill = self._store[entry_id]
            return self._skill_to_entry(skill)
        return None

    def _skill_to_entry(self, skill: dict) -> Any:
        from memory.memory_manager import MemoryEntry
        return MemoryEntry(
            entry_id=skill["entry_id"],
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
            timestamp=skill["timestamp"],
            importance=skill["importance"],
            tags=skill["tags"],
        )

    async def search(
        self,
        query: str,
        limit: int = 10,
        min_importance: float = 0.0,
        tags: list[str] | None = None,
    ) -> list[Any]:
        """Search skills by name, description, or category."""
        from memory.memory_manager import MemoryEntry

        query_lower = query.lower()
        results = []

        for skill_id, skill in self._store.items():
            if skill["importance"] < min_importance:
                continue

            if tags and not any(tag in skill["tags"] for tag in tags):
                continue

            # Search in name, description, category
            searchable = f"{skill['name']} {skill['description']} {skill['category']}".lower()
            if query_lower in searchable:
                results.append(self._skill_to_entry(skill))

        # Sort by relevance (exact matches first), then importance
        results.sort(
            key=lambda e: (
                query_lower in e.metadata.get("skill_name", "").lower(),
                e.importance,
            ),
            reverse=True,
        )

        return results[:limit]

    async def get_by_category(self, category: str, limit: int = 50) -> list[Any]:
        """Get all skills in a category."""
        from memory.memory_manager import MemoryEntry

        skill_ids = self._skill_index.get(category, [])
        skills = []
        for sid in skill_ids[:limit]:
            if sid in self._store:
                skills.append(self._skill_to_entry(self._store[sid]))
        return skills

    async def update(self, entry_id: str, updates: dict) -> bool:
        """Update skill."""
        if entry_id in self._store:
            skill = self._store[entry_id]

            # Handle category change
            old_category = skill["category"]
            new_category = updates.get("category", old_category)

            # Update fields
            for key, value in updates.items():
                if key in skill or key in ["name", "description", "category", "steps", "parameters", "code"]:
                    if key == "category":
                        skill["category"] = value
                    elif key == "name":
                        skill["name"] = value
                    elif key == "description":
                        skill["description"] = value
                    elif key == "steps":
                        skill["steps"] = value
                    elif key == "parameters":
                        skill["parameters"] = value
                    elif key == "code":
                        skill["code"] = value
                    elif key == "language":
                        skill["language"] = value
                    elif key == "examples":
                        skill["examples"] = value
                    elif key == "version":
                        skill["version"] = value
                    elif key == "importance":
                        skill["importance"] = value
                    elif key == "tags":
                        skill["tags"] = value
                    elif key in skill:
                        skill[key] = value

            # Update index if category changed
            if new_category != old_category:
                if skill_id in self._skill_index.get(old_category, []):
                    self._skill_index[old_category].remove(skill_id)
                self._update_index(entry_id, new_category)

            skill["updated_at"] = time.time()
            await self._save_store()
            return True
        return False

    async def delete(self, entry_id: str) -> bool:
        """Delete skill."""
        if entry_id in self._store:
            skill = self._store[entry_id]
            category = skill["category"]
            if category in self._skill_index:
                self._skill_index[category] = [s for s in self._skill_index[category] if s != entry_id]
            del self._store[entry_id]
            await self._save_store()
            return True
        return False

    async def execute_skill(
        self,
        skill_id: str,
        parameters: dict | None = None,
        context: dict | None = None,
    ) -> dict:
        """Execute a stored skill."""
        skill = self._store.get(skill_id)
        if not skill:
            return {"success": False, "error": "Skill not found"}

        # Update execution stats
        skill["execution_count"] = skill.get("execution_count", 0) + 1

        # Prepare execution context
        exec_params = {**skill["parameters"], **(parameters or {})}
        exec_context = {**(context or {}), "skill": skill["name"]}

        # Check preconditions
        for precondition in skill.get("preconditions", []):
            if not self._check_precondition(precondition, exec_context):
                return {"success": False, "error": f"Precondition failed: {precondition}"}

        # Execute based on language
        result = {"success": False, "output": None, "error": None}

        try:
            if skill["language"] == "python" and skill["code"]:
                result = await self._execute_python(skill["code"], exec_params, exec_context)
            elif skill["language"] == "javascript" and skill["code"]:
                result = await self._execute_javascript(skill["code"], exec_params, exec_context)
            elif skill["steps"]:
                result = await self._execute_steps(skill["steps"], exec_params, exec_context)
            else:
                result = {"success": False, "error": "No executable code or steps"}

        except Exception as e:
            result = {"success": False, "error": str(e)}

        # Update success stats
        if result["success"]:
            skill["success_count"] = skill.get("success_count", 0) + 1
        skill["success_rate"] = skill.get("success_count", 0) / max(1, skill.get("execution_count", 1))

        await self._save_store()
        return result

    def _check_precondition(self, precondition: str, context: dict) -> bool:
        """Check if precondition is met."""
        # Simple evaluation - in production, use a proper expression evaluator
        try:
            return eval(precondition, {"__builtins__": {}}, context)
        except Exception:
            return False

    async def _execute_python(
        self,
        code: str,
        params: dict,
        context: dict,
    ) -> dict:
        """Execute Python code."""
        import subprocess
        import tempfile

        # Prepare execution script
        script = f"""
import json
import sys

params = {json.dumps(params)}
context = {json.dumps(context)}

result = {{"success": False, "output": None, "error": None}}

try:
    # User code
{chr(10).join('    ' + line for line in code.split(chr(10)))}

    # If code doesn't set result, capture last expression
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
                sys.executable, script_path,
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
        """Execute JavaScript code (Node.js)."""
        import subprocess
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
                "node", script_path,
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
    ) -> dict:
        """Execute procedural steps."""
        results = []
        for i, step in enumerate(steps):
            action = step.get("action")
            step_params = {**params, **step.get("parameters", {})}

            if action == "call_skill":
                sub_result = await self.execute_skill(step["skill_id"], step_params, context)
                results.append(sub_result)
                if not sub_result["success"]:
                    return {"success": False, "error": f"Step {i+1} failed: {sub_result.get('error')}", "step_results": results}

        return {"success": True, "output": results}

    async def get_recent(self, limit: int = 10) -> list[Any]:
        skills = list(self._store.values())
        skills.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        return [self._skill_to_entry(s) for s in skills[:limit]]

    async def get_consolidation_candidates(
        self,
        limit: int = 100,
        min_importance: float = 0.7,
    ) -> list[Any]:
        candidates = []
        for skill in self._store.values():
            if skill["importance"] >= min_importance:
                candidates.append(self._skill_to_entry(skill))
        candidates.sort(key=lambda e: e.importance, reverse=True)
        return candidates[:limit]

    async def get_stats(self) -> dict:
        return {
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