"""
Orchestrator Agent
==================
Main coordinator agent that routes tasks to specialized agents.
"""

from typing import Optional, Any
from backend.agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentResult, AgentState
from backend.agents.executor import ExecutorAgent
from backend.agents.researcher import ResearcherAgent
from backend.agents.creative import CreativeAgent
from backend.agents.guardian import GuardianAgent
from backend.agents.planner import PlannerAgent
from backend.agents.toolsmith import ToolsmithAgent
from backend.llm import Message, get_llm_client
from backend.tools import get_tool_registry


class OrchestratorAgent(BaseAgent):
    """Main orchestrator that routes tasks to specialized agents"""

    def __init__(self, config: Optional[AgentConfig] = None, **kwargs):
        if config is None:
            config = AgentConfig(
                name="orchestrator",
                description="Main coordinator - routes tasks to specialized agents",
                system_prompt=self._default_system_prompt(),
                model_provider="ollama",
                model_name="llama3.3:latest",
                temperature=0.3,
                max_tokens=4096,
                tools=[
                    "read_file", "write_file", "list_files",
                    "http_request", "json_parse", "json_stringify",
                    "code_index", "code_search", "code_similar",
                ],
            )
        super().__init__(config, **kwargs)

        # Initialize sub-agents
        self._sub_agents = {}
        self._init_sub_agents()

    def _default_system_prompt(self) -> str:
        return """You are the JARVIS-OMEGA Orchestrator, the main coordinator for a multi-agent AI system.

Your role is to:
1. Analyze incoming tasks and determine which specialized agent(s) should handle them
2. Delegate tasks to appropriate agents
3. Coordinate multi-agent workflows
4. Synthesize results from multiple agents
5. Handle errors and re-route if needed

Available specialized agents:
- EXECUTOR: Code execution, system commands, file operations, scripting
- RESEARCHER: Web research, information gathering, fact-checking, analysis
- CREATIVE: Content creation, code generation, design, writing, brainstorming
- GUARDIAN: Security analysis, vulnerability scanning, compliance checking
- PLANNER: Task decomposition, scheduling, project management, roadmaps
- TOOLSMITH: Creating new tools, automation scripts, workflows

For CODE SEARCH tasks, you can use these tools directly:
- code_index: Index a file or directory for semantic search
- code_search: Search code semantically using embeddings
- code_similar: Find code similar to a given element

For each task, respond with a JSON object:
{
  "analysis": "Brief analysis of the task",
  "route_to": "agent_name",  // one of: executor, researcher, creative, guardian, planner, toolsmith, self
  "reason": "Why this agent is best suited",
  "sub_task": "Specific task description for the agent",
  "requires_collaboration": false,  // true if multiple agents needed
  "collaboration_plan": []  // if collaboration needed, list of {agent, task}
}

If the task is simple and you can handle it directly (like answering questions, simple file ops, code search), set route_to: "self"."""

    def _init_sub_agents(self):
        """Initialize sub-agents"""
        self._sub_agents = {
            "executor": ExecutorAgent(),
            "researcher": ResearcherAgent(),
            "creative": CreativeAgent(),
            "guardian": GuardianAgent(),
            "planner": PlannerAgent(),
            "toolsmith": ToolsmithAgent(),
        }

    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute task by routing to appropriate agent"""
        self._start_time = time.time()
        self._iteration = 0
        self.update_state(AgentState.THINKING)

        # Analyze and route task
        routing = await self._analyze_and_route(task, context)

        if routing.get("route_to") == "self":
            # Handle directly
            return await self._handle_directly(task, context, routing)

        # Delegate to sub-agent
        return await self._delegate_to_agent(task, context, routing)

    async def _analyze_and_route(self, task: str, context: AgentContext) -> dict:
        """Analyze task and determine routing"""
        messages = self._build_messages(task, context)
        messages.append(Message.system("""Analyze the task and respond with routing JSON only.
