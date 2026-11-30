"""
JARVIS OMEGA - Tool Registry
=============================
Central registry for all tools available to agents.
Supports dynamic tool registration, execution, and discovery.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.tools.registry")


@dataclass
class Tool:
    """Tool definition."""
    name: str
    description: str
    parameters: dict  # JSON Schema
    function: Callable
    category: str = "general"
    requires_approval: bool = False
    timeout: float = 30.0
    version: str = "1.0.0"


@dataclass
class ToolResult:
    """Tool execution result."""
    success: bool
    result: Any = None
    error: str | None = None
    execution_time: float = 0.0
    tool_name: str = ""
    call_id: str = ""


class ToolRegistry:
    """
    Central tool registry for agent tool management.
    Handles registration, discovery, and execution of tools.
    """

    def __init__(self):
        self._tools: dict[str, Tool] = {}
        self._categories: dict[str, list[str]] = {}
        self._stats = {
            "total_calls": 0,
            "successful_calls": 0,
            "failed_calls": 0,
            "total_execution_time": 0.0,
        }
        self._initialized = False

        # Register built-in tools
        self._register_builtin_tools()

    def _register_builtin_tools(self) -> None:
        """Register all built-in tools."""
        # File operations
        self.register(Tool(
            name="file_read",
            description="Read contents of a file",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to read"},
                    "encoding": {"type": "string", "default": "utf-8"},
                },
                "required": ["path"],
            },
            function=self._tool_file_read,
            category="files",
        ))

        self.register(Tool(
            name="file_write",
            description="Write content to a file",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to write"},
                    "content": {"type": "string", "description": "Content to write"},
                    "mode": {"type": "string", "enum": ["w", "a"], "default": "w"},
                },
                "required": ["path", "content"],
            },
            function=self._tool_file_write,
            category="files",
        ))

        self.register(Tool(
            name="file_list",
            description="List files in a directory",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path", "default": "."},
                    "pattern": {"type": "string", "description": "Glob pattern", "default": "*"},
                    "recursive": {"type": "boolean", "default": False},
                },
            },
            function=self._tool_file_list,
            category="files",
        ))

        self.register(Tool(
            name="file_delete",
            description="Delete a file",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to delete"},
                },
                "required": ["path"],
            },
            function=self._tool_file_delete,
            category="files",
            requires_approval=True,
        ))

        # System operations
        self.register(Tool(
            name="shell_exec",
            description="Execute a shell command",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Command to execute"},
                    "cwd": {"type": "string", "description": "Working directory", "default": "."},
                    "timeout": {"type": "number", "default": 30},
                },
                "required": ["command"],
            },
            function=self._tool_shell_exec,
            category="system",
            requires_approval=True,
        ))

        self.register(Tool(
            name="process_list",
            description="List running processes",
            parameters={
                "type": "object",
                "properties": {
                    "filter": {"type": "string", "description": "Filter by process name"},
                },
            },
            function=self._tool_process_list,
            category="system",
        ))

        self.register(Tool(
            name="system_info",
            description="Get system information",
            parameters={},
            function=self._tool_system_info,
            category="system",
        ))

        # Network operations
        self.register(Tool(
            name="http_request",
            description="Make an HTTP request",
            parameters={
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "URL to request"},
                    "method": {"type": "string", "enum": ["GET", "POST", "PUT", "DELETE", "PATCH"], "default": "GET"},
                    "headers": {"type": "object", "description": "Request headers"},
                    "body": {"type": "object", "description": "Request body"},
                    "timeout": {"type": "number", "default": 30},
                },
                "required": ["url"],
            },
            function=self._tool_http_request,
            category="network",
        ))

        self.register(Tool(
            name="web_search",
            description="Search the web",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "max_results": {"type": "integer", "default": 10},
                },
                "required": ["query"],
            },
            function=self._tool_web_search,
            category="network",
        ))

        # Code execution
        self.register(Tool(
            name="python_exec",
            description="Execute Python code",
            parameters={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Python code to execute"},
                    "timeout": {"type": "number", "default": 30},
                },
                "required": ["code"],
            },
            function=self._tool_python_exec,
            category="code",
            requires_approval=True,
        ))

        self.register(Tool(
            name="code_analyze",
            description="Analyze code for issues",
            parameters={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Code to analyze"},
                    "language": {"type": "string", "default": "python"},
                },
                "required": ["code"],
            },
            function=self._tool_code_analyze,
            category="code",
        ))

        # Memory operations
        self.register(Tool(
            name="memory_store",
            description="Store information in memory",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Memory key"},
                    "value": {"type": "string", "description": "Value to store"},
                    "tier": {"type": "string", "enum": ["short_term", "working", "episodic", "semantic"], "default": "working"},
                },
                "required": ["key", "value"],
            },
            function=self._tool_memory_store,
            category="memory",
        ))

        self.register(Tool(
            name="memory_recall",
            description="Recall information from memory",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "tier": {"type": "string", "enum": ["short_term", "working", "episodic", "semantic", "all"], "default": "all"},
                    "limit": {"type": "integer", "default": 10},
                },
                "required": ["query"],
            },
            function=self._tool_memory_recall,
            category="memory",
        ))

        # Scheduling
        self.register(Tool(
            name="schedule_task",
            description="Schedule a task for later execution",
            parameters={
                "type": "object",
                "properties": {
                    "task": {"type": "string", "description": "Task description"},
                    "when": {"type": "string", "description": "When to execute (ISO format or natural language)"},
                    "recurring": {"type": "boolean", "default": False},
                },
                "required": ["task", "when"],
            },
            function=self._tool_schedule_task,
            category="scheduling",
        ))

        # Notifications
        self.register(Tool(
            name="notify",
            description="Send a notification",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Notification title"},
                    "message": {"type": "string", "description": "Notification message"},
                    "level": {"type": "string", "enum": ["info", "warning", "error", "success"], "default": "info"},
                },
                "required": ["title", "message"],
            },
            function=self._tool_notify,
            category="notifications",
        ))

        self._initialized = True
        logger.info(f"ToolRegistry initialized with {len(self._tools)} built-in tools")

    # -------------------------------------------------------------------------
    # REGISTRATION
    # -------------------------------------------------------------------------

    def register(self, tool: Tool) -> None:
        """Register a tool."""
        self._tools[tool.name] = tool
        if tool.category not in self._categories:
            self._categories[tool.category] = []
        if tool.name not in self._categories[tool.category]:
            self._categories[tool.category].append(tool.name)
        logger.debug(f"Registered tool: {tool.name}")

    def unregister(self, name: str) -> bool:
        """Unregister a tool."""
        if name in self._tools:
            tool = self._tools.pop(name)
            if tool.category in self._categories:
                self._categories[tool.category].remove(name)
            return True
        return False

    def get_tool(self, name: str) -> Tool | None:
        """Get a tool by name."""
        return self._tools.get(name)

    def list_tools(self, category: str | None = None) -> list[dict]:
        """List all tools, optionally filtered by category."""
        tools = []
        for name, tool in self._tools.items():
            if category is None or tool.category == category:
                tools.append({
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                    "category": tool.category,
                    "requires_approval": tool.requires_approval,
                    "version": tool.version,
                })
        return tools

    def get_categories(self) -> list[str]:
        """Get all categories."""
        return list(self._categories.keys())

    # -------------------------------------------------------------------------
    # EXECUTION
    # -------------------------------------------------------------------------

    async def execute(self, name: str, parameters: dict, requestor: str = "unknown") -> ToolResult:
        """Execute a tool by name."""
        tool = self._tools.get(name)
        if not tool:
            return ToolResult(
                success=False,
                error=f"Tool '{name}' not found",
                tool_name=name,
                call_id=str(uuid.uuid4()),
            )

        call_id = str(uuid.uuid4())
        start_time = asyncio.get_event_loop().time()

        self._stats["total_calls"] += 1

        try:
            # Validate parameters
            if not self._validate_parameters(tool.parameters, parameters):
                raise ValueError("Invalid parameters")

            # Execute with timeout
            if inspect.iscoroutinefunction(tool.function):
                result = await asyncio.wait_for(
                    tool.function(**parameters),
                    timeout=tool.timeout,
                )
            else:
                result = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: tool.function(**parameters),
                )

            execution_time = asyncio.get_event_loop().time() - start_time
            self._stats["successful_calls"] += 1
            self._stats["total_execution_time"] += execution_time

            return ToolResult(
                success=True,
                result=result,
                execution_time=execution_time,
                tool_name=name,
                call_id=call_id,
            )

        except asyncio.TimeoutError:
            execution_time = asyncio.get_event_loop().time() - start_time
            self._stats["failed_calls"] += 1
            self._stats["total_execution_time"] += execution_time
            return ToolResult(
                success=False,
                error=f"Tool '{name}' timed out after {tool.timeout}s",
                execution_time=execution_time,
                tool_name=name,
                call_id=call_id,
            )
        except Exception as e:
            execution_time = asyncio.get_event_loop().time() - start_time
            self._stats["failed_calls"] += 1
            self._stats["total_execution_time"] += execution_time
            logger.error(f"Tool '{name}' execution failed: {e}")
            return ToolResult(
                success=False,
                error=str(e),
                execution_time=execution_time,
                tool_name=name,
                call_id=call_id,
            )

    def _validate_parameters(self, schema: dict, parameters: dict) -> bool:
        """Basic parameter validation against JSON schema."""
        if not schema:
            return True

        required = schema.get("required", [])
        for req in required:
            if req not in parameters:
                return False
        return True

    # -------------------------------------------------------------------------
    # STATS
    # -------------------------------------------------------------------------

    def get_stats(self) -> dict:
        """Get registry statistics."""
        avg_time = 0.0
        if self._stats["total_calls"] > 0:
            avg_time = self._stats["total_execution_time"] / self._stats["total_calls"]

        return {
            **self._stats,
            "tools_registered": len(self._tools),
            "categories": len(self._categories),
            "avg_execution_time": avg_time,
        }

    # -------------------------------------------------------------------------
    # BUILT-IN TOOL IMPLEMENTATIONS
    # -------------------------------------------------------------------------

    async def _tool_file_read(self, path: str, encoding: str = "utf-8") -> str:
        """Read file contents."""
        from pathlib import Path
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        return file_path.read_text(encoding=encoding)

    async def _tool_file_write(self, path: str, content: str, mode: str = "w") -> dict:
        """Write file contents."""
        from pathlib import Path
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        return {"success": True, "path": str(file_path), "bytes": len(content.encode("utf-8"))}

    async def _tool_file_list(self, path: str = ".", pattern: str = "*", recursive: bool = False) -> list[dict]:
        """List files in directory."""
        from pathlib import Path
        dir_path = Path(path)
        if not dir_path.exists():
            raise FileNotFoundError(f"Directory not found: {path}")

        files = []
        if recursive:
            for f in dir_path.rglob(pattern):
                if f.is_file():
                    stat = f.stat()
                    files.append({
                        "name": f.name,
                        "path": str(f),
                        "size": stat.st_size,
                        "modified": stat.st_mtime,
                    })
        else:
            for f in dir_path.glob(pattern):
                if f.is_file():
                    stat = f.stat()
                    files.append({
                        "name": f.name,
                        "path": str(f),
                        "size": stat.st_size,
                        "modified": stat.st_mtime,
                    })

        return files

    async def _tool_file_delete(self, path: str) -> dict:
        """Delete a file."""
        from pathlib import Path
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        file_path.unlink()
        return {"success": True, "path": path}

    async def _tool_shell_exec(self, command: str, cwd: str = ".", timeout: float = 30) -> dict:
        """Execute shell command."""
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return {
                "returncode": proc.returncode,
                "stdout": stdout.decode("utf-8", errors="replace"),
                "stderr": stderr.decode("utf-8", errors="replace"),
            }
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise

    async def _tool_process_list(self, filter: str | None = None) -> list[dict]:
        """List running processes."""
        import psutil
        processes = []
        for proc in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'status']):
            try:
                info = proc.info
                if filter and filter.lower() not in info['name'].lower():
                    continue
                processes.append(info)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return processes

    async def _tool_system_info(self) -> dict:
        """Get system information."""
        import psutil
        import platform
        return {
            "platform": platform.system(),
            "platform_version": platform.version(),
            "architecture": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": psutil.cpu_count(),
            "cpu_percent": psutil.cpu_percent(interval=1),
            "memory_total": psutil.virtual_memory().total,
            "memory_available": psutil.virtual_memory().available,
            "memory_percent": psutil.virtual_memory().percent,
            "disk_total": psutil.disk_usage('/').total,
            "disk_free": psutil.disk_usage('/').free,
            "disk_percent": psutil.disk_usage('/').percent,
        }

    async def _tool_http_request(self, url: str, method: str = "GET", headers: dict | None = None, body: dict | None = None, timeout: float = 30) -> dict:
        """Make HTTP request."""
        import httpx
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(
                method=method,
                url=url,
                headers=headers or {},
                json=body,
            )
            return {
                "status_code": response.status_code,
                "headers": dict(response.headers),
                "content": response.text,
            }

    async def _tool_web_search(self, query: str, max_results: int = 10) -> list[dict]:
        """Search the web (placeholder - would use a search API)."""
        # This is a placeholder - in production would use a search API like Google, Bing, DuckDuckGo
        return [{
            "title": f"Search result for: {query}",
            "url": "https://example.com",
            "snippet": "This is a placeholder search result.",
        }]

    async def _tool_python_exec(self, code: str, timeout: float = 30) -> dict:
        """Execute Python code."""
        import subprocess
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(code)
            temp_path = f.name

        try:
            proc = await asyncio.create_subprocess_exec(
                'python', temp_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return {
                "returncode": proc.returncode,
                "stdout": stdout.decode("utf-8", errors="replace"),
                "stderr": stderr.decode("utf-8", errors="replace"),
            }
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise
        finally:
            os.unlink(temp_path)

    async def _tool_code_analyze(self, code: str, language: str = "python") -> dict:
        """Analyze code for issues."""
        issues = []
        if language == "python":
            import ast
            try:
                tree = ast.parse(code)
                # Check for common issues
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name in ['os', 'sys', 'subprocess', 'eval', 'exec']:
                                issues.append({"type": "warning", "message": f"Potentially dangerous import: {alias.name}"})
            except SyntaxError as e:
                issues.append({"type": "error", "message": f"Syntax error: {e}"})

        return {"issues": issues, "language": language}

    async def _tool_memory_store(self, key: str, value: str, tier: str = "working") -> dict:
        """Store in memory (placeholder - would use memory manager)."""
        # This would integrate with the memory manager
        return {"success": True, "key": key, "tier": tier}

    async def _tool_memory_recall(self, query: str, tier: str = "all", limit: int = 10) -> list[dict]:
        """Recall from memory (placeholder)."""
        return [{"key": "example", "value": "This is a placeholder memory recall", "tier": "episodic"}]

    async def _tool_schedule_task(self, task: str, when: str, recurring: bool = False) -> dict:
        """Schedule a task (placeholder)."""
        return {"success": True, "task": task, "when": when, "recurring": recurring, "id": str(uuid.uuid4())}

    async def _tool_notify(self, title: str, message: str, level: str = "info") -> dict:
        """Send notification."""
        # Would integrate with system notifications
        return {"success": True, "title": title, "message": message, "level": level}


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_registry: ToolRegistry | None = None


def get_tool_registry() -> ToolRegistry:
    """Get global tool registry instance."""
    global _global_registry
    if _global_registry is None:
        _global_registry = ToolRegistry()
    return _global_registry


__all__ = [
    "ToolRegistry",
    "Tool",
    "ToolResult",
    "get_tool_registry",
]