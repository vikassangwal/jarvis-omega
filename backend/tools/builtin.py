"""
Builtin Tools
=============
Core tools available to all agents.
"""

import os
import json
import asyncio
import subprocess
from pathlib import Path
from typing import Any, Optional

from backend.tools.base import Tool, ToolResult, register_tool, get_tool_registry
from backend.sandbox import get_sandbox, SandboxConfig


class ReadFileTool(Tool):
    """Read file contents"""

    def __init__(self):
        super().__init__()
        self.name = "read_file"
        self.description = "Read contents of a file"

    async def execute(self, path: str, encoding: str = "utf-8", _context: Any = None) -> ToolResult:
        try:
            file_path = Path(path)
            if not file_path.exists():
                return ToolResult.error_result(f"File not found: {path}")

            content = file_path.read_text(encoding=encoding)
            return ToolResult.success_result(content, size=len(content))
        except Exception as e:
            return ToolResult.error_result(f"Failed to read file: {e}")


class WriteFileTool(Tool):
    """Write file contents"""

    def __init__(self):
        super().__init__()
        self.name = "write_file"
        self.description = "Write content to a file"

    async def execute(self, path: str, content: str, encoding: str = "utf-8", _context: Any = None) -> ToolResult:
        try:
            file_path = Path(path)
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content, encoding=encoding)
            return ToolResult.success_result(f"Written {len(content)} bytes to {path}")
        except Exception as e:
            return ToolResult.error_result(f"Failed to write file: {e}")


class ListFilesTool(Tool):
    """List files in directory"""

    def __init__(self):
        super().__init__()
        self.name = "list_files"
        self.description = "List files in a directory"

    async def execute(self, path: str = ".", pattern: str = "*", _context: Any = None) -> ToolResult:
        try:
            dir_path = Path(path)
            if not dir_path.exists():
                return ToolResult.error_result(f"Directory not found: {path}")

            files = []
            for item in dir_path.glob(pattern):
                files.append({
                    "name": item.name,
                    "path": str(item),
                    "is_dir": item.is_dir(),
                    "size": item.stat().st_size if item.is_file() else 0,
                    "modified": item.stat().st_mtime,
                })

            return ToolResult.success_result(files, count=len(files))
        except Exception as e:
            return ToolResult.error_result(f"Failed to list files: {e}")


class PythonExecTool(Tool):
    """Execute Python code in sandbox"""

    def __init__(self):
        super().__init__()
        self.name = "python_exec"
        self.description = "Execute Python code in isolated sandbox"

    async def execute(self, code: str, timeout: int = 30, _context: Any = None) -> ToolResult:
        try:
            sandbox = get_sandbox()
            result = await sandbox.execute("python", code, timeout=timeout)
            return ToolResult.success_result(result.output, error=result.error, exit_code=result.exit_code)
        except Exception as e:
            return ToolResult.error_result(f"Python execution failed: {e}")


class ShellExecTool(Tool):
    """Execute shell command in sandbox"""

    def __init__(self):
        super().__init__()
        self.name = "shell_exec"
        self.description = "Execute shell command in isolated sandbox"

    async def execute(self, command: str, timeout: int = 30, workdir: str = "/workspace", _context: Any = None) -> ToolResult:
        try:
            sandbox = get_sandbox()
            result = await sandbox.execute("shell", command, timeout=timeout, workdir=workdir)
            return ToolResult.success_result(result.output, error=result.error, exit_code=result.exit_code)
        except Exception as e:
            return ToolResult.error_result(f"Shell execution failed: {e}")


class WebSearchTool(Tool):
    """Search the web (placeholder - integrate with actual search API)"""

    def __init__(self):
        super().__init__()
        self.name = "web_search"
        self.description = "Search the web for information"

    async def execute(self, query: str, max_results: int = 10, _context: Any = None) -> ToolResult:
        # Placeholder - would integrate with actual search API
        return ToolResult.success_result(
            f"Web search for: {query} (not implemented - needs search API integration)",
            query=query,
            results=[]
        )


class HttpRequestTool(Tool):
    """Make HTTP requests"""

    def __init__(self):
        super().__init__()
        self.name = "http_request"
        self.description = "Make HTTP request to a URL"

    async def execute(
        self,
        url: str,
        method: str = "GET",
        headers: dict = None,
        data: Any = None,
        timeout: int = 30,
        _context: Any = None
    ) -> ToolResult:
        try:
            import httpx
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.request(
                    method=method.upper(),
                    url=url,
                    headers=headers or {},
                    json=data if isinstance(data, dict) else None,
                    content=data if isinstance(data, str) else None,
                )
                return ToolResult.success_result({
                    "status_code": response.status_code,
                    "headers": dict(response.headers),
                    "content": response.text,
                })
        except Exception as e:
            return ToolResult.error_result(f"HTTP request failed: {e}")


class JsonParseTool(Tool):
    """Parse JSON string"""

    def __init__(self):
        super().__init__()
        self.name = "json_parse"
        self.description = "Parse JSON string to object"

    async def execute(self, json_string: str, _context: Any = None) -> ToolResult:
        try:
            parsed = json.loads(json_string)
            return ToolResult.success_result(parsed)
        except json.JSONDecodeError as e:
            return ToolResult.error_result(f"Invalid JSON: {e}")


class JsonStringifyTool(Tool):
    """Convert object to JSON string"""

    def __init__(self):
        super().__init__()
        self.name = "json_stringify"
        self.description = "Convert object to JSON string"

    async def execute(self, obj: Any, indent: int = 2, _context: Any = None) -> ToolResult:
        try:
            return ToolResult.success_result(json.dumps(obj, indent=indent, default=str))
        except Exception as e:
            return ToolResult.error_result(f"JSON stringify failed: {e}")


# Register all builtin tools
def register_builtin_tools():
    """Register all builtin tools"""
    registry = get_tool_registry()

    tools = [
        ReadFileTool(),
        WriteFileTool(),
        ListFilesTool(),
        PythonExecTool(),
        ShellExecTool(),
        WebSearchTool(),
        HttpRequestTool(),
        JsonParseTool(),
        JsonStringifyTool(),
    ]

    for tool in tools:
        registry.register(tool, category="builtin")