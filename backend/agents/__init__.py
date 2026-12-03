"""
================================================================================
VEGA AGENTS - Multi-Agent Swarm Package
================================================================================
Specialist agents orchestrated by the Butler (Orchestrator):
- Orchestrator: Master controller, task routing, coordination
- Executor: Code execution, OS control, browser automation
- Researcher: Web search, document analysis, synthesis
- Creative: Image/video/audio generation, content writing, presentations
- Guardian: Security, authentication, anomaly detection
- Planner: Goals, calendar, habits, project management
- Toolsmith: Dynamic tool creation, testing, deployment, evolution

References:
- langchain-ai/langgraph: Stateful cyclic agent graphs, multi-agent handoffs
- microsoft/autogen: Multi-agent conversation patterns
- crewAIInc/crewAI: Role-based agent design
- devansh2506/JARVIS-A-Multi-Agentic-Personal-Assistant: LangGraph supervisor
- open-interpreter/open-interpreter: Code execution sandbox
================================================================================
"""

from __future__ import annotations

from typing import Any, TypeVar

from .base_agent import (
    AgentCapability,
    AgentConfig,
    AgentContext,
    AgentMessage,
    AgentState,
    BaseAgent,
    MessageType,
    ToolCall,
    ToolResult,
)
from .creative_agent import CreativeAgent
from .executor_agent import ExecutorAgent
from .guardian_agent import GuardianAgent
from .orchestrator import (
    AgentRegistry,
    Orchestrator,
    OrchestratorConfig,
    RoutingStrategy,
    TaskPlan,
    create_orchestrator,
)
from .planner_agent import PlannerAgent
from .researcher_agent import ResearcherAgent
from .specialists import (
    SPECIALIST_ROSTER_SPECS,
    SpecialistBaseAgent,
    build_specialist_roster,
    clear_audit_log,
    get_audit_log,
    requires_hitl_confirmation,
)
from .toolsmith_agent import ToolsmithAgent

_AgentT = TypeVar("_AgentT", bound=BaseAgent)


def _build_specialist_agent(
    agent_cls: type[_AgentT],
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
    **kwargs: Any,
) -> _AgentT:
    """Instantiate a specialist agent with shared dependency wiring."""
    return agent_cls(
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
        **kwargs,
    )


def create_executor_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
    sandbox_config: Any = None,
) -> ExecutorAgent:
    """Create an ExecutorAgent instance."""
    return _build_specialist_agent(
        ExecutorAgent,
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
        sandbox_config=sandbox_config,
    )


def create_researcher_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> ResearcherAgent:
    """Create a ResearcherAgent instance."""
    return _build_specialist_agent(
        ResearcherAgent,
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )


def create_creative_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> CreativeAgent:
    """Create a CreativeAgent instance."""
    return _build_specialist_agent(
        CreativeAgent,
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )


def create_guardian_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
    vision_engine: Any = None,
) -> GuardianAgent:
    """Create a GuardianAgent instance."""
    return _build_specialist_agent(
        GuardianAgent,
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
        vision_engine=vision_engine,
    )


def create_planner_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> PlannerAgent:
    """Create a PlannerAgent instance."""
    return _build_specialist_agent(
        PlannerAgent,
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )


def create_toolsmith_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> ToolsmithAgent:
    """Create a ToolsmithAgent instance."""
    return _build_specialist_agent(
        ToolsmithAgent,
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )


__all__ = [
    "BaseAgent",
    "AgentConfig",
    "AgentCapability",
    "AgentState",
    "AgentMessage",
    "MessageType",
    "ToolCall",
    "ToolResult",
    "AgentContext",
    "Orchestrator",
    "OrchestratorConfig",
    "RoutingStrategy",
    "TaskPlan",
    "AgentRegistry",
    "create_orchestrator",
    "ExecutorAgent",
    "ResearcherAgent",
    "CreativeAgent",
    "GuardianAgent",
    "PlannerAgent",
    "ToolsmithAgent",
    "create_executor_agent",
    "create_researcher_agent",
    "create_creative_agent",
    "create_guardian_agent",
    "create_planner_agent",
    "create_toolsmith_agent",
    "SPECIALIST_ROSTER_SPECS",
    "SpecialistBaseAgent",
    "build_specialist_roster",
    "get_audit_log",
    "clear_audit_log",
    "requires_hitl_confirmation",
]
