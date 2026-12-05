"""
JARVIS OMEGA - Hardened Self-Evolution, Script Absorber & Dynamic UI Mutator
=============================================================================
Integrates v5 Voice UI/Hologram mutation and Script/Skill absorption into the
canonical SecurityGovernanceEngine, WorkspaceManager, and PluginSandbox stack:
1. Validates all UI mutations against strict hex colors and allowed 3D shapes
   (eliminating arbitrary raw HTML/CSS XSS injection).
2. Validates absorbed scripts & generated skills via strict AST security policy,
   confines paths inside WorkspaceManager, and executes absorbed skill handlers
   inside isolated PluginSandbox subprocesses.
"""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("jarvis.core.self_evolution")

VALID_HOLOGRAM_SHAPES: frozenset[str] = frozenset({
    "sphere_rings",
    "dna_helix",
    "arc_reactor",
    "matrix_cube",
})

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")

_SAFE_SKILL_IMPORTS: frozenset[str] = frozenset({
    "math",
    "statistics",
    "random",
    "json",
    "re",
    "datetime",
    "time",
    "itertools",
    "functools",
    "collections",
    "decimal",
    "fractions",
    "hashlib",
    "uuid",
    "base64",
    "string",
    "textwrap",
    "typing",
    "dataclasses",
    "enum",
    "copy",
})

_BLOCKED_AST_CALLS: frozenset[str] = frozenset({
    "eval",
    "exec",
    "compile",
    "__import__",
    "open",
    "breakpoint",
    "globals",
    "locals",
    "vars",
    "getattr",
    "setattr",
    "delattr",
})


