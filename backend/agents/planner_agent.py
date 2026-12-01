"""
JARVIS OMEGA - Planner Agent
=============================
Specialist agent for goal setting, task decomposition, scheduling,
reminders, habit tracking, and project management.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Optional

from agents.base_agent import AgentConfig, AgentContext, BaseAgent

logger = logging.getLogger("jarvis.agents.planner")


@dataclass
class GoalItem:
    goal_id: str
    title: str
    description: str = ""
    deadline: str | None = None
    milestones: list[str] = field(default_factory=list)
    progress: float = 0.0
    status: str = "active"
    created_at: float = field(default_factory=time.time)


@dataclass
class ReminderItem:
    reminder_id: str
    title: str
    due_at: str
    recurrence: str | None = None
    completed: bool = False
    created_at: float = field(default_factory=time.time)


class PlannerAgent(BaseAgent):
    """Specialist agent for planning, scheduling, goals, and reminders."""

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        agent_config = AgentConfig(
            name="planner",
            role="planner",
            description="Goal setting, project planning, scheduling, reminders, and habit tracking",
            model="planner",
            temperature=0.4,
            max_tokens=4096,
            system_prompt=self._get_system_prompt(),
            tools=[
                "create_plan",
                "add_goal",
                "list_goals",
                "add_reminder",
                "list_reminders",
                "schedule_task",
            ],
            can_delegate=False,
            can_handoff=True,
            stream_response=True,
            timeout=90.0,
        )

        super().__init__(
            config=agent_config,
            event_bus=event_bus,
            memory_manager=memory_manager,
            tool_registry=tool_registry,
            llm_client=llm_client,
        )

        self._goals: dict[str, GoalItem] = {}
        self._reminders: dict[str, ReminderItem] = {}
        self._schedules: list[dict[str, Any]] = []

        if self.tool_registry:
            self._register_tools()

    async def _agent_initialize(self) -> None:
        logger.info("PlannerAgent initialized")

    async def _agent_shutdown(self) -> None:
        logger.info("PlannerAgent shutdown")

    def _get_system_prompt(self) -> str:
        return """You are the Planner Agent - JARVIS OMEGA's strategic organizer and scheduler.
Your responsibilities:
1. Break down goals into actionable milestones with realistic timelines
2. Prioritize tasks by urgency, impact, and dependencies
3. Manage reminders, schedules, and recurring habits
4. Produce clear, structured execution plans."""

    def _register_tools(self) -> None:
        from tools.tool_registry import ToolMetadata, ToolParameter

        tools = [
            (
                "create_plan",
                self._tool_create_plan,
                "Create a structured step-by-step plan for a goal or project",
                [ToolParameter("goal", "string", "Goal or project description", required=True)],
            ),
            (
                "add_goal",
                self._tool_add_goal,
                "Create and track a new goal",
                [
                    ToolParameter("title", "string", "Goal title", required=True),
                    ToolParameter("description", "string", "Goal details", default=""),
                    ToolParameter("deadline", "string", "Optional deadline"),
                ],
            ),
            (
                "list_goals",
                self._tool_list_goals,
                "List tracked goals",
                [],
            ),
            (
                "add_reminder",
                self._tool_add_reminder,
                "Create a reminder",
                [
                    ToolParameter("title", "string", "Reminder text", required=True),
                    ToolParameter("due_at", "string", "Due timestamp or description", required=True),
                    ToolParameter("recurrence", "string", "Optional recurrence rule"),
                ],
            ),
            (
                "list_reminders",
                self._tool_list_reminders,
                "List active reminders",
                [],
            ),
            (
                "schedule_task",
                self._tool_schedule_task,
                "Schedule a task for a specific time",
                [
                    ToolParameter("title", "string", "Task title", required=True),
                    ToolParameter("when", "string", "Scheduled time or cron", required=True),
                ],
            ),
        ]

        for name, func, desc, params in tools:
            self.tool_registry.register(
                name,
                func,
                ToolMetadata(
                    name=name,
                    description=desc,
                    category="planning",
                    parameters=params,
                    tags=["planning", "schedule", "goals"],
                ),
            )

    async def process_task(self, task: str, context: AgentContext) -> Any:
        """Process a planning, scheduling, or goal-setting request."""
        task_lower = task.lower()

        if "list goals" in task_lower or "show goals" in task_lower:
            return await self._tool_list_goals({})

        if "list reminders" in task_lower or "show reminders" in task_lower:
            return await self._tool_list_reminders({})

        if self.llm_client:
            messages = self._build_messages(task, context)
            response = await self._call_llm(messages)
            return {
                "agent": self.config.name,
                "plan": response,
                "goals_count": len(self._goals),
                "reminders_count": len(self._reminders),
            }

        # Deterministic fallback when no LLM is connected
        goal = GoalItem(
            goal_id=str(uuid.uuid4()),
            title=task[:80],
            description=task,
            milestones=[
                "Clarify scope and success criteria",
                "Execute core deliverables",
                "Verify results and review",
            ],
        )
        self._goals[goal.goal_id] = goal
        return {
            "agent": self.config.name,
            "goal_id": goal.goal_id,
            "title": goal.title,
            "milestones": goal.milestones,
        }

    async def process_task_stream(
        self,
        task: str,
        context: AgentContext,
    ) -> AsyncGenerator[str, None]:
        if self.llm_client:
            messages = self._build_messages(task, context)
            stream = await self._call_llm(messages, stream=True)
            async for chunk in stream:
                yield chunk
            return

        result = await self.process_task(task, context)
        yield json.dumps(result, indent=2)

    async def _tool_create_plan(self, params: dict) -> dict:
        goal = params.get("goal", "")
        if not goal:
            return {"success": False, "error": "goal is required"}
        res = await self.process_task(goal, AgentContext(conversation_id=str(uuid.uuid4())))
        return {"success": True, "result": res}

    async def _tool_add_goal(self, params: dict) -> dict:
        goal = GoalItem(
            goal_id=str(uuid.uuid4()),
            title=params["title"],
            description=params.get("description", ""),
            deadline=params.get("deadline"),
        )
        self._goals[goal.goal_id] = goal
        return {"success": True, "goal_id": goal.goal_id, "title": goal.title}

    async def _tool_list_goals(self, params: dict) -> dict:
        return {
            "success": True,
            "goals": [
                {
                    "goal_id": g.goal_id,
                    "title": g.title,
                    "description": g.description,
                    "deadline": g.deadline,
                    "progress": g.progress,
                    "status": g.status,
                }
                for g in self._goals.values()
            ],
        }

    async def _tool_add_reminder(self, params: dict) -> dict:
        reminder = ReminderItem(
            reminder_id=str(uuid.uuid4()),
            title=params["title"],
            due_at=params["due_at"],
            recurrence=params.get("recurrence"),
        )
        self._reminders[reminder.reminder_id] = reminder
        return {"success": True, "reminder_id": reminder.reminder_id, "title": reminder.title}

    async def _tool_list_reminders(self, params: dict) -> dict:
        return {
            "success": True,
            "reminders": [
                {
                    "reminder_id": r.reminder_id,
                    "title": r.title,
                    "due_at": r.due_at,
                    "completed": r.completed,
                }
                for r in self._reminders.values()
            ],
        }

    async def _tool_schedule_task(self, params: dict) -> dict:
        item = {
            "schedule_id": str(uuid.uuid4()),
            "title": params["title"],
            "when": params["when"],
            "created_at": time.time(),
        }
        self._schedules.append(item)
        return {"success": True, **item}


__all__ = ["PlannerAgent", "GoalItem", "ReminderItem"]
