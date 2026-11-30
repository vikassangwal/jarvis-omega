"""
JARVIS OMEGA - Executor Agent
==============================
Specialist agent for code execution, terminal commands, file operations,
browser automation, and OS-level tasks.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import tempfile
from typing import Any

from agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentState
from config import get_settings

logger = logging.getLogger("jarvis.agents.executor")


class ExecutorAgent(BaseAgent):
    """Agent for executing code, commands, and system operations."""

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        config = AgentConfig(
            name="executor",
            role="executor",
            description="Executes code, terminal commands, file operations, browser automation",
            model="executor",
            temperature=0.1,
            system_prompt=self._get_system_prompt(),
            tools=[
                "shell_exec", "file_read", "file_write", "file_list", "file_delete",
                "python_exec", "process_list", "system_info", "http_request",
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

        self._sandbox_dir = None
        self._active_processes = {}

    def _get_system_prompt(self) -> str:
        return """You are the Executor Agent - JARVIS's hands for system operations.

Your capabilities:
- Execute shell commands and terminal operations
- Read, write, list, and delete files
- Run Python code and scripts
- Manage processes and system resources
- Make HTTP requests
- Browser automation (when available)

Safety rules:
- NEVER execute destructive commands without confirmation
- Always use sandboxed execution for untrusted code
- Prefer file operations over shell commands when possible
- Report errors clearly with stdout/stderr
- Ask for approval before system modifications

When given a task, think about:
1. What's the safest way to accomplish this?
2. Do I need to use the shell or can I use file tools?
3. Should I ask for approval first?
4. What's the expected output format?"""

    async def _agent_initialize(self) -> None:
        """Initialize executor-specific resources."""
        # Create sandbox directory
        import tempfile
        self._sandbox_dir = tempfile.mkdtemp(prefix="jarvis-executor-")
        logger.info(f"Executor sandbox: {self._sandbox_dir}")

        # Register tool handlers
        if self.tool_registry:
            # Tools are already registered in ToolRegistry
            pass

        self._set_state(AgentState.IDLE)

    async def _agent_shutdown(self) -> None:
        """Cleanup executor resources."""
        # Terminate any active processes
        for pid, proc in self._active_processes.items():
            try:
                proc.terminate()
                await proc.wait()
            except Exception:
                pass
        self._active_processes.clear()

        # Cleanup sandbox
        if self._sandbox_dir and os.path.exists(self._sandbox_dir):
            import shutil
            shutil.rmtree(self._sandbox_dir, ignore_errors=True)

    async def process_task(self, task: str, context: AgentContext) -> Any:
        """Process execution task."""
        self._set_state(AgentState.PROCESSING)

        try:
            # Determine task type and execute
            task_lower = task.lower()

            if any(kw in task_lower for kw in ["run", "execute", "command", "shell", "terminal"]):
                return await self._execute_shell_task(task, context)
            elif any(kw in task_lower for kw in ["python", "script", "code"]):
                return await self._execute_python_task(task, context)
            elif any(kw in task_lower for kw in ["file", "read", "write", "create", "delete"]):
                return await self._execute_file_task(task, context)
            elif any(kw in task_lower for kw in ["process", "ps", "running"]):
                return await self._execute_process_task(task, context)
            elif any(kw in task_lower for kw in ["http", "request", "api", "fetch", "curl"]):
                return await self._execute_http_task(task, context)
            elif any(kw in task_lower for kw in ["system", "info", "status"]):
                return await self._execute_system_task(task, context)
            else:
                # Default: try to understand and execute
                return await self._execute_generic_task(task, context)

        except Exception as e:
            logger.exception(f"Executor task failed: {e}")
            return {"error": str(e), "task": task}
        finally:
            self._set_state(AgentState.IDLE)

    async def process_task_stream(self, task: str, context: AgentContext):
        """Stream execution results."""
        result = await self.process_task(task, context)
        if isinstance(result, str):
            yield result
        else:
            import json
            yield json.dumps(result, indent=2)

    async def _execute_shell_task(self, task: str, context: AgentContext) -> dict:
        """Execute shell command."""
        # Extract command from task
        if self.tool_registry:
            result = await self.tool_registry.execute("shell_exec", {"command": task})
            return {"type": "shell", "result": result}
        return {"error": "No tool registry available"}

    async def _execute_python_task(self, task: str, context: AgentContext) -> dict:
        """Execute Python code."""
        if self.tool_registry:
            # Extract code from task (simplified)
            result = await self.tool_registry.execute("python_exec", {"code": task})
            return {"type": "python", "result": result}
        return {"error": "No tool registry available"}

    async def _execute_file_task(self, task: str, context: AgentContext) -> dict:
        """Execute file operation."""
        task_lower = task.lower()

        if "read" in task_lower:
            # Extract path
            import re
            paths = re.findall(r'["\']([^"\']+)["\']', task)
            path = paths[0] if paths else "."
            if self.tool_registry:
                result = await self.tool_registry.execute("file_read", {"path": path})
                return {"type": "file_read", "result": result}
        elif "write" in task_lower or "create" in task_lower:
            if self.tool_registry:
                result = await self.tool_registry.execute("file_write", {"path": "output.txt", "content": task})
                return {"type": "file_write", "result": result}
        elif "list" in task_lower or "ls" in task_lower:
            if self.tool_registry:
                result = await self.tool_registry.execute("file_list", {"path": "."})
                return {"type": "file_list", "result": result}
        elif "delete" in task_lower or "remove" in task_lower:
            if self.tool_registry:
                result = await self.tool_registry.execute("file_delete", {"path": "output.txt"})
                return {"type": "file_delete", "result": result}

        return {"error": "Could not determine file operation"}

    async def _execute_process_task(self, task: str, context: AgentContext) -> dict:
        """List processes."""
        if self.tool_registry:
            result = await self.tool_registry.execute("process_list", {})
            return {"type": "process_list", "result": result}
        return {"error": "No tool registry available"}

    async def _execute_http_task(self, task: str, context: AgentContext) -> dict:
        """Execute HTTP request."""
        if self.tool_registry:
            # Simplified - would parse URL from task
            result = await self.tool_registry.execute("http_request", {"url": "https://api.example.com"})
            return {"type": "http", "result": result}
        return {"error": "No tool registry available"}

    async def _execute_system_task(self, task: str, context: AgentContext) -> dict:
        """Get system info."""
        if self.tool_registry:
            result = await self.tool_registry.execute("system_info", {})
            return {"type": "system_info", "result": result}
        return {"error": "No tool registry available"}

    async def _execute_generic_task(self, task: str, context: AgentContext) -> dict:
        """Generic task execution using LLM."""
        if self.llm_client:
            prompt = f"""You are the Executor Agent. Convert this task into a specific action:

Task: {task}

Available tools: shell_exec, file_read, file_write, file_list, file_delete, python_exec, process_list, system_info, http_request

Respond with JSON:
{{
  "tool": "tool_name",
  "parameters": {{...}},
  "explanation": "Why this tool"
}}"""

            # This would call the LLM
            return {"status": "Would execute with LLM planning", "task": task}
        return {"error": "No LLM client available"}


# =============================================================================
# FACTORY
# =============================================================================

async def create_executor_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> ExecutorAgent:
    agent = ExecutorAgent(
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )
    await agent.initialize()
    return agent


__all__ = ["ExecutorAgent", "create_executor_agent"]