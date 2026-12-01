"""
JARVIS OMEGA - Supervisor Agent
LangGraph-style supervisor for multi-agent orchestration
"""

import asyncio
import time
import uuid
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Callable, Awaitable, Union

try:
    from ..core.graph_state import GraphState, get_state_store
    from ..core.human_in_loop import get_human_in_loop, InterruptType, InterruptStatus
    from ..llm import get_llm_client, LLMConfig, Message, MessageRole
    from ..tools.tool_registry import ToolRegistry
except ImportError:
    from core.graph_state import GraphState, get_state_store
    from core.human_in_loop import get_human_in_loop, InterruptType, InterruptStatus
    from llm import get_llm_client, LLMConfig, Message, MessageRole
    from tools.tool_registry import ToolRegistry


class ProcessType(str, Enum):
    """Supervisor process types"""
    SEQUENTIAL = "sequential"       # Agents run in sequence
    PARALLEL = "parallel"           # Agents run in parallel
    HIERARCHICAL = "hierarchical"   # Supervisor delegates to sub-supervisors
    CONSENSUS = "consensus"         # Agents vote on decisions
    REACT = "react"                 # ReAct-style reasoning + acting


class AgentStatus(str, Enum):
    """Agent execution status"""
    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    WAITING = "waiting"
    PAUSED = "paused"


@dataclass
class AgentTask:
    """Task assigned to an agent"""
    id: str
    agent_name: str
    description: str
    input_data: dict = field(default_factory=dict)
    expected_output: str = ""
    status: AgentStatus = AgentStatus.IDLE
    result: Any = None
    error: str = ""
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    dependencies: list[str] = field(default_factory=list)  # Task IDs this depends on
    metadata: dict = field(default_factory=dict)


@dataclass
class SupervisorConfig:
    """Supervisor configuration"""
    process_type: ProcessType = ProcessType.SEQUENTIAL
    max_iterations: int = 10
    max_parallel: int = 3
    timeout: float = 300.0
    require_approval: bool = True
    human_in_loop: bool = True
    checkpoint_interval: int = 1  # Checkpoint every N steps


class BaseAgent(ABC):
    """Base class for supervised agents"""

    def __init__(self, name: str, description: str = ""):
        self.name = name
        self.description = description
        self.status = AgentStatus.IDLE
        self._tools: dict[str, Callable] = {}

    @abstractmethod
    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        """Execute agent task"""
        pass

    def register_tool(self, name: str, func: Callable):
        self._tools[name] = func

    def get_tool(self, name: str) -> Optional[Callable]:
        return self._tools.get(name)


