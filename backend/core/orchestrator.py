"""
JARVIS OMEGA - Core Orchestrator Compatibility Shim
===================================================
Re-exports the canonical Orchestrator symbols from ``agents.orchestrator``
so legacy ``core.orchestrator`` / ``backend.core.orchestrator`` imports stay
in sync with a single source of truth.
"""

from __future__ import annotations

try:
    from agents.orchestrator import (
        AgentRegistry,
        Orchestrator,
        OrchestratorConfig,
        RoutingStrategy,
        TaskPlan,
        create_orchestrator,
    )
except ImportError:
    from backend.agents.orchestrator import (  # type: ignore[no-redef]
        AgentRegistry,
        Orchestrator,
        OrchestratorConfig,
        RoutingStrategy,
        TaskPlan,
        create_orchestrator,
    )

__all__ = [
    "Orchestrator",
    "OrchestratorConfig",
    "RoutingStrategy",
    "TaskPlan",
    "AgentRegistry",
    "create_orchestrator",
]
