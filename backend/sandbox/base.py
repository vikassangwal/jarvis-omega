"""
Sandbox Base Classes
====================
Abstract base for sandbox execution environments.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class SandboxType(str, Enum):
    """Supported sandbox types"""
    DOCKER = "docker"
    E2B = "e2b"
    FIRECRACKER = "firecracker"
    LOCAL = "local"  # Unsafe - for development only


@dataclass
class SandboxConfig:
    """Sandbox configuration"""
    type: SandboxType = SandboxType.DOCKER
    docker_image: str = "python:3.11-slim"
    timeout: int = 30
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    network_enabled: bool = False
    filesystem_readonly: bool = True
    workdir: str = "/workspace"
    environment: dict = field(default_factory=dict)


@dataclass
class SandboxResult:
    """Sandbox execution result"""
    output: str = ""
    error: str = ""
    exit_code: int = 0
    duration_ms: float = 0.0
    timed_out: bool = False
    metadata: dict = field(default_factory=dict)

    def is_success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


class SandboxClient(ABC):
    """Abstract sandbox client"""

    def __init__(self, config: SandboxConfig):
        self.config = config

    @abstractmethod
    async def execute(
        self,
        language: str,
        code: str,
        timeout: Optional[int] = None,
        workdir: Optional[str] = None,
    ) -> SandboxResult:
        """
        Execute code in sandbox.

        Args:
            language: Language/runtime (python, shell, node, etc.)
            code: Code to execute
            timeout: Override default timeout
            workdir: Working directory

        Returns:
            SandboxResult with output/error/exit_code
        """
        pass

    @abstractmethod
    async def create_session(self, session_id: str) -> bool:
        """Create a persistent session"""
        pass

    @abstractmethod
    async def close_session(self, session_id: str) -> bool:
        """Close a session"""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check if sandbox is healthy"""
        pass

    def _build_docker_command(
        self,
        language: str,
        code: str,
        workdir: str,
        timeout: int,
    ) -> list[str]:
        """Build docker run command"""
        cmd = [
            "docker", "run", "--rm",
            "--memory", self.config.memory_limit,
            "--cpus", str(self.config.cpu_limit),
            "--workdir", workdir,
        ]

        if not self.config.network_enabled:
            cmd.append("--network=none")

        if self.config.filesystem_readonly:
            cmd.append("--read-only")
            # Need tmpfs for /tmp and workdir
            cmd.extend(["--tmpfs", "/tmp:rw,noexec,nosuid", "--tmpfs", f"{workdir}:rw,noexec,nosuid"])

        # Environment variables
        for key, value in self.config.environment.items():
            cmd.extend(["-e", f"{key}={value}"])

        # Image and command
        cmd.append(self.config.docker_image)

        # Language-specific command
        if language == "python":
            cmd.extend(["python3", "-c", code])
        elif language == "shell":
            cmd.extend(["bash", "-c", code])
        elif language == "node":
            cmd.extend(["node", "-e", code])
        else:
            cmd.extend(["sh", "-c", code])

        return cmd