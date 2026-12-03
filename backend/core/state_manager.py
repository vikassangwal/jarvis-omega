"""
JARVIS OMEGA - State Manager
=============================
Global state management with persistence, snapshots, and real-time sync.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
from contextlib import asynccontextmanager
import json
import logging
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.state_manager")


# =============================================================================
# STATE TYPES
# =============================================================================

@dataclass
class StateSnapshot:
    """Snapshot of global state at a point in time."""
    snapshot_id: str
    timestamp: float
    data: dict
    version: int


class StateManager:
    """
    Global state manager with persistence, snapshots, and real-time sync.
    """

    def __init__(self, persistence_path: str = "./data/state"):
        self.persistence_path = Path(persistence_path)
        self.persistence_path.mkdir(parents=True, exist_ok=True)

        self._state: dict = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._subscribers: dict[str, list[Callable]] = defaultdict(list)
        self._snapshots: list[StateSnapshot] = []
        self._max_snapshots = 100
        self._version = 0
        self._dirty = False
        self._save_task: asyncio.Task | None = None
        self._save_interval = 30  # seconds

    async def initialize(self) -> bool:
        """Initialize state manager and load persisted state."""
        try:
            await self._load_state()
            logger.info("StateManager initialized")
            return True
        except Exception as e:
            logger.exception(f"StateManager initialization failed: {e}")
            return False

    async def shutdown(self) -> None:
        """Shutdown state manager."""
        if self._save_task:
            self._save_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._save_task

        await self._save_state()
        logger.info("StateManager shutdown")

    # -------------------------------------------------------------------------
    # STATE OPERATIONS
    # -------------------------------------------------------------------------

    def get(self, key: str, default: Any = None) -> Any:
        """Get value by dot-notation key (e.g., 'agents.executor.status')."""
        keys = key.split(".")
        current = self._state
        for k in keys:
            if isinstance(current, dict) and k in current:
                current = current[k]
            else:
                return default
        return current

    def set(self, key: str, value: Any) -> None:
        """Set value by dot-notation key."""
        old_value = self.get(key)
        keys = key.split(".")
        current = self._state
        for k in keys[:-1]:
            if k not in current or not isinstance(current[k], dict):
                current[k] = {}
            current = current[k]
        current[keys[-1]] = value
        self._mark_dirty()
        self._notify_subscribers(key, old_value, value)

    def delete(self, key: str) -> bool:
        """Delete key by dot-notation."""
        keys = key.split(".")
        current = self._state
        for k in keys[:-1]:
            if k not in current:
                return False
            current = current[k]
        if keys[-1] in current:
            del current[keys[-1]]
            self._mark_dirty()
            return True
        return False

    def exists(self, key: str) -> bool:
        """Check if key exists."""
        return self.get(key) is not None

    def get_dict(self, prefix: str = "") -> dict:
        """Get all keys with prefix as dict."""
        prefix_keys = prefix.split(".") if prefix else []
        current = self._state
        for k in prefix_keys:
            if k not in current:
                return {}
            current = current[k]
        return current if isinstance(current, dict) else {}

    def update(self, prefix: str, data: dict) -> None:
        """Update multiple keys under prefix."""
        current = self.get_dict(prefix)
        current.update(data)
        self.set(prefix, current)

    def increment(self, key: str, delta: float = 1.0) -> float:
        """Atomically increment numeric value."""
        current = self.get(key, 0)
        new_value = current + delta
        self.set(key, new_value)
        return new_value

    # -------------------------------------------------------------------------
    # SUBSCRIPTIONS
    # -------------------------------------------------------------------------

    def subscribe(self, key: str, callback: Callable[[Any, Any], None]) -> Callable[[], None]:
        """Subscribe to key changes."""
        self._subscribers[key].append(callback)

        def unsubscribe():
            try:
                self._subscribers[key].remove(callback)
            except ValueError:
                pass
        return unsubscribe

    def _notify_subscribers(self, key: str, old_value: Any, new_value: Any) -> None:
        """Notify all subscribers of key change."""
        dead_refs = []
        for callback in self._subscribers[key]:
            try:
                callback(new_value, old_value)
            except Exception as e:
                logger.error(f"Subscriber callback error: {e}")

    def _mark_dirty(self) -> None:
        self._dirty = True
        self._version += 1

    # -------------------------------------------------------------------------
    # SNAPSHOTS
    # -------------------------------------------------------------------------

    def create_snapshot(self, label: str = "") -> str:
        """Create a named snapshot of current state."""
        snapshot_id = str(uuid.uuid4())
        snapshot = StateSnapshot(
            snapshot_id=snapshot_id,
            timestamp=time.time(),
            data=json.loads(json.dumps(self._state, default=str)),
            version=self._version,
        )
        self._snapshots.append(snapshot)
        if len(self._snapshots) > self._max_snapshots:
            self._snapshots = self._snapshots[-self._max_snapshots:]
        logger.info(f"Created snapshot: {snapshot_id} ({label})")
        return snapshot_id

    def restore_snapshot(self, snapshot_id: str) -> bool:
        """Restore state from snapshot."""
        snapshot = next((s for s in self._snapshots if s.snapshot_id == snapshot_id), None)
        if not snapshot:
            return False

        self._state = copy.deepcopy(snapshot.data)
        self._version = snapshot.version
        self._mark_dirty()
        logger.info(f"Restored snapshot: {snapshot_id}")
        return True

    def list_snapshots(self) -> list[dict]:
        """List available snapshots."""
        return [
            {
                "id": s.snapshot_id,
                "timestamp": s.timestamp,
                "version": s.version,
            }
            for s in self._snapshots
        ]

    # -------------------------------------------------------------------------
    # LOCKS (for distributed coordination)
    # -------------------------------------------------------------------------

    async def acquire_lock(self, key: str, timeout: float = 10.0) -> bool:
        """Acquire distributed lock."""
        lock = self._locks[key]
        try:
            await asyncio.wait_for(lock.acquire(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    def release_lock(self, key: str) -> None:
        lock = self._locks.get(key)
        if lock and lock.locked():
            lock.release()

    @asynccontextmanager
    async def lock(self, key: str, timeout: float = 10.0):
        """Context manager for lock."""
        acquired = await self.acquire_lock(key, timeout)
        try:
            yield acquired
        finally:
            if acquired:
                self.release_lock(key)

    # -------------------------------------------------------------------------
    # PERSISTENCE
    # -------------------------------------------------------------------------

    async def _load_state(self) -> None:
        """Load state from disk."""
        try:
            state_file = self.persistence_path / "state.json"
            if state_file.exists():
                with open(state_file) as f:
                    data = json.load(f)
                self._state = data.get("state", {})
                self._version = data.get("version", 0)
                logger.info(f"Loaded state version {self._version}")
        except Exception as e:
            logger.error(f"Failed to load state: {e}")

    async def _save_state(self) -> None:
        """Save state to disk."""
        try:
            state_file = self.persistence_path / "state.json"
            temp_file = self.persistence_path / "state.json.tmp"

            data = {
                "version": self._version,
                "timestamp": time.time(),
                "state": self._state,
            }

            with open(temp_file, "w") as f:
                json.dump(data, f, default=str)

            temp_file.replace(state_file)
            self._dirty = False
            logger.debug("State saved")
        except Exception as e:
            logger.error(f"Failed to save state: {e}")

    async def _auto_save_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(self._save_interval)
                if self._dirty:
                    await self._save_state()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Auto-save error: {e}")

    async def start(self) -> None:
        """Start auto-save loop."""
        if self._save_task:
            return
        self._save_task = asyncio.create_task(self._auto_save_loop())
        logger.info("StateManager started")

    async def stop(self) -> None:
        if self._save_task:
            self._save_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._save_task
        await self._save_state()
        logger.info("StateManager stopped")

    # -------------------------------------------------------------------------
    # UTILITIES
    # -------------------------------------------------------------------------

    def get_stats(self) -> dict:
        return {
            "version": self._version,
            "dirty": self._dirty,
            "keys_count": len(self._flatten_keys(self._state)),
            "subscribers": sum(len(v) for v in self._subscribers.values()),
            "snapshots": len(self._snapshots),
        }

    def _flatten_keys(self, d: dict, prefix: str = "") -> list[str]:
        keys = []
        for k, v in d.items():
            full_key = f"{prefix}.{k}" if prefix else k
            keys.append(full_key)
            if isinstance(v, dict):
                keys.extend(self._flatten_keys(v, full_key))
        return keys

    async def health_check(self) -> dict:
        return {
            "healthy": True,
            "version": self._version,
            "dirty": self._dirty,
            "keys_count": len(self._flatten_keys(self._state)),
            "subscribers": sum(len(v) for v in self._subscribers.values()),
            "snapshots": len(self._snapshots),
        }


# =============================================================================
# GLOBAL STATE MANAGER INSTANCE
# =============================================================================

_global_state_manager: StateManager | None = None


def get_state_manager(persistence_path: str = "./data/state") -> StateManager:
    global _global_state_manager
    if _global_state_manager is None:
        _global_state_manager = StateManager(persistence_path)
    return _global_state_manager


async def init_state_manager(persistence_path: str = "./data/state") -> StateManager:
    manager = get_state_manager(persistence_path)
    await manager._load_state()
    await manager.start()
    return manager


async def shutdown_state_manager() -> None:
    global _global_state_manager
    if _global_state_manager:
        await _global_state_manager.stop()
        _global_state_manager = None


__all__ = [
    "StateManager",
    "StateSnapshot",
    "get_state_manager",
    "init_state_manager",
    "shutdown_state_manager",
]