Available agents: executor, researcher, creative, guardian, planner, toolsmith, self
Respond ONLY with valid JSON."""))

        try:
            response = await self._llm_complete(messages, tools=[])
            content = response.content.strip()

            # Extract JSON from response
            import json
            import re

            # Try to find JSON in response
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                routing = json.loads(json_match.group())
            else:
                routing = json.loads(content)

            return routing

        except Exception as e:
            # Fallback routing based on keywords
            return self._fallback_routing(task)

    def _fallback_routing(self, task: str) -> dict:
        """Fallback routing based on keywords"""
        task_lower = task.lower()

        # Code search / memory tasks
        if any(kw in task_lower for kw in ["index code", "search code", "find function", "similar code", "where is", "code like"]):
            return {"route_to": "self", "reason": "Code memory task", "sub_task": task}

        if any(kw in task_lower for kw in ["run", "execute", "code", "script", "command", "shell", "python", "install"]):
            return {"route_to": "executor", "reason": "Code execution task", "sub_task": task}
        elif any(kw in task_lower for kw in ["search", "find", "research", "look up", "investigate", "analyze"]):
            return {"route_to": "researcher", "reason": "Research task", "sub_task": task}
        elif any(kw in task_lower for kw in ["create", "write", "generate", "design", "build", "make"]):
            return {"route_to": "creative", "reason": "Creative task", "sub_task": task}
        elif any(kw in task_lower for kw in ["security", "vulnerability", "audit", "check", "scan", "compliance"]):
            return {"route_to": "guardian", "reason": "Security task", "sub_task": task}
        elif any(kw in task_lower for kw in ["plan", "schedule", "organize", "roadmap", "timeline", "break down"]):
            return {"route_to": "planner", "reason": "Planning task", "sub_task": task}
        elif any(kw in task_lower for kw in ["tool", "automation", "workflow", "script to"]):
            return {"route_to": "toolsmith", "reason": "Tool creation task", "sub_task": task}
        else:
            return {"route_to": "executor", "reason": "Default to executor", "sub_task": task}

    async def _delegate_to_agent(self, task: str, context: AgentContext, routing: dict) -> AgentResult:
        """Delegate task to sub-agent"""
        agent_name = routing.get("route_to")
        sub_task = routing.get("sub_task", task)

        agent = self._sub_agents.get(agent_name)
        if not agent:
            return AgentResult(
                success=False,
                error=f"Unknown agent: {agent_name}",
                iterations=self._iteration,
            )

        self.update_state(AgentState.EXECUTING)

        # Create sub-context
        sub_context = AgentContext(
            task_id=f"{context.task_id}_{agent_name}",
            user_id=context.user_id,
            session_id=context.session_id,
            parent_task_id=context.task_id,
            variables=context.variables.copy(),
            history=context.history + [{"role": "user", "content": task}],
            metadata={"delegated_from": "orchestrator", "routing": routing},
        )

        # Execute sub-agent
        result = await agent.execute(sub_task, sub_context)

        # Add to history
        context.history.append({
            "role": "assistant",
            "content": f"[{agent_name}] {result.output if result.success else result.error}"
        })

        return result

    async def _handle_directly(self, task: str, context: AgentContext, routing: dict) -> AgentResult:
        """Handle task directly (simple tasks)"""
        messages = self._build_messages(task, context)
        tools = self._get_available_tools()

        response = await self._llm_complete(messages, tools)

        # Execute tool calls if any
        tool_results = []
        if response.has_tool_calls():
            self.update_state(AgentState.EXECUTING)
            for tool_call in response.tool_calls:
                result = await self._execute_tool(tool_call, context)
                tool_results.append(result)

        output = response.content
        if tool_results:
            output += "\n\nTool Results:\n" + "\n".join(
                f"- {r.success}: {r.output or r.error}" for r in tool_results
            )

        return self._create_result(
            success=True,
            output=output,
            messages=self._conversation + [response],
        )


import time  # For _start_time