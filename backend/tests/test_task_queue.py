"""
JARVIS OMEGA - Task Queue Tests
================================
Tests for async task execution, sync wrapping, handler registration, and monitoring.
"""

import asyncio
import time
import pytest
import pytest_asyncio

from core.exceptions import (
    AgentError,
    AuthenticationError,
    AuthorizationError,
    JarvisError,
    MemoryError as JarvisMemoryError,
    ProviderError,
    ResourceError,
    ToolExecutionError,
    ValidationError,
)
from core.task_queue import QueuedTask, TaskPriority, TaskQueue, TaskStatus


@pytest_asyncio.fixture
async def task_queue():
    """Create and start an isolated TaskQueue for tests."""
    queue = TaskQueue(max_concurrent=4, default_timeout=5.0, max_retries=0)
    await queue.start()
    try:
        yield queue
    finally:
        await queue.stop()


@pytest.mark.asyncio
async def test_async_enqueue_and_execute(task_queue):
    """Test async coroutine enqueueing, priority ordering, and result retrieval."""
    order: list[str] = []

    async def record(label: str, value: int) -> str:
        order.append(label)
        return f"{label}:{value}"

    # Pause worker momentarily by enqueueing before yielding
    id_low = task_queue.enqueue(record, "low", 1, priority=TaskPriority.LOW)
    id_high = task_queue.enqueue(record, "high", 2, priority=TaskPriority.HIGH)

    res_high = await task_queue.wait_for_task(id_high, timeout=2.0)
    res_low = await task_queue.wait_for_task(id_low, timeout=2.0)

    assert res_high == "high:2"
    assert res_low == "low:1"
    assert order[0] == "high"


@pytest.mark.asyncio
async def test_enqueue_sync_forwards_args_and_kwargs(task_queue):
    """Test enqueue_sync executes sync callables in a worker thread with args and kwargs."""
    def sync_compute(a: int, b: int, scale: int = 1) -> int:
        return (a + b) * scale

    task_id = task_queue.enqueue_sync(sync_compute, 3, 4, scale=5)
    result = await task_queue.wait_for_task(task_id, timeout=2.0)
    assert result == 35


@pytest.mark.asyncio
async def test_register_handler_and_get_coro(task_queue):
    """Test task handler registration, _get_coro lookup, and execute()."""
    async def multiply(x: int, factor: int = 2) -> int:
        return x * factor

    task_queue.register_handler("multiply", multiply)
    assert task_queue._get_coro("multiply") is multiply

    result = await task_queue.execute("multiply", 6, factor=7)
    assert result == 42

    with pytest.raises(KeyError, match="not registered"):
        task_queue._get_coro("unknown_task")


@pytest.mark.asyncio
async def test_get_running_tasks_metadata(task_queue):
    """Test get_running_tasks returns metadata without AttributeError on asyncio.Task."""
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocking_task() -> str:
        started.set()
        await release.wait()
        return "finished"

    task_id = task_queue.enqueue(
        blocking_task,
        priority=TaskPriority.HIGH,
        metadata={"owner": "unit-test"},
    )
    await asyncio.wait_for(started.wait(), timeout=2.0)

    running = task_queue.get_running_tasks()
    assert len(running) == 1
    entry = running[0]
    assert entry["task_id"] == task_id
    assert entry["priority"] == "HIGH"
    assert isinstance(entry["started_at"], float)
    assert isinstance(entry["created_at"], float)
    assert entry["metadata"] == {"owner": "unit-test"}

    release.set()
    result = await task_queue.wait_for_task(task_id, timeout=2.0)
    assert result == "finished"
    assert task_queue.get_running_tasks() == []


@pytest.mark.asyncio
async def test_task_failure_propagates(task_queue):
    """Test failed tasks propagate their exception through wait_for_task."""
    async def failing_task() -> None:
        raise ValueError("boom")

    task_id = task_queue.enqueue(failing_task, max_retries=0)
    with pytest.raises(ValueError, match="boom"):
        await task_queue.wait_for_task(task_id, timeout=2.0)


