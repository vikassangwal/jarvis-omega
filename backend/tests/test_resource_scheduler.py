"""
JARVIS OMEGA - Adaptive Resource Scheduler Tests
===============================================
Unit tests for backend/core/resource_scheduler.py covering:
- 8 GB RAM CPU-only profile selection (plus 16 GB & GPU tiers)
- Memory pressure concurrency throttling and slot admission
- Idle model eviction tracking (mocking Ollama /api/generate)
- Offline deferred task queueing & priority draining
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from backend.core.resource_scheduler import (
    AdaptiveResourceScheduler,
    BALANCED_LLM_CANDIDATES,
    HardwareSnapshot,
    LIGHTWEIGHT_LLM_CANDIDATES,
    PERFORMANCE_GPU_LLM_CANDIDATES,
    ResourceProfile,
)


def _make_scheduler(
    *,
    total_ram_gb: float = 8.0,
    available_ram_gb: float = 4.2,
    ram_percent: float = 47.5,
    cpu_count: int = 4,
    gpu_available: bool = False,
    gpu_name: str = "None",
    gpu_vram_gb: float = 0.0,
    online: bool = True,
    idle_timeout_seconds: float = 300.0,
) -> AdaptiveResourceScheduler:
    hw = HardwareSnapshot(
        cpu_count=cpu_count,
        total_ram_gb=total_ram_gb,
        available_ram_gb=available_ram_gb,
        ram_percent=ram_percent,
        gpu_available=gpu_available,
        gpu_name=gpu_name,
        gpu_vram_gb=gpu_vram_gb,
    )
    return AdaptiveResourceScheduler(
        idle_timeout_seconds=idle_timeout_seconds,
        hardware_probe=lambda: hw,
        connectivity_probe=lambda: online,
    )


# =============================================================================
# 1. PROFILE SELECTION (8 GB RAM CPU-ONLY & SCALING)
# =============================================================================


def test_8gb_ram_cpu_only_profile_selection():
    """8 GB RAM CPU-only host selects LIGHTWEIGHT_8GB with conservative concurrency & STT."""
    sched = _make_scheduler(
        total_ram_gb=8.0,
        available_ram_gb=4.0,
        ram_percent=50.0,
        gpu_available=False,
    )

    budget = sched.get_budget()
    assert budget.profile == ResourceProfile.LIGHTWEIGHT_8GB
    assert budget.max_concurrent_llm == 1
    assert budget.max_concurrent_tools == 2
    assert budget.under_pressure is False
    assert budget.critical_pressure is False
    assert budget.recommended_llm_model == LIGHTWEIGHT_LLM_CANDIDATES[0]
    assert budget.recommended_llm_candidates == list(LIGHTWEIGHT_LLM_CANDIDATES)
    assert budget.recommended_stt_model == "base"
    assert budget.recommended_stt_compute_type == "int8"
    assert budget.recommended_stt_device == "cpu"

    stt_cfg = sched.select_stt_config()
    assert stt_cfg == {
        "model_size": "base",
        "compute_type": "int8",
        "device": "cpu",
        "profile": "lightweight_8gb",
        "under_pressure": False,
    }


def test_8gb_low_available_ram_downgrades_stt_to_tiny():
    """When available RAM < 2.0 GB on 8 GB host, STT drops to tiny."""
    sched = _make_scheduler(
        total_ram_gb=8.0,
        available_ram_gb=1.8,
        ram_percent=77.5,
        gpu_available=False,
    )
    budget = sched.get_budget()
    assert budget.profile == ResourceProfile.LIGHTWEIGHT_8GB
    assert budget.recommended_stt_model == "tiny"
    assert budget.recommended_stt_compute_type == "int8"
    assert budget.recommended_stt_device == "cpu"


def test_16gb_and_gpu_profile_selection():
    """16 GB CPU selects BALANCED_16GB; >=6 GB VRAM GPU selects PERFORMANCE_GPU."""
    sched_16 = _make_scheduler(total_ram_gb=16.0, available_ram_gb=10.0, ram_percent=37.5)
    b16 = sched_16.get_budget()
    assert b16.profile == ResourceProfile.BALANCED_16GB
    assert b16.max_concurrent_llm == 2
    assert b16.max_concurrent_tools == 4
    assert b16.recommended_llm_candidates == list(BALANCED_LLM_CANDIDATES)
    assert b16.recommended_stt_model == "small"
    assert b16.recommended_stt_device == "cpu"

    sched_gpu = _make_scheduler(
        total_ram_gb=16.0,
        available_ram_gb=11.0,
        ram_percent=31.0,
        gpu_available=True,
        gpu_name="RTX 3060",
        gpu_vram_gb=8.0,
    )
    bgpu = sched_gpu.get_budget()
    assert bgpu.profile == ResourceProfile.PERFORMANCE_GPU
    assert bgpu.max_concurrent_llm == 4
    assert bgpu.max_concurrent_tools == 8
    assert bgpu.recommended_llm_candidates == list(PERFORMANCE_GPU_LLM_CANDIDATES)
    assert bgpu.recommended_stt_model == "large-v3"
    assert bgpu.recommended_stt_compute_type == "float16"
    assert bgpu.recommended_stt_device == "cuda"


def test_select_llm_model_prefers_lightweight_quantized_on_8gb():
    """On 8 GB RAM, select_llm_model picks small quantized candidates over larger ones."""
    sched = _make_scheduler(total_ram_gb=8.0, available_ram_gb=4.0, ram_percent=50.0)
    sel = sched.select_llm_model(
        available_local_models=["llama3.2:latest", "qwen2.5:3b-instruct", "phi3:mini"]
    )
    assert sel.deferred is False
    assert sel.is_cloud is False
    assert sel.provider == "ollama"
    assert sel.device == "cpu"
    assert sel.model_name == "qwen2.5:3b-instruct"
    assert sel.profile == ResourceProfile.LIGHTWEIGHT_8GB


# =============================================================================
# 2. MEMORY PRESSURE CONCURRENCY THROTTLING
# =============================================================================


def test_memory_pressure_throttling():
    """High RAM usage (>=80%) or low free RAM (<1.5 GB) throttles concurrency."""
    # Lightweight 8 GB under pressure
    sched_8_press = _make_scheduler(
        total_ram_gb=8.0,
        available_ram_gb=1.2,
        ram_percent=85.0,
    )
    b8 = sched_8_press.get_budget()
    assert b8.under_pressure is True
    assert b8.critical_pressure is False
    assert b8.max_concurrent_llm == 1
    assert b8.max_concurrent_tools == 1
    assert b8.recommended_stt_model == "tiny"
    assert "ram_percent" in b8.pressure_reason
    assert "available_ram_gb" in b8.pressure_reason

    # Balanced 16 GB under moderate pressure vs critical pressure
    sched_16_press = _make_scheduler(
        total_ram_gb=16.0,
        available_ram_gb=2.5,
        ram_percent=84.0,
    )
    b16 = sched_16_press.get_budget()
    assert b16.under_pressure is True
    assert b16.critical_pressure is False
    assert b16.max_concurrent_llm == 1
    assert b16.max_concurrent_tools == 2  # halved from 4

    sched_16_crit = _make_scheduler(
        total_ram_gb=16.0,
        available_ram_gb=0.6,
        ram_percent=96.0,
    )
    b16c = sched_16_crit.get_budget()
    assert b16c.under_pressure is True
    assert b16c.critical_pressure is True
    assert b16c.max_concurrent_llm == 1
    assert b16c.max_concurrent_tools == 1


@pytest.mark.asyncio
async def test_acquire_llm_and_tool_slots_enforce_throttled_limits():
    """Concurrency slots enforce live max_concurrent_llm/tools and release cleanly."""
    sched = _make_scheduler(total_ram_gb=8.0, available_ram_gb=1.1, ram_percent=86.0)

    async with sched.acquire_llm_slot(timeout=0.5) as budget:
        assert budget.max_concurrent_llm == 1
        assert sched._active_llm == 1
        with pytest.raises(TimeoutError):
            async with sched.acquire_llm_slot(timeout=0.05):
                pass
    assert sched._active_llm == 0

    async with sched.acquire_tool_slot(timeout=0.5) as budget:
        assert budget.max_concurrent_tools == 1
        assert sched._active_tools == 1
        with pytest.raises(TimeoutError):
            async with sched.acquire_tool_slot(timeout=0.05):
                pass
    assert sched._active_tools == 0


# =============================================================================
# 3. IDLE MODEL EVICTION TRACKING (MOCKING OLLAMA /api/generate)
# =============================================================================


@pytest.mark.asyncio
async def test_idle_model_eviction_calls_ollama_keep_alive_zero():
    """evict_idle_models unloads stale non-pinned models via Ollama /api/generate keep_alive=0."""
    sched = _make_scheduler(
        total_ram_gb=8.0,
        available_ram_gb=4.0,
        ram_percent=50.0,
        idle_timeout_seconds=120.0,
    )

    t0 = 1000.0
    sched.mark_model_loaded("qwen2.5:3b", provider="ollama", estimated_ram_mb=2100.0, now=t0)
    sched.mark_model_loaded("phi3:mini", provider="ollama", estimated_ram_mb=2200.0, now=t0)
    sched.mark_model_loaded(
        "nomic-embed-text", provider="ollama", estimated_ram_mb=300.0, pinned=True, now=t0
    )

    # Touch phi3:mini so it stays fresh at t0 + 100
    assert sched.touch_model("phi3:mini", now=t0 + 100.0) is True
    assert sched.touch_model("nonexistent-model") is False

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=MagicMock(status_code=200))
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with patch("backend.core.resource_scheduler.httpx.AsyncClient", return_value=mock_client):
        evicted = await sched.evict_idle_models(now=t0 + 150.0)

    assert evicted == ["qwen2.5:3b"]
    remaining_names = {m["model_name"] for m in sched.get_loaded_models()}
    assert remaining_names == {"phi3:mini", "nomic-embed-text"}

    mock_client.post.assert_awaited_once_with(
        "http://localhost:11434/api/generate",
        json={"model": "qwen2.5:3b", "keep_alive": 0},
    )
    status = sched.get_status()
    assert status["evictions_total"] == 1


@pytest.mark.asyncio
async def test_idle_eviction_halves_timeout_under_memory_pressure():
    """Under RAM pressure, idle timeout is tightened to <=60s to reclaim memory faster."""
    sched = _make_scheduler(
        total_ram_gb=8.0,
        available_ram_gb=1.0,
        ram_percent=88.0,
        idle_timeout_seconds=300.0,
    )
    t0 = 2000.0
    sched.mark_model_loaded("llama3.2:3b", provider="ollama", now=t0)

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=MagicMock(status_code=200))
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with patch("backend.core.resource_scheduler.httpx.AsyncClient", return_value=mock_client):
        # At t0 + 65s (< 300s normal timeout, >= 60s pressure timeout), it must evict
        evicted = await sched.evict_idle_models(now=t0 + 65.0)

    assert evicted == ["llama3.2:3b"]
    assert sched.get_loaded_models() == []


# =============================================================================
# 4. OFFLINE DEFERRED TASK QUEUEING
# =============================================================================


def test_offline_deferred_task_queueing_and_cloud_gate():
    """
    When no local model is available:
    - Offline -> defers task
    - Online + cloud_api_allowed=False -> defers task
    - Online + cloud_api_allowed=True -> selects cloud model
    """
    offline_sched = _make_scheduler(online=False)
    sel_offline = offline_sched.select_llm_model(
        available_local_models=[],
        cloud_api_allowed=True,
        payload={"prompt": "summarize logs"},
    )
    assert sel_offline.deferred is True
    assert sel_offline.is_cloud is False
    assert sel_offline.provider == "deferred"
    assert sel_offline.deferred_task_id is not None
    assert "Offline" in sel_offline.reason
    assert len(offline_sched.get_deferred_tasks()) == 1

    online_no_cloud = _make_scheduler(online=True)
    sel_blocked = online_no_cloud.select_llm_model(
        available_local_models=[],
        cloud_api_allowed=False,
        payload={"prompt": "test"},
    )
    assert sel_blocked.deferred is True
    assert "disabled" in sel_blocked.reason.lower()
    assert len(online_no_cloud.get_deferred_tasks()) == 1

    online_cloud = _make_scheduler(online=True)
    sel_cloud = online_cloud.select_llm_model(
        available_local_models=[],
        cloud_api_allowed=True,
        cloud_model="gpt-4o-mini",
    )
    assert sel_cloud.deferred is False
    assert sel_cloud.is_cloud is True
    assert sel_cloud.provider == "cloud"
    assert sel_cloud.model_name == "gpt-4o-mini"


def test_deferred_queue_priority_ordering_and_clear():
    """drain_deferred_tasks yields tasks in priority-descending, FIFO order."""
    sched = _make_scheduler(online=False)
    t_low = sched.enqueue_deferred_task("llm", {"id": 1}, priority=1)
    t_high_1 = sched.enqueue_deferred_task("llm", {"id": 2}, priority=10)
    t_high_2 = sched.enqueue_deferred_task("tool", {"id": 3}, priority=10)

    assert len(sched.get_deferred_tasks()) == 3
    drained = sched.drain_deferred_tasks()
    assert [t.task_id for t in drained] == [t_high_1.task_id, t_high_2.task_id, t_low.task_id]
    assert sched.get_deferred_tasks() == []

    sched.enqueue_deferred_task("llm", {"id": 4})
    assert sched.clear_deferred_tasks() == 1
    assert sched.get_deferred_tasks() == []