def inspect_python_ast(source_code: str) -> dict[str, Any]:
    """Parse Python source, enforce fail-closed AST safety rules, and list exported symbols."""
    tree = ast.parse(source_code)
    functions: list[dict[str, Any]] = []
    classes: list[dict[str, Any]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top_mod = alias.name.split(".", 1)[0]
                if top_mod not in _SAFE_SKILL_IMPORTS:
                    raise PermissionError(f"Blocked unsafe import in skill code: '{alias.name}'")
        elif isinstance(node, ast.ImportFrom):
            top_mod = (node.module or "").split(".", 1)[0]
            if not top_mod or top_mod not in _SAFE_SKILL_IMPORTS:
                raise PermissionError(f"Blocked unsafe import-from in skill code: '{node.module}'")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _BLOCKED_AST_CALLS:
                raise PermissionError(f"Blocked unsafe builtin call in skill code: '{node.func.id}()'")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                if node.attr not in {"__doc__", "__name__"}:
                    raise PermissionError(f"Blocked dunder attribute access in skill code: '{node.attr}'")
        elif isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            args = [a.arg for a in node.args.args]
            doc = ast.get_docstring(node) or ""
            functions.append({"name": node.name, "args": args, "doc": doc[:160]})
        elif isinstance(node, ast.ClassDef):
            methods = [n.name for n in node.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
            classes.append({"name": node.name, "methods": methods})

    return {"functions": functions, "classes": classes}


class SelfEvolutionEngine:
    """Hardened dynamic UI/Hologram mutator and sandboxed script/skill absorber."""

    def __init__(
        self,
        custom_skills_dir: str | Path | None = None,
        ui_override_path: str | Path | None = None,
    ) -> None:
        from tools.builtin.file_tools import get_workspace

        data_dir = Path(os.getenv("JARVIS_DATA_DIR", "./data")).resolve()
        data_dir.mkdir(parents=True, exist_ok=True)
        ws_root = get_workspace().workspace_root
        self.custom_skills_dir = Path(custom_skills_dir) if custom_skills_dir else (ws_root / "dynamic_skills")
        self.custom_skills_dir.mkdir(parents=True, exist_ok=True)
        self.ui_override_path = Path(ui_override_path) if ui_override_path else (data_dir / "ui_theme_override.json")
        self.ui_override_path.parent.mkdir(parents=True, exist_ok=True)
        self._dynamic_skills: dict[str, dict[str, Any]] = {}
        self.load_all_absorbed_skills()

    @staticmethod
    def _sanitize_slug(raw: str) -> str:
        cleaned = re.sub(r"[^a-z0-9_]", "_", (raw or "").strip().lower()).strip("_")
        if not cleaned or not cleaned[0].isalpha():
            cleaned = f"skill_{cleaned or 'mod'}"
        cleaned = cleaned[:48]
        if not _SLUG_RE.match(cleaned):
            cleaned = f"skill_{uuid.uuid4().hex[:8]}"
        return cleaned

    def _run_skill_function_sandboxed(
        self,
        plugin_path: Path,
        slug: str,
        func_name: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """Run an absorbed skill function inside an isolated PluginSandbox subprocess."""
        from plugins.manifest import PluginManifest
        from plugins.sandbox import PluginSandbox

        manifest = PluginManifest(
            name=f"evo_{slug}",
            version="1.0.0",
            description=f"Sandboxed absorbed skill {slug}",
            author="jarvis_evolution",
            permissions=[],
        )
        source_code = plugin_path.read_text(encoding="utf-8")
        inspect_python_ast(source_code)
        runner_code = (
            f"{source_code}\n\n"
            f"_target_fn = locals().get({func_name!r})\n"
            f"if not callable(_target_fn):\n"
            f"    raise AttributeError('Function not found')\n"
            f"_call_args = kwargs if isinstance(kwargs, dict) else {{}}\n"
            f"output = _target_fn(**_call_args)\n"
        )
        sandbox = PluginSandbox(manifest, plugin_path.parent)
        res = sandbox.execute_in_subprocess(
            runner_code,
            context={"kwargs": dict(params or {})},
            timeout_seconds=12.0,
            max_memory_mb=128,
        )
        return {"ok": True, "skill": f"{slug}.{func_name}", "result": res.get("output")}

    def _register_skill_file(
        self,
        plugin_path: Path,
        slug: str,
        ast_info: dict[str, Any],
        override_desc: str = "",
    ) -> list[str]:
        """Register validated top-level functions cleanly without overwriting core tools."""
        from tools.tool_registry import ToolMetadata, get_tool_registry

        registry = get_tool_registry()
        registered: list[str] = []

        for fn_meta in ast_info.get("functions", []):
            fn_name = fn_meta["name"]
            skill_key = f"{slug}.{fn_name}"
            if registry.has_tool(skill_key):
                existing = registry.get_entry(skill_key)
                if existing and existing.metadata.category != "evolution":
                    skill_key = f"custom_{skill_key}"

            desc = (override_desc or fn_meta.get("doc") or f"Absorbed skill {skill_key}")[:200]

            async def _handler(
                params: dict[str, Any],
                _p: Path = plugin_path,
                _s: str = slug,
                _f: str = fn_name,
            ) -> dict[str, Any]:
                return await asyncio.to_thread(
                    self._run_skill_function_sandboxed,
                    _p,
                    _s,
                    _f,
                    params,
                )

            registry.register(
                skill_key,
                _handler,
                ToolMetadata(
                    name=skill_key,
                    description=desc,
                    category="evolution",
                    requires_approval=True,
                ),
            )
            self._dynamic_skills[skill_key] = {
                "name": skill_key,
                "module": slug,
                "function": fn_name,
                "args": fn_meta.get("args", []),
                "description": desc,
                "file_path": str(plugin_path),
            }
            registered.append(skill_key)
        return registered

    def absorb_script(self, script_path: str, custom_name: str = "") -> dict[str, Any]:
        """Safely inspect, copy into dynamic_skills, and register a workspace Python script."""
        from tools.builtin.file_tools import get_workspace

        resolved = get_workspace().resolve_path(script_path)
        if not resolved.exists() or not resolved.is_file():
            return {"ok": False, "error": f"Script not found in workspace: {script_path}"}
        if resolved.suffix.lower() != ".py":
            return {"ok": False, "error": "Only .py scripts can be absorbed"}
        if resolved.stat().st_size > 256 * 1024:
            return {"ok": False, "error": "Script exceeds 256KB evolution limit"}

        raw_code = resolved.read_text(encoding="utf-8", errors="ignore")
        try:
            ast_info = inspect_python_ast(raw_code)
        except (SyntaxError, PermissionError) as exc:
            return {"ok": False, "error": str(exc)}

        if not ast_info.get("functions"):
            return {"ok": False, "error": "Script must define at least one public function"}

        slug = self._sanitize_slug(custom_name or resolved.stem)
        dest_path = (self.custom_skills_dir / f"absorbed_{slug}.py").resolve()
        if not dest_path.is_relative_to(self.custom_skills_dir.resolve()):
            return {"ok": False, "error": "Invalid target path for absorbed skill"}

        dest_path.write_text(raw_code, encoding="utf-8")
        loaded = self._register_skill_file(dest_path, slug, ast_info)
        return {
            "ok": True,
            "absorbed_from": str(resolved),
            "plugin_saved_at": str(dest_path),
            "new_skills_registered": loaded,
            "total_dynamic_skills": len(self._dynamic_skills),
        }

    def absorb_code_string(self, skill_name: str, python_code: str, description: str = "") -> dict[str, Any]:
        """Validate AST and register Python skill source code inside workspace dynamic_skills."""
        if not python_code or len(python_code.encode("utf-8")) > 256 * 1024:
            return {"ok": False, "error": "Python skill code missing or exceeds 256KB limit"}

        try:
            ast_info = inspect_python_ast(python_code)
        except (SyntaxError, PermissionError) as exc:
            return {"ok": False, "error": f"Blocked skill code: {exc}"}

        if not ast_info.get("functions"):
            return {"ok": False, "error": "Skill code must define at least one public function"}

        slug = self._sanitize_slug(skill_name)
        dest_path = (self.custom_skills_dir / f"absorbed_{slug}.py").resolve()
        dest_path.write_text(python_code, encoding="utf-8")
        loaded = self._register_skill_file(dest_path, slug, ast_info, override_desc=description)
        return {
            "ok": True,
            "skill_module": slug,
            "registered": loaded,
            "total_dynamic_skills": len(self._dynamic_skills),
        }

    async def create_and_absorb_skill_from_prompt(self, feature_request: str) -> dict[str, Any]:
        """Generate a safe Python skill from natural language, AST-validate it, and register it."""
        from core.inference_providers import get_inference_manager

        mgr = get_inference_manager()
        prompt = (
            "Write a clean, self-contained Python module implementing the requested capability:\n"
            f'"{feature_request}"\n\n'
            "Rules:\n"
            "1. Define 1 or 2 clear top-level functions with type hints and docstrings.\n"
            "2. Return ONLY valid Python code (no markdown fences, no explanations).\n"
            f"3. Only import from pure stdlib: {', '.join(sorted(_SAFE_SKILL_IMPORTS))}.\n"
        )
        raw = await mgr.complete([{"role": "user", "content": prompt}])
        lines = (raw or "").strip().splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        clean_code = "\n".join(lines).strip()
        slug = f"voice_skill_{uuid.uuid4().hex[:8]}"
        return self.absorb_code_string(slug, clean_code, description=feature_request[:140])

    def load_all_absorbed_skills(self) -> list[str]:
        loaded: list[str] = []
        if not self.custom_skills_dir.exists():
            return loaded
        for fn in sorted(self.custom_skills_dir.glob("absorbed_*.py")):
            slug = fn.stem[len("absorbed_"):]
            try:
                raw_code = fn.read_text(encoding="utf-8")
                ast_info = inspect_python_ast(raw_code)
                loaded.extend(self._register_skill_file(fn.resolve(), slug, ast_info))
            except Exception as exc:
                logger.warning(f"Skipped unsafe/invalid absorbed skill '{fn.name}': {exc}")
        return loaded

    def list_dynamic_skills(self) -> list[dict[str, Any]]:
        return list(self._dynamic_skills.values())

    # ------------------------------------------------------------------
    # Dynamic UI & 3D Hologram Theme/Shape Mutator (XSS-safe)
    # ------------------------------------------------------------------

    @staticmethod
    def _default_ui_state() -> dict[str, Any]:
        return {
            "title": "JARVIS OMEGA",
            "primary_color": "#00d4ff",
            "accent_color": "#0099cc",
            "bg_color": "#0a0a0f",
            "hologram_shape": "sphere_rings",
            "preset_name": "default_cyan",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def get_ui_state(self) -> dict[str, Any]:
        state = self._default_ui_state()
        if self.ui_override_path.exists():
            try:
                saved = json.loads(self.ui_override_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    state.update(self._validate_ui_patch(saved))
                    if "updated_at" in saved:
                        state["updated_at"] = str(saved["updated_at"])
            except Exception as exc:
                logger.warning(f"Failed loading UI override state: {exc}")
        return state

    @staticmethod
    def _validate_ui_patch(patch: dict[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        if isinstance(patch.get("title"), str) and patch["title"].strip():
            clean["title"] = re.sub(r"[<>]", "", patch["title"].strip())[:64]
        for color_key in ("primary_color", "accent_color", "bg_color"):
            val = str(patch.get(color_key) or "").strip()
            if _HEX_COLOR_RE.match(val):
                clean[color_key] = val.lower()
        shape = str(patch.get("hologram_shape") or "").strip().lower()
        if shape in VALID_HOLOGRAM_SHAPES:
            clean["hologram_shape"] = shape
        if isinstance(patch.get("preset_name"), str) and patch["preset_name"].strip():
            clean["preset_name"] = re.sub(r"[^a-z0-9_-]", "_", patch["preset_name"].lower())[:40]
        return clean

    @staticmethod
    def quick_voice_ui_preset(text: str) -> Optional[dict[str, Any]]:
        """Instant offline preset matcher for spoken/typed UI & 3D hologram commands."""
        low = (text or "").lower()
        patch: dict[str, Any] = {}

        if any(k in low for k in ("iron man", "gold", "mark 85", "sona")):
            patch.update({
                "primary_color": "#f59e0b",
                "accent_color": "#ef4444",
                "bg_color": "#120705",
                "preset_name": "iron_man_gold",
            })
        elif any(k in low for k in ("green", "matrix", "emerald", "hara")):
            patch.update({
                "primary_color": "#00ff88",
                "accent_color": "#10b981",
                "bg_color": "#03120b",
                "preset_name": "matrix_emerald",
            })
        elif any(k in low for k in ("ultron", "crimson", "red theme", "lal")):
            patch.update({
                "primary_color": "#ff3344",
                "accent_color": "#f97316",
                "bg_color": "#120406",
                "preset_name": "ultron_crimson",
            })
        elif any(k in low for k in ("purple", "nebula", "violet")):
            patch.update({
                "primary_color": "#b866ff",
                "accent_color": "#7c3aed",
                "bg_color": "#0b0514",
                "preset_name": "nebula_purple",
            })
        elif any(k in low for k in ("cyan", "blue", "neela", "default theme")):
            patch.update({
                "primary_color": "#00d4ff",
                "accent_color": "#0099cc",
                "bg_color": "#0a0a0f",
                "preset_name": "default_cyan",
            })

        if "arc reactor" in low or "reactor" in low:
            patch["hologram_shape"] = "arc_reactor"
        elif "dna" in low or "helix" in low:
            patch["hologram_shape"] = "dna_helix"
        elif "cube" in low or "box" in low or "tesseract" in low:
            patch["hologram_shape"] = "matrix_cube"
        elif "sphere" in low or "globe" in low or "orb" in low:
            patch["hologram_shape"] = "sphere_rings"

        return patch if patch else None

    async def mutate_ui_from_instruction(self, instruction: str) -> dict[str, Any]:
        """Mutate HUD colors and 3D hologram geometry from natural language safely."""
        current = self.get_ui_state()
        quick = self.quick_voice_ui_preset(instruction)
        mode = "instant_preset"
        if quick:
            current.update(quick)
        else:
            mode = "llm_architect"
            try:
                from core.inference_providers import get_inference_manager
                mgr = get_inference_manager()
                prompt = (
                    "You are the UI Theme Architect for JARVIS OMEGA.\n"
                    f"Current UI JSON: {json.dumps(current)}\n"
                    f'User request: "{instruction}"\n'
                    'Return ONLY valid JSON with optional keys: "title", "primary_color" (#RRGGBB), '
                    '"accent_color" (#RRGGBB), "bg_color" (#RRGGBB), '
                    '"hologram_shape" ("sphere_rings"|"dna_helix"|"arc_reactor"|"matrix_cube").'
                )
                raw = await mgr.complete([{"role": "user", "content": prompt}])
                s, e = raw.find("{"), raw.rfind("}") + 1
                parsed = json.loads(raw[s:e]) if s != -1 and e > s else {}
                patch = self._validate_ui_patch(parsed)
                if not patch:
                    return {"ok": False, "error": "Could not derive valid UI theme changes", "ui_state": current}
                current.update(patch)
            except Exception as exc:
                return {"ok": False, "error": f"UI mutation failed: {exc}", "ui_state": current}

        current["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.ui_override_path.write_text(json.dumps(current, indent=2), encoding="utf-8")
        return {"ok": True, "mode": mode, "ui_state": current}

    def reset_ui(self) -> dict[str, Any]:
        if self.ui_override_path.exists():
            self.ui_override_path.unlink(missing_ok=True)
        return {"ok": True, "ui_state": self._default_ui_state()}


_evolution_engine: SelfEvolutionEngine | None = None


def get_evolution_engine() -> SelfEvolutionEngine:
    global _evolution_engine
    if _evolution_engine is None:
        _evolution_engine = SelfEvolutionEngine()
    return _evolution_engine


def reset_evolution_engine() -> None:
    global _evolution_engine
    _evolution_engine = None
