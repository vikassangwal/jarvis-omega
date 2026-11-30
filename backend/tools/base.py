"""
Base Tool Classes
=================
Foundation for all tools in JARVIS-OMEGA.
"""

import inspect
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional, get_type_hints
from functools import wraps


@dataclass
class ToolResult:
    """Tool execution result"""
    success: bool
    output: Any = None
    error: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "output": self.output,
            "error": self.error,
            "metadata": self.metadata,
        }

    @classmethod
    def success_result(cls, output: Any, **metadata) -> "ToolResult":
        return cls(success=True, output=output, metadata=metadata)

    @classmethod
    def error_result(cls, error: str, **metadata) -> "ToolResult":
        return cls(success=False, error=error, metadata=metadata)


class Tool(ABC):
    """Base tool class"""

    def __init__(self):
        self.name = self.__class__.__name__.replace("Tool", "").lower()
        self.description = self.__doc__ or ""
        self._parameters = self._infer_parameters()

    @abstractmethod
    async def execute(self, **kwargs) -> ToolResult:
        """Execute the tool"""
        pass

    def _infer_parameters(self) -> dict:
        """Infer JSON schema from execute method signature"""
        sig = inspect.signature(self.execute)
        type_hints = get_type_hints(self.execute)

        properties = {}
        required = []

        for name, param in sig.parameters.items():
            if name in ("self", "cls", "_context"):
                continue

            param_type = type_hints.get(name, Any)
            properties[name] = self._type_to_json_schema(param_type)

            if param.default == inspect.Parameter.empty:
                required.append(name)

        return {
            "type": "object",
            "properties": properties,
            "required": required,
        }

    def _type_to_json_schema(self, typ: Any) -> dict:
        """Convert Python type to JSON schema"""
        if typ is str:
            return {"type": "string"}
        elif typ is int:
            return {"type": "integer"}
        elif typ is float:
            return {"type": "number"}
        elif typ is bool:
            return {"type": "boolean"}
        elif typ is list or typ is list[Any]:
            return {"type": "array", "items": {}}
        elif typ is dict or typ is dict[Any, Any]:
            return {"type": "object"}
        elif hasattr(typ, "__origin__"):
            # Handle generics like list[str], dict[str, int]
            origin = typ.__origin__
            if origin is list:
                return {"type": "array", "items": self._type_to_json_schema(typ.__args__[0])}
            elif origin is dict:
                return {"type": "object"}
        return {"type": "string"}  # Default

    def to_openai_format(self) -> dict:
        """Convert to OpenAI tool format"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self._parameters,
            }
        }

    def validate_args(self, args: dict) -> tuple[bool, Optional[str]]:
        """Validate arguments against schema"""
        # Check required fields
        for req in self._parameters.get("required", []):
            if req not in args:
                return False, f"Missing required argument: {req}"

        # Basic type checking
        for name, value in args.items():
            if name in self._parameters.get("properties", {}):
                prop = self._parameters["properties"][name]
                expected_type = prop.get("type")
                if not self._check_type(value, expected_type):
                    return False, f"Argument '{name}' has wrong type. Expected {expected_type}"

        return True, None

    def _check_type(self, value: Any, expected_type: str) -> bool:
        """Check if value matches expected type"""
        if expected_type == "string":
            return isinstance(value, str)
        elif expected_type == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        elif expected_type == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        elif expected_type == "boolean":
            return isinstance(value, bool)
        elif expected_type == "array":
            return isinstance(value, list)
        elif expected_type == "object":
            return isinstance(value, dict)
        return True


class ToolRegistry:
    """Registry for managing tools"""

    def __init__(self):
        self._tools: dict[str, Tool] = {}
        self._categories: dict[str, list[str]] = {}

    def register(self, tool: Tool, category: str = "general") -> None:
        """Register a tool"""
        self._tools[tool.name] = tool
        if category not in self._categories:
            self._categories[category] = []
        self._categories[category].append(tool.name)

    def unregister(self, name: str) -> bool:
        """Unregister a tool"""
        if name in self._tools:
            tool = self._tools.pop(name)
            for cat, tools in self._categories.items():
                if name in tools:
                    tools.remove(name)
            return True
        return False

    def get(self, name: str) -> Optional[Tool]:
        """Get tool by name"""
        return self._tools.get(name)

    def list_tools(self, category: Optional[str] = None) -> list[Tool]:
        """List all tools, optionally filtered by category"""
        if category:
            names = self._categories.get(category, [])
            return [self._tools[n] for n in names if n in self._tools]
        return list(self._tools.values())

    def get_categories(self) -> list[str]:
        """Get all categories"""
        return list(self._categories.keys())

    def get_openai_tools(self, tool_names: Optional[list[str]] = None) -> list[dict]:
        """Get OpenAI-format tool definitions"""
        if tool_names:
            return [self._tools[n].to_openai_format() for n in tool_names if n in self._tools]
        return [tool.to_openai_format() for tool in self._tools.values()]

    async def execute(self, name: str, **kwargs) -> ToolResult:
        """Execute a tool by name"""
        tool = self.get(name)
        if not tool:
            return ToolResult.error_result(f"Tool not found: {name}")

        # Validate arguments
        valid, error = tool.validate_args(kwargs)
        if not valid:
            return ToolResult.error_result(error)

        try:
            return await tool.execute(**kwargs)
        except Exception as e:
            return ToolResult.error_result(f"Tool execution failed: {e}")


# Global registry instance
_registry: Optional[ToolRegistry] = None


def get_tool_registry() -> ToolRegistry:
    """Get global tool registry"""
    global _registry
    if _registry is None:
        _registry = ToolRegistry()
    return _registry


def register_tool(tool: Tool, category: str = "general") -> None:
    """Register a tool globally"""
    get_tool_registry().register(tool, category)


# Decorator for simple tool creation
def tool(name: str, description: str = "", category: str = "general"):
    """Decorator to create a tool from a function"""
    def decorator(func):
        @wraps(func)
        class FunctionTool(Tool):
            def __init__(self):
                super().__init__()
                self.name = name
                self.description = description or func.__doc__ or ""

            async def execute(self, **kwargs) -> ToolResult:
                try:
                    result = await func(**kwargs)
                    return ToolResult.success_result(result)
                except Exception as e:
                    return ToolResult.error_result(str(e))

        tool_instance = FunctionTool()
        register_tool(tool_instance, category)
        return tool_instance

    return decorator