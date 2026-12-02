"""
JARVIS OMEGA - Scheduled Agents & Background Routines
===================================================
Lightweight persistent task scheduler inspired by OpenJarvis
(`morning_digest`, `monitor_operative`, custom interval/cron jobs).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

logger = logging.getLogger("jarvis.core.scheduler")

SCHEDULE_PRESETS: dict[str, dict[str, Any]] = {
    "morning_digest": {
        "id": "morning_digest",
        "name": "Morning Digest",
        "description": "Summarize system health, pending tasks, and recent alerts via active LLM.",
        "preset_type": "morning_digest",
        "interval_seconds": 86400,
        "prompt": "Give a crisp morning briefing based on system health, pending tasks, and recent alerts.",
        "enabled": False,
    },
    "monitor_operative": {
        "id": "monitor_operative",
        "name": "Monitor Operative",
        "description": "Check CPU, memory, disk, and inference circuit breakers, emitting alerts on anomalies.",
        "preset_type": "monitor_operative",
        "interval_seconds": 300,
        "prompt": "Inspect live system telemetry and provider circuit breakers for bottlenecks.",
        "enabled": False,
    },
    "trace_digest": {
        "id": "trace_digest",
        "name": "Efficiency & Trace Digest",
        "description": "Analyze recent latency/tokens-per-sec execution traces and recommend faster routes.",
        "preset_type": "trace_digest",
        "interval_seconds": 3600,
        "prompt": "Summarize agent execution speed, success rates, and model efficiency metrics.",
        "enabled": False,
    },
}


@dataclass
class ScheduledRoutine:
    id: str
    name: str
    description: str = ""
    preset_type: str = "custom_prompt"
    interval_seconds: int = 3600
    prompt: str = ""
    enabled: bool = True
    last_run_at: float | None = None
    next_run_at: float | None = None
    last_status: str = "never"
    last_output: str = ""
    run_count: int = 0
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AgentScheduler:
    """Async background routine runner with JSON persistence and instant presets."""

    def __init__(
        self,
        storage_path: Path | str | None = None,
        orchestrator: Any = None,
        metrics_collector: Callable[[], dict[str, Any]] | None = None,
        notifier: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
    ):
        default_dir = Path(__file__).resolve().parent.parent / "data"
        self.storage_path = Path(storage_path) if storage_path else (default_dir / "schedules.json")
        self.orchestrator = orchestrator
        self.metrics_collector = metrics_collector
        self.notifier = notifier
        self._routines: dict[str, ScheduledRoutine] = {}
        self._task: asyncio.Task | None = None
        self._running = False
        self._load()

    def attach(
        self,
        *,
        orchestrator: Any = None,
        metrics_collector: Callable[[], dict[str, Any]] | None = None,
        notifier: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
    ) -> None:
        if orchestrator is not None:
            self.orchestrator = orchestrator
        if metrics_collector is not None:
            self.metrics_collector = metrics_collector
        if notifier is not None:
            self.notifier = notifier

    def _load(self) -> None:
        self._routines.clear()
        if self.storage_path.exists():
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for item in raw if isinstance(raw, list) else raw.get("schedules", []):
                    r = ScheduledRoutine(**item)
                    self._routines[r.id] = r
            except Exception as exc:
                logger.warning(f"Failed loading schedules from {self.storage_path}: {exc}")

        if not self._routines:
            for pid, preset in SCHEDULE_PRESETS.items():
                self._routines[pid] = ScheduledRoutine(
                    id=preset["id"],
                    name=preset["name"],
                    description=preset["description"],
                    preset_type=preset["preset_type"],
                    interval_seconds=preset["interval_seconds"],
                    prompt=preset["prompt"],
                    enabled=preset["enabled"],
                )

    def _save(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schedules": [r.to_dict() for r in self._routines.values()]}
        self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_presets(self) -> list[dict[str, Any]]:
        return [dict(v) for v in SCHEDULE_PRESETS.values()]

    def list_schedules(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in self._routines.values()]

    def get_schedule(self, schedule_id: str) -> dict[str, Any] | None:
        r = self._routines.get(schedule_id)
        return r.to_dict() if r else None

    def upsert_schedule(self, data: dict[str, Any]) -> dict[str, Any]:
        preset_id = data.get("preset")
        base = dict(SCHEDULE_PRESETS.get(str(preset_id), {})) if preset_id else {}
        sid = str(data.get("id") or base.get("id") or f"sched_{uuid.uuid4().hex[:8]}")
        existing = self._routines.get(sid)
        interval = max(15, int(data.get("interval_seconds") or (existing.interval_seconds if existing else base.get("interval_seconds", 3600))))
        enabled = bool(data["enabled"]) if "enabled" in data else (existing.enabled if existing else True)
        now = time.time()

        routine = ScheduledRoutine(
            id=sid,
            name=str(data.get("name") or (existing.name if existing else base.get("name", sid))),
            description=str(data.get("description") if "description" in data else (existing.description if existing else base.get("description", ""))),
            preset_type=str(data.get("preset_type") or (existing.preset_type if existing else base.get("preset_type", "custom_prompt"))),
            interval_seconds=interval,
            prompt=str(data.get("prompt") if "prompt" in data else (existing.prompt if existing else base.get("prompt", ""))),
            enabled=enabled,
            last_run_at=existing.last_run_at if existing else None,
            next_run_at=(now + interval) if enabled else None,
            last_status=existing.last_status if existing else "never",
            last_output=existing.last_output if existing else "",
            run_count=existing.run_count if existing else 0,
            created_at=existing.created_at if existing else now,
        )
        self._routines[sid] = routine
        self._save()
        return routine.to_dict()

    def update_schedule(self, schedule_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        r = self._routines.get(schedule_id)
        if not r:
            return None
        if "name" in patch and patch["name"] is not None:
            r.name = str(patch["name"])
        if "description" in patch and patch["description"] is not None:
            r.description = str(patch["description"])
        if "prompt" in patch and patch["prompt"] is not None:
            r.prompt = str(patch["prompt"])
        if "interval_seconds" in patch and patch["interval_seconds"] is not None:
            r.interval_seconds = max(15, int(patch["interval_seconds"]))
        if "enabled" in patch and patch["enabled"] is not None:
            r.enabled = bool(patch["enabled"])
            r.next_run_at = (time.time() + r.interval_seconds) if r.enabled else None
        self._save()
        return r.to_dict()

    def delete_schedule(self, schedule_id: str) -> bool:
        if schedule_id not in self._routines:
            return False
        del self._routines[schedule_id]
        self._save()
        return True

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="jarvis-scheduler")
        logger.info(f"AgentScheduler started ({len(self._routines)} routines)")

    async def stop(self) -> None:
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _loop(self) -> None:
        while self._running:
            try:
                now = time.time()
                due = [
                    r for r in list(self._routines.values())
                    if r.enabled and (r.next_run_at is None or r.next_run_at <= now)
                ]
                for routine in due:
                    await self.run_now(routine.id)
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error(f"Scheduler loop error: {exc}")
                await asyncio.sleep(10)

    async def run_now(self, schedule_id: str) -> dict[str, Any]:
        routine = self._routines.get(schedule_id)
        if not routine:
            raise KeyError(f"Schedule '{schedule_id}' not found")

        now = time.time()
        output = ""
        status = "success"
        try:
            if routine.preset_type == "monitor_operative":
                metrics = self.metrics_collector() if self.metrics_collector else {}
                from core.circuit_breaker import get_circuit_breaker_registry
                cbs = get_circuit_breaker_registry().get_all_status()
                open_cbs = [k for k, v in cbs.items() if v.get("state") == "open"]
                cpu = metrics.get("cpu_percent", "?")
                mem = metrics.get("memory_percent", "?")
                disk = metrics.get("disk_percent", "?")
                output = f"CPU {cpu}%, Memory {mem}%, Disk {disk}%"
                if open_cbs:
                    output += f" | Open circuit breakers: {', '.join(open_cbs)}"
                    status = "warning"
            elif routine.preset_type == "trace_digest":
                from core.skills_and_traces import get_efficiency_tracker
                stats = get_efficiency_tracker().get_summary()
                output = (
                    f"Traces: {stats['total_runs']}, Success Rate: {stats['success_rate_pct']}%, "
                    f"Avg Latency: {stats['avg_latency_ms']} ms, Avg Throughput: {stats['avg_tokens_per_sec']} tok/s"
                )
            elif routine.preset_type == "morning_digest":
                metrics = self.metrics_collector() if self.metrics_collector else {}
                tasks_path = self.storage_path.parent / "tasks.json"
                tasks = []
                if tasks_path.exists():
                    try:
                        tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
                    except Exception:
                        tasks = []
                pending = [t.get("title", "") for t in tasks if t.get("status") not in ("completed", "done")][:5]
                summary_ctx = (
                    f"System: CPU {metrics.get('cpu_percent', '?')}%, RAM {metrics.get('memory_percent', '?')}%, "
                    f"Disk {metrics.get('disk_percent', '?')}%. "
                    f"Pending tasks ({len(pending)}): {', '.join(pending) if pending else 'None'}."
                )
                if self.orchestrator:
                    try:
                        res = await self.orchestrator.chat(
                            f"{routine.prompt}\n\nContext: {summary_ctx}",
                            {"schedule_id": routine.id},
                            stream=False,
                        )
                        output = res.get("response") if isinstance(res, dict) else str(res)
                    except Exception as llm_exc:
                        output = f"{summary_ctx} (LLM unavailable: {llm_exc})"
                else:
                    output = summary_ctx
            else:
                if self.orchestrator and routine.prompt:
                    res = await self.orchestrator.chat(routine.prompt, {"schedule_id": routine.id}, stream=False)
                    output = res.get("response") if isinstance(res, dict) else str(res)
                else:
                    output = f"Executed routine '{routine.name}'"
        except Exception as exc:
            status = "error"
            output = f"Error: {exc}"

        routine.last_run_at = now
        routine.next_run_at = (now + routine.interval_seconds) if routine.enabled else None
        routine.last_status = status
        routine.last_output = str(output)[:1200]
        routine.run_count += 1
        self._save()

        if self.notifier:
            try:
                await self.notifier({
                    "id": f"sched_{routine.id}_{int(now)}",
                    "level": "warning" if status in ("warning", "error") else "info",
                    "title": f"Scheduled Routine: {routine.name}",
                    "message": routine.last_output[:300],
                    "timestamp": now,
                    "source": "scheduler",
                    "data": {"schedule_id": routine.id, "status": status},
                })
            except Exception:
                pass

        return routine.to_dict()


_scheduler: AgentScheduler | None = None


def get_scheduler(storage_path: Path | str | None = None) -> AgentScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AgentScheduler(storage_path=storage_path)
    return _scheduler