class SupervisorAgent:
    """
    Supervisor agent for multi-agent orchestration.
    Implements LangGraph-style supervision with planning, delegation, and monitoring.
    """

    def __init__(
        self,
        name: str = "supervisor",
        config: SupervisorConfig = None,
        llm_config: LLMConfig = None,
        tool_registry: ToolRegistry = None,
    ):
        self.name = name
        self.config = config or SupervisorConfig()
        self.llm_config = llm_config
        self.tool_registry = tool_registry

        self._agents: dict[str, BaseAgent] = {}
        self._task_queue: list[AgentTask] = []
        self._completed_tasks: dict[str, AgentTask] = {}
        self._failed_tasks: dict[str, AgentTask] = {}
        self._state: Optional[GraphState] = None
        self._llm = None
        self._running = False
        self._current_iteration = 0

    async def _get_llm(self):
        if self._llm is None:
            self._llm = get_llm_client(config=self.llm_config)
        return self._llm

    def register_agent(self, agent: BaseAgent):
        """Register an agent with the supervisor"""
        self._agents[agent.name] = agent

    def unregister_agent(self, name: str) -> bool:
        if name in self._agents:
            del self._agents[name]
            return True
        return False

    def get_agent(self, name: str) -> Optional[BaseAgent]:
        return self._agents.get(name)

    def list_agents(self) -> list[str]:
        return list(self._agents.keys())

    async def run(
        self,
        goal: str,
        initial_state: dict = None,
        thread_id: str = None,
    ) -> dict:
        """
        Run supervisor to achieve goal.

        Args:
            goal: High-level goal description
            initial_state: Initial state for workflow
            thread_id: Thread ID for checkpointing

        Returns:
            Final state with results
        """
        self._running = True
        self._current_iteration = 0

        # Initialize state
        store = get_state_store()
        self._state = GraphState(
            thread_id=thread_id,
            store=store,
            initial_state={
                "goal": goal,
                "supervisor": self.name,
                "started_at": time.time(),
                **(initial_state or {}),
            },
        )

        # Initial checkpoint
        await self._state.checkpoint("start")

        try:
            # Phase 1: Plan
            plan = await self._plan(goal)
            self._state.set("plan", plan)

            # Phase 2: Execute based on process type
            if self.config.process_type == ProcessType.SEQUENTIAL:
                await self._execute_sequential(plan)
            elif self.config.process_type == ProcessType.PARALLEL:
                await self._execute_parallel(plan)
            elif self.config.process_type == ProcessType.HIERARCHICAL:
                await self._execute_hierarchical(plan)
            elif self.config.process_type == ProcessType.CONSENSUS:
                await self._execute_consensus(plan)
            elif self.config.process_type == ProcessType.REACT:
                await self._execute_react(goal)

            # Final checkpoint
            await self._state.checkpoint("complete")

            return self._state.state

        except Exception as e:
            await self._state.checkpoint("error", {"error": str(e)})
            raise
        finally:
            self._running = False

    async def _plan(self, goal: str) -> list[AgentTask]:
        """Generate execution plan using LLM"""
        llm = await self._get_llm()

        agents_info = "\n".join([
            f"- {name}: {agent.description}"
            for name, agent in self._agents.items()
        ])

        prompt = f"""You are a supervisor agent planning task delegation.

GOAL: {goal}

AVAILABLE AGENTS:
{agents_info}

Create a detailed execution plan as a JSON array of tasks. Each task should have:
- id: unique identifier
- agent_name: which agent should execute
- description: what the agent should do
- input_data: data to pass to agent
- expected_output: what the agent should produce
- dependencies: list of task IDs that must complete first

Return ONLY valid JSON array."""

        messages = [
            Message.system("You are a task planning supervisor. Create detailed, executable plans."),
            Message.user(prompt),
        ]

        response = await llm.complete(messages, config=LLMConfig(temperature=0.3))

        try:
            import json
            plan_data = json.loads(response.content)

            tasks = []
            for task_data in plan_data:
                task = AgentTask(
                    id=task_data["id"],
                    agent_name=task_data["agent_name"],
                    description=task_data["description"],
                    input_data=task_data.get("input_data", {}),
                    expected_output=task_data.get("expected_output", ""),
                    dependencies=task_data.get("dependencies", []),
                )
                tasks.append(task)

            return tasks

        except Exception as e:
            # Fallback: simple sequential plan
            return [
                AgentTask(
                    id=f"task_{i}",
                    agent_name=name,
                    description=f"Execute {name} for goal: {goal}",
                )
                for i, name in enumerate(self._agents.keys())
            ]

    async def _execute_sequential(self, plan: list[AgentTask]):
        """Execute tasks sequentially"""
        for task in plan:
            # Wait for dependencies
            await self._wait_for_dependencies(task)

            if not self._running:
                break

            await self._execute_task(task)

            # Checkpoint periodically
            if self._current_iteration % self.config.checkpoint_interval == 0:
                await self._state.checkpoint(f"task_{task.id}")

            self._current_iteration += 1

    async def _execute_parallel(self, plan: list[AgentTask]):
        """Execute tasks in parallel with dependency resolution"""
        pending = {task.id: task for task in plan}
        running = {}
        completed = set()

        while pending or running:
            if not self._running:
                break

            # Start ready tasks
            ready = [
                task for task in pending.values()
                if all(dep in completed for dep in task.dependencies)
            ]

            for task in ready[:self.config.max_parallel]:
                del pending[task.id]
                running[task.id] = task
                asyncio.create_task(self._execute_task(task))

            # Wait for at least one to complete
            if running:
                await asyncio.sleep(0.1)

                # Check completed
                for task_id, task in list(running.items()):
                    if task.status in (AgentStatus.COMPLETED, AgentStatus.FAILED):
                        del running[task_id]
                        completed.add(task_id)

                        if task.status == AgentStatus.FAILED:
                            # Handle failure
                            await self._handle_failure(task)

            self._current_iteration += 1

            if self._current_iteration % self.config.checkpoint_interval == 0:
                await self._state.checkpoint("parallel_step")

    async def _execute_hierarchical(self, plan: list[AgentTask]):
        """Execute with hierarchical delegation"""
        # Group tasks by agent type or domain
        groups = defaultdict(list)
        for task in plan:
            agent = self._agents.get(task.agent_name)
            if agent:
                domain = getattr(agent, "domain", "general")
                groups[domain].append(task)

        # Execute each group (could have sub-supervisors)
        for domain, tasks in groups.items():
            await self._execute_sequential(tasks)

    async def _execute_consensus(self, plan: list[AgentTask]):
        """Execute with consensus voting"""
        for task in plan:
            await self._wait_for_dependencies(task)

            # Run task multiple times or with multiple agents
            agent_names = [task.agent_name]
            # Could add more agents for voting

            results = []
            for agent_name in agent_names:
                agent_task = AgentTask(
                    id=f"{task.id}_{agent_name}",
                    agent_name=agent_name,
                    description=task.description,
                    input_data=task.input_data,
                )
                await self._execute_task(agent_task)
                results.append(agent_task.result)

            # Vote on result (simplified: first successful)
            task.result = next((r for r in results if r is not None), None)
            task.status = AgentStatus.COMPLETED if task.result else AgentStatus.FAILED

    async def _execute_react(self, goal: str):
        """ReAct-style execution: Reason -> Act -> Observe"""
        max_steps = self.config.max_iterations

        for step in range(max_steps):
            if not self._running:
                break

            # Reason: Decide next action
            action = await self._reason(goal, step)

            if action.get("type") == "finish":
                break

            # Act: Execute action
            task = AgentTask(
                id=f"react_step_{step}",
                agent_name=action.get("agent", list(self._agents.keys())[0]),
                description=action.get("description", ""),
                input_data=action.get("input", {}),
            )
            await self._execute_task(task)

            # Observe: Check result
            observation = await self._observe(task, goal)

            self._state.set(f"step_{step}", {
                "action": action,
                "result": task.result,
                "observation": observation,
            })

            await self._state.checkpoint(f"react_step_{step}")

    async def _reason(self, goal: str, step: int) -> dict:
        """Reason about next action"""
        llm = await self._get_llm()

        state_summary = self._get_state_summary()

        prompt = f"""You are a ReAct agent. Decide the next action.

GOAL: {goal}
CURRENT STEP: {step}
STATE SUMMARY: {state_summary}

AVAILABLE AGENTS: {list(self._agents.keys())}

Choose one:
1. DELEGATE: Assign task to agent
2. FINISH: Goal achieved

Return JSON: {{"type": "delegate|finish", "agent": "name", "description": "...", "input": {{...}}}}"""

        messages = [
            Message.system("You are a ReAct reasoning agent."),
            Message.user(prompt),
        ]

        response = await llm.complete(messages, config=LLMConfig(temperature=0.3))

        try:
            import json
            return json.loads(response.content)
        except Exception:
            return {"type": "finish"}

    async def _observe(self, task: AgentTask, goal: str) -> str:
        """Observe task result"""
        if task.status == AgentStatus.COMPLETED:
            return f"Task {task.id} completed successfully: {task.result}"
        else:
            return f"Task {task.id} failed: {task.error}"

    def _get_state_summary(self) -> str:
        """Get summary of current state"""
        summary = []
        for key, value in self._state.state.items():
            if key not in ("goal", "supervisor", "started_at", "plan"):
                summary.append(f"{key}: {str(value)[:100]}")
        return "\n".join(summary) if summary else "No state yet"

    async def _execute_task(self, task: AgentTask):
        """Execute a single task"""
        agent = self._agents.get(task.agent_name)
        if not agent:
            task.status = AgentStatus.FAILED
            task.error = f"Agent not found: {task.agent_name}"
            return

        task.status = AgentStatus.RUNNING
        task.started_at = time.time()

        try:
            # Merge state into input
            input_data = {**task.input_data, "state": self._state.state}

            # Execute
            result = await agent.execute(task, self._state)

            task.result = result
            task.status = AgentStatus.COMPLETED
            task.completed_at = time.time()

            # Store in state
            self._state.set(f"task_{task.id}_result", result)
            self._completed_tasks[task.id] = task

            # Human approval if required
            if self.config.require_approval and self.config.human_in_loop:
                await self._request_approval(task)

        except Exception as e:
            task.status = AgentStatus.FAILED
            task.error = str(e)
            task.completed_at = time.time()
            self._failed_tasks[task.id] = task
            await self._handle_failure(task)

    async def _wait_for_dependencies(self, task: AgentTask):
        """Wait for dependency tasks to complete"""
        for dep_id in task.dependencies:
            while dep_id not in self._completed_tasks and dep_id not in self._failed_tasks:
                await asyncio.sleep(0.1)

            if dep_id in self._failed_tasks:
                raise RuntimeError(f"Dependency {dep_id} failed")

    async def _request_approval(self, task: AgentTask):
        """Request human approval for task result"""
        from ..core.human_in_loop import request_approval

        thread_id = self._state.thread_id
        approved = await request_approval(
            thread_id=thread_id,
            operation=f"task_{task.id}",
            description=f"Approve result from {task.agent_name}: {task.description}",
            risk_level="medium",
            details={"task_id": task.id, "result": str(task.result)[:500]},
        )

        if not approved:
            task.status = AgentStatus.FAILED
            task.error = "Human rejected result"

    async def _handle_failure(self, task: AgentTask):
        """Handle task failure"""
        # Could implement retry logic, fallback agents, etc.
        self._state.set(f"task_{task.id}_error", task.error)

        # Check if we should continue or abort
        if len(self._failed_tasks) > len(self._completed_tasks):
            # Too many failures
            self._running = False

    def get_status(self) -> dict:
        """Get supervisor status"""
        return {
            "name": self.name,
            "running": self._running,
            "iteration": self._current_iteration,
            "agents": {name: agent.status.value for name, agent in self._agents.items()},
            "tasks": {
                "pending": len(self._task_queue),
                "completed": len(self._completed_tasks),
                "failed": len(self._failed_tasks),
            },
            "state": self._state.to_dict() if self._state else None,
        }

    async def pause(self):
        """Pause execution"""
        self._running = False

    async def resume(self):
        """Resume execution"""
        self._running = True

    async def stop(self):
        """Stop execution"""
        self._running = False
        await self._state.checkpoint("stopped")


