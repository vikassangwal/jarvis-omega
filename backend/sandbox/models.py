"""
JARVIS OMEGA - Sandbox Models
Data models for sandbox execution (duplicate exports for compatibility)
"""

from dataclasses import dataclass, field
from typing import Optional
from .base import SandboxConfig, ExecutionResult, ResourceLimits, SandboxProvider, Language

# Re-export for convenience
__all__ = [
    "SandboxConfig",
    "ExecutionResult",
    "ResourceLimits",
    "SandboxProvider",
    "Language",
]


@dataclass
class SandboxInfo:
    """Sandbox information"""
    provider: SandboxProvider
    image: str
    status: str  # running, stopped, error
    sessions: int
    resource_limits: ResourceLimits
    created_at: float


@dataclass
class SessionInfo:
    """Session information"""
    id: str
    sandbox_id: str
    status: str  # active, closed, error
    created_at: float
    last_used: float
    executions: int