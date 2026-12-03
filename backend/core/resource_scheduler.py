"""
JARVIS OMEGA - 8 GB RAM Adaptive Resource Scheduler
====================================================
Hardware-aware resource profiling, lazy model load/unload tracking,
idle Ollama model eviction, RAM-pressure concurrency throttling,
smart local/cloud model routing, and offline deferred task queueing.
"""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from enum import Enum
import logging
import shutil
import socket
import subprocess
import time
from typing import Any, AsyncIterator, Callable, Optional
import uuid

import psutil

try:
    import httpx
except ImportError:  # pragma: no cover - optional runtime dependency
    httpx = None  # type: ignore[assignment]

logger = logging.getLogger("jarvis.core.resource_scheduler")


# =============================================================================
# PROFILES & DATA MODELS
# =============================================================================

class ResourceProfile(str, Enum):
    """Hardware resource profiles for adaptive scheduling."""

    LIGHTWEIGHT_8GB = "lightweight_8gb"
    BALANCED_16GB = "balanced_16gb"
    PERFORMANCE_GPU = "performance_gpu"


LIGHTWEIGHT_LLM_CANDIDATES: tuple[str, ...] = (
    "qwen2.5:3b",
    "llama3.2:3b",
    "phi3:mini",
)
BALANCED_LLM_CANDIDATES: tuple[str, ...] = (
    "llama3.2:latest",
    "qwen2.5:7b",
    "qwen2.5:3b",
)
PERFORMANCE_GPU_LLM_CANDIDATES: tuple[str, ...] = (
    "qwen2.5:14b",
    "deepseek-r1:latest",
    "llama3.2:latest",
)


@dataclass
class HardwareSnapshot:
    """Point-in-time hardware telemetry."""

    cpu_count: int
    total_ram_gb: float
    available_ram_gb: float
    ram_percent: float
    gpu_available: bool = False
    gpu_name: str = "None"
    gpu_vram_gb: float = 0.0
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResourceBudget:
    """Computed concurrency and model recommendations for the current host."""

    profile: ResourceProfile
    total_ram_gb: float
    available_ram_gb: float
    ram_percent: float
    cpu_count: int
    gpu_available: bool = False
    gpu_name: str = "None"
    gpu_vram_gb: float = 0.0
    max_concurrent_llm: int = 1
    max_concurrent_tools: int = 2
    under_pressure: bool = False
    critical_pressure: bool = False
    pressure_reason: str = ""
    recommended_llm_model: str = "qwen2.5:3b"
    recommended_llm_candidates: list[str] = field(
        default_factory=lambda: list(LIGHTWEIGHT_LLM_CANDIDATES)
    )
    recommended_stt_model: str = "base"
    recommended_stt_compute_type: str = "int8"
    recommended_stt_device: str = "cpu"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["profile"] = self.profile.value
        return data


@dataclass
class LoadedModelRecord:
    """Tracks a lazily loaded model for idle eviction."""

    model_name: str
    provider: str = "ollama"
    estimated_ram_mb: float = 0.0
    loaded_at: float = field(default_factory=time.time)
    last_used: float = field(default_factory=time.time)
    use_count: int = 1
    pinned: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ModelSelection:
    """Model routing decision returned by AdaptiveResourceScheduler."""

    model_name: str
    provider: str
    device: str = "cpu"
    compute_type: str | None = None
    is_cloud: bool = False
    deferred: bool = False
    deferred_task_id: str | None = None
    reason: str = ""
    profile: ResourceProfile = ResourceProfile.LIGHTWEIGHT_8GB

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["profile"] = self.profile.value
        return data


@dataclass
class DeferredTask:
    """Task queued when offline or when memory pressure prevents immediate execution."""

    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    task_type: str = "llm"
    payload: dict[str, Any] = field(default_factory=dict)
    reason: str = "offline"
    priority: int = 0
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# =============================================================================
# ADAPTIVE RESOURCE SCHEDULER
# =============================================================================

