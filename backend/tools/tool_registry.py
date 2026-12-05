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


class ApprovalRequiredError(PermissionError):
    """Raised when centralized permission governance requires user approval."""

    def __init__(self, message: str, approval_request: dict[str, Any] | None = None):
        super().__init__(message)
        self.approval_request = approval_request or {}


class _AwaitableList(list):
    """List subclass that supports both synchronous iteration and ``await``."""

    def __await__(self):
        async def _resolve() -> "_AwaitableList":
            return self

        return _resolve().__await__()


def _normalize_parameter(param: Any) -> "ToolParameter":
    """Convert a ToolParameter-like object or dict into this module's ToolParameter."""
    if isinstance(param, ToolParameter):
        return param
    if isinstance(param, dict):
        return ToolParameter(
            name=param.get("name", ""),
            type=param.get("type", "string"),
            description=param.get("description", ""),
            required=bool(param.get("required", False)),
            default=param.get("default"),
            enum=param.get("enum"),
        )
    return ToolParameter(
        name=getattr(param, "name", ""),
        type=getattr(param, "type", "string"),
        description=getattr(param, "description", ""),
        required=bool(getattr(param, "required", False)),
        default=getattr(param, "default", None),
        enum=getattr(param, "enum", None),
    )


def _schema_to_parameters(schema: dict[str, Any] | list[Any] | None) -> list["ToolParameter"]:
    """Convert a JSON Schema dict or parameter list into ToolParameter instances."""
    if not schema:
        return []
    if isinstance(schema, list):
        return [_normalize_parameter(p) for p in schema]
    if isinstance(schema, dict):
        properties = schema.get("properties")
        if isinstance(properties, dict):
            required_names = set(schema.get("required") or [])
            params: list[ToolParameter] = []
            for name, spec in properties.items():
                spec_dict = spec if isinstance(spec, dict) else {}
                params.append(
                    ToolParameter(
                        name=name,
                        type=str(spec_dict.get("type", "string")),
                        description=str(spec_dict.get("description", "")),
                        required=name in required_names,
                        default=spec_dict.get("default"),
                        enum=spec_dict.get("enum"),
                    )
                )
            return params
    return []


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
class Tool:
    """High-level tool wrapper supporting schema-based registration."""
    name: str
    description: str = ""
    parameters: dict[str, Any] | list[ToolParameter] = field(default_factory=dict)
    function: Callable[..., Any] | None = None
    category: str = "general"
    returns: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    sandboxed: bool = False
    requires_approval: bool = False
    tags: list[str] = field(default_factory=list)
    version: str = "1.0.0"

    def to_metadata(self) -> ToolMetadata:
        return ToolMetadata(
            name=self.name,
            description=self.description,
            category=self.category,
            parameters=_schema_to_parameters(self.parameters),
            returns=self.returns,
            sandboxed=self.sandboxed,
            requires_approval=self.requires_approval,
            tags=list(self.tags),
            version=self.version,
        )


@dataclass
class ToolResult:
    """Structured result returned by tool execution."""
    success: bool
    result: Any = None
    error: str | None = None
    execution_time: float = 0.0
    tool_name: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RegisteredTool:
    """Internal record of a registered tool handler and metadata."""
    name: str
    func: Callable[..., Any]
    metadata: ToolMetadata
    call_count: int = 0
    error_count: int = 0
    total_time: float = 0.0


def _normalize_metadata(metadata: Any, fallback_name: str) -> ToolMetadata:
    """Ensure metadata and its parameters belong to this module's dataclasses."""
    if isinstance(metadata, ToolMetadata):
        metadata.parameters = [_normalize_parameter(p) for p in metadata.parameters]
        return metadata
    return ToolMetadata(
        name=getattr(metadata, "name", fallback_name),
        description=getattr(metadata, "description", ""),
        category=getattr(metadata, "category", "general"),
        parameters=[_normalize_parameter(p) for p in getattr(metadata, "parameters", [])],
        returns=getattr(metadata, "returns", {"type": "object"}),
        sandboxed=bool(getattr(metadata, "sandboxed", False)),
        requires_approval=bool(getattr(metadata, "requires_approval", False)),
        tags=list(getattr(metadata, "tags", [])),
        version=getattr(metadata, "version", "1.0.0"),
    )


