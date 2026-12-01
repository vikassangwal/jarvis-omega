"""
JARVIS OMEGA - Agent Teams
Multi-agent team orchestration with roles, processes, and shared state
"""

import asyncio
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Callable, Awaitable, Union

from .supervisor import (
    BaseAgent,
    SupervisorAgent,
    AgentTask,
    AgentStatus,
    ProcessType,
    SupervisorConfig,
    ResearcherAgent,
    CoderAgent,
    ReviewerAgent,
    TesterAgent,
    DocumenterAgent,
    PlannerAgent,
    create_standard_agents,
)
try:
    from ..core.graph_state import GraphState, get_state_store
    from ..core.human_in_loop import get_human_in_loop, InterruptType
    from ..llm import get_llm_client, LLMConfig, Message, MessageRole
except ImportError:
    from core.graph_state import GraphState, get_state_store
    from core.human_in_loop import get_human_in_loop, InterruptType
    from llm import get_llm_client, LLMConfig, Message, MessageRole


class TeamRole(str, Enum):
    """Agent roles in team"""
    LEADER = "leader"
    RESEARCHER = "researcher"
    CODER = "coder"
    REVIEWER = "reviewer"
    TESTER = "tester"
    DOCUMENTER = "documenter"
    PLANNER = "planner"
    SPECIALIST = "specialist"


@dataclass
class TeamMember:
    """Team member with role"""
    agent: BaseAgent
    role: TeamRole
    capabilities: list[str] = field(default_factory=list)
    weight: float = 1.0  # For consensus voting


class ProcessType(str, Enum):
    """Team process types"""
    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    HIERARCHICAL = "hierarchical"
    CONSENSUS = "consensus"
    SWARM = "swarm"  # All agents work on same task


@dataclass
class TeamConfig:
    """Team configuration"""
    process_type: ProcessType = ProcessType.SEQUENTIAL
    max_parallel: int = 3
    require_consensus: bool = False
    consensus_threshold: float = 0.66  # 2/3 majority
    timeout: float = 600.0
    max_retries: int = 3
    human_approval: bool = True
    share_state: bool = True
    checkpoint_interval: int = 1


@dataclass
class TeamResult:
    """Team execution result"""
    success: bool
    goal: str
    output: Any
    member_results: dict[str, Any] = field(default_factory=dict)
    duration: float = 0.0
    iterations: int = 0
    errors: list[str] = field(default_factory=list)
    checkpoints: list[str] = field(default_factory=list)


