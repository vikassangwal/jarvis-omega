"""
JARVIS OMEGA - Event Bus
========================
High-performance pub/sub event bus for inter-agent communication.
Supports async handlers, wildcard subscriptions, event replay, and persistence.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Awaitable, Optional

logger = logging.getLogger("jarvis.core.event_bus")


# =============================================================================
# EVENT DEFINITIONS
# =============================================================================

@dataclass
class Event:
    """Event structure for the event bus."""
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str = ""
    source: str = ""
    payload: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    correlation_id: str = ""
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "source": self.source,
            "payload": self.payload,
            "timestamp": self.timestamp,
            "correlation_id": self.correlation_id,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Event":
        return cls(**data)


# =============================================================================
# EVENT BUS
# =============================================================================

class EventBus:
    """
    High-performance async event bus with:
    - Wildcard pattern matching (e.g., "agent.*", "system.*")
    - Async handler execution with concurrency control
    - Event persistence and replay
    - Dead letter queue for failed handlers
    - Metrics and monitoring
    """

    def __init__(
        self,
        max_concurrent_handlers: int = 100,
        persist_events: bool = True,
        persistence_path: str = "./data/events",
        max_event_history: int = 10000,
    ):
        self.max_concurrent_handlers = max_concurrent_handlers
        self.persist_events = persist_events
        self.persistence_path = Path(persistence_path)
        self.max_event_history = max_event_history

        # Subscriptions: event_type -> list of (handler, filter_fn)
        self._subscriptions: dict[str, list[tuple[Callable, Optional[Callable]]]] = defaultdict(list)
        # Wildcard subscriptions
        self._wildcard_subscriptions: list[tuple[str, Callable, Optional[Callable]]] = []

        # Event history for replay
        self._event_history: list[Event] = []

        # Dead letter queue
        self._dead_letter_queue: list[dict] = []

        # Metrics
        self._stats = {
            "events_published": 0,
            "events_delivered": 0,
            "handler_errors": 0,
            "dead_letter_count": 0,
        }

        # Concurrency control
        self._semaphore = asyncio.Semaphore(max_concurrent_handlers)
        self._running = False
        self._persistence_task: asyncio.Task | None = None

        # Ensure persistence directory
        if self.persist_events:
            self.persistence_path.mkdir(parents=True, exist_ok=True)

    async def start(self) -> None:
        """Start the event bus."""
        if self._running:
            return

        self._running = True

        # Load event history from disk
        if self.persist_events:
            await self._load_event_history()

        # Start persistence task
        self._persistence_task = asyncio.create_task(self._persistence_loop())

        logger.info("EventBus started")

    async def stop(self) -> None:
        """Stop the event bus."""
        self._running = False

        if self._persistence_task:
            self._persistence_task.cancel()
            try:
                await self._persistence_task
            except asyncio.CancelledError:
                pass

        # Flush any remaining events
        if self.persist_events:
            await self._persist_events()

        logger.info("EventBus stopped")

    # -------------------------------------------------------------------------
    # SUBSCRIPTION MANAGEMENT
    # -------------------------------------------------------------------------

    def subscribe(
        self,
        event_type: str,
        handler: Callable[[Event], Awaitable[None]],
        filter_fn: Optional[Callable[[Event], bool]] = None,
    ) -> Callable[[], None]:
        """
        Subscribe to an event type.

        Args:
            event_type: Event type to subscribe to (supports wildcards: "agent.*")
            handler: Async function to handle the event
            filter_fn: Optional filter function (event) -> bool

        Returns:
            Unsubscribe function
        """
        if "*" in event_type or "?" in event_type:
            # Wildcard subscription
            self._wildcard_subscriptions.append((event_type, handler, filter_fn))
        else:
            # Exact match subscription
            self._subscriptions[event_type].append((handler, filter_fn))

        def unsubscribe():
            if "*" in event_type or "?" in event_type:
                try:
                    self._wildcard_subscriptions.remove((event_type, handler, filter_fn))
                except ValueError:
                    pass
            else:
                try:
                    self._subscriptions[event_type].remove((handler, filter_fn))
                except ValueError:
                    pass

        return unsubscribe

    def unsubscribe(self, event_type: str, handler: Callable) -> bool:
        """Unsubscribe a handler from an event type."""
        if "*" in event_type or "?" in event_type:
            for i, (pat, h, _) in enumerate(self._wildcard_subscriptions):
                if pat == event_type and h == handler:
                    self._wildcard_subscriptions.pop(i)
                    return True
        else:
            for i, (h, _) in enumerate(self._subscriptions.get(event_type, [])):
                if h == handler:
                    self._subscriptions[event_type].pop(i)
                    return True
        return False

    # -------------------------------------------------------------------------
    # EVENT PUBLISHING
    # -------------------------------------------------------------------------

    async def publish(self, event: Event) -> int:
        """
        Publish an event to all subscribers.

        Returns:
            Number of handlers that received the event
        """
        if not self._running:
            logger.warning("EventBus not running, event dropped")
            return 0

        # Add to history
        self._event_history.append(event)
        if len(self._event_history) > self.max_event_history:
            self._event_history = self._event_history[-self.max_event_history:]

        self._stats["events_published"] += 1

        # Find matching handlers
        handlers = self._find_handlers(event)

        if not handlers:
            return 0

        # Execute handlers concurrently with semaphore
        tasks = []
        for handler, filter_fn in handlers:
            task = asyncio.create_task(self._execute_handler(handler, filter_fn, event))
            tasks.append(task)

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            delivered = sum(1 for r in results if r is True)
            self._stats["events_delivered"] += delivered
            return delivered

        return 0

    async def publish_sync(self, event_type: str, source: str, payload: dict, **kwargs) -> int:
        """Convenience method to create and publish an event."""
        event = Event(
            event_type=event_type,
            source=source,
            payload=payload,
            **kwargs
        )
        return await self.publish(event)

    async def emit(
        self,
        event_type: str,
        payload: dict | None = None,
        source: str = "system",
        **kwargs,
    ) -> int:
        """Alias for publish_sync used by agents and subsystems."""
        return await self.publish_sync(
            event_type=event_type,
            source=source,
            payload=payload or {},
            **kwargs,
        )

    def _find_handlers(self, event: Event) -> list[tuple[Callable, Optional[Callable]]]:
        """Find all handlers matching the event type."""
        handlers = []

        # Exact match subscriptions
        if event.event_type in self._subscriptions:
            handlers.extend(self._subscriptions[event.event_type])

        # Wildcard subscriptions
        for pattern, handler, filter_fn in self._wildcard_subscriptions:
            if self._match_pattern(pattern, event.event_type):
                handlers.append((handler, filter_fn))

        return handlers

    def _match_pattern(self, pattern: str, event_type: str) -> bool:
        """Match event type against pattern (supports * and ?)."""
        import fnmatch
        return fnmatch.fnmatch(event_type, pattern)

    async def _execute_handler(
        self,
        handler: Callable,
        filter_fn: Optional[Callable],
        event: Event,
    ) -> bool:
        """Execute a single handler with error handling."""
        async with self._semaphore:
            try:
                # Apply filter if provided
                if filter_fn and not filter_fn(event):
                    return False

                import inspect
                if inspect.iscoroutinefunction(handler):
                    await handler(event)
                else:
                    res = handler(event)
                    if inspect.isawaitable(res):
                        await res
                return True

            except Exception as e:
                self._stats["handler_errors"] += 1
                logger.error(f"Handler error for {event.event_type}: {e}")

                # Add to dead letter queue
                self._dead_letter_queue.append({
                    "event": event.to_dict(),
                    "error": str(e),
                    "timestamp": time.time(),
                })
                self._stats["dead_letter_count"] += 1

                # Limit dead letter queue size
                if len(self._dead_letter_queue) > 1000:
                    self._dead_letter_queue = self._dead_letter_queue[-1000:]

                return False

    # -------------------------------------------------------------------------
    # EVENT REPLAY & HISTORY
    # -------------------------------------------------------------------------

    def get_event_history(
        self,
        event_type: str | None = None,
        source: str | None = None,
        since: float | None = None,
        limit: int = 100,
    ) -> list[Event]:
        """Get event history with optional filters."""
        events = self._event_history

        if event_type:
            events = [e for e in events if e.event_type == event_type]
        if source:
            events = [e for e in events if e.source == source]
        if since:
            events = [e for e in events if e.timestamp >= since]

        return events[-limit:]

    async def replay_events(
        self,
        event_type: str | None = None,
        since: float | None = None,
        handler: Callable[[Event], Awaitable[None]] | None = None,
    ) -> int:
        """Replay historical events to a handler or current subscribers."""
        events = self.get_event_history(event_type=event_type, since=since, limit=10000)
        count = 0

        for event in events:
            if handler:
                try:
                    await handler(event)
                    count += 1
                except Exception as e:
                    logger.error(f"Replay handler error: {e}")
            else:
                await self.publish(event)
                count += 1

        return count

    def get_dead_letters(self, limit: int = 100) -> list[dict]:
        """Get dead letter queue entries."""
        return self._dead_letter_queue[-limit:]

    async def retry_dead_letters(self) -> int:
        """Retry all dead letter events."""
        retry_count = 0
        dead_letters = self._dead_letter_queue.copy()
        self._dead_letter_queue.clear()

        for dl in dead_letters:
            event = Event.from_dict(dl["event"])
            await self.publish(event)
            retry_count += 1

        return retry_count

    # -------------------------------------------------------------------------
    # PERSISTENCE
    # -------------------------------------------------------------------------

    async def _persistence_loop(self) -> None:
        """Periodically persist events to disk."""
        while self._running:
            try:
                await asyncio.sleep(30)  # Persist every 30 seconds
                await self._persist_events()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Persistence error: {e}")

    async def _persist_events(self) -> None:
        """Persist event history to disk."""
        if not self.persist_events or not self._event_history:
            return

        try:
            date_str = datetime.now().strftime("%Y%m%d")
            file_path = self.persistence_path / f"events_{date_str}.jsonl"

            # Only persist events not yet persisted to avoid duplicating history every 30s
            cursor = getattr(self, "_persisted_cursor", 0)
            if cursor > len(self._event_history):
                cursor = 0
            events_to_persist = self._event_history[cursor:]
            if not events_to_persist:
                return

            with open(file_path, "a", encoding="utf-8") as f:
                for event in events_to_persist:
                    f.write(json.dumps(event.to_dict()) + "\n")
            self._persisted_cursor = len(self._event_history)

        except Exception as e:
            logger.error(f"Failed to persist events: {e}")

    async def _load_event_history(self) -> None:
        """Load event history from disk."""
        try:
            # Load events from last 7 days
            for i in range(7):
                date_str = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
                file_path = self.persistence_path / f"events_{date_str}.jsonl"

                if file_path.exists():
                    with open(file_path) as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                try:
                                    event = Event.from_dict(json.loads(line))
                                    self._event_history.append(event)
                                except Exception:
                                    pass

            # Sort by timestamp and limit
            self._event_history.sort(key=lambda e: e.timestamp)
            if len(self._event_history) > self.max_event_history:
                self._event_history = self._event_history[-self.max_event_history:]

            logger.info(f"Loaded {len(self._event_history)} events from history")

        except Exception as e:
            logger.error(f"Failed to load event history: {e}")

    # -------------------------------------------------------------------------
    # STATISTICS & HEALTH
    # -------------------------------------------------------------------------

    def get_stats(self) -> dict:
        """Get event bus statistics."""
        return {
            **self._stats,
            "subscriptions": sum(len(v) for v in self._subscriptions.values()),
            "wildcard_subscriptions": len(self._wildcard_subscriptions),
            "event_history_size": len(self._event_history),
            "dead_letter_queue_size": len(self._dead_letter_queue),
            "running": self._running,
        }

    async def health_check(self) -> dict:
        """Health check for the event bus."""
        return {
            "healthy": self._running,
            "stats": self.get_stats(),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_event_bus: EventBus | None = None


def get_event_bus(
    max_concurrent_handlers: int = 100,
    persist_events: bool = True,
    persistence_path: str = "./data/events",
) -> EventBus:
    """Get or create global event bus instance."""
    global _global_event_bus
    if _global_event_bus is None:
        _global_event_bus = EventBus(
            max_concurrent_handlers=max_concurrent_handlers,
            persist_events=persist_events,
            persistence_path=persistence_path,
        )
    return _global_event_bus


async def init_event_bus(**kwargs) -> EventBus:
    """Initialize and start the event bus."""
    bus = get_event_bus(**kwargs)
    await bus.start()
    return bus


async def shutdown_event_bus() -> None:
    """Shutdown the global event bus."""
    global _global_event_bus
    if _global_event_bus:
        await _global_event_bus.stop()
        _global_event_bus = None


__all__ = [
    "EventBus",
    "Event",
    "get_event_bus",
    "init_event_bus",
    "shutdown_event_bus",
]