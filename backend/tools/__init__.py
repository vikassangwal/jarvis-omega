"""
JARVIS-OMEGA Tools Package
==========================
Tool system for agent capabilities.
"""

from backend.tools.base import Tool, ToolResult, ToolRegistry
from backend.tools.builtin import register_builtin_tools
from backend.tools.registry import get_tool_registry, register_tool
from backend.tools.github import register_github_tools
from backend.tools.code_embedder import register_code_memory_tools
from backend.tools.ast_analyzer import register_ast_tools
from backend.tools.dependency_graph import register_dependency_graph_tools

__all__ = [
    "Tool",
    "ToolResult",
    "ToolRegistry",
    "register_builtin_tools",
    "get_tool_registry",
    "register_tool",
    "register_github_tools",
    "register_code_memory_tools",
    "register_ast_tools",
    "register_dependency_graph_tools",
]