class AgentTeam:
    """
    Multi-agent team with role-based collaboration.
    Supports various process types and shared state.
    """

    def __init__(
        self,
        name: str,
        config: TeamConfig = None,
        members: dict[TeamRole, BaseAgent] = None,
        llm_config: LLMConfig = None,
    ):
        self.name = name
        self.config = config or TeamConfig()
        self.llm_config = llm_config
        self._llm = None

        # Initialize members
        self._members: dict[TeamRole, TeamMember] = {}
        if members:
            for role, agent in members.items():
                self.add_member(role, agent)

        # State
        self._state: Optional[GraphState] = None
        self._shared_state: dict = {}
        self._running = False
        self._task_history: list[dict] = []

        # Tool sharing
        self._shared_tools: dict[str, Callable] = {}

    async def _get_llm(self):
        if self._llm is None:
            self._llm = get_llm_client(config=self.llm_config)
        return self._llm

    def add_member(self, role: TeamRole, agent: BaseAgent, capabilities: list[str] = None, weight: float = 1.0):
        """Add team member"""
        self._members[role] = TeamMember(
            agent=agent,
            role=role,
            capabilities=capabilities or [],
            weight=weight,
        )

    def remove_member(self, role: TeamRole) -> bool:
        if role in self._members:
            del self._members[role]
            return True
        return False

    def get_member(self, role: TeamRole) -> Optional[TeamMember]:
        return self._members.get(role)

    def list_members(self) -> list[TeamRole]:
        return list(self._members.keys())

    def share_tool(self, name: str, func: Callable):
        """Share tool with all team members"""
        self._shared_tools[name] = func
        for member in self._members.values():
            member.agent.register_tool(name, func)

    async def execute(
        self,
        goal: str,
        initial_state: dict = None,
        thread_id: str = None,
    ) -> TeamResult:
        """
        Execute team goal.

        Args:
            goal: High-level goal
            initial_state: Initial state
            thread_id: Thread ID for checkpointing

        Returns:
            TeamResult with output and member results
        """
        start_time = time.time()
        self._running = True

        # Initialize shared state
        store = get_state_store()
        self._state = GraphState(
            thread_id=thread_id,
            store=store,
            initial_state={
                "goal": goal,
                "team": self.name,
                "started_at": start_time,
                **(initial_state or {}),
            },
        )

        if self.config.share_state:
            self._shared_state = self._state.state

        # Initial checkpoint
        await self._state.checkpoint("team_start")

        try:
            result = None

            if self.config.process_type == ProcessType.SEQUENTIAL:
                result = await self._execute_sequential(goal)
            elif self.config.process_type == ProcessType.PARALLEL:
                result = await self._execute_parallel(goal)
            elif self.config.process_type == ProcessType.HIERARCHICAL:
                result = await self._execute_hierarchical(goal)
            elif self.config.process_type == ProcessType.CONSENSUS:
                result = await self._execute_consensus(goal)
            elif self.config.process_type == ProcessType.SWARM:
                result = await self._execute_swarm(goal)

            duration = time.time() - start_time

            return TeamResult(
                success=True,
                goal=goal,
                output=result,
                member_results={role.value: member.agent for role, member in self._members.items()},
                duration=duration,
                iterations=len(self._task_history),
                checkpoints=[],
            )

        except Exception as e:
            return TeamResult(
                success=False,
                goal=goal,
                output=None,
                duration=time.time() - start_time,
                errors=[str(e)],
            )
        finally:
            self._running = False

    async def _execute_sequential(self, goal: str) -> Any:
        """Execute members sequentially"""
        results = {}

        # Default order
        role_order = [
            TeamRole.PLANNER,
            TeamRole.RESEARCHER,
            TeamRole.CODER,
            TeamRole.REVIEWER,
            TeamRole.TESTER,
            TeamRole.DOCUMENTER,
        ]

        for role in role_order:
            if role not in self._members:
                continue

            if not self._running:
                break

            member = self._members[role]
            task_result = await self._execute_member(role, goal, results)

            results[role.value] = task_result
            self._shared_state[f"{role.value}_result"] = task_result

            # Update state
            self._state.update({f"{role.value}_result": task_result})
            await self._state.checkpoint(f"{role.value}_done")

        return results

    async def _execute_parallel(self, goal: str) -> Any:
        """Execute members in parallel"""
        # Group by dependencies
        independent_roles = [
            TeamRole.RESEARCHER,
            TeamRole.PLANNER,
        ]
        dependent_roles = [
            TeamRole.CODER,
            TeamRole.REVIEWER,
            TeamRole.TESTER,
            TeamRole.DOCUMENTER,
        ]

        # Phase 1: Independent roles in parallel
        phase1_tasks = []
        for role in independent_roles:
            if role in self._members:
                task = asyncio.create_task(self._execute_member(role, goal, {}))
                phase1_tasks.append((role, task))

        phase1_results = {}
        for role, task in phase1_tasks:
            result = await task
            phase1_results[role.value] = result
            self._shared_state[f"{role.value}_result"] = result

        # Phase 2: Dependent roles in parallel (with phase 1 results)
        phase2_tasks = []
        for role in dependent_roles:
            if role in self._members:
                task = asyncio.create_task(self._execute_member(role, goal, phase1_results))
                phase2_tasks.append((role, task))

        phase2_results = {}
        for role, task in phase2_tasks:
            result = await task
            phase2_results[role.value] = result
            self._shared_state[f"{role.value}_result"] = result

        return {**phase1_results, **phase2_results}

    async def _execute_hierarchical(self, goal: str) -> Any:
        """Execute with leader delegating"""
        # Leader plans
        leader = self._members.get(TeamRole.LEADER)
        if not leader:
            # Use planner as leader
            leader = self._members.get(TeamRole.PLANNER)

        if leader:
            plan = await self._create_plan(leader.agent, goal)
            return await self._execute_plan(plan)

        return await self._execute_sequential(goal)

    async def _execute_consensus(self, goal: str) -> Any:
        """Execute with consensus voting"""
        results = {}

        # Each member works on goal independently
        tasks = []
        for role, member in self._members.items():
            task = asyncio.create_task(self._execute_member(role, goal, {}))
            tasks.append((role, task))

        # Collect all results
        member_results = {}
        for role, task in tasks:
            result = await task
            member_results[role.value] = result

        # Vote on final output
        final_output = await self._vote_on_output(member_results, goal)

        return final_output

    async def _execute_swarm(self, goal: str) -> Any:
        """Swarm: all agents work on same task iteratively"""
        current_output = None
        previous_swarm_output = None

        for iteration in range(self.config.max_retries):
            if not self._running:
                break

            # All members work on current output
            tasks = []
            for role, member in self._members.items():
                task = asyncio.create_task(
                    self._execute_member(role, goal, {"previous_output": current_output})
                )
                tasks.append((role, task))

            member_results = {}
            for role, task in tasks:
                result = await task
                member_results[role.value] = result

            # Combine results
            previous_swarm_output = current_output
            current_output = await self._combine_results(member_results)

            self._task_history.append({
                "iteration": iteration,
                "results": member_results,
                "combined": current_output,
            })

            await self._state.checkpoint(f"swarm_iteration_{iteration}")

            # Check convergence against previous swarm iteration (not _execute_member history entry)
            if iteration > 0 and current_output == previous_swarm_output:
                break

        return current_output

    async def _execute_member(
        self,
        role: TeamRole,
        goal: str,
        context: dict,
    ) -> Any:
        """Execute single team member"""
        member = self._members.get(role)
        if not member:
            return None

        # Prepare input
        input_data = {
            "goal": goal,
            "role": role.value,
            "context": context,
            "shared_state": self._shared_state,
            "team": self.name,
        }

        # Create task
        task = AgentTask(
            id=f"{self.name}_{role.value}_{uuid.uuid4().hex[:8]}",
            agent_name=member.agent.name,
            description=f"{role.value} working on: {goal}",
            input_data=input_data,
        )

        # Execute
        try:
            result = await member.agent.execute(task, self._state)
            self._task_history.append({
                "role": role.value,
                "task": task.description,
                "result": result,
                "timestamp": time.time(),
            })
            return result
        except Exception as e:
            return {"error": str(e), "role": role.value}

    async def _create_plan(self, leader_agent: BaseAgent, goal: str) -> list[dict]:
        """Create execution plan using leader"""
        llm = await self._get_llm()

        members_info = "\n".join([
            f"- {role.value}: {member.agent.description} (capabilities: {member.capabilities})"
            for role, member in self._members.items()
        ])

        prompt = f"""Create execution plan for team.

GOAL: {goal}

TEAM MEMBERS:
{members_info}

Return JSON array of steps with: role, description, input_data, dependencies."""

        messages = [
            Message.system("You are a team leader creating execution plans."),
            Message.user(prompt),
        ]

        response = await llm.complete(messages, config=LLMConfig(temperature=0.3))

        try:
            import json
            return json.loads(response.content)
        except Exception:
            return []

    async def _execute_plan(self, plan: list[dict]) -> Any:
        """Execute plan"""
        results = {}

        for step in plan:
            role_str = step.get("role")
            try:
                role = TeamRole(role_str)
            except ValueError:
                continue

            if role not in self._members:
                continue

            result = await self._execute_member(role, step.get("description", ""), results)
            results[role.value] = result
            self._shared_state[f"{role.value}_result"] = result

        return results

    async def _vote_on_output(self, member_results: dict, goal: str) -> Any:
        """Vote on final output"""
        # Simple consensus: return first successful result
        for role, result in member_results.items():
            if isinstance(result, dict) and "error" not in result:
                return result

        # If all failed, return combined
        return {"consensus": "failed", "member_results": member_results}

    async def _combine_results(self, member_results: dict) -> Any:
        """Combine swarm results"""
        llm = await self._get_llm()

        prompt = f"""Combine results from team members into unified output.

GOAL: {self._state.get('goal', '')}

MEMBER RESULTS:
{chr(10).join([f'{role}: {result}' for role, result in member_results.items()])}

Return combined unified result."""

        messages = [
            Message.system("You are combining team outputs into a unified result."),
            Message.user(prompt),
        ]

        response = await llm.complete(messages, config=LLMConfig(temperature=0.3))
        return response.content

    def get_status(self) -> dict:
        return {
            "name": self.name,
            "running": self._running,
            "members": {
                role.value: {
                    "agent": member.agent.name,
                    "capabilities": member.capabilities,
                    "weight": member.weight,
                }
                for role, member in self._members.items()
            },
            "config": {
                "process_type": self.config.process_type.value,
                "max_parallel": self.config.max_parallel,
            },
            "task_history": len(self._task_history),
        }


