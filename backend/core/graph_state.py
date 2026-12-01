"""
JARVIS OMEGA - Graph State Management
LangGraph-style shared state with checkpoints for multi-agent workflows
"""

from __future__ import annotations

import asyncio
import json
import pickle
import time
import uuid
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Callable, Awaitable

try:
    import redis.asyncio as redis
    HAS_REDIS = True
except ImportError:
    redis = None  # type: ignore[assignment]
    HAS_REDIS = False


@dataclass
class Checkpoint:
    """State checkpoint"""
    id: str
    thread_id: str
    node: str
    state: dict
    metadata: dict = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    parent_id: Optional[str] = None

    def to_bytes(self) -> bytes:
        return pickle.dumps({
            "id": self.id,
            "thread_id": self.thread_id,
            "node": self.node,
            "state": self.state,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "parent_id": self.parent_id,
        })

    @classmethod
    def from_bytes(cls, data: bytes) -> "Checkpoint":
        d = pickle.loads(data)
        return cls(**d)


class StateStore(ABC):
    """Abstract state store"""

    @abstractmethod
    async def save_checkpoint(self, checkpoint: Checkpoint) -> str:
        pass

    @abstractmethod
    async def load_checkpoint(self, thread_id: str, checkpoint_id: str = None) -> Optional[Checkpoint]:
        pass

    @abstractmethod
    async def list_checkpoints(self, thread_id: str) -> list[Checkpoint]:
        pass

    @abstractmethod
    async def delete_checkpoint(self, checkpoint_id: str) -> bool:
        pass


class InMemoryStateStore(StateStore):
    """In-memory state store"""

    def __init__(self):
        self._checkpoints: dict[str, dict[str, Checkpoint]] = defaultdict(dict)  # thread_id -> checkpoint_id -> Checkpoint

    async def save_checkpoint(self, checkpoint: Checkpoint) -> str:
        self._checkpoints[checkpoint.thread_id][checkpoint.id] = checkpoint
        return checkpoint.id

    async def load_checkpoint(self, thread_id: str, checkpoint_id: str = None) -> Optional[Checkpoint]:
        thread_checkpoints = self._checkpoints.get(thread_id, {})
        if not thread_checkpoints:
            return None

        if checkpoint_id:
            return thread_checkpoints.get(checkpoint_id)

        # Return latest
        return max(thread_checkpoints.values(), key=lambda c: c.created_at)

    async def list_checkpoints(self, thread_id: str) -> list[Checkpoint]:
        return list(self._checkpoints.get(thread_id, {}).values())

    async def delete_checkpoint(self, checkpoint_id: str) -> bool:
        for thread_id, checkpoints in self._checkpoints.items():
            if checkpoint_id in checkpoints:
                del checkpoints[checkpoint_id]
                return True
        return False


class RedisStateStore(StateStore):
    """Redis-backed state store"""

    def __init__(self, redis_url: str = "redis://localhost:6379"):
        self._redis_url = redis_url
        self._client: Optional[redis.Redis] = None

    async def _get_client(self) -> redis.Redis:
        if self._client is None:
            self._client = redis.from_url(self._redis_url, decode_responses=False)
        return self._client

    def _checkpoint_key(self, thread_id: str, checkpoint_id: str) -> str:
        return f"checkpoint:{thread_id}:{checkpoint_id}"

    def _thread_index_key(self, thread_id: str) -> str:
        return f"checkpoint:index:{thread_id}"

    async def save_checkpoint(self, checkpoint: Checkpoint) -> str:
        client = await self._get_client()
        key = self._checkpoint_key(checkpoint.thread_id, checkpoint.id)
        await client.set(key, checkpoint.to_bytes())
        # Add to thread index
        await client.zadd(self._thread_index_key(checkpoint.thread_id), {checkpoint.id: checkpoint.created_at})
        return checkpoint.id

    async def load_checkpoint(self, thread_id: str, checkpoint_id: str = None) -> Optional[Checkpoint]:
        client = await self._get_client()

        if checkpoint_id:
            key = self._checkpoint_key(thread_id, checkpoint_id)
            data = await client.get(key)
            if data:
                return Checkpoint.from_bytes(data)
            return None

        # Get latest from index
        index_key = self._thread_index_key(thread_id)
        latest_id = await client.zrevrange(index_key, 0, 0)
        if latest_id:
            key = self._checkpoint_key(thread_id, latest_id[0])
            data = await client.get(key)
            if data:
                return Checkpoint.from_bytes(data)

        return None

    async def list_checkpoints(self, thread_id: str) -> list[Checkpoint]:
        client = await self._get_client()
        index_key = self._thread_index_key(thread_id)
        checkpoint_ids = await client.zrange(index_key, 0, -1)

        checkpoints = []
        for cid in checkpoint_ids:
            key = self._checkpoint_key(thread_id, cid)
            data = await client.get(key)
            if data:
                checkpoints.append(Checkpoint.from_bytes(data))

        return checkpoints

    async def delete_checkpoint(self, checkpoint_id: str) -> bool:
        client = await self._get_client()
        # Need to find thread_id first - scan all
        # For simplicity, require thread_id
        return False


