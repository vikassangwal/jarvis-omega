"""
Sandbox Models
==============
Data models for sandbox execution.
"""

from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from enum import Enum


class Language(str, Enum):
    """Supported languages"""
    PYTHON = "python"
    SHELL = "shell"
    NODE = "node"
    GO = "go"
    RUST = "rust"
    JAVA = "java"
    CSHARP = "csharp"


@dataclass
class SandboxConfig:
    """Sandbox configuration"""
    type: str = "docker"
    docker_image: str = "python:3.11-slim"
    timeout: int = 30
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    network_enabled: bool = False
    filesystem_readonly: bool = True
    workdir: str = "/workspace"
    environment: Dict[str, str] = field(default_factory=dict)


@dataclass
class SandboxResult:
    """Sandbox execution result"""
    output: str = ""
    error: str = ""
    exit_code: int = 0
    duration_ms: float = 0.0
    timed_out: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def is_success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


@dataclass
class SandboxSession:
    """Sandbox session"""
    id: str
    created_at: float
    last_used: float
    workdir: str
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionRequest:
    """Execution request"""
    language: Language
    code: str
    timeout: Optional[int] = None
    workdir: Optional[str] = None
    environment: Dict[str, str] = field(default_factory=dict)
    files: Dict[str, str] = field(default_factory=dict)  # Pre-create files


@dataclass
class ExecutionResponse:
    """Execution response"""
    result: SandboxResult
    session_id: Optional[str] = None
    files_created: List[str] = field(default_factory=list)