def _invoke_tool_callable(
    func: Callable[..., Any],
    payload: dict[str, Any],
    requestor: str | None = None,
) -> Any:
    """Invoke a tool function supporting both ``func(params)`` and ``func(**params)`` signatures."""
    sig = inspect.signature(func)
    params = sig.parameters
    extra_kwargs: dict[str, Any] = {}
    if "requestor" in params:
        extra_kwargs["requestor"] = requestor

    non_requestor = [p for name, p in params.items() if name != "requestor"]
    if not non_requestor:
        return func(**extra_kwargs)

    first = non_requestor[0]
    if len(non_requestor) == 1 and first.name in ("params", "payload", "parameters"):
        return func(payload, **extra_kwargs)

    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in non_requestor):
        return func(**payload, **extra_kwargs)

    accepted = {p.name for p in non_requestor}
    matched_kwargs = {k: v for k, v in payload.items() if k in accepted}
    if matched_kwargs or not payload:
        return func(**matched_kwargs, **extra_kwargs)

    return func(payload, **extra_kwargs)


class ToolRegistry:
    """Registry for registering, discovering, and executing tools."""

    def __init__(self, register_builtin: bool = True):
        self._tools: dict[str, RegisteredTool] = {}
        if register_builtin:
            self._register_builtins()

    def _register_builtins(self) -> None:
        """Register built-in tools if available."""
        try:
            from .builtin import register_all_builtin_tools

            register_all_builtin_tools(self)
        except Exception as e:
            logger.warning(f"Failed registering some built-in tools: {e}")

    def register(
        self,
        name_or_tool: str | Tool,
        func: Callable[..., Any] | None = None,
        metadata: ToolMetadata | None = None,
    ) -> None:
        """Register a tool by ``(name, func, metadata)`` or by ``Tool`` instance."""
        if isinstance(name_or_tool, Tool):
            if name_or_tool.function is None:
                raise ValueError(f"Tool '{name_or_tool.name}' must define a callable function")
            name = name_or_tool.name
            callable_func = name_or_tool.function
            meta = name_or_tool.to_metadata()
        else:
            if func is None:
                raise ValueError(f"Tool '{name_or_tool}' requires a callable function")
            name = name_or_tool
            callable_func = func
            if metadata is not None:
                meta = _normalize_metadata(metadata, name)
            else:
                meta = ToolMetadata(name=name, description=getattr(func, "__doc__", "") or "")

        self._tools[name] = RegisteredTool(name=name, func=callable_func, metadata=meta)
        logger.debug(f"Registered tool: {name} ({meta.category})")

    def unregister(self, name: str) -> bool:
        return self._tools.pop(name, None) is not None

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    def get_tool(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    def list_tools(self, category: str | None = None) -> _AwaitableList:
        """List registered tools (usable both synchronously and with ``await``)."""
        tools = _AwaitableList()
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

    def get_categories(self) -> list[str]:
        """Return sorted unique categories for all registered tools."""
        return sorted({entry.metadata.category for entry in self._tools.values()})

    def get_stats(self) -> dict[str, Any]:
        """Return aggregate execution statistics across registered tools."""
        total_calls = sum(entry.call_count for entry in self._tools.values())
        failed_calls = sum(entry.error_count for entry in self._tools.values())
        return {
            "tools_registered": len(self._tools),
            "total_calls": total_calls,
            "successful_calls": max(0, total_calls - failed_calls),
            "failed_calls": failed_calls,
            "categories": self.get_categories(),
            "tools": {
                name: {
                    "call_count": entry.call_count,
                    "error_count": entry.error_count,
                    "total_time": entry.total_time,
                }
                for name, entry in self._tools.items()
            },
        }

    async def execute_result(
        self,
        name: str,
        params: dict[str, Any] | None = None,
        requestor: str | None = None,
        validate: bool = True,
        approval_token: str | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> ToolResult:
        """Execute a tool and always return a structured ``ToolResult``."""
        return await self.execute(
            name=name,
            params=params,
            requestor=requestor,
            validate=validate,
            return_result=True,
            approval_token=approval_token,
            user_id=user_id,
            session_id=session_id,
        )

    async def execute(
        self,
        name: str,
        params: dict[str, Any] | None = None,
        requestor: str | None = None,
        validate: bool = True,
        return_result: bool = False,
        approval_token: str | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> Any:
        entry = self._tools.get(name)
        if not entry:
            msg = f"Tool '{name}' is not registered (not found)"
            if return_result:
                return ToolResult(success=False, error=msg, tool_name=name)
            raise KeyError(msg)

        payload = dict(params or {})
        try:
            if validate:
                validated_payload, errors = validate_tool_params(payload, entry.metadata)
                if errors:
                    raise ToolValidationError(
                        f"Tool '{name}' parameter validation failed: {'; '.join(errors)}"
                    )
                payload = validated_payload
            else:
                for param in entry.metadata.parameters:
                    if isinstance(param, ToolParameter) and param.name not in payload:
                        if param.default is not None:
                            payload[param.name] = param.default
                        elif param.required:
                            raise ValueError(
                                f"Tool '{name}' missing required parameter '{param.name}'"
                            )
        except Exception as exc:
            if return_result:
                return ToolResult(success=False, error=str(exc), tool_name=name)
            raise

        # Centralized authorization & risk enforcement (cannot be bypassed by tool params or AI caller)
        if entry.metadata.category != "test":
            from security.security_governance import (
                PermissionDecision,
                get_security_governance,
            )

            gov = get_security_governance()
            resolved_user = user_id or requestor or "dev_local"
            resolved_session = session_id or "default"
            assessment = gov.assess_action(
                action=name,
                params=payload,
                user_id=resolved_user,
                session_id=resolved_session,
                requires_approval_hint=bool(entry.metadata.requires_approval),
            )
            if not assessment.allowed and assessment.decision == PermissionDecision.DENY:
                gov.record_security_event(
                    event_type="permission_denied",
                    severity="medium",
                    message=f"Blocked tool '{name}': {assessment.reason}",
                    recommendation="Grant permission in Security & Privacy Center if this tool should run.",
                    category=assessment.category.value,
                    user_id=resolved_user,
                )
                if return_result:
                    return ToolResult(success=False, error=assessment.reason, tool_name=name)
                raise PermissionError(assessment.reason)

            must_approve = assessment.requires_approval or (
                entry.metadata.requires_approval
                and assessment.decision not in (PermissionDecision.ALLOW_SESSION, PermissionDecision.ALLOW_TIMED, PermissionDecision.ALLOW_SCOPED)
            )
            if must_approve:
                if approval_token:
                    ok, tok_msg = gov.verify_and_consume_approval_token(
                        approval_token,
                        action=name,
                        params=payload,
                        user_id=resolved_user,
                        session_id=resolved_session,
                    )
                    if not ok:
                        if return_result:
                            return ToolResult(success=False, error=tok_msg, tool_name=name)
                        raise PermissionError(tok_msg)
                else:
                    rec = gov.create_approval_request(
                        assessment,
                        action=name,
                        params=payload,
                        user_id=resolved_user,
                        session_id=resolved_session,
                    )
                    approval_payload = rec.to_public_dict()
                    msg = f"Approval required before executing '{name}': {assessment.reason}"
                    if return_result:
                        return ToolResult(
                            success=False,
                            error=msg,
                            tool_name=name,
                            metadata={"approval_required": True, "approval_request": approval_payload},
                        )
                    raise ApprovalRequiredError(msg, approval_request=approval_payload)

            gov.record_privacy_event(
                kind="background_task" if entry.metadata.category not in ("file", "web", "browser") else ("file" if entry.metadata.category == "file" else "network"),
                target=assessment.target_scope or name,
                action=name,
                user_id=resolved_user,
            )

        start = time.time()
        entry.call_count += 1
        try:
            result = _invoke_tool_callable(entry.func, payload, requestor=requestor)
            if inspect.isawaitable(result):
                result = await result

            elapsed = time.time() - start
            entry.total_time += elapsed
            if return_result:
                return ToolResult(
                    success=True,
                    result=result,
                    execution_time=elapsed,
                    tool_name=name,
                )
            return result
        except Exception as exc:
            elapsed = time.time() - start
            entry.error_count += 1
            entry.total_time += elapsed
            if return_result:
                return ToolResult(
                    success=False,
                    error=str(exc),
                    execution_time=elapsed,
                    tool_name=name,
                )
            raise


_global_registry: Optional[ToolRegistry] = None


def get_tool_registry(register_builtin: bool = True) -> ToolRegistry:
    """Get or initialize the global ToolRegistry singleton."""
    global _global_registry
    if _global_registry is None:
        _global_registry = ToolRegistry(register_builtin=register_builtin)
    return _global_registry


__all__ = [
    "ApprovalRequiredError",
    "Tool",
    "ToolResult",
    "ToolParameter",
    "ToolMetadata",
    "RegisteredTool",
    "ToolRegistry",
    "ToolValidationError",
    "validate_parameter",
    "validate_tool_params",
    "get_tool_registry",
]