@pytest.mark.asyncio
async def test_task_status_transitions_queued_running_completed(task_queue):
    """Test TaskStatus transitions from queued -> running -> completed with timestamps."""
    started = asyncio.Event()
    release = asyncio.Event()

    async def work() -> str:
        started.set()
        await release.wait()
        return "done"

    # Enqueue on a paused queue first to observe QUEUED deterministically
    paused_queue = TaskQueue(max_concurrent=2, default_timeout=5.0, max_retries=0)
    queued_id = paused_queue.enqueue(
        work,
        name="custom-job",
        agent_type="researcher",
        metadata={"trace": "abc"},
    )
    queued_status = paused_queue.get_task_status(queued_id)
    assert queued_status is not None
    assert queued_status["status"] == TaskStatus.QUEUED
    assert queued_status["name"] == "custom-job"
    assert queued_status["agent_type"] == "researcher"
    assert queued_status["started_at"] is None
    assert queued_status["completed_at"] is None

    # Now run on the live queue to observe RUNNING -> COMPLETED
    task_id = task_queue.enqueue(work, name="live-job", agent_type="executor")
    await asyncio.wait_for(started.wait(), timeout=2.0)

    running_status = task_queue.get_task_status(task_id)
    assert running_status is not None
    assert running_status["status"] == TaskStatus.RUNNING
    assert running_status["name"] == "live-job"
    assert running_status["agent_type"] == "executor"
    assert isinstance(running_status["started_at"], float)
    assert running_status["completed_at"] is None

    release.set()
    result = await task_queue.wait_for_task(task_id, timeout=2.0)
    assert result == "done"

    completed_status = task_queue.get_task_status(task_id)
    assert completed_status is not None
    assert completed_status["status"] == TaskStatus.COMPLETED
    assert completed_status["result"] == "done"
    assert completed_status["error"] is None
    assert isinstance(completed_status["completed_at"], float)
    assert completed_status["completed_at"] >= completed_status["started_at"]
    assert task_queue.get_task_status("nonexistent") is None


@pytest.mark.asyncio
async def test_retry_task_transitions_failed_to_retrying_to_completed(task_queue):
    """Test failed -> retrying -> completed lifecycle via retry_task()."""
    attempts = 0
    retried_events: list[tuple[str, int, BaseException | None]] = []

    task_queue.on_event(
        "retried",
        lambda task, exc: retried_events.append((task.task_id, task.retries, exc)),
    )

    async def flaky_task() -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("transient outage")
        return "recovered"

    task_id = task_queue.enqueue(flaky_task, max_retries=0, name="flaky")
    with pytest.raises(RuntimeError, match="transient outage"):
        await task_queue.wait_for_task(task_id, timeout=2.0)

    failed_status = task_queue.get_task_status(task_id)
    assert failed_status is not None
    assert failed_status["status"] == TaskStatus.FAILED
    assert failed_status["error"] == "transient outage"
    retries_after_fail = failed_status["retries"]

    retried_id = task_queue.retry_task(task_id)
    assert retried_id == task_id
    assert len(retried_events) == 1
    assert retried_events[0][0] == task_id
    assert retried_events[0][1] == retries_after_fail + 1
    assert isinstance(retried_events[0][2], RuntimeError)

    # Immediately after retry_task (or before completion), status was set to RETRYING
    # Wait for execution to complete
    result = await task_queue.wait_for_task(task_id, timeout=2.0)
    assert result == "recovered"

    completed_status = task_queue.get_task_status(task_id)
    assert completed_status is not None
    assert completed_status["status"] == TaskStatus.COMPLETED
    assert completed_status["result"] == "recovered"
    assert completed_status["error"] is None
    assert completed_status["retries"] == retries_after_fail + 1

    # Retrying a completed or unknown task returns None
    assert task_queue.retry_task(task_id) is None
    assert task_queue.retry_task("missing-id") is None


