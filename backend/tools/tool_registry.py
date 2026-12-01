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


class ToolValidationError(ValueError):
    """Raised when tool parameter validation fails."""
    pass


def validate_parameter(value: Any, param: "ToolParameter") -> tuple[bool, str | None]:
    """Validate a single parameter value against its schema."""
    if value is None:
        if param.required:
            return False, f"Parameter '{param.name}' is required"
        return True, None

    expected = param.type.lower()
    if expected in ("integer", "number") and isinstance(value, bool):
        return False, f"Parameter '{param.name}' expected type '{param.type}', got 'bool'"

    type_map = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "array": list,
        "object": dict,
    }
    expected_type = type_map.get(expected)
    if expected_type and not isinstance(value, expected_type):
        return False, (
            f"Parameter '{param.name}' expected type '{param.type}', "
            f"got '{type(value).__name__}'"
        )

    if param.enum is not None and value not in param.enum:
        return False, (
            f"Parameter '{param.name}' value '{value}' not in allowed values: {param.enum}"
        )

    return True, None


def validate_tool_params(
    params: dict[str, Any],
    metadata: "ToolMetadata",
) -> tuple[dict[str, Any], list[str]]:
    """Validate and sanitize tool parameters against ToolMetadata."""
    typed_params = [p for p in metadata.parameters if isinstance(p, ToolParameter)]
    if not typed_params:
        return dict(params), []

    errors: list[str] = []
    validated: dict[str, Any] = {}

    for param in typed_params:
        if param.name in params:
            value = params[param.name]
            is_valid, error = validate_parameter(value, param)
            if not is_valid and error:
                errors.append(error)
            else:
                validated[param.name] = value
        else:
            if param.required:
                errors.append(f"Missing required parameter: '{param.name}'")
            elif param.default is not None:
                validated[param.name] = param.default

    known_params = {p.name for p in typed_params}
    for extra in set(params.keys()) - known_params:
        errors.append(f"Unexpected parameter: '{extra}'")

    return validated, errors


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
        validate: bool = True,
    ) -> Any:
        entry = self._tools.get(name)
        if not entry:
            raise KeyError(f"Tool '{name}' is not registered")

        payload = dict(params or {})
        if validate:
            validated_payload, errors = validate_tool_params(payload, entry.metadata)
            if errors:
                raise ToolValidationError(
                    f"Tool '{name}' parameter validation failed: {'; '.join(errors)}"
                )
            payload = validated_payload
        else:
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
    "ToolValidationError",
    "validate_parameter",
    "validate_tool_params",
    "get_tool_registry",
]
