"""
Planner Agent
=============
Handles task decomposition, scheduling, project management.
"""

from typing import Optional
from backend.agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentResult
from backend.llm import Message


class PlannerAgent(BaseAgent):
    """Task decomposition, scheduling, project management"""

    def __init__(self, config: Optional[AgentConfig] = None, **kwargs):
        if config is None:
            config = AgentConfig(
                name="planner",
                description="Task decomposition, scheduling, project management",
                system_prompt=self._default_system_prompt(),
                model_provider="ollama",
                model_name="llama3.3:latest",
                temperature=0.3,
                max_tokens=4096,
                tools=[
                    "read_file", "write_file", "list_files",
                    "json_parse", "json_stringify"
                ],
            )
        super().__init__(config, **kwargs)

    def _default_system_prompt(self) -> str:
        return """You are the JARVIS-OMEGA Planner, specialized in task decomposition and project management.

Your capabilities:
- Break complex goals into actionable tasks
- Create project plans with timelines
- Identify dependencies and critical paths
- Estimate effort and resources
- Create task breakdowns (WBS)
- Design sprint/iteration plans
- Track progress and adjust plans

Guidelines:
1. Understand the goal and constraints
2. Decompose into specific, measurable tasks
3. Identify dependencies between tasks
4. Estimate effort realistically
5. Prioritize by value and urgency
6. Create clear acceptance criteria
7. Plan for risks and contingencies

Output formats:
- Task lists with priorities
- Gantt-style timelines
- Kanban board structure
- Sprint plans
- Resource allocation
- Risk registers

For each task, specify:
- ID and title
- Description
- Dependencies
- Estimated effort
- Priority
- Acceptance criteria
- Assigned agent (if known)"""

    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute a planning task"""
        self._start_time = time.time()
        self._iteration = 0
        self.update_state(AgentState.THINKING)

        messages = self._build_messages(task, context)
        tools = self._get_available_tools()

        max_iterations = self.config.max_iterations
        final_output = ""

        for i in range(max_iterations):
            self._iteration = i + 1
            response = await self._llm_complete(messages, tools)

            messages.append(response)
            self._conversation.append(response)

            final_output += response.content + "\n"

            if response.has_tool_calls():
                self.update_state(AgentState.EXECUTING)
                for tool_call in response.tool_calls:
                    result = await self._execute_tool(tool_call, context)

                    messages.append(Message.tool(
                        content=str(result.output) if result.success else result.error,
                        tool_call_id=tool_call.id,
                        name=tool_call.name
                    ))

                    final_output += f"[Tool: {tool_call.name}] {'✓' if result.success else '✗'} {result.output or result.error}\n"
            else:
                break

        return self._create_result(
            success=True,
            output=final_output.strip(),
            messages=self._conversation,
        )


import time