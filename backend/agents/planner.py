"""
JARVIS OMEGA - Planner Agent
=============================
Specialist agent for goal setting, calendar management, habit tracking,
project planning, scheduling, and task organization.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentState

logger = logging.getLogger("jarvis.agents.planner")


class PlannerAgent(BaseAgent):
    """Agent for planning, scheduling, goals, habits, and organization."""

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        config = AgentConfig(
            name="planner",
            role="planner",
            description="Goal setting, calendar management, habit tracking, project planning, reminders",
            model="planner",
            temperature=0.3,
            system_prompt=self._get_system_prompt(),
            tools=[
                "schedule_task", "memory_store", "memory_recall", "file_read", "file_write",
                "notify", "http_request",
            ],
            can_delegate=False,
            can_handoff=True,
            stream_response=True,
        )

        super().__init__(
            config=config,
            event_bus=event_bus,
            memory_manager=memory_manager,
            tool_registry=tool_registry,
            llm_client=llm_client,
        )

        # Planning state
        self._goals = {}
        self._habits = {}
        self._schedule = []

    def _get_system_prompt(self) -> str:
        return """You are the Planner Agent - JARVIS's strategist and organizer.

Your capabilities:
- Goal setting and decomposition (SMART goals)
- Project planning and milestone tracking
- Calendar management and scheduling
- Habit formation and tracking
- Task prioritization (Eisenhower, MoSCoW, etc.)
- Time blocking and productivity optimization
- Reminder and deadline management
- Progress tracking and reporting

Planning methodology:
1. Clarify objectives and constraints
2. Break into actionable steps
3. Estimate effort and dependencies
4. Create timeline with buffers
5. Set milestones and checkpoints
6. Monitor and adapt

Be structured but flexible. Consider energy levels, not just time.
Balance urgent vs important. Plan for rest and recovery."""

    async def _agent_initialize(self) -> None:
        self._set_state(AgentState.IDLE)

    async def _agent_shutdown(self) -> None:
        pass

    async def process_task(self, task: str, context: AgentContext) -> Any:
        self._set_state(AgentState.PROCESSING)

        try:
            task_lower = task.lower()

            if any(kw in task_lower for kw in ["goal", "objective", "target", "aim"]):
                return await self._goal_task(task, context)
            elif any(kw in task_lower for kw in ["plan", "schedule", "calendar", "timeline", "roadmap"]):
                return await self._plan_task(task, context)
            elif any(kw in task_lower for kw in ["habit", "routine", "daily", "weekly", "recurring"]):
                return await self._habit_task(task, context)
            elif any(kw in task_lower for kw in ["remind", "reminder", "alert", "deadline", "due"]):
                return await self._reminder_task(task, context)
            elif any(kw in task_lower for kw in ["prioritize", "priority", "organize", "todo", "task"]):
                return await self._prioritize_task(task, context)
            elif any(kw in task_lower for kw in ["progress", "track", "review", "status", "report"]):
                return await self._progress_task(task, context)
            else:
                return await self._generic_plan_task(task, context)

        except Exception as e:
            logger.exception(f"Planner task failed: {e}")
            return {"error": str(e), "task": task}
        finally:
            self._set_state(AgentState.IDLE)

    async def process_task_stream(self, task: str, context: AgentContext):
        result = await self.process_task(task, context)
        if isinstance(result, str):
            yield result
        else:
            import json
            yield json.dumps(result, indent=2)

    async def _goal_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "goal", "status": "Would set goal with LLM", "task": task}
        return {"error": "No LLM client"}

    async def _plan_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            result = await self.tool_registry.execute("schedule_task", {
                "task": task,
                "when": "tomorrow",
            })
            return {"type": "plan", "result": result}
        return {"error": "No tool registry"}

    async def _habit_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "habit", "status": "Habit tracking not yet implemented", "task": task}

    async def _reminder_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            result = await self.tool_registry.execute("notify", {
                "title": "Reminder",
                "message": task,
                "level": "info",
            })
            return {"type": "reminder", "result": result}
        return {"error": "No tool registry"}

    async def _prioritize_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "prioritize", "status": "Would prioritize with LLM", "task": task}
        return {"error": "No LLM client"}

    async def _progress_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "progress", "status": "Progress tracking not yet implemented", "task": task}

    async def _generic_plan_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "plan", "status": "Would plan with LLM", "task": task}
        return {"error": "No LLM client"}


async def create_planner_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> PlannerAgent:
    agent = PlannerAgent(
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )
    await agent.initialize()
    return agent


__all__ = ["PlannerAgent", "create_planner_agent"]