"""
JARVIS OMEGA - Task Queue
=========================
Async task queue with priority support, persistence, and monitoring.
"""

from __future__ import annotations

import asyncio
import heapq
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Awaitable, Optional
from collections import defaultdict

logger = logging.getLogger("jarvis.task_queue")


# =============================================================================
# TASK TYPES
# =============================================================================

class TaskPriority(Enum):
    LOW = 0
    NORMAL = 1
    HIGH = 2
    CRITICAL = 3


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

        self._queue: list = []
        self._running: dict[str, asyncio.Task] = {}
        self._completed: dict[str, Any] = {}
        self._failed: dict[str, Exception] = {}
        self._running_flag = False
        self._worker_task: asyncio.Task | None = None
        self._stats = {
            "enqueued": 0,
            "completed": 0,
            "failed": 0,
            "retried": 0,
        }
        self._lock = asyncio.Lock()
        self._event_callbacks: dict[str, list[Callable]] = {
            "enqueued": [],
            "started": [],
            "completed": [],
            "failed": [],
            "retried": [],
        }

    async def start(self) -> None:
        """Start the task queue worker."""
        if self._running_flag:
            return
        self._running_flag = True
        self._worker_task = asyncio.create_task(self._worker_loop())
        logger.info("TaskQueue started")

    async def stop(self) -> None:
        """Stop the task queue."""
        self._running_flag = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        logger.info("TaskQueue stopped")

    def enqueue(
        self,
        coro: Callable[..., Awaitable[Any]],
        *args,
        priority: TaskPriority = TaskPriority.NORMAL,
        scheduled_at: float | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        metadata: dict | None = None,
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
            timeout=timeout or self.default_timeout,
            max_retries=max_retries or self.max_retries,
            metadata=metadata or {},
        )

        heapq.heappush(self._queue, task)
        self._stats["enqueued"] += 1

        # Trigger callbacks
        for callback in self._event_callbacks["enqueued"]:
            try:
                callback(task)
            except Exception as e:
                logger.error(f"Enqueue callback error: {e}")

        return task_id

    def enqueue_sync(self, func: Callable, *args, **kwargs) -> str:
        """Enqueue a synchronous function by wrapping it."""
        async def wrapper():
            loop = asyncio.get_event_loop()
            return await asyncio.get_event_loop().run_in_executor(None, func, *args)

        return self.enqueue(wrapper, *args, priority=TaskPriority.NORMAL)

    # -------------------------------------------------------------------------
    # EVENT CALLBACKS
    # -------------------------------------------------------------------------

    def on_event(self, event: str, callback: Callable) -> None:
        """Register event callback."""
        if event in self._event_callbacks:
            self._event_callbacks[event].append(callback)

    # -------------------------------------------------------------------------
    # WORKER LOOP
    # -------------------------------------------------------------------------

    async def _worker_loop(self) -> None:
        """Main worker loop that processes the queue."""
        while self._running_flag:
            try:
                # Check for scheduled tasks
                now = time.time()
                while self._queue and self._queue[0].scheduled_at and self._queue[0].scheduled_at <= now:
                    task = heapq.heappop(self._queue)
                    await self._execute_task(task)

                # Check for runnable tasks
                if self._queue and len(self._running) < self.max_concurrent:
                    task = heapq.heappop(self._queue)
                    if task.scheduled_at and task.scheduled_at > now:
                        # Put back, not ready yet
                        heapq.heappush(self._queue, task)
                        await asyncio.sleep(0.1)
                        continue

                    await self._execute_task(task)
                else:
                    # No tasks ready, wait a bit
                    await asyncio.sleep(0.1)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Worker loop error: {e}")
                await asyncio.sleep(0.1)

    async def _execute_task(self, task: QueuedTask) -> None:
        """Execute a single task with retries and timeout."""
        task_id = task.task_id
        self._running[task_id] = asyncio.current_task()

        # Trigger started callbacks
        for cb in self._event_callbacks["started"]:
            try:
                cb(task)
            except Exception:
                pass

        start_time = time.time()
        last_exception = None

        try:
            for attempt in range(task.max_retries + 1):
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

                    result_obj = TaskResult(
                        task_id=task.task_id,
                        success=True,
                        result=result,
                        execution_time=time.time() - start_time,
                        retries=task.retries,
                    )

                    self._completed[task.task_id] = result_obj
                    self._stats["completed"] += 1

                    # Trigger completion callbacks
                    for cb in self._event_callbacks["completed"]:
                        try:
                            cb(task, result)
                        except Exception:
                            pass

                    return

                except asyncio.TimeoutError:
                    last_exception = TimeoutError(f"Task timed out after {task.timeout}s")
                    task.retries += 1
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    last_exception = e
                    task.retries += 1

                if task.retries <= task.max_retries:
                    # Exponential backoff
                    wait_time = min(2 ** task.retries, 60)
                    logger.warning(f"Task {task.task_id} failed (attempt {task.retries}), retrying in {wait_time}s: {last_exception}")
                    await asyncio.sleep(wait_time)
                    self._stats["retried"] += 1

                    # Trigger retry callbacks
                    for cb in self._event_callbacks["retried"]:
                        try:
                            cb(task, last_exception)
                        except Exception:
                            pass
                else:
                    break

            # All retries exhausted
            error_msg = str(last_exception) if last_exception else "Unknown error"

            result_obj = TaskResult(
                task_id=task.task_id,
                success=False,
                error=error_msg,
                execution_time=time.time() - start_time,
                retries=task.retries,
            )

            self._completed[task.task_id] = result_obj
            self._failed[task.task_id] = last_exception
            self._stats["failed"] += 1

            for cb in self._event_callbacks["failed"]:
                try:
                    cb(task, last_exception)
                except Exception:
                    pass

            logger.error(f"Task failed after {task.retries} retries: {task_id} - {last_exception}")
        finally:
            self._running.pop(task_id, None)

    def on_event(self, event: str, callback: Callable) -> None:
        """Register event callback."""
        if event in self._event_callbacks:
            self._event_callbacks[event].append(callback)

    async def execute(self, task_name: str, *args, **kwargs) -> Any:
        """Execute a task and wait for result."""
        task_id = self.enqueue(self._get_coro(task_name), priority=TaskPriority.HIGH)
        return await self.wait_for_task(task_id)

    def _get_coro(self, task_name: str):
        """Get coroutine for built-in task."""
        # This would map to registered task functions
        raise NotImplementedError("Task functions must be registered")

    def get_result(self, task_id: str) -> Any:
        """Get task result."""
        if task_id in self._completed:
            return self._completed[task_id].result
        if task_id in self._failed:
            raise self._failed[task_id]
        return None

    async def wait_for_task(self, task_id: str, timeout: float | None = None) -> Any:
        """Wait for a task to complete and return its result."""
        start = time.time()
        while True:
            if task_id in self._completed:
                return self._completed[task_id].result
            if task_id in self._failed:
                raise self._failed[task_id]
            if timeout and time.time() - start > timeout:
                raise TimeoutError(f"Task {task_id} timed out")
            await asyncio.sleep(0.1)

    def cancel(self, task_id: str) -> bool:
        """Cancel a queued or running task."""
        # Check queued
        for i, task in enumerate(self._queue):
            if task.task_id == task_id:
                self._queue.pop(i)
                heapq.heapify(self._queue)
                return True

        # Check running
        if task_id in self._running:
            self._running[task_id].cancel()
            return True

        return False

    def get_stats(self) -> dict:
        """Get queue statistics."""
        return {
            **self._stats,
            "queued": len(self._queue),
            "running": len(self._running),
            "completed": len(self._completed),
            "failed": len(self._failed),
        }

    async def wait_for_task(self, task_id: str, timeout: float | None = None) -> Any:
        """Wait for a task to complete and return its result."""
        start = time.time()
        while True:
            if task_id in self._completed:
                return self._completed[task_id].result
            if task_id in self._failed:
                raise self._failed[task_id]
            if timeout and time.time() - start > timeout:
                raise TimeoutError(f"Task {task_id} timed out")
            await asyncio.sleep(0.1)

    def get_pending_tasks(self, limit: int = 100) -> list[dict]:
        """Get pending tasks."""
        tasks = []
        for task in sorted(self._queue, key=lambda t: (t.priority.value, t.created_at))[:limit]:
            tasks.append({
                "task_id": task.task_id,
                "priority": task.priority.name,
                "created_at": task.created_at,
                "scheduled_at": task.scheduled_at,
            })
        return tasks

    def get_running_tasks(self) -> list[dict]:
        """Get currently running tasks."""
        return [
            {
                "task_id": task_id,
                "started_at": task.created_at,
            }
            for task_id, task in self._running.items()
        ]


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
    "get_task_queue",
    "init_task_queue",
    "shutdown_task_queue",
]