@pytest.mark.asyncio
async def test_retry_task_sets_retrying_status_before_dispatch():
    """Verify retry_task sets TaskStatus.RETRYING while queued before worker dispatch."""
    queue = TaskQueue(max_concurrent=2, default_timeout=5.0, max_retries=0)

    async def sample() -> str:
        return "ok"

    # Simulate a failed task without running worker yet
    task_id = queue.enqueue(sample, name="manual-retry")
    queue._queue.clear()
    task = queue._tasks[task_id]
    task.status = TaskStatus.FAILED
    queue._failed[task_id] = RuntimeError("fail")

    retried_id = queue.retry_task(task_id)
    assert retried_id == task_id
    status = queue.get_task_status(task_id)
    assert status is not None
    assert status["status"] == TaskStatus.RETRYING
    assert status["retries"] == 1


@pytest.mark.asyncio
async def test_cancel_queued_and_running_tasks(task_queue):
    """Test cancel_task on both queued and running tasks transitions to CANCELLED."""
    cancelled_events: list[str] = []
    task_queue.on_event("cancelled", lambda task: cancelled_events.append(task.task_id))

    async def future_job() -> str:
        return "never"

    # Scheduled far in the future so it stays queued
    queued_id = task_queue.enqueue(
        future_job,
        scheduled_at=time.time() + 60.0,
        name="future-job",
    )
    assert task_queue.cancel_task(queued_id) is True
    queued_status = task_queue.get_task_status(queued_id)
    assert queued_status is not None
    assert queued_status["status"] == TaskStatus.CANCELLED
    assert isinstance(queued_status["completed_at"], float)
    assert task_queue.cancel_task(queued_id) is False  # Already cancelled

    # Running task cancellation
    started = asyncio.Event()
    never_set = asyncio.Event()

    async def long_job() -> str:
        started.set()
        await never_set.wait()
        return "unreachable"

    running_id = task_queue.enqueue(long_job, name="long-job")
    await asyncio.wait_for(started.wait(), timeout=2.0)

    assert task_queue.cancel_task(running_id) is True
    running_status = task_queue.get_task_status(running_id)
    assert running_status is not None
    assert running_status["status"] == TaskStatus.CANCELLED

    with pytest.raises(asyncio.CancelledError):
        await task_queue.wait_for_task(running_id, timeout=2.0)

    # Yield once so finally block finishes cleanup
    await asyncio.sleep(0.05)
    assert task_queue.get_running_tasks() == []
    assert cancelled_events.count(queued_id) == 1
    assert cancelled_events.count(running_id) == 1
    assert task_queue.cancel("unknown-task") is False

    # A cancelled task can also be retried via retry_task()
    retried_id = task_queue.retry_task(queued_id)
    assert retried_id == queued_id
    res = await task_queue.wait_for_task(queued_id, timeout=2.0)
    assert res == "never"


@pytest.mark.asyncio
async def test_get_task_history_and_limit(task_queue):
    """Test get_task_history records terminal tasks and respects limit."""
    async def ok_job(val: int) -> int:
        return val * 2

    async def fail_job() -> None:
        raise KeyError("missing")

    id1 = task_queue.enqueue(ok_job, 1, name="job-1")
    await task_queue.wait_for_task(id1, timeout=2.0)

    id2 = task_queue.enqueue(fail_job, max_retries=0, name="job-2")
    with pytest.raises(KeyError):
        await task_queue.wait_for_task(id2, timeout=2.0)

    id3 = task_queue.enqueue(ok_job, 3, name="job-3")
    await task_queue.wait_for_task(id3, timeout=2.0)

    full_history = task_queue.get_task_history()
    assert [entry["task_id"] for entry in full_history] == [id1, id2, id3]
    assert [entry["status"] for entry in full_history] == [
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.COMPLETED,
    ]
    assert full_history[0]["name"] == "job-1"
    assert full_history[0]["result"] == 2
    assert full_history[1]["error"] == "'missing'"

    limited = task_queue.get_task_history(limit=2)
    assert [entry["task_id"] for entry in limited] == [id2, id3]
    assert task_queue.get_task_history(limit=0) == []


@pytest.mark.asyncio
async def test_parent_and_child_task_relationships(task_queue):
    """Test parent_task_id and child_task_ids tracking across enqueued tasks."""
    async def noop(label: str) -> str:
        return label

    parent_id = task_queue.enqueue(noop, "parent", name="parent-task", agent_type="orchestrator")
    child1_id = task_queue.enqueue(
        noop,
        "child-1",
        name="child-1",
        agent_type="researcher",
        parent_task_id=parent_id,
    )
    child2_id = task_queue.enqueue(
        noop,
        "child-2",
        name="child-2",
        agent_type="executor",
        parent_task_id=parent_id,
    )
    orphan_id = task_queue.enqueue(
        noop,
        "orphan",
        parent_task_id="missing-parent",
    )

    await task_queue.wait_for_task(parent_id, timeout=2.0)
    await task_queue.wait_for_task(child1_id, timeout=2.0)
    await task_queue.wait_for_task(child2_id, timeout=2.0)
    await task_queue.wait_for_task(orphan_id, timeout=2.0)

    parent_status = task_queue.get_task_status(parent_id)
    assert parent_status is not None
    assert parent_status["parent_task_id"] is None
    assert parent_status["child_task_ids"] == [child1_id, child2_id]

    child1_status = task_queue.get_task_status(child1_id)
    assert child1_status is not None
    assert child1_status["parent_task_id"] == parent_id
    assert child1_status["child_task_ids"] == []

    orphan_status = task_queue.get_task_status(orphan_id)
    assert orphan_status is not None
    assert orphan_status["parent_task_id"] == "missing-parent"


def test_queued_task_defaults():
    """Verify QueuedTask new lifecycle fields have expected defaults."""
    async def dummy() -> None:
        return None

    qt = QueuedTask(task_id="abc", priority=TaskPriority.NORMAL, coro=dummy)
    assert qt.name == "task"
    assert qt.agent_type == "orchestrator"
    assert qt.status == TaskStatus.QUEUED
    assert qt.started_at is None
    assert qt.completed_at is None
    assert qt.parent_task_id is None
    assert qt.child_task_ids == []


def test_jarvis_error_base_and_to_dict():
    """Test JarvisError defaults, defensive details copy, retryable flag, and to_dict()."""
    raw_details = {"component": "queue", "attempt": 1}
    err = JarvisError("Something failed", details=raw_details, retryable=True)

    # Mutating caller dict must not alter exception details
    raw_details["attempt"] = 99

    assert isinstance(err, Exception)
    assert err.message == "Something failed"
    assert err.error_code == "JARVIS_ERROR"
    assert err.details == {"component": "queue", "attempt": 1}
    assert err.retryable is True
    assert err.to_dict() == {
        "error": "Something failed",
        "error_code": "JARVIS_ERROR",
        "details": {"component": "queue", "attempt": 1},
        "retryable": True,
    }

    custom = JarvisError("Custom", error_code="CUSTOM_42")
    assert custom.error_code == "CUSTOM_42"
    assert custom.details == {}
    assert custom.retryable is False


@pytest.mark.parametrize(
    ("exc_cls", "expected_code"),
    [
        (AuthenticationError, "AUTH_ERROR"),
        (AuthorizationError, "FORBIDDEN"),
        (ValidationError, "VALIDATION_ERROR"),
        (ResourceError, "RESOURCE_ERROR"),
        (AgentError, "AGENT_ERROR"),
        (ToolExecutionError, "TOOL_EXECUTION_ERROR"),
        (JarvisMemoryError, "MEMORY_ERROR"),
        (ProviderError, "PROVIDER_ERROR"),
    ],
)
def test_jarvis_error_subclasses(exc_cls, expected_code):
    """Test all JarvisError subclasses preserve hierarchy, default codes, and to_dict()."""
    assert issubclass(exc_cls, JarvisError)

    err = exc_cls("failure", details={"source": expected_code}, retryable=True)
    assert isinstance(err, JarvisError)
    assert err.error_code == expected_code
    assert err.retryable is True
    assert err.to_dict() == {
        "error": "failure",
        "error_code": expected_code,
        "details": {"source": expected_code},
        "retryable": True,
    }

    override = exc_cls("override", error_code="OVERRIDE_CODE", retryable=False)
    assert override.error_code == "OVERRIDE_CODE"
    assert override.retryable is False