# Specialized agents

class ResearcherAgent(BaseAgent):
    """Agent for research and information gathering"""

    def __init__(self):
        super().__init__("researcher", "Researches topics and gathers information")
        self.domain = "research"

    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        # Use browser, search, etc.
        query = task.input_data.get("query", task.description)
        # Implementation would use browser/search tools
        return {"research": f"Research results for: {query}", "sources": []}


class CoderAgent(BaseAgent):
    """Agent for code generation and modification"""

    def __init__(self):
        super().__init__("coder", "Writes and modifies code")
        self.domain = "code"

    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        # Use sandbox, LLM for code generation
        spec = task.input_data.get("spec", task.description)
        # Implementation would use sandbox + LLM
        return {"code": f"# Generated code for: {spec}", "files": []}


class ReviewerAgent(BaseAgent):
    """Agent for code review and quality assurance"""

    def __init__(self):
        super().__init__("reviewer", "Reviews code and provides feedback")
        self.domain = "review"

    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        # Review code, run tests, check quality
        code = task.input_data.get("code", "")
        # Implementation would use AST analyzer, test runner
        return {"review": "Code looks good", "issues": [], "score": 90}


class TesterAgent(BaseAgent):
    """Agent for test generation and execution"""

    def __init__(self):
        super().__init__("tester", "Generates and runs tests")
        self.domain = "test"

    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        # Generate tests, run them
        code = task.input_data.get("code", "")
        # Implementation would use test generator + test runner
        return {"tests_generated": 5, "tests_passed": 5, "coverage": 85}


