"""
JARVIS OMEGA - Circuit Breaker
===============================
Circuit breaker pattern implementation for external dependency resilience.
Prevents cascade failures when external services (Ollama, inference APIs, DBs, Redis) are down.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger("jarvis.core.circuit_breaker")


class CircuitState(Enum):
    CLOSED = "closed"        # Normal operation, requests pass through
    OPEN = "open"            # Failing, requests blocked
    HALF_OPEN = "half_open"  # Testing if service recovered


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breaker behavior."""
    failure_threshold: int = 5           # Failures before opening circuit
    success_threshold: int = 3           # Successes in half-open before closing
    timeout: float = 30.0                # Seconds before trying half-open
    excluded_exceptions: tuple = ()      # Exception types that don't count as failures
    expected_exception: type = Exception # Expected exception type for failures


@dataclass
class CircuitBreakerStats:
    """Statistics for circuit breaker monitoring."""
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rejected_calls: int = 0
    state_changes: int = 0
    last_failure_time: float = 0.0
    last_success_time: float = 0.0
    last_state_change: float = 0.0


class CircuitBreakerOpenError(Exception):
    """Raised when circuit breaker is open and rejects a call."""
    pass


class CircuitBreaker:
    """Circuit breaker for protecting external service calls."""

    def __init__(
        self,
        name: str,
        config: CircuitBreakerConfig | None = None,
    ):
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time = 0.0
        self._lock = asyncio.Lock()
        self._stats = CircuitBreakerStats()

    @property
    def state(self) -> CircuitState:
        return self._state

    @property
    def stats(self) -> CircuitBreakerStats:
        return self._stats

    def is_available(self) -> bool:
        """Check if circuit allows requests."""
        if self._state == CircuitState.CLOSED:
            return True
        if self._state == CircuitState.OPEN:
            return (time.time() - self._last_failure_time) >= self.config.timeout
        return True

    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """Execute function with circuit breaker protection."""
        async with self._lock:
            self._stats.total_calls += 1

            if not self.is_available():
                self._stats.rejected_calls += 1
                raise CircuitBreakerOpenError(
                    f"Circuit breaker '{self.name}' is OPEN. Service unavailable."
                )

            if self._state == CircuitState.OPEN:
                self._transition_to_half_open()

        try:
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                result = func(*args, **kwargs)
                if asyncio.iscoroutine(result):
                    result = await result

            await self._on_success()
            self._stats.successful_calls += 1
            return result

        except self.config.excluded_exceptions:
            raise

        except self.config.expected_exception:
            await self._on_failure()
            self._stats.failed_calls += 1
            raise

    async def record_success(self) -> None:
        """Record an external call success."""
        async with self._lock:
            self._stats.total_calls += 1
            self._stats.successful_calls += 1
        await self._on_success()

    async def record_failure(self) -> None:
        """Record an external call failure."""
        async with self._lock:
            self._stats.total_calls += 1
            self._stats.failed_calls += 1
        await self._on_failure()

    async def _on_success(self) -> None:
        async with self._lock:
            self._stats.last_success_time = time.time()
            if self._state == CircuitState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.config.success_threshold:
                    self._transition_to_closed()
            elif self._state == CircuitState.CLOSED:
                self._failure_count = 0

    async def _on_failure(self) -> None:
        async with self._lock:
            self._failure_count += 1
            now = time.time()
            self._last_failure_time = now
            self._stats.last_failure_time = now

            if self._state == CircuitState.HALF_OPEN:
                self._transition_to_open()
            elif self._state == CircuitState.CLOSED:
                if self._failure_count >= self.config.failure_threshold:
                    self._transition_to_open()

    def _transition_to_open(self) -> None:
        if self._state != CircuitState.OPEN:
            self._state = CircuitState.OPEN
            self._success_count = 0
            self._stats.state_changes += 1
            self._stats.last_state_change = time.time()
            logger.warning(f"Circuit breaker '{self.name}' opened after {self._failure_count} failures")

    def _transition_to_half_open(self) -> None:
        if self._state != CircuitState.HALF_OPEN:
            self._state = CircuitState.HALF_OPEN
            self._success_count = 0
            self._stats.state_changes += 1
            self._stats.last_state_change = time.time()
            logger.info(f"Circuit breaker '{self.name}' half-open (testing recovery)")

    def _transition_to_closed(self) -> None:
        if self._state != CircuitState.CLOSED:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._success_count = 0
            self._stats.state_changes += 1
            self._stats.last_state_change = time.time()
            logger.info(f"Circuit breaker '{self.name}' closed (service recovered)")

    def get_status(self) -> dict:
        """Get circuit breaker status for monitoring."""
        return {
            "name": self.name,
            "state": self._state.value,
            "failure_count": self._failure_count,
            "success_count": self._success_count,
            "is_available": self.is_available(),
            "stats": {
                "total_calls": self._stats.total_calls,
                "successful_calls": self._stats.successful_calls,
                "failed_calls": self._stats.failed_calls,
                "rejected_calls": self._stats.rejected_calls,
                "state_changes": self._stats.state_changes,
            },
            "config": {
                "failure_threshold": self.config.failure_threshold,
                "success_threshold": self.config.success_threshold,
                "timeout": self.config.timeout,
            },
        }

    async def reset(self) -> None:
        """Manually reset circuit breaker to closed state."""
        async with self._lock:
            self._transition_to_closed()
            logger.info(f"Circuit breaker '{self.name}' manually reset")


