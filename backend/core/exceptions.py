"""
JARVIS OMEGA - Standardized Exception Hierarchy
===============================================
Domain-specific error taxonomy with machine-readable error codes,
structured metadata details, and retryability hints.
"""

from __future__ import annotations

from typing import Any, Optional


class JarvisError(Exception):
    """Base exception for all JARVIS OMEGA subsystems."""

    default_code = "JARVIS_ERROR"

    def __init__(
        self,
        message: str,
        error_code: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
        retryable: bool = False,
    ):
        self.message = message
        self.error_code = error_code or self.default_code
        self.details = dict(details) if details else {}
        self.retryable = bool(retryable)
        super().__init__(message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": self.message,
            "error_code": self.error_code,
            "details": self.details,
            "retryable": self.retryable,
        }


class AuthenticationError(JarvisError):
    default_code = "AUTH_ERROR"


class AuthorizationError(JarvisError):
    default_code = "FORBIDDEN"


class ValidationError(JarvisError):
    default_code = "VALIDATION_ERROR"


class ResourceError(JarvisError):
    default_code = "RESOURCE_ERROR"


class AgentError(JarvisError):
    default_code = "AGENT_ERROR"


class ToolExecutionError(JarvisError):
    default_code = "TOOL_EXECUTION_ERROR"


class MemoryError(JarvisError):
    default_code = "MEMORY_ERROR"


class ProviderError(JarvisError):
    default_code = "PROVIDER_ERROR"


__all__ = [
    "JarvisError",
    "AuthenticationError",
    "AuthorizationError",
    "ValidationError",
    "ResourceError",
    "AgentError",
    "ToolExecutionError",
    "MemoryError",
    "ProviderError",
]
