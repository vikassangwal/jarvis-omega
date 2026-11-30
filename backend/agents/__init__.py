"""
JARVIS OMEGA - Agents Module
=============================
Multi-agent system with specialist agents.
"""

from .base_agent import (
    BaseAgent,
    AgentConfig,
    AgentState,
    AgentMessage,
    MessageType,
    ToolCall,
    ToolResult,
    AgentContext,
    AgentFactory,
)

from .orchestrator import (
    Orchestrator,
    OrchestratorConfig,
    RoutingStrategy,
    TaskPlan,
    AgentRegistry,
    create_orchestrator,
)

from .executor import ExecutorAgent, create_executor_agent
from .researcher import ResearcherAgent, create_researcher_agent
from .creative import CreativeAgent, create_creative_agent
from .guardian import GuardianAgent, create_guardian_agent
from .planner import PlannerAgent, create_planner_agent
from .toolsmith import ToolsmithAgent, create_toolsmith_agent

__all__ = [
    "BaseAgent",
    "AgentConfig",
    "AgentState",
    "AgentMessage",
    "MessageType",
    "ToolCall",
    "ToolResult",
    "AgentContext",
    "AgentFactory",
    "Orchestrator",
    "OrchestratorConfig",
    "RoutingStrategy",
    "TaskPlan",
    "AgentRegistry",
    "create_orchestrator",
    "ExecutorAgent",
    "create_executor_agent",
    "ResearcherAgent",
    "create_researcher_agent",
    "CreativeAgent",
    "create_creative_agent",
    "GuardianAgent",
    "create_guardian_agent",
    "PlannerAgent",
    "create_planner_agent",
    "ToolsmithAgent",
    "create_toolsmith_agent",
]