class DocumenterAgent(BaseAgent):
    """Agent for documentation generation"""

    def __init__(self):
        super().__init__("documenter", "Generates documentation")
        self.domain = "docs"

    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        # Generate docs
        code = task.input_data.get("code", "")
        return {"documentation": f"# Documentation\n\nGenerated for: {code[:100]}"}


class PlannerAgent(BaseAgent):
    """Agent for task planning and scheduling"""

    def __init__(self):
        super().__init__("planner", "Plans tasks and creates schedules")
        self.domain = "planning"

    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        # Create plans, break down tasks
        goal = task.input_data.get("goal", task.description)
        return {"plan": [f"Step 1: {goal}", "Step 2: ...", "Step 3: ..."]}


# Agent factory
def create_standard_agents() -> dict[str, BaseAgent]:
    """Create standard agent team"""
    return {
        "researcher": ResearcherAgent(),
        "coder": CoderAgent(),
        "reviewer": ReviewerAgent(),
        "tester": TesterAgent(),
        "documenter": DocumenterAgent(),
        "planner": PlannerAgent(),
    }


async def create_supervisor(
    agents: dict[str, BaseAgent] = None,
    config: SupervisorConfig = None,
    **kwargs,
) -> SupervisorAgent:
    """Create supervisor with agents"""
    supervisor = SupervisorAgent(config=config, **kwargs)

    if agents is None:
        agents = create_standard_agents()

    for agent in agents.values():
        supervisor.register_agent(agent)

    return supervisor