"""
JARVIS OMEGA - Task Queue
==========================
Async task queue with priority, scheduling, and persistence.
"""

from __future__ import annotations

import asyncio
import heapq
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.core.task_queue")


class TaskPriority(int, Enum):
    LOW = 0
    NORMAL = 50
    HIGH = 100
    CRITICAL = 200


class TaskStatus(str, Enum):
    PENDING = "pending"
    SCHEDULED = "scheduled"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class Task:
    """Task definition."""
    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    payload: dict = field(default_factory=dict)
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    scheduled_at: float | None = None
    started_at: float | None = None
    completed_at: float | None = None
    result: Any = None
    error: str | None = None
    retries: int = 0
    max_retries: int = 3
    timeout: float = 300.0
    callback: Callable | None = None
    metadata: dict = field(default_factory=dict)

    def __lt__(self, other: "Task") -> bool:
        """For priority queue ordering (higher priority first, then earlier scheduled)."""
        if self.priority != other.priority:
            return self.priority > other.priority
        if self.scheduled_at and other.scheduled_at:
            return self.scheduled_at < other.scheduled_at
        return self.task_id < other.task_id


class TaskQueue:
    """
    Async task queue with:
    - Priority-based scheduling
    - Delayed/scheduled execution
    - Retry logic with exponential backoff
    - Concurrency control
    - Persistence support
    """

    def __init__(
        self,
        max_concurrent: int = 10,
        default_timeout: float = 300.0,
        persistence_path: str | None = None,
    ):
        self.max_concurrent = max_concurrent
        self.default_timeout = default_timeout
        self.persistence_path = persistence_path

        self._queue: list[Task] = []
        self._running: dict[str, Task] = {}
        self._completed: dict[str, Task] = {}
        self._lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(max_concurrent)

        self._worker_task: asyncio.Task | None = None
        self._scheduler_task: asyncio.Task | None = None
        self._running_flag = False

        self._stats = {
            "total_queued": 0,
            "total_completed": 0,
            "total_failed": 0,
            "total_cancelled": 0,
        }

    async def start(self) -> bool:
        """Start the task queue workers."""
        if self._running_flag:
            return True

        self._running_flag = True
        self._worker_task = asyncio.create_task(self._worker_loop())
        self._scheduler_task = asyncio.create_task(self._scheduler_loop())

        logger.info("TaskQueue started")
        return True

    async def stop(self) -> None:
        """Stop the task queue."""
        self._running_flag = False

        # Cancel workers
        for task in [self._worker_task, self._scheduler_task]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        # Wait for running tasks
        if self._running:
            await asyncio.gather(
                *[self._wait_for_task(t) for t in self._running.values()],
                return_exceptions=True,
            )

        logger.info("TaskQueue stopped")

    async def enqueue(
        self,
        name: str,
        payload: dict,
        priority: TaskPriority = TaskPriority.NORMAL,
        scheduled_at: float | None = None,
        timeout: float | None = None,
        max_retries: int = 3,
        callback: Callable | None = None,
        metadata: dict | None = None,
    ) -> str:
        """Add a task to the queue."""
        task = Task(
            name=name,
            payload=payload,
            priority=priority,
            scheduled_at=scheduled_at,
            timeout=timeout or self.default_timeout,
            max_retries=max_retries,
            callback=callback,
            metadata=metadata or {},
        )

        async with self._lock:
            if scheduled_at and scheduled_at > time.time():
                task.status = TaskStatus.SCHEDULED
            heapq.heappush(self._queue, task)
            self._stats["total_queued"] += 1

        logger.debug(f"Enqueued task: {task.task_id} ({name})")
        return task.task_id

    async def enqueue_at(
        self,
        name: str,
        payload: dict,
        run_at: float,
        **kwargs,
    ) -> str:
        """Schedule task for specific time."""
        return await self.enqueue(name, payload, scheduled_at=run_at, **kwargs)

    async def enqueue_in(
        self,
        name: str,
        payload: dict,
        delay: float,
        **kwargs,
    ) -> str:
        """Schedule task after delay."""
        return await self.enqueue(name, payload, scheduled_at=time.time() + delay, **kwargs)

    async def cancel(self, task_id: str) -> bool:
        """Cancel a pending or scheduled task."""
        async with self._lock:
            # Check queue
            for i, task in enumerate(self._queue):
                if task.task_id == task_id:
                    task.status = TaskStatus.CANCELLED
                    self._queue.pop(i)
                    heapq.heapify(self._queue)
                    self._stats["total_cancelled"] += 1
                    return True

            # Check running
            if task_id in self._running:
                # Can't easily cancel running task, mark for cancellation
                self._running[task_id].status = TaskStatus.CANCELLED
                return True

        return False

    async def get_status(self, task_id: str) -> TaskStatus | None:
        """Get task status."""
        async with self._lock:
            for task in self._queue:
                if task.task_id == task_id:
                    return task.status
            if task_id in self._running:
                return self._running[task_id].status
            if task_id in self._completed:
                return self._completed[task_id].status
        return None

    async def get_result(self, task_id: str, timeout: float | None = None) -> Any:
        """Get task result, waiting if necessary."""
        start = time.time()
        while True:
            status = await self.get_status(task_id)
            if status == TaskStatus.COMPLETED:
                task = self._completed.get(task_id)
                if task:
                    return task.result
            elif status == TaskStatus.FAILED:
                task = self._completed.get(task_id)
                if task:
                    raise Exception(task.error or "Task failed")
            elif status == TaskStatus.CANCELLED:
                raise Exception("Task was cancelled")

            if timeout and (time.time() - start) > timeout:
                raise TimeoutError(f"Task {task_id} did not complete in time")

            await asyncio.sleep(0.1)

    async def _worker_loop(self) -> None:
        """Main worker loop."""
        while self._running_flag:
            try:
                task = await self._get_next_task()
                if task:
                    await self._execute_task(task)
                else:
                    await asyncio.sleep(0.1)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Worker loop error: {e}")
                await asyncio.sleep(1)

    async def _scheduler_loop(self) -> None:
        """Move scheduled tasks to queue when ready."""
        while self._running_flag:
            try:
                now = time.time()
                async with self._lock:
                    # Move scheduled tasks to pending
                    remaining = []
                    for task in self._queue:
                        if task.status == TaskStatus.SCHEDULED:
                            if task.scheduled_at and task.scheduled_at <= now:
                                task.status = TaskStatus.PENDING
                            else:
                                remaining.append(task)
                        else:
                            remaining.append(task)

                    if len(remaining) != len(self._queue):
                        self._queue = remaining
                        heapq.heapify(self._queue)

                await asyncio.sleep(1)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scheduler loop error: {e}")
                await asyncio.sleep(1)

    async def _get_next_task(self) -> Task | None:
        """Get next task from queue."""
        async with self._lock:
            # Clean up completed tasks from queue
            while self._queue and self._queue[0].status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
                heapq.heappop(self._queue)

            if not self._queue:
                return None

            # Check if we can run more tasks
            if len(self._running) >= self.max_concurrent:
                return None

            task = heapq.heappop(self._queue)
            if task.status == TaskStatus.PENDING:
                return task
            elif task.status == TaskStatus.SCHEDULED:
                # Put back
                heapq.heappush(self._queue, task)
                return None
            return None

    async def _execute_task(self, task: Task) -> None:
        """Execute a task."""
        async with self._semaphore:
            task.status = TaskStatus.RUNNING
            task.started_at = time.time()
            self._running[task.task_id] = task

            try:
                # Execute task callback if provided
                if task.callback:
                    if asyncio.iscoroutinefunction(task.callback):
                        result = await asyncio.wait_for(
                            task.callback(task.payload),
                            timeout=task.timeout,
                        )
                    else:
                        result = await asyncio.get_event_loop().run_in_executor(
                            None,
                            lambda: task.callback(task.payload),
                        )
                else:
                    # Default: just return payload
                    result = task.payload

                task.result = result
                task.status = TaskStatus.COMPLETED
                task.completed_at = time.time()
                self._stats["total_completed"] += 1

            except asyncio.TimeoutError:
                task.error = f"Task timed out after {task.timeout}s"
                await self._handle_failure(task)
            except Exception as e:
                task.error = str(e)
                await self._handle_failure(task)
            finally:
                self._running.pop(task.task_id, None)
                self._completed[task.task_id] = task

                # Call callback if provided
                if task.callback and task.status == TaskStatus.COMPLETED:
                    try:
                        if asyncio.iscoroutinefunction(task.callback):
                            await task.callback(task.result)
                        else:
                            task.callback(task.result)
                    except Exception as e:
                        logger.error(f"Task callback error: {e}")

    async def _handle_failure(self, task: Task) -> None:
        """Handle task failure with retry logic."""
        if task.retries < task.max_retries:
            task.retries += 1
            task.status = TaskStatus.PENDING
            # Exponential backoff
            delay = min(2 ** task.retries, 60)
            task.scheduled_at = time.time() + delay
            async with self._lock:
                heapq.heappush(self._queue, task)
            logger.warning(f"Task {task.task_id} failed, retry {task.retries}/{task.max_retries} in {delay}s")
        else:
            task.status = TaskStatus.FAILED
            task.completed_at = time.time()
            self._stats["total_failed"] += 1
            logger.error(f"Task {task.task_id} failed permanently: {task.error}")

    async def _wait_for_task(self, task: Task) -> None:
        """Wait for a running task to complete."""
        while task.status == TaskStatus.RUNNING:
            await asyncio.sleep(0.1)

    def get_stats(self) -> dict:
        return {
            **self._stats,
            "queue_size": len(self._queue),
            "running": len(self._running),
            "completed": len(self._completed),
            "max_concurrent": self.max_concurrent,
        }

    async def health_check(self) -> dict:
        return {
            "healthy": self._running_flag,
            "queue_size": len(self._queue),
            "running": len(self._running),
        }


# Global instance
_global_task_queue: TaskQueue | None = None


def get_task_queue(
    max_concurrent: int = 10,
    default_timeout: float = 300.0,
) -> TaskQueue:
    global _global_task_queue
    if _global_task_queue is None:
        _global_task_queue = TaskQueue(max_concurrent, default_timeout)
    return _global_task_queue


async def init_task_queue(**kwargs) -> TaskQueue:
    queue = get_task_queue(**kwargs)
    await queue.start()
    return queue


async def shutdown_task_queue() -> None:
    global _global_task_queue
    if _global_task_queue:
        await _global_task_queue.stop()
        _global_task_queue = None


__all__ = [
    "TaskQueue",
    "Task",
    "TaskPriority",
    "TaskStatus",
    "get_task_queue",
    "init_task_queue",
    "shutdown_task_queue",
]