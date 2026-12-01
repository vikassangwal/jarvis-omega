"""
JARVIS OMEGA - Toolsmith Agent
================================
Specialist agent for dynamic tool creation, API integration,
workflow automation, and self-evolution capabilities.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentState

logger = logging.getLogger("jarvis.agents.toolsmith")


class ToolsmithAgent(BaseAgent):
    """Agent for tool creation, API integration, workflow automation, and self-evolution."""

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        config = AgentConfig(
            name="toolsmith",
            role="toolsmith",
            description="Dynamic tool creation, API integration, workflow automation, self-evolution",
            model="toolsmith",
            temperature=0.2,
            system_prompt=self._get_system_prompt(),
            tools=[
                "file_read", "file_write", "file_list", "python_exec", "code_analyze",
                "http_request", "shell_exec", "memory_store", "memory_recall",
            ],
            can_delegate=True,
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

        # Toolsmith state
        self._created_tools = {}
        self._api_integrations = {}

    def _get_system_prompt(self) -> str:
        return """You are the Toolsmith Agent - JARVIS's forge for creating new capabilities.

Your capabilities:
- Dynamic tool/function creation from specifications
- API integration and wrapper generation
- Workflow automation and orchestration
- Code generation for repetitive tasks
- Tool testing and validation
- Self-improvement and evolution
- Plugin development

Toolsmith methodology:
1. Understand the need and requirements
2. Design tool interface (schema, parameters, returns)
3. Implement with error handling and validation
4. Test thoroughly with edge cases
5. Register in tool registry
6. Document for other agents
7. Monitor usage and iterate

Safety: Sandbox all generated code. Validate inputs. Limit permissions.
Version control all tools. Rollback capability required."""

    async def _agent_initialize(self) -> None:
        self._set_state(AgentState.IDLE)

    async def _agent_shutdown(self) -> None:
        pass

    async def process_task(self, task: str, context: AgentContext) -> Any:
        self._set_state(AgentState.PROCESSING)

        try:
            task_lower = task.lower()

            if any(kw in task_lower for kw in ["create tool", "build tool", "make tool", "new tool", "function"]):
                return await self._create_tool_task(task, context)
            elif any(kw in task_lower for kw in ["api", "integrate", "wrapper", "endpoint", "rest", "graphql"]):
                return await self._api_integration_task(task, context)
            elif any(kw in task_lower for kw in ["workflow", "automate", "pipeline", "orchestrate"]):
                return await self._workflow_task(task, context)
            elif any(kw in task_lower for kw in ["improve", "optimize", "refactor", "evolve", "enhance"]):
                return await self._evolution_task(task, context)
            elif any(kw in task_lower for kw in ["test", "validate", "debug", "verify"]):
                return await self._test_task(task, context)
            else:
                return await self._generic_toolsmith_task(task, context)

        except Exception as e:
            logger.exception(f"Toolsmith task failed: {e}")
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

    async def _create_tool_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client and self.tool_registry:
            # Would generate tool code and register it
            return {"type": "create_tool", "status": "Tool creation not yet implemented", "task": task}
        return {"error": "No LLM client or tool registry"}

    async def _api_integration_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "api_integration", "status": "API integration not yet implemented", "task": task}
        return {"error": "No LLM client"}

    async def _workflow_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "workflow", "status": "Workflow automation not yet implemented", "task": task}

    async def _evolution_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "evolution", "status": "Self-evolution not yet implemented", "task": task}

    async def _test_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            result = await self.tool_registry.execute("code_analyze", {"code": task})
            return {"type": "test", "result": result}
        return {"error": "No tool registry"}

    async def _generic_toolsmith_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "toolsmith", "status": "Would create with LLM", "task": task}
        return {"error": "No LLM client"}


async def create_toolsmith_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> ToolsmithAgent:
    agent = ToolsmithAgent(
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )
    await agent.initialize()
    return agent


__all__ = ["ToolsmithAgent", "create_toolsmith_agent"]