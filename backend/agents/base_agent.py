"""
Base Agent Class
================
Foundation for all JARVIS agents with LLM integration.
"""

import asyncio
import uuid
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional, AsyncGenerator
from enum import Enum
from datetime import datetime

from backend.llm import LLMClient, Message, LLMResponse, ToolCall, get_llm_client
from backend.tools import ToolRegistry, ToolResult
from backend.config import get_llm_config


class AgentState(str, Enum):
    """Agent execution state"""
    IDLE = "idle"
    THINKING = "thinking"
    EXECUTING = "executing"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"


@dataclass
class AgentConfig:
    """Agent configuration"""
    name: str
    description: str = ""
    system_prompt: str = ""
    model_provider: str = "ollama"
    model_name: str = "llama3.3:latest"
    temperature: float = 0.7
    max_tokens: int = 4096
    max_iterations: int = 10
    timeout: float = 300.0
    tools: list[str] = field(default_factory=list)  # Tool names this agent can use
    enable_streaming: bool = True
    enable_tools: bool = True
    metadata: dict = field(default_factory=dict)


@dataclass
class AgentContext:
    """Execution context passed between agents"""
    task_id: str
    user_id: str = "default"
    session_id: str = ""
    parent_task_id: Optional[str] = None
    variables: dict = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


@dataclass
class AgentResult:
    """Agent execution result"""
    success: bool
    output: Any = None
    error: Optional[str] = None
    iterations: int = 0
    tokens_used: int = 0
    cost: float = 0.0
    duration_ms: float = 0.0
    tool_calls: list[dict] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)


class BaseAgent(ABC):
    """Base class for all agents"""

    def __init__(
        self,
        config: AgentConfig,
        llm_client: Optional[LLMClient] = None,
        tool_registry: Optional[ToolRegistry] = None,
    ):
        self.config = config
        self.agent_id = str(uuid.uuid4())[:8]
        self.state = AgentState.IDLE
        self._llm_client = llm_client
        self._tool_registry = tool_registry
        self._system_prompt = config.system_prompt or self._default_system_prompt()
        self._conversation: list[Message] = []
        self._iteration = 0
        self._start_time: float = 0

    @abstractmethod
    def _default_system_prompt(self) -> str:
        """Return default system prompt for this agent type"""
        pass

    @abstractmethod
    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute a task"""
        pass

    @property
    def llm_client(self) -> LLMClient:
        """Get or create LLM client"""
        if self._llm_client is None:
            llm_config = get_llm_config()
            self._llm_client = get_llm_client(
                provider=self.config.model_provider,
                model=self.config.model_name,
            )
        return self._llm_client

    @property
    def tool_registry(self) -> ToolRegistry:
        """Get or create tool registry"""
        if self._tool_registry is None:
            from backend.tools import get_tool_registry
            self._tool_registry = get_tool_registry()
        return self._tool_registry

    def _build_messages(self, task: str, context: AgentContext) -> list[Message]:
        """Build message list for LLM"""
        messages = [Message.system(self._system_prompt)]

        # Add context/history
        for item in context.history:
            if item.get("role") == "user":
                messages.append(Message.user(item["content"]))
            elif item.get("role") == "assistant":
                messages.append(Message.assistant(item["content"]))

        # Add current task
        messages.append(Message.user(task))

        return messages

    def _get_available_tools(self) -> list[dict]:
        """Get tool definitions for LLM"""
        if not self.config.enable_tools:
            return []

        tools = []
        for tool_name in self.config.tools:
            tool = self.tool_registry.get(tool_name)
            if tool:
                tools.append(tool.to_openai_format())
        return tools

    async def _llm_complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        stream: bool = False,
    ) -> LLMResponse:
        """Call LLM with error handling"""
        try:
            return await self.llm_client.complete(
                messages=messages,
                tools=tools,
                stream=stream,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
            )
        except Exception as e:
            raise AgentError(f"LLM call failed: {e}", self.config.name)

    async def _execute_tool(self, tool_call: ToolCall, context: AgentContext) -> ToolResult:
        """Execute a tool call"""
        tool = self.tool_registry.get(tool_call.name)
        if not tool:
            return ToolResult(
                success=False,
                error=f"Tool not found: {tool_call.name}"
            )

        try:
            # Inject context into tool arguments
            args = tool_call.arguments.copy()
            args["_context"] = context

            result = await tool.execute(**args)
            return result
        except Exception as e:
            return ToolResult(
                success=False,
                error=f"Tool execution failed: {e}"
            )

    async def _run_iteration(
        self,
        task: str,
        context: AgentContext,
        messages: list[Message],
    ) -> tuple[LLMResponse, list[ToolResult]]:
        """Run a single reasoning iteration"""
        self.state = AgentState.THINKING

        tools = self._get_available_tools()
        response = await self._llm_complete(messages, tools)

        # Execute tool calls if any
        tool_results = []
        if response.has_tool_calls():
            self.state = AgentState.EXECUTING
            for tool_call in response.tool_calls:
                result = await self._execute_tool(tool_call, context)
                tool_results.append(result)

                # Add tool result to messages
                messages.append(Message.tool(
                    content=str(result.output) if result.success else result.error,
                    tool_call_id=tool_call.id,
                    name=tool_call.name
                ))

        return response, tool_results

    def _create_result(
        self,
        success: bool,
        output: Any = None,
        error: Optional[str] = None,
        messages: Optional[list[Message]] = None,
    ) -> AgentResult:
        """Create agent result"""
        return AgentResult(
            success=success,
            output=output,
            error=error,
            iterations=self._iteration,
            duration_ms=(time.time() - self._start_time) * 1000,
            messages=messages or self._conversation,
        )

    def update_state(self, state: AgentState):
        """Update agent state"""
        self.state = state

    def get_status(self) -> dict:
        """Get agent status"""
        return {
            "agent_id": self.agent_id,
            "name": self.config.name,
            "state": self.state.value,
            "iteration": self._iteration,
            "model": f"{self.config.model_provider}:{self.config.model_name}",
        }


class AgentError(Exception):
    """Agent execution error"""
    def __init__(self, message: str, agent_name: str = ""):
        self.agent_name = agent_name
        super().__init__(f"[{agent_name}] {message}")