# Predefined team configurations

def create_development_team(
    name: str = "dev_team",
    config: TeamConfig = None,
) -> AgentTeam:
    """Create standard development team"""
    agents = create_standard_agents()

    members = {
        TeamRole.PLANNER: agents["planner"],
        TeamRole.RESEARCHER: agents["researcher"],
        TeamRole.CODER: agents["coder"],
        TeamRole.REVIEWER: agents["reviewer"],
        TeamRole.TESTER: agents["tester"],
        TeamRole.DOCUMENTER: agents["documenter"],
    }

    return AgentTeam(name, config, members)


def create_research_team(
    name: str = "research_team",
    config: TeamConfig = None,
) -> AgentTeam:
    """Create research-focused team"""
    agents = create_standard_agents()

    members = {
        TeamRole.LEADER: agents["planner"],
        TeamRole.RESEARCHER: agents["researcher"],
        TeamRole.REVIEWER: agents["reviewer"],
        TeamRole.DOCUMENTER: agents["documenter"],
    }

    return AgentTeam(name, config, members)


def create_code_review_team(
    name: str = "code_review_team",
    config: TeamConfig = None,
) -> AgentTeam:
    """Create code review team"""
    agents = create_standard_agents()

    members = {
        TeamRole.CODER: agents["coder"],
        TeamRole.REVIEWER: agents["reviewer"],
        TeamRole.TESTER: agents["tester"],
    }

    return AgentTeam(name, config, members)


async def run_team(
    team: AgentTeam,
    goal: str,
    **kwargs,
) -> TeamResult:
    """Convenience function to run team"""
    return await team.execute(goal, **kwargs)