class FileStateStore(StateStore):
    """File-based state store"""

    def __init__(self, base_dir: str = "./checkpoints"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _thread_dir(self, thread_id: str) -> Path:
        return self.base_dir / thread_id

    def _checkpoint_file(self, thread_id: str, checkpoint_id: str) -> Path:
        return self._thread_dir(thread_id) / f"{checkpoint_id}.pkl"

    async def save_checkpoint(self, checkpoint: Checkpoint) -> str:
        thread_dir = self._thread_dir(checkpoint.thread_id)
        thread_dir.mkdir(parents=True, exist_ok=True)

        file_path = self._checkpoint_file(checkpoint.thread_id, checkpoint.id)
        file_path.write_bytes(checkpoint.to_bytes())

        return checkpoint.id

    async def load_checkpoint(self, thread_id: str, checkpoint_id: str = None) -> Optional[Checkpoint]:
        thread_dir = self._thread_dir(thread_id)
        if not thread_dir.exists():
            return None

        if checkpoint_id:
            file_path = self._checkpoint_file(thread_id, checkpoint_id)
            if file_path.exists():
                return Checkpoint.from_bytes(file_path.read_bytes())
            return None

        # Find latest
        files = list(thread_dir.glob("*.pkl"))
        if not files:
            return None

        latest_file = max(files, key=lambda f: f.stat().st_mtime)
        return Checkpoint.from_bytes(latest_file.read_bytes())

    async def list_checkpoints(self, thread_id: str) -> list[Checkpoint]:
        thread_dir = self._thread_dir(thread_id)
        if not thread_dir.exists():
            return []

        checkpoints = []
        for file_path in thread_dir.glob("*.pkl"):
            try:
                checkpoints.append(Checkpoint.from_bytes(file_path.read_bytes()))
            except Exception:
                pass

        return sorted(checkpoints, key=lambda c: c.created_at)

    async def delete_checkpoint(self, checkpoint_id: str) -> bool:
        # Would need thread_id to find file
        return False


class GraphState:
    """
    Shared state for multi-agent workflows.
    Provides checkpointing, branching, and state synchronization.
    """

    def __init__(
        self,
        thread_id: str = None,
        store: StateStore = None,
        initial_state: dict = None,
    ):
        self.thread_id = thread_id or str(uuid.uuid4())[:8]
        self.store = store or InMemoryStateStore()
        self._state = initial_state or {}
        self._current_node = "start"
        self._checkpoint_id: Optional[str] = None
        self._history: list[dict] = []
        self._subgraphs: dict[str, "GraphState"] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    @property
    def state(self) -> dict:
        return self._state

    @property
    def current_node(self) -> str:
        return self._current_node

    def get(self, key: str, default: Any = None) -> Any:
        return self._state.get(key, default)

    def set(self, key: str, value: Any):
        self._state[key] = value

    def update(self, data: dict):
        self._state.update(data)

    def pop(self, key: str, default: Any = None) -> Any:
        return self._state.pop(key, default)

    async def checkpoint(self, node: str = None, metadata: dict = None) -> Checkpoint:
        """Create a checkpoint"""
        checkpoint = Checkpoint(
            id=str(uuid.uuid4())[:12],
            thread_id=self.thread_id,
            node=node or self._current_node,
            state=self._state.copy(),
            metadata=metadata or {},
            parent_id=self._checkpoint_id,
        )

        self._checkpoint_id = await self.store.save_checkpoint(checkpoint)
        self._history.append({
            "checkpoint_id": checkpoint.id,
            "node": checkpoint.node,
            "timestamp": checkpoint.created_at,
        })

        return checkpoint

    async def load_checkpoint(self, checkpoint_id: str = None) -> bool:
        """Load state from checkpoint"""
        checkpoint = await self.store.load_checkpoint(self.thread_id, checkpoint_id)
        if checkpoint:
            self._state = checkpoint.state.copy()
            self._current_node = checkpoint.node
            self._checkpoint_id = checkpoint.id
            return True
        return False

    async def list_checkpoints(self) -> list[Checkpoint]:
        return await self.store.list_checkpoints(self.thread_id)

    async def fork(self, new_thread_id: str = None) -> "GraphState":
        """Fork state to new thread (for experimentation)"""
        new_thread_id = new_thread_id or str(uuid.uuid4())[:8]
        new_state = GraphState(
            thread_id=new_thread_id,
            store=self.store,
            initial_state=self._state.copy(),
        )
        new_state._history = self._history.copy()
        new_state._current_node = self._current_node
        new_state._checkpoint_id = self._checkpoint_id
        return new_state

    async def merge(self, other: "GraphState", strategy: str = "override") -> dict:
        """Merge another state into this one"""
        if strategy == "override":
            self._state.update(other._state)
        elif strategy == "shallow":
            for k, v in other._state.items():
                if k not in self._state:
                    self._state[k] = v
        elif strategy == "deep":
            self._deep_merge(self._state, other._state)

        await self.checkpoint("merge", {"merged_from": other.thread_id})
        return self._state

    def _deep_merge(self, target: dict, source: dict):
        for k, v in source.items():
            if k in target and isinstance(target[k], dict) and isinstance(v, dict):
                self._deep_merge(target[k], v)
            else:
                target[k] = v

    def create_subgraph(self, name: str, initial_state: dict = None) -> "GraphState":
        """Create a subgraph with shared store"""
        subgraph = GraphState(
            thread_id=f"{self.thread_id}:{name}",
            store=self.store,
            initial_state={**self._state, **(initial_state or {})},
        )
        self._subgraphs[name] = subgraph
        return subgraph

    def get_subgraph(self, name: str) -> Optional["GraphState"]:
        return self._subgraphs.get(name)

    async def run_with_checkpoint(
        self,
        node: str,
        func: Callable[["GraphState"], Awaitable[Any]],
        checkpoint: bool = True,
    ) -> Any:
        """Run function with automatic checkpointing"""
        self._current_node = node

        async with self._locks[node]:
            try:
                result = await func(self)
                if checkpoint:
                    await self.checkpoint(node)
                return result
            except Exception as e:
                # Checkpoint on error for debugging
                await self.checkpoint(f"{node}_error", {"error": str(e)})
                raise

    def to_dict(self) -> dict:
        return {
            "thread_id": self.thread_id,
            "state": self._state,
            "current_node": self._current_node,
            "checkpoint_id": self._checkpoint_id,
            "history": self._history,
            "subgraphs": list(self._subgraphs.keys()),
        }


# Global state store
_state_store: Optional[StateStore] = None


def get_state_store(store_type: str = "memory", **kwargs) -> StateStore:
    """Get or create global state store"""
    global _state_store
    if _state_store is None:
        if store_type == "memory":
            _state_store = InMemoryStateStore()
        elif store_type == "redis":
            _state_store = RedisStateStore(kwargs.get("redis_url", "redis://localhost:6379"))
        elif store_type == "file":
            _state_store = FileStateStore(kwargs.get("base_dir", "./checkpoints"))
        else:
            raise ValueError(f"Unknown store type: {store_type}")
    return _state_store


async def create_graph_state(
    thread_id: str = None,
    store_type: str = "memory",
    initial_state: dict = None,
    **kwargs,
) -> GraphState:
    """Create graph state with store"""
    store = get_state_store(store_type, **kwargs)
    return GraphState(thread_id, store, initial_state)