class CircuitBreakerRegistry:
    """Registry for managing multiple circuit breakers."""

    def __init__(self):
        self._breakers: dict[str, CircuitBreaker] = {}

    def get_or_create(
        self,
        name: str,
        config: CircuitBreakerConfig | None = None,
    ) -> CircuitBreaker:
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(name, config)
        return self._breakers[name]

    def get(self, name: str) -> CircuitBreaker | None:
        return self._breakers.get(name)

    def remove(self, name: str) -> bool:
        return self._breakers.pop(name, None) is not None

    def get_all_status(self) -> dict[str, dict]:
        return {name: cb.get_status() for name, cb in self._breakers.items()}

    async def reset_all(self) -> None:
        for cb in self._breakers.values():
            await cb.reset()


_global_registry: CircuitBreakerRegistry | None = None


def get_circuit_breaker_registry() -> CircuitBreakerRegistry:
    global _global_registry
    if _global_registry is None:
        _global_registry = CircuitBreakerRegistry()
    return _global_registry


def get_circuit_breaker(
    name: str,
    config: CircuitBreakerConfig | None = None,
) -> CircuitBreaker:
    return get_circuit_breaker_registry().get_or_create(name, config)


def get_ollama_circuit_breaker() -> CircuitBreaker:
    return get_circuit_breaker("ollama", CircuitBreakerConfig(failure_threshold=5, success_threshold=3, timeout=30.0))


def get_database_circuit_breaker() -> CircuitBreaker:
    return get_circuit_breaker("database", CircuitBreakerConfig(failure_threshold=3, success_threshold=2, timeout=60.0))


def get_redis_circuit_breaker() -> CircuitBreaker:
    return get_circuit_breaker("redis", CircuitBreakerConfig(failure_threshold=5, success_threshold=3, timeout=15.0))


def get_neo4j_circuit_breaker() -> CircuitBreaker:
    return get_circuit_breaker("neo4j", CircuitBreakerConfig(failure_threshold=3, success_threshold=2, timeout=60.0))


def get_chromadb_circuit_breaker() -> CircuitBreaker:
    return get_circuit_breaker("chromadb", CircuitBreakerConfig(failure_threshold=5, success_threshold=3, timeout=30.0))


__all__ = [
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitBreakerStats",
    "CircuitState",
    "CircuitBreakerOpenError",
    "CircuitBreakerRegistry",
    "get_circuit_breaker_registry",
    "get_circuit_breaker",
    "get_ollama_circuit_breaker",
    "get_database_circuit_breaker",
    "get_redis_circuit_breaker",
    "get_neo4j_circuit_breaker",
    "get_chromadb_circuit_breaker",
]
