"""
JARVIS OMEGA - Tool Registry
==============================
Centralized tool registration, schema metadata, validation, and execution.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.tools.registry")


@dataclass
class ToolParameter:
    """Metadata describing a single tool parameter."""
    name: str
    type: str = "string"
    description: str = ""
    required: bool = False
    default: Any = None
    enum: list[Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "type": self.type,
            "description": self.description,
            "required": self.required,
        }
        if self.default is not None:
            data["default"] = self.default
        if self.enum is not None:
            data["enum"] = self.enum
        return data


@dataclass
class ToolMetadata:
    """Metadata describing a registered tool."""
    name: str
    description: str = ""
    category: str = "general"
    parameters: list[ToolParameter] = field(default_factory=list)
    returns: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    sandboxed: bool = False
    requires_approval: bool = False
    tags: list[str] = field(default_factory=list)
    version: str = "1.0.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "parameters": [
                p.to_dict() if isinstance(p, ToolParameter) else p
                for p in self.parameters
            ],
            "returns": self.returns,
            "sandboxed": self.sandboxed,
            "requires_approval": self.requires_approval,
            "tags": self.tags,
            "version": self.version,
        }


@dataclass
class RegisteredTool:
    """Internal record of a registered tool handler and metadata."""
    name: str
    func: Callable[..., Any]
    metadata: ToolMetadata
    call_count: int = 0
    error_count: int = 0
    total_time: float = 0.0


class ToolRegistry:
    """Registry for registering, discovering, and executing tools."""

    def __init__(self):
        self._tools: dict[str, RegisteredTool] = {}

    def register(
        self,
        name: str,
        func: Callable[..., Any],
        metadata: ToolMetadata | None = None,
    ) -> None:
        meta = metadata or ToolMetadata(name=name, description=getattr(func, "__doc__", "") or "")
        self._tools[name] = RegisteredTool(name=name, func=func, metadata=meta)
        logger.debug(f"Registered tool: {name} ({meta.category})")

    def unregister(self, name: str) -> bool:
        return self._tools.pop(name, None) is not None

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    def get_tool(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    async def list_tools(self, category: str | None = None) -> list[dict[str, Any]]:
        tools = []
        for entry in self._tools.values():
            if category and entry.metadata.category != category:
                continue
            info = entry.metadata.to_dict()
            info["stats"] = {
                "call_count": entry.call_count,
                "error_count": entry.error_count,
            }
            tools.append(info)
        return tools

    def list_tool_names(self, category: str | None = None) -> list[str]:
        return [
            name for name, entry in self._tools.items()
            if not category or entry.metadata.category == category
        ]

    async def execute(
        self,
        name: str,
        params: dict[str, Any] | None = None,
        requestor: str | None = None,
    ) -> Any:
        entry = self._tools.get(name)
        if not entry:
            raise KeyError(f"Tool '{name}' is not registered")

        payload = dict(params or {})
        # Apply parameter defaults and check required parameters
        for param in entry.metadata.parameters:
            if isinstance(param, ToolParameter):
                if param.name not in payload:
                    if param.default is not None:
                        payload[param.name] = param.default
                    elif param.required:
                        raise ValueError(f"Tool '{name}' missing required parameter '{param.name}'")

        start = time.time()
        entry.call_count += 1
        try:
            sig = inspect.signature(entry.func)
            if "requestor" in sig.parameters:
                result = entry.func(payload, requestor=requestor)
            else:
                result = entry.func(payload)

            if inspect.isawaitable(result):
                result = await result

            entry.total_time += time.time() - start
            return result
        except Exception:
            entry.error_count += 1
            entry.total_time += time.time() - start
            raise


_global_registry: Optional[ToolRegistry] = None


def get_tool_registry(register_builtin: bool = True) -> ToolRegistry:
    """Get or initialize the global ToolRegistry singleton."""
    global _global_registry
    if _global_registry is None:
        _global_registry = ToolRegistry()
        if register_builtin:
            try:
                from tools.builtin import register_all_builtin_tools
                register_all_builtin_tools(_global_registry)
            except Exception as e:
                logger.warning(f"Failed registering some built-in tools: {e}")
    return _global_registry


__all__ = [
    "ToolParameter",
    "ToolMetadata",
    "RegisteredTool",
    "ToolRegistry",
    "get_tool_registry",
]
