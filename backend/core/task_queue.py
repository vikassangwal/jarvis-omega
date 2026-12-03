"""
JARVIS OMEGA - Task Queue
=========================
Async task queue with priority support, persistence, and monitoring.
"""

from __future__ import annotations

import asyncio
import contextlib
import heapq
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable

logger = logging.getLogger("jarvis.task_queue")


# =============================================================================
# TASK TYPES
# =============================================================================

class TaskPriority(Enum):
    LOW = 0
    NORMAL = 1
    HIGH = 2
    CRITICAL = 3


class TaskStatus(str, Enum):
    """Lifecycle status values for tasks managed by TaskQueue."""

    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


@dataclass
class QueuedTask:
    task_id: str
    priority: TaskPriority
    coro: Callable[..., Awaitable[Any]]
    args: tuple = field(default_factory=tuple)
    kwargs: dict = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    scheduled_at: float | None = None
    retries: int = 0
    max_retries: int = 3
    timeout: float = 300.0
    metadata: dict = field(default_factory=dict)
    name: str = "task"
    agent_type: str = "orchestrator"
    status: TaskStatus = TaskStatus.QUEUED
    started_at: float | None = None
    completed_at: float | None = None
    parent_task_id: str | None = None
    child_task_ids: list[str] = field(default_factory=list)

    def __lt__(self, other: "QueuedTask") -> bool:
        # Higher priority first, then earlier creation time
        if self.priority != other.priority:
            return self.priority.value > other.priority.value
        return self.created_at < other.created_at


@dataclass
class TaskResult:
    task_id: str
    success: bool
    result: Any = None
    error: str | None = None
    execution_time: float = 0.0
    retries: int = 0


class TaskQueue:
    """
    Priority-based async task queue with retries, scheduling, and monitoring.
    """

    def __init__(
        self,
        max_concurrent: int = 10,
        default_timeout: float = 300.0,
        max_retries: int = 3,
    ):
        self.max_concurrent = max_concurrent
        self.default_timeout = default_timeout
        self.max_retries = max_retries

        self._queue: list[QueuedTask] = []
        self._running: dict[str, asyncio.Task] = {}
        self._running_meta: dict[str, dict[str, Any]] = {}
        self._completed: dict[str, TaskResult] = {}
        self._failed: dict[str, BaseException] = {}
        self._tasks: dict[str, QueuedTask] = {}
        self._history: list[dict[str, Any]] = []
        self._max_history = 1000
        self._handlers: dict[str, Callable[..., Any]] = {}
        self._running_flag = False
        self._worker_task: asyncio.Task | None = None
        self._stats = {
            "enqueued": 0,
            "completed": 0,
            "failed": 0,
            "retried": 0,
            "cancelled": 0,
        }
        self._lock = asyncio.Lock()
        self._event_callbacks: dict[str, list[Callable]] = {
            "enqueued": [],
            "started": [],
            "completed": [],
            "failed": [],
            "retried": [],
            "cancelled": [],
        }

    async def start(self) -> None:
        """Start the task queue worker."""
        if self._running_flag:
            return
        self._running_flag = True
        self._worker_task = asyncio.create_task(self._worker_loop())
        logger.info("TaskQueue started")

    async def stop(self) -> None:
        """Stop the task queue and cancel any in-flight tasks."""
        self._running_flag = False
        if self._worker_task:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
            self._worker_task = None

        running_tasks = list(self._running.values())
        for task in running_tasks:
            if not task.done():
                task.cancel()
        if running_tasks:
            await asyncio.gather(*running_tasks, return_exceptions=True)

        self._running.clear()
        self._running_meta.clear()
        logger.info("TaskQueue stopped")

    # -------------------------------------------------------------------------
    # HANDLER REGISTRATION
    # -------------------------------------------------------------------------

    def register_handler(self, name: str, coro: Callable[..., Any]) -> None:
        """Register a named task handler (async or sync callable)."""
        if not name or not isinstance(name, str):
            raise ValueError("Task handler name must be a non-empty string")
        if not callable(coro):
            raise TypeError(f"Task handler for '{name}' must be callable")
        self._handlers[name] = coro

    def unregister_handler(self, name: str) -> bool:
        """Remove a registered task handler by name."""
        return self._handlers.pop(name, None) is not None

    def _get_coro(self, task_name: str) -> Callable[..., Any]:
        """Look up a registered task handler by name."""
        if task_name not in self._handlers:
            raise KeyError(f"Task handler '{task_name}' is not registered")
        return self._handlers[task_name]

    # -------------------------------------------------------------------------
    # ENQUEUEING
    # -------------------------------------------------------------------------

    def enqueue(
        self,
        coro: Callable[..., Awaitable[Any]],
        *args,
        priority: TaskPriority = TaskPriority.NORMAL,
        scheduled_at: float | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        metadata: dict | None = None,
        name: str = "task",
        agent_type: str = "orchestrator",
        parent_task_id: str | None = None,
        **kwargs,
    ) -> str:
        """
        Enqueue a coroutine for execution.

        Returns:
            task_id: Unique identifier for the task
        """
        task_id = uuid.uuid4().hex

        task = QueuedTask(
            task_id=task_id,
            priority=priority,
            coro=coro,
            args=args,
            kwargs=kwargs,
            scheduled_at=scheduled_at,
            timeout=self.default_timeout if timeout is None else timeout,
            max_retries=self.max_retries if max_retries is None else max_retries,
            metadata=metadata or {},
            name=name or "task",
            agent_type=agent_type or "orchestrator",
            status=TaskStatus.QUEUED,
            parent_task_id=parent_task_id,
        )

        self._tasks[task_id] = task
        if parent_task_id and parent_task_id in self._tasks:
            parent_task = self._tasks[parent_task_id]
            if task_id not in parent_task.child_task_ids:
                parent_task.child_task_ids.append(task_id)

        heapq.heappush(self._queue, task)
        self._stats["enqueued"] += 1
        self._emit_event("enqueued", task)

        return task_id

    def enqueue_sync(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
        """Enqueue a synchronous function by wrapping it with ``asyncio.to_thread``."""
        async def wrapper(*a: Any, **kw: Any) -> Any:
            return await asyncio.to_thread(func, *a, **kw)

        return self.enqueue(wrapper, *args, priority=TaskPriority.NORMAL, **kwargs)

    # -------------------------------------------------------------------------
    # EVENT CALLBACKS
    # -------------------------------------------------------------------------

    def on_event(self, event: str, callback: Callable) -> None:
        """Register event callback."""
        if event in self._event_callbacks:
            self._event_callbacks[event].append(callback)

    def _emit_event(self, event: str, *args: Any) -> None:
        """Invoke registered callbacks for an event without propagating callback errors."""
        for cb in self._event_callbacks.get(event, ()):
            try:
                cb(*args)
            except Exception as exc:
                logger.error(f"TaskQueue '{event}' callback error: {exc}")

    # -------------------------------------------------------------------------
    # LIFECYCLE HELPERS
    # -------------------------------------------------------------------------

    def _task_to_dict(self, task: QueuedTask) -> dict[str, Any]:
        """Serialize a QueuedTask and its latest outcome into a status/history dictionary."""
        result_obj = self._completed.get(task.task_id)
        failed_exc = self._failed.get(task.task_id)
        error_msg: str | None = None
        if failed_exc is not None:
            error_msg = str(failed_exc)
        elif result_obj is not None and not result_obj.success:
            error_msg = result_obj.error

        return {
            "task_id": task.task_id,
            "name": task.name,
            "agent_type": task.agent_type,
            "status": task.status.value,
            "priority": task.priority.name,
            "created_at": task.created_at,
            "started_at": task.started_at,
            "completed_at": task.completed_at,
            "scheduled_at": task.scheduled_at,
            "retries": task.retries,
            "max_retries": task.max_retries,
            "timeout": task.timeout,
            "parent_task_id": task.parent_task_id,
            "child_task_ids": list(task.child_task_ids),
            "metadata": dict(task.metadata),
            "result": result_obj.result if result_obj and result_obj.success else None,
            "error": error_msg,
            "execution_time": result_obj.execution_time if result_obj else None,
        }

    def _record_history(self, task: QueuedTask) -> None:
        """Append a terminal lifecycle snapshot to bounded task history."""
        snapshot = self._task_to_dict(task)
        snapshot["recorded_at"] = time.time()
        self._history.append(snapshot)
        if len(self._history) > self._max_history:
            self._history = self._history[-self._max_history:]

    def _mark_started(self, task: QueuedTask) -> float:
        """Mark a task as RUNNING and populate its running metadata entry."""
        now = time.time()
        task.status = TaskStatus.RUNNING
        if task.started_at is None:
            task.started_at = now
        self._tasks[task.task_id] = task
        self._running_meta[task.task_id] = {
            "task_id": task.task_id,
            "name": task.name,
            "agent_type": task.agent_type,
            "status": task.status.value,
            "priority": task.priority.name,
            "created_at": task.created_at,
            "started_at": task.started_at,
            "metadata": dict(task.metadata),
        }
        return task.started_at

    def _mark_cancelled(self, task: QueuedTask) -> None:
        """Transition a task to CANCELLED once and emit cancellation event/history."""
        if task.status == TaskStatus.CANCELLED:
            return
        task.status = TaskStatus.CANCELLED
        task.completed_at = time.time()
        self._stats["cancelled"] += 1
        self._record_history(task)
        self._emit_event("cancelled", task)

    # -------------------------------------------------------------------------
    # WORKER LOOP
    # -------------------------------------------------------------------------

    def _spawn_task(self, task: QueuedTask) -> None:
        """Schedule a QueuedTask for concurrent execution and track its metadata."""
        self._mark_started(task)
        async_task = asyncio.create_task(self._execute_task(task))
        self._running[task.task_id] = async_task

    async def _worker_loop(self) -> None:
        """Main worker loop that processes the queue."""
        while self._running_flag:
            try:
                now = time.time()
                dispatched = False

                while self._queue and len(self._running) < self.max_concurrent:
                    head = self._queue[0]
                    if head.scheduled_at and head.scheduled_at > now:
                        break
                    task = heapq.heappop(self._queue)
                    self._spawn_task(task)
                    dispatched = True

                if not dispatched:
                    await asyncio.sleep(0.02)
                else:
                    # Yield control so spawned tasks can start immediately
                    await asyncio.sleep(0)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Worker loop error: {e}")
                await asyncio.sleep(0.05)

    async def _execute_task(self, task: QueuedTask) -> None:
        """Execute a single task with retries and timeout."""
        task_id = task.task_id
        if task.status == TaskStatus.CANCELLED:
            return

        current = asyncio.current_task()
        if current is not None:
            self._running[task_id] = current
        if task_id not in self._running_meta:
            self._mark_started(task)

        self._emit_event("started", task)

        start_time = time.time()
        last_exception: BaseException | None = None

        try:
            for attempt in range(task.max_retries + 1):
                if attempt > 0:
                    task.status = TaskStatus.RUNNING
                try:
                    # Execute with timeout
                    if asyncio.iscoroutinefunction(task.coro):
                        result = await asyncio.wait_for(
                            task.coro(*task.args, **task.kwargs),
                            timeout=task.timeout,
                        )
                    else:
                        result = await asyncio.wait_for(
                            asyncio.to_thread(task.coro, *task.args, **task.kwargs),
                            timeout=task.timeout,
                        )

                    completed_at = time.time()
                    result_obj = TaskResult(
                        task_id=task.task_id,
                        success=True,
                        result=result,
                        execution_time=completed_at - start_time,
                        retries=task.retries,
                    )

                    task.status = TaskStatus.COMPLETED
                    task.completed_at = completed_at
                    self._completed[task.task_id] = result_obj
                    self._stats["completed"] += 1
                    self._record_history(task)
                    self._emit_event("completed", task, result)
                    return

                except asyncio.TimeoutError:
                    last_exception = TimeoutError(f"Task timed out after {task.timeout}s")
                    task.retries += 1
                except asyncio.CancelledError:
                    self._mark_cancelled(task)
                    raise
                except Exception as e:
                    last_exception = e
                    task.retries += 1

                if task.retries <= task.max_retries:
                    task.status = TaskStatus.RETRYING
                    wait_time = min(2 ** task.retries, 60)
                    logger.warning(
                        f"Task {task.task_id} failed (attempt {task.retries}), retrying in {wait_time}s: {last_exception}"
                    )
                    await asyncio.sleep(wait_time)
                    self._stats["retried"] += 1
                    self._emit_event("retried", task, last_exception)
                else:
                    break

            # All retries exhausted
            completed_at = time.time()
            error_msg = str(last_exception) if last_exception else "Unknown error"

            result_obj = TaskResult(
                task_id=task.task_id,
                success=False,
                error=error_msg,
                execution_time=completed_at - start_time,
                retries=task.retries,
            )

            task.status = TaskStatus.FAILED
            task.completed_at = completed_at
            self._completed[task.task_id] = result_obj
            self._failed[task.task_id] = last_exception or RuntimeError(error_msg)
            self._stats["failed"] += 1
            self._record_history(task)
            self._emit_event("failed", task, last_exception)

            logger.error(f"Task failed after {task.retries} retries: {task_id} - {last_exception}")
        finally:
            self._running.pop(task_id, None)
            self._running_meta.pop(task_id, None)

    async def execute(self, task_name: str, *args: Any, **kwargs: Any) -> Any:
        """Execute a registered task handler by name and wait for its result."""
        coro = self._get_coro(task_name)
        task_id = self.enqueue(coro, *args, priority=TaskPriority.HIGH, name=task_name, **kwargs)
        return await self.wait_for_task(task_id)

    def get_result(self, task_id: str) -> Any:
        """Get task result or raise if the task failed."""
        if task_id in self._failed:
            raise self._failed[task_id]
        if task_id in self._completed:
            return self._completed[task_id].result
        return None

    async def wait_for_task(self, task_id: str, timeout: float | None = None) -> Any:
        """Wait for a task to complete and return its result."""
        start = time.time()
        while True:
            if task_id in self._failed:
                raise self._failed[task_id]
            if task_id in self._completed:
                return self._completed[task_id].result
            task = self._tasks.get(task_id)
            if task is not None and task.status == TaskStatus.CANCELLED:
                raise asyncio.CancelledError(f"Task {task_id} was cancelled")
            if timeout is not None and time.time() - start > timeout:
                raise TimeoutError(f"Task {task_id} timed out")
            await asyncio.sleep(0.02)

    def get_task_status(self, task_id: str) -> dict[str, Any] | None:
        """Return full lifecycle status dictionary for a task, or None if unknown."""
        task = self._tasks.get(task_id)
        if task is None:
            return None
        return self._task_to_dict(task)

    def cancel_task(self, task_id: str) -> bool:
        """Cancel a queued or running task and transition its status to CANCELLED."""
        for i, task in enumerate(self._queue):
            if task.task_id == task_id:
                self._queue.pop(i)
                heapq.heapify(self._queue)
                self._mark_cancelled(task)
                return True

        if task_id in self._running:
            task = self._tasks.get(task_id)
            if task is not None:
                self._mark_cancelled(task)
            self._running[task_id].cancel()
            return True

        return False

    def cancel(self, task_id: str) -> bool:
        """Cancel a queued or running task (alias for ``cancel_task``)."""
        return self.cancel_task(task_id)

    def retry_task(self, task_id: str) -> str | None:
        """Re-enqueue a failed or cancelled task, incrementing retries and emitting 'retried'."""
        task = self._tasks.get(task_id)
        if task is None or task.status not in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            return None

        prev_error = self._failed.pop(task_id, None)
        self._completed.pop(task_id, None)

        task.retries += 1
        task.status = TaskStatus.RETRYING
        task.started_at = None
        task.completed_at = None
        task.scheduled_at = None

        heapq.heappush(self._queue, task)
        self._stats["retried"] += 1
        self._emit_event("retried", task, prev_error)
        return task.task_id

    def get_task_history(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recorded terminal task snapshots (most recent entries up to ``limit``)."""
        if limit <= 0:
            return []
        return [dict(entry) for entry in self._history[-limit:]]

    def get_stats(self) -> dict:
        """Get queue statistics."""
        return {
            **self._stats,
            "queued": len(self._queue),
            "running": len(self._running),
            "completed": len(self._completed),
            "failed": len(self._failed),
            "registered_handlers": len(self._handlers),
        }

    def get_pending_tasks(self, limit: int = 100) -> list[dict]:
        """Get pending tasks."""
        tasks = []
        for task in sorted(self._queue, key=lambda t: (-t.priority.value, t.created_at))[:limit]:
            tasks.append({
                "task_id": task.task_id,
                "priority": task.priority.name,
                "created_at": task.created_at,
                "scheduled_at": task.scheduled_at,
            })
        return tasks

    def get_running_tasks(self) -> list[dict[str, Any]]:
        """Get metadata for currently running tasks."""
        return [dict(meta) for meta in self._running_meta.values()]


# =============================================================================
# GLOBAL TASK QUEUE INSTANCE
# =============================================================================

_global_task_queue: TaskQueue | None = None


def get_task_queue() -> TaskQueue:
    global _global_task_queue
    if _global_task_queue is None:
        _global_task_queue = TaskQueue()
    return _global_task_queue


async def init_task_queue(max_concurrent: int = 10) -> TaskQueue:
    queue = get_task_queue()
    await queue.start()
    return queue


async def shutdown_task_queue() -> None:
    global _global_task_queue
    if _global_task_queue:
        await _global_task_queue.stop()
        _global_task_queue = None


__all__ = [
    "TaskQueue",
    "QueuedTask",
    "TaskResult",
    "TaskPriority",
    "TaskStatus",
    "get_task_queue",
    "init_task_queue",
    "shutdown_task_queue",
]
