"""
JARVIS OMEGA - Atomic Distributed Rate Limiter
==============================================
Provides atomic sliding-window rate limiting backed by Redis Lua scripts when Redis
is available, with an asyncio-locked in-memory sliding-window fallback and separate
strict limits for authentication and expensive AI/tool endpoints.
"""

from __future__ import annotations

import asyncio
import collections
import math
import time
import uuid
from typing import Any, Optional

_REDIS_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local cutoff = tonumber(ARGV[2])
local window = tonumber(ARGV[3])
local limit = tonumber(ARGV[4])
local member = ARGV[5]

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local count = redis.call('ZCARD', key)
if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry = window
    if oldest[2] ~= nil then
        retry = math.max(1, math.ceil(tonumber(oldest[2]) + window - now))
    end
    return {0, 0, retry}
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, math.ceil(window) + 1)
return {1, math.max(0, limit - (count + 1)), 0}
"""


def resolve_endpoint_tier(path: str, base_limit: int, base_window: int) -> tuple[str, int, int]:
    """Return (tier_name, effective_limit, window_seconds) for an HTTP endpoint."""
    normalized = (path or "/").lower()
    if normalized.startswith("/api/v1/auth/"):
        return "auth", max(1, min(base_limit, 15)), max(1, min(base_window, 60))
    if any(
        normalized.startswith(prefix)
        for prefix in (
            "/api/v1/chat",
            "/api/v1/tools/execute",
            "/api/v1/tasks",
            "/api/v1/agents",
            "/api/v1/voice/",
            "/api/voice/",
            "/api/v1/vision/",
            "/api/vision/",
            "/api/v1/inference/",
        )
    ):
        return "ai_exec", max(1, min(base_limit, 60)), max(1, min(base_window, 60))
    if normalized.startswith("/api/v1/security/"):
        return "security", max(1, min(base_limit, 90)), max(1, min(base_window, 60))
    return "default", max(1, base_limit), max(1, base_window)


class AtomicRateLimiter:
    """
    Hybrid Redis + in-memory atomic sliding-window rate limiter.

    Uses atomic Lua evaluation in Redis across worker processes whenever a Redis
    client is attached, and falls back seamlessly to an asyncio-locked deque bucket
    when Redis is offline or disabled.
    """

    def __init__(self, redis_client: Optional[Any] = None, key_prefix: str = "jarvis:rl") -> None:
        self._redis = redis_client
        self._key_prefix = key_prefix
        self._buckets: dict[tuple[str, str, str], collections.deque[float]] = collections.defaultdict(
            collections.deque
        )
        self._lock = asyncio.Lock()

    def attach_redis(self, redis_client: Optional[Any]) -> None:
        """Attach or replace the async Redis client after startup initialization."""
        self._redis = redis_client

    async def check(
        self,
        client_ip: str,
        path: str,
        limit: int,
        window_seconds: int,
        *,
        identity: Optional[str] = None,
    ) -> tuple[bool, int, int, str]:
        """
        Atomically check and record a request.

        Returns (allowed, remaining, retry_after_seconds, backend_used).
        """
        tier, eff_limit, eff_window = resolve_endpoint_tier(path, limit, window_seconds)
        actor = f"{identity or 'anon'}:{client_ip or 'unknown'}"

        if self._redis is not None:
            redis_key = f"{self._key_prefix}:{tier}:{actor}:{path}"
            now = time.time()
            cutoff = now - eff_window
            member = f"{now}:{uuid.uuid4().hex[:12]}"
            try:
                res = await self._redis.eval(
                    _REDIS_SLIDING_WINDOW_LUA,
                    1,
                    redis_key,
                    str(now),
                    str(cutoff),
                    str(eff_window),
                    str(eff_limit),
                    member,
                )
                return bool(int(res[0])), int(res[1]), int(res[2]), "redis"
            except Exception:
                # Fail safely into local atomic fallback without crashing request path
                pass

        now_mono = time.monotonic()
        cutoff_mono = now_mono - eff_window
        bucket_key = (tier, actor, path)

        async with self._lock:
            bucket = self._buckets[bucket_key]
            while bucket and bucket[0] <= cutoff_mono:
                bucket.popleft()

            if len(bucket) >= eff_limit:
                retry_after = max(1, int(math.ceil(bucket[0] + eff_window - now_mono)))
                return False, 0, retry_after, "memory"

            bucket.append(now_mono)
            remaining = max(0, eff_limit - len(bucket))

            if len(self._buckets) > 10000:
                stale = [
                    k for k, dq in self._buckets.items()
                    if not dq or dq[-1] <= cutoff_mono
                ]
                for k in stale:
                    del self._buckets[k]

            return True, remaining, 0, "memory"


__all__ = ["AtomicRateLimiter", "resolve_endpoint_tier"]
