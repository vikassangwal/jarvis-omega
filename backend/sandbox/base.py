"""
JARVIS OMEGA - Base Sandbox Interface
Abstract base class for sandbox execution
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional, AsyncIterator
from enum import Enum


class SandboxProvider(str, Enum):
    """Supported sandbox providers"""
    DOCKER = "docker"
    E2B = "e2b"
    FIRECRACKER = "firecracker"
    LOCAL = "local"  # For development only


class Language(str, Enum):
    """Supported languages"""
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    BASH = "bash"
    SHELL = "shell"


@dataclass
class ResourceLimits:
    """Resource limits for sandbox execution"""
    cpu_quota: int = 50000  # CPU quota (microseconds per period)
    cpu_period: int = 100000  # CPU period (microseconds)
    memory_limit: str = "512m"  # Memory limit (e.g., "512m", "1g")
    memory_swap_limit: str = "1g"  # Memory + swap limit
    pids_limit: int = 100  # Max processes
    timeout: int = 30  # Execution timeout in seconds
    disk_limit: str = "1g"  # Disk limit for container
    network_enabled: bool = False  # Network access


@dataclass
class SandboxConfig:
    """Sandbox configuration"""
    provider: SandboxProvider = SandboxProvider.DOCKER
    image: str = "python:3.11-slim"
    working_dir: str = "/workspace"
    resource_limits: ResourceLimits = field(default_factory=ResourceLimits)
    environment: dict = field(default_factory=dict)
    volumes: dict = field(default_factory=dict)  # host_path: container_path
    entrypoint: Optional[str] = None
    user: str = "sandbox"
    readonly_rootfs: bool = True
    tmpfs: dict = field(default_factory=dict)  # path: size
    security_opt: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)  # Linux capabilities to add
    capabilities_drop: list[str] = field(default_factory=lambda: ["ALL"])  # Capabilities to drop


@dataclass
class ExecutionResult:
    """Result of code execution"""
    success: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    execution_time: float = 0.0
    memory_used: int = 0  # bytes
    cpu_used: float = 0.0  # CPU seconds
    error: Optional[str] = None
    artifacts: list[str] = field(default_factory=list)  # Generated files
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "exit_code": self.exit_code,
            "execution_time": self.execution_time,
            "memory_used": self.memory_used,
            "cpu_used": self.cpu_used,
            "error": self.error,
            "artifacts": self.artifacts,
            "metadata": self.metadata,
        }


class SandboxClient(ABC):
    """Abstract base class for sandbox clients"""

    def __init__(self, config: SandboxConfig):
        self.config = config

    @abstractmethod
    async def execute(
        self,
        code: str,
        language: Language = Language.PYTHON,
        files: Optional[dict[str, str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> ExecutionResult:
        """
        Execute code in sandbox.

        Args:
            code: Code to execute
            language: Programming language
            files: Additional files to write before execution (path -> content)
            config: Optional config override

        Returns:
            ExecutionResult with stdout, stderr, exit_code, etc.
        """
        pass

    @abstractmethod
    async def execute_file(
        self,
        file_path: str,
        language: Language = Language.PYTHON,
        args: Optional[list[str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> ExecutionResult:
        """Execute a file in sandbox"""
        pass

    @abstractmethod
    async def create_session(self, config: Optional[SandboxConfig] = None) -> str:
        """Create a persistent session, return session ID"""
        pass

    @abstractmethod
    async def execute_in_session(
        self,
        session_id: str,
        code: str,
        language: Language = Language.PYTHON,
    ) -> ExecutionResult:
        """Execute code in existing session"""
        pass

    @abstractmethod
    async def close_session(self, session_id: str) -> bool:
        """Close a session"""
        pass

    @abstractmethod
    async def list_sessions(self) -> list[str]:
        """List active sessions"""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check if sandbox is available"""
        pass

    @abstractmethod
    async def pull_image(self, image: str) -> bool:
        """Pull sandbox image"""
        pass

    def _get_language_config(self, language: Language) -> dict:
        """Get execution config for language"""
        configs = {
            Language.PYTHON: {
                "command": ["python3", "-c"],
                "file_extension": ".py",
                "filename": "main.py",
            },
            Language.JAVASCRIPT: {
                "command": ["node", "-e"],
                "file_extension": ".js",
                "filename": "main.js",
            },
            Language.TYPESCRIPT: {
                "command": ["npx", "ts-node", "-e"],
                "file_extension": ".ts",
                "filename": "main.ts",
            },
            Language.BASH: {
                "command": ["bash", "-c"],
                "file_extension": ".sh",
                "filename": "main.sh",
            },
            Language.SHELL: {
                "command": ["sh", "-c"],
                "file_extension": ".sh",
                "filename": "main.sh",
            },
        }
        return configs.get(language, configs[Language.PYTHON])