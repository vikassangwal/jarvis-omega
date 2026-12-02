"""
JARVIS OMEGA - Modular Skills & Trace Efficiency Tracker
=========================================================
Inspired by OpenJarvis:
- Load reusable Markdown/JSON skills (Hermes/OpenClaw compatible frontmatter)
- Record real execution traces (latency ms, estimated tokens/sec, provider, model)
- Expose aggregated efficiency/intelligence metrics & learned patterns
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger("jarvis.core.skills_traces")

DEFAULT_SKILLS: dict[str, dict[str, Any]] = {
    "morning-digest": {
        "id": "morning-digest",
        "name": "Morning Digest",
        "description": "Concise daily status across system telemetry, pending tasks, and alerts.",
        "category": "productivity",
        "triggers": ["morning digest", "daily briefing", "brief me"],
        "instructions": "Summarize pending tasks, system CPU/RAM/disk health, and top priorities in bullet points.",
        "source": "builtin",
    },
    "code-assistant": {
        "id": "code-assistant",
        "name": "Code Assistant",
        "description": "Fast focused debugging, code generation, and test verification workflow.",
        "category": "development",
        "triggers": ["debug", "refactor", "fix bug", "write tests"],
        "instructions": "Inspect error tracebacks, make minimal clean patches, and report verification commands.",
        "source": "builtin",
    },
    "research-brief": {
        "id": "research-brief",
        "name": "Research Brief",
        "description": "Structured synthesis with citations and concise executive takeaway.",
        "category": "research",
        "triggers": ["research", "compare", "literature", "deep dive"],
        "instructions": "Compare claims objectively with concrete facts, pros/cons table, and next actions.",
        "source": "builtin",
    },
    "system-doctor": {
        "id": "system-doctor",
        "name": "System Doctor",
        "description": "Diagnose high CPU/RAM processes, open circuit breakers, and connectivity.",
        "category": "ops",
        "triggers": ["diagnose", "system doctor", "health check", "slow system"],
        "instructions": "Inspect psutil metrics, provider circuit states, and pinpoint bottlenecks cleanly.",
        "source": "builtin",
    },
}


@dataclass
class ExecutionTrace:
    id: str
    kind: str
    prompt_preview: str
    provider: str
    model: str
    latency_ms: float
    prompt_tokens_est: int
    completion_tokens_est: int
    tokens_per_sec: float
    success: bool
    error: str | None = None
    skill_used: str | None = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, round(len(text) / 4))


class SkillRegistry:
    """Loads built-in, JSON, and Hermes-style SKILL.md markdown skills from disk."""

    def __init__(self, skills_dir: Path | str | None = None, custom_file: Path | str | None = None):
        root = Path(__file__).resolve().parent.parent.parent
        self.skills_dir = Path(skills_dir) if skills_dir else (root / "skills")
        data_dir = Path(__file__).resolve().parent.parent / "data"
        self.custom_file = Path(custom_file) if custom_file else (data_dir / "custom_skills.json")
        self._skills: dict[str, dict[str, Any]] = {}
        self.reload()

    def _parse_skill_md(self, path: Path) -> dict[str, Any] | None:
        try:
            content = path.read_text(encoding="utf-8")
            name = path.parent.name if path.name.lower() == "skill.md" else path.stem
            description = ""
            instructions = content.strip()
            fm = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
            if fm:
                header, body = fm.group(1), fm.group(2)
                instructions = body.strip()
                for line in header.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        k, v = k.strip().lower(), v.strip().strip("\"'")
                        if k == "name" and v:
                            name = v
                        elif k == "description":
                            description = v
            sid = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-") or path.stem
            return {
                "id": sid,
                "name": name,
                "description": description or f"Skill loaded from {path.name}",
                "category": "markdown",
                "triggers": [sid.replace("-", " ")],
                "instructions": instructions[:4000],
                "source": str(path),
            }
        except Exception as exc:
            logger.warning(f"Failed parsing skill file {path}: {exc}")
            return None

    def reload(self) -> None:
        self._skills = {k: dict(v) for k, v in DEFAULT_SKILLS.items()}

        if self.skills_dir.exists():
            for md_file in sorted(self.skills_dir.rglob("*.md")):
                parsed = self._parse_skill_md(md_file)
                if parsed:
                    self._skills[parsed["id"]] = parsed

        if self.custom_file.exists():
            try:
                raw = json.loads(self.custom_file.read_text(encoding="utf-8"))
                for item in raw if isinstance(raw, list) else raw.get("skills", []):
                    if isinstance(item, dict) and item.get("id"):
                        self._skills[item["id"]] = item
            except Exception as exc:
                logger.warning(f"Failed loading custom skills: {exc}")

    def list_skills(self) -> list[dict[str, Any]]:
        return list(self._skills.values())

    def get_skill(self, skill_id: str) -> dict[str, Any] | None:
        return self._skills.get(skill_id)

    def upsert_skill(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValueError("Skill name is required")
        sid = str(data.get("id") or re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-"))
        skill = {
            "id": sid,
            "name": name,
            "description": str(data.get("description") or ""),
            "category": str(data.get("category") or "custom"),
            "triggers": list(data.get("triggers") or [name.lower()]),
            "instructions": str(data.get("instructions") or ""),
            "source": "custom",
        }
        self._skills[sid] = skill
        self.custom_file.parent.mkdir(parents=True, exist_ok=True)
        custom_only = [s for s in self._skills.values() if s.get("source") == "custom"]
        self.custom_file.write_text(json.dumps({"skills": custom_only}, indent=2), encoding="utf-8")
        return skill

    def match_skill(self, text: str) -> dict[str, Any] | None:
        lower = text.lower()
        for skill in self._skills.values():
            for trig in skill.get("triggers") or []:
                if trig and str(trig).lower() in lower:
                    return skill
        return None


class TraceEfficiencyTracker:
    """Records agent/LLM execution traces for latency, tok/s, and success analytics."""

    def __init__(self, storage_path: Path | str | None = None, max_traces: int = 200):
        data_dir = Path(__file__).resolve().parent.parent / "data"
        self.storage_path = Path(storage_path) if storage_path else (data_dir / "traces.json")
        self.max_traces = max_traces
        self._traces: list[ExecutionTrace] = []
        self._load()

    def _load(self) -> None:
        self._traces.clear()
        if self.storage_path.exists():
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for item in raw if isinstance(raw, list) else raw.get("traces", []):
                    self._traces.append(ExecutionTrace(**item))
            except Exception as exc:
                logger.warning(f"Failed loading traces from {self.storage_path}: {exc}")

    def _save(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"traces": [t.to_dict() for t in self._traces[-self.max_traces:]]}
        self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def record(
        self,
        *,
        kind: str = "chat",
        prompt: str = "",
        response: str = "",
        provider: str = "unknown",
        model: str = "unknown",
        latency_ms: float = 0.0,
        success: bool = True,
        error: str | None = None,
        skill_used: str | None = None,
    ) -> ExecutionTrace:
        ptok = _estimate_tokens(prompt)
        ctok = _estimate_tokens(response) if success else 0
        secs = max(latency_ms / 1000.0, 0.001)
        tps = round(ctok / secs, 2) if ctok > 0 else 0.0

        trace = ExecutionTrace(
            id=f"tr_{uuid.uuid4().hex[:10]}",
            kind=kind,
            prompt_preview=prompt[:120],
            provider=provider,
            model=model,
            latency_ms=round(latency_ms, 2),
            prompt_tokens_est=ptok,
            completion_tokens_est=ctok,
            tokens_per_sec=tps,
            success=success,
            error=error,
            skill_used=skill_used,
        )
        self._traces.append(trace)
        if len(self._traces) > self.max_traces:
            self._traces = self._traces[-self.max_traces:]
        self._save()
        return trace

    def list_traces(self, limit: int = 50) -> list[dict[str, Any]]:
        return [t.to_dict() for t in reversed(self._traces[-limit:])]

    def get_summary(self) -> dict[str, Any]:
        total = len(self._traces)
        if total == 0:
            return {
                "total_runs": 0,
                "success_count": 0,
                "success_rate_pct": 100.0,
                "avg_latency_ms": 0.0,
                "avg_tokens_per_sec": 0.0,
                "total_tokens_est": 0,
                "by_provider": {},
            }

        ok_traces = [t for t in self._traces if t.success]
        avg_latency = round(sum(t.latency_ms for t in self._traces) / total, 2)
        tps_vals = [t.tokens_per_sec for t in ok_traces if t.tokens_per_sec > 0]
        avg_tps = round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else 0.0
        total_tok = sum(t.prompt_tokens_est + t.completion_tokens_est for t in self._traces)

        by_provider: dict[str, dict[str, Any]] = {}
        for t in self._traces:
            bucket = by_provider.setdefault(
                t.provider,
                {"runs": 0, "successes": 0, "avg_latency_ms": 0.0, "_lat_sum": 0.0},
            )
            bucket["runs"] += 1
            if t.success:
                bucket["successes"] += 1
            bucket["_lat_sum"] += t.latency_ms

        for bucket in by_provider.values():
            bucket["avg_latency_ms"] = round(bucket.pop("_lat_sum") / bucket["runs"], 2)

        return {
            "total_runs": total,
            "success_count": len(ok_traces),
            "success_rate_pct": round((len(ok_traces) / total) * 100.0, 1),
            "avg_latency_ms": avg_latency,
            "avg_tokens_per_sec": avg_tps,
            "total_tokens_est": total_tok,
            "by_provider": by_provider,
        }


_skill_registry: SkillRegistry | None = None
_efficiency_tracker: TraceEfficiencyTracker | None = None


def get_skill_registry() -> SkillRegistry:
    global _skill_registry
    if _skill_registry is None:
        _skill_registry = SkillRegistry()
    return _skill_registry


def get_efficiency_tracker(storage_path: Path | str | None = None) -> TraceEfficiencyTracker:
    global _efficiency_tracker
    if _efficiency_tracker is None:
        _efficiency_tracker = TraceEfficiencyTracker(storage_path=storage_path)
    return _efficiency_tracker