class AdaptiveResourceScheduler:
    """
    Adaptive resource scheduler optimized for 8 GB RAM CPU-only machines
    while scaling cleanly to 16 GB+ and GPU-equipped hosts.
    """

    def __init__(
        self,
        *,
        idle_timeout_seconds: float = 300.0,
        ollama_host: str = "http://localhost:11434",
        pressure_ram_percent: float = 80.0,
        pressure_min_free_gb: float = 1.5,
        critical_ram_percent: float = 92.0,
        critical_min_free_gb: float = 0.75,
        hardware_probe: Callable[[], HardwareSnapshot | dict[str, Any]] | None = None,
        connectivity_probe: Callable[[], bool] | None = None,
    ):
        self.idle_timeout_seconds = idle_timeout_seconds
        self.ollama_host = ollama_host.rstrip("/")
        self.pressure_ram_percent = pressure_ram_percent
        self.pressure_min_free_gb = pressure_min_free_gb
        self.critical_ram_percent = critical_ram_percent
        self.critical_min_free_gb = critical_min_free_gb
        self._hardware_probe = hardware_probe
        self._connectivity_probe = connectivity_probe

        self._loaded_models: dict[str, LoadedModelRecord] = {}
        self._deferred_queue: deque[DeferredTask] = deque()
        self._eviction_history: list[dict[str, Any]] = []

        self._active_llm: int = 0
        self._active_tools: int = 0
        self._concurrency_cond: asyncio.Condition | None = None

        self._eviction_task: asyncio.Task | None = None
        self._running = False

    # -------------------------------------------------------------------------
    # HARDWARE DETECTION & BUDGETING
    # -------------------------------------------------------------------------

    def detect_hardware(self) -> HardwareSnapshot:
        """Detect CPU, RAM, and optional GPU without assuming a dedicated GPU."""
        if self._hardware_probe is not None:
            probed = self._hardware_probe()
            if isinstance(probed, HardwareSnapshot):
                return probed
            return HardwareSnapshot(
                cpu_count=int(probed.get("cpu_count", 4)),
                total_ram_gb=float(probed.get("total_ram_gb", 8.0)),
                available_ram_gb=float(probed.get("available_ram_gb", 4.0)),
                ram_percent=float(probed.get("ram_percent", 50.0)),
                gpu_available=bool(probed.get("gpu_available", False)),
                gpu_name=str(probed.get("gpu_name", "None")),
                gpu_vram_gb=float(probed.get("gpu_vram_gb", 0.0)),
            )

        cpu_count = psutil.cpu_count(logical=True) or 2
        vm = psutil.virtual_memory()
        total_ram_gb = round(vm.total / (1024 ** 3), 2)
        available_ram_gb = round(vm.available / (1024 ** 3), 2)
        ram_percent = float(vm.percent)

        gpu_available, gpu_name, gpu_vram_gb = self._detect_optional_gpu()

        return HardwareSnapshot(
            cpu_count=cpu_count,
            total_ram_gb=total_ram_gb,
            available_ram_gb=available_ram_gb,
            ram_percent=ram_percent,
            gpu_available=gpu_available,
            gpu_name=gpu_name,
            gpu_vram_gb=gpu_vram_gb,
        )

    def _detect_optional_gpu(self) -> tuple[bool, str, float]:
        """Safely probe for an optional CUDA GPU; return CPU-only defaults if absent."""
        # 1. Try torch if installed
        try:
            import torch

            if torch.cuda.is_available():
                props = torch.cuda.get_device_properties(0)
                vram_gb = round(props.total_memory / (1024 ** 3), 2)
                return True, str(props.name), vram_gb
        except Exception:
            pass

        # 2. Try nvidia-smi if present on PATH
        nvidia_smi = shutil.which("nvidia-smi")
        if nvidia_smi:
            try:
                proc = subprocess.run(
                    [
                        nvidia_smi,
                        "--query-gpu=name,memory.total",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    first_line = proc.stdout.strip().splitlines()[0]
                    parts = [p.strip() for p in first_line.split(",")]
                    name = parts[0] if parts else "GPU"
                    vram_mb = float(parts[1]) if len(parts) > 1 else 0.0
                    return True, name, round(vram_mb / 1024.0, 2)
            except Exception:
                pass

        return False, "None", 0.0

    def determine_profile(self, hw: HardwareSnapshot | None = None) -> ResourceProfile:
        """Select ResourceProfile based on RAM and optional GPU capabilities."""
        hw = hw or self.detect_hardware()
        if hw.gpu_available and hw.gpu_vram_gb >= 6.0:
            return ResourceProfile.PERFORMANCE_GPU
        if hw.total_ram_gb >= 12.0:
            return ResourceProfile.BALANCED_16GB
        return ResourceProfile.LIGHTWEIGHT_8GB

    def get_budget(self) -> ResourceBudget:
        """Compute live RAM-budget-aware concurrency limits and model recommendations."""
        hw = self.detect_hardware()
        profile = self.determine_profile(hw)

        reasons: list[str] = []
        if hw.ram_percent >= self.pressure_ram_percent:
            reasons.append(f"ram_percent={hw.ram_percent:.1f}%>={self.pressure_ram_percent:.1f}%")
        if hw.available_ram_gb < self.pressure_min_free_gb:
            reasons.append(
                f"available_ram_gb={hw.available_ram_gb:.2f}<{self.pressure_min_free_gb:.2f}"
            )
        under_pressure = len(reasons) > 0
        critical_pressure = (
            hw.ram_percent >= self.critical_ram_percent
            or hw.available_ram_gb < self.critical_min_free_gb
        )

        # Base concurrency limits by profile
        if profile == ResourceProfile.PERFORMANCE_GPU:
            max_llm, max_tools = 4, 8
            llm_candidates = list(PERFORMANCE_GPU_LLM_CANDIDATES)
            stt_model, stt_compute, stt_device = "large-v3", "float16", "cuda"
        elif profile == ResourceProfile.BALANCED_16GB:
            max_llm, max_tools = 2, 4
            llm_candidates = list(BALANCED_LLM_CANDIDATES)
            if hw.gpu_available and hw.gpu_vram_gb >= 3.0:
                stt_model, stt_compute, stt_device = "small", "float16", "cuda"
            else:
                stt_model, stt_compute, stt_device = "small", "int8", "cpu"
        else:
            # 8 GB RAM / constrained CPU-only host
            max_llm, max_tools = 1, 2
            llm_candidates = list(LIGHTWEIGHT_LLM_CANDIDATES)
            stt_model = "base" if hw.available_ram_gb >= 2.0 else "tiny"
            stt_compute = "int8"
            stt_device = "cpu"

        # Throttle gracefully under high RAM pressure (>=80% or <1.5 GB free)
        if under_pressure:
            max_llm = 1
            if profile == ResourceProfile.LIGHTWEIGHT_8GB:
                max_tools = 1
                stt_model = "tiny"
            elif critical_pressure:
                max_tools = 1
            else:
                max_tools = max(1, max_tools // 2)

        return ResourceBudget(
            profile=profile,
            total_ram_gb=hw.total_ram_gb,
            available_ram_gb=hw.available_ram_gb,
            ram_percent=hw.ram_percent,
            cpu_count=hw.cpu_count,
            gpu_available=hw.gpu_available,
            gpu_name=hw.gpu_name,
            gpu_vram_gb=hw.gpu_vram_gb,
            max_concurrent_llm=max_llm,
            max_concurrent_tools=max_tools,
            under_pressure=under_pressure,
            critical_pressure=critical_pressure,
            pressure_reason=", ".join(reasons),
            recommended_llm_model=llm_candidates[0],
            recommended_llm_candidates=llm_candidates,
            recommended_stt_model=stt_model,
            recommended_stt_compute_type=stt_compute,
            recommended_stt_device=stt_device,
        )

    # -------------------------------------------------------------------------
    # SMART MODEL SELECTION & OFFLINE QUEUEING
    # -------------------------------------------------------------------------

    def is_online(self) -> bool:
        """Check network connectivity safely without blocking for long."""
        if self._connectivity_probe is not None:
            try:
                return bool(self._connectivity_probe())
            except Exception:
                return False

        try:
            with socket.create_connection(("1.1.1.1", 53), timeout=0.5):
                return True
        except OSError:
            return False

    def select_llm_model(
        self,
        *,
        available_local_models: list[str] | None = None,
        cloud_api_allowed: bool = False,
        is_online: bool | None = None,
        prefer_local: bool = True,
        cloud_model: str = "gpt-4o-mini",
        task_id: str | None = None,
        payload: dict[str, Any] | None = None,
        defer_when_unavailable: bool = True,
    ) -> ModelSelection:
        """
        Choose the best LLM model for current RAM/GPU budget.

        - On 8 GB RAM, prefers small quantized models (`qwen2.5:3b`, `llama3.2:3b`, `phi3:mini`).
        - Falls back to cloud ONLY when `cloud_api_allowed=True` AND online.
        - Queues deferred tasks when offline or when cloud fallback is needed but unavailable.
        """
        budget = self.get_budget()
        candidates = budget.recommended_llm_candidates

        # Check local model viability
        local_choice: str | None = None
        if prefer_local:
            if available_local_models is None:
                local_choice = candidates[0]
            elif len(available_local_models) > 0:
                lowered = {m.lower(): m for m in available_local_models}
                for cand in candidates:
                    if cand.lower() in lowered:
                        local_choice = lowered[cand.lower()]
                        break
                    # Match prefix like "qwen2.5:3b-instruct"
                    prefix = cand.split(":")[0].lower()
                    for k, orig in lowered.items():
                        if k.startswith(prefix):
                            local_choice = orig
                            break
                    if local_choice:
                        break
                if local_choice is None:
                    local_choice = available_local_models[0]

        if local_choice is not None:
            return ModelSelection(
                model_name=local_choice,
                provider="ollama",
                device="cuda" if budget.gpu_available and budget.profile == ResourceProfile.PERFORMANCE_GPU else "cpu",
                is_cloud=False,
                deferred=False,
                reason=f"Selected local model for {budget.profile.value}",
                profile=budget.profile,
            )

        # Local execution unavailable or cloud explicitly preferred -> check cloud gate
        online = self.is_online() if is_online is None else is_online
        if cloud_api_allowed and online:
            return ModelSelection(
                model_name=cloud_model,
                provider="cloud",
                device="cloud",
                is_cloud=True,
                deferred=False,
                reason="Cloud fallback permitted and online",
                profile=budget.profile,
            )

        # Offline or cloud disallowed -> defer task
        reason = (
            "Offline: cannot reach cloud fallback"
            if not online
            else "Cloud API disabled and no suitable local model available"
        )
        deferred_id: str | None = None
        if defer_when_unavailable:
            task = self.enqueue_deferred_task(
                task_type="llm",
                payload=payload or {},
                reason=reason,
                task_id=task_id,
            )
            deferred_id = task.task_id

        return ModelSelection(
            model_name="",
            provider="deferred",
            device="none",
            is_cloud=False,
            deferred=True,
            deferred_task_id=deferred_id,
            reason=reason,
            profile=budget.profile,
        )

    def select_stt_config(self) -> dict[str, Any]:
        """Return faster-whisper configuration suited for current RAM and GPU."""
        budget = self.get_budget()
        return {
            "model_size": budget.recommended_stt_model,
            "compute_type": budget.recommended_stt_compute_type,
            "device": budget.recommended_stt_device,
            "profile": budget.profile.value,
            "under_pressure": budget.under_pressure,
        }

    # -------------------------------------------------------------------------
    # LAZY MODEL LOAD / UNLOAD TRACKING & IDLE EVICTION
    # -------------------------------------------------------------------------

    def mark_model_loaded(
        self,
        model_name: str,
        *,
        provider: str = "ollama",
        estimated_ram_mb: float = 0.0,
        pinned: bool = False,
        now: float | None = None,
    ) -> LoadedModelRecord:
        """Record a lazily loaded model in the active registry."""
        ts = time.time() if now is None else now
        if model_name in self._loaded_models:
            rec = self._loaded_models[model_name]
            rec.last_used = ts
            rec.use_count += 1
            if estimated_ram_mb > 0:
                rec.estimated_ram_mb = estimated_ram_mb
            rec.pinned = rec.pinned or pinned
            return rec

        rec = LoadedModelRecord(
            model_name=model_name,
            provider=provider,
            estimated_ram_mb=estimated_ram_mb,
            loaded_at=ts,
            last_used=ts,
            use_count=1,
            pinned=pinned,
        )
        self._loaded_models[model_name] = rec
        return rec

    def touch_model(self, model_name: str, now: float | None = None) -> bool:
        """Update last_used timestamp when a loaded model handles a request."""
        if model_name not in self._loaded_models:
            return False
        rec = self._loaded_models[model_name]
        rec.last_used = time.time() if now is None else now
        rec.use_count += 1
        return True

    def mark_model_unloaded(self, model_name: str) -> bool:
        """Remove a model from the active loaded registry."""
        removed = self._loaded_models.pop(model_name, None)
        return removed is not None

    def get_loaded_models(self) -> list[dict[str, Any]]:
        """Return currently tracked loaded models."""
        return [rec.to_dict() for rec in self._loaded_models.values()]

    async def unload_model(
        self,
        model_name: str,
        *,
        ollama_host: str | None = None,
    ) -> bool:
        """
        Unload a model lazily: if Ollama-backed and httpx/endpoint available,
        send `/api/generate` with `keep_alive: 0`, and always update internal state.
        """
        rec = self._loaded_models.get(model_name)
        provider = rec.provider if rec else "ollama"

        if provider == "ollama" and httpx is not None:
            host = (ollama_host or self.ollama_host).rstrip("/")
            try:
                async with httpx.AsyncClient(timeout=2.0) as client:
                    await client.post(
                        f"{host}/api/generate",
                        json={"model": model_name, "keep_alive": 0},
                    )
            except Exception as exc:
                logger.debug("Ollama keep_alive=0 unload skipped for %s: %s", model_name, exc)

        existed = self.mark_model_unloaded(model_name)
        if existed:
            self._eviction_history.append(
                {"model_name": model_name, "provider": provider, "evicted_at": time.time()}
            )
        return existed

    async def evict_idle_models(
        self,
        *,
        idle_timeout_seconds: float | None = None,
        now: float | None = None,
        ollama_host: str | None = None,
    ) -> list[str]:
        """Evict non-pinned models that have exceeded the idle timeout."""
        timeout = (
            self.idle_timeout_seconds
            if idle_timeout_seconds is None
            else idle_timeout_seconds
        )
        current = time.time() if now is None else now

        # Under memory pressure, halve effective idle timeout to reclaim RAM faster
        budget = self.get_budget()
        if budget.under_pressure and idle_timeout_seconds is None:
            timeout = min(timeout, 60.0)

        candidates = [
            name
            for name, rec in self._loaded_models.items()
            if not rec.pinned and (current - rec.last_used) >= timeout
        ]

        evicted: list[str] = []
        for name in candidates:
            if await self.unload_model(name, ollama_host=ollama_host):
                evicted.append(name)

        if evicted:
            logger.info("Evicted idle models: %s", evicted)
        return evicted

    # -------------------------------------------------------------------------
    # DEFERRED TASK QUEUE (OFFLINE / PRESSURE)
    # -------------------------------------------------------------------------

    def enqueue_deferred_task(
        self,
        task_type: str,
        payload: dict[str, Any] | None = None,
        *,
        reason: str = "offline",
        priority: int = 0,
        task_id: str | None = None,
    ) -> DeferredTask:
        """Queue a task for later execution when online or RAM recovers."""
        task = DeferredTask(
            task_id=task_id or str(uuid.uuid4()),
            task_type=task_type,
            payload=payload or {},
            reason=reason,
            priority=priority,
        )
        self._deferred_queue.append(task)
        return task

    def get_deferred_tasks(self) -> list[DeferredTask]:
        """Inspect currently queued deferred tasks without removing them."""
        return list(self._deferred_queue)

    def drain_deferred_tasks(self) -> list[DeferredTask]:
        """Pop all deferred tasks in priority-descending, FIFO order."""
        tasks = list(self._deferred_queue)
        self._deferred_queue.clear()
        tasks.sort(key=lambda t: (-t.priority, t.created_at))
        return tasks

    def clear_deferred_tasks(self) -> int:
        count = len(self._deferred_queue)
        self._deferred_queue.clear()
        return count

    # -------------------------------------------------------------------------
    # CONCURRENCY ADMISSION & LIFECYCLE
    # -------------------------------------------------------------------------

    def _get_condition(self) -> asyncio.Condition:
        if self._concurrency_cond is None:
            self._concurrency_cond = asyncio.Condition()
        return self._concurrency_cond

    @asynccontextmanager
    async def acquire_llm_slot(self, timeout: float | None = None) -> AsyncIterator[ResourceBudget]:
        """Acquire a concurrency slot bounded by live `max_concurrent_llm`."""
        cond = self._get_condition()
        deadline = (time.monotonic() + timeout) if timeout is not None else None

        async with cond:
            while True:
                budget = self.get_budget()
                if self._active_llm < budget.max_concurrent_llm:
                    self._active_llm += 1
                    break
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Timed out waiting for LLM resource slot")
                    await asyncio.wait_for(cond.wait(), timeout=remaining)
                else:
                    await cond.wait()

        try:
            yield budget
        finally:
            async with cond:
                self._active_llm = max(0, self._active_llm - 1)
                cond.notify_all()

    @asynccontextmanager
    async def acquire_tool_slot(self, timeout: float | None = None) -> AsyncIterator[ResourceBudget]:
        """Acquire a concurrency slot bounded by live `max_concurrent_tools`."""
        cond = self._get_condition()
        deadline = (time.monotonic() + timeout) if timeout is not None else None

        async with cond:
            while True:
                budget = self.get_budget()
                if self._active_tools < budget.max_concurrent_tools:
                    self._active_tools += 1
                    break
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Timed out waiting for tool resource slot")
                    await asyncio.wait_for(cond.wait(), timeout=remaining)
                else:
                    await cond.wait()

        try:
            yield budget
        finally:
            async with cond:
                self._active_tools = max(0, self._active_tools - 1)
                cond.notify_all()

    async def start(self, check_interval_seconds: float = 30.0) -> None:
        """Start periodic idle model eviction loop."""
        if self._running:
            return
        self._running = True
        self._eviction_task = asyncio.create_task(self._eviction_loop(check_interval_seconds))

    async def stop(self) -> None:
        """Stop periodic idle model eviction loop."""
        self._running = False
        if self._eviction_task is not None:
            self._eviction_task.cancel()
            try:
                await self._eviction_task
            except asyncio.CancelledError:
                pass
            self._eviction_task = None

    async def _eviction_loop(self, interval: float) -> None:
        while self._running:
            try:
                await asyncio.sleep(interval)
                if self._running:
                    await self.evict_idle_models()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Idle eviction loop error: %s", exc)

    def get_status(self) -> dict[str, Any]:
        """Return scheduler status, budget, loaded models, and deferred queue depth."""
        budget = self.get_budget()
        return {
            "budget": budget.to_dict(),
            "active_llm": self._active_llm,
            "active_tools": self._active_tools,
            "loaded_models": self.get_loaded_models(),
            "deferred_queue_size": len(self._deferred_queue),
            "evictions_total": len(self._eviction_history),
        }


# =============================================================================
# SINGLETON ACCESSOR
# =============================================================================

_global_resource_scheduler: AdaptiveResourceScheduler | None = None


def get_resource_scheduler() -> AdaptiveResourceScheduler:
    """Return the global AdaptiveResourceScheduler singleton."""
    global _global_resource_scheduler
    if _global_resource_scheduler is None:
        _global_resource_scheduler = AdaptiveResourceScheduler()
    return _global_resource_scheduler


__all__ = [
    "ResourceProfile",
    "HardwareSnapshot",
    "ResourceBudget",
    "LoadedModelRecord",
    "ModelSelection",
    "DeferredTask",
    "AdaptiveResourceScheduler",
    "get_resource_scheduler",
]
