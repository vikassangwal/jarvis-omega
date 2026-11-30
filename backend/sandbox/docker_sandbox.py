"""
Docker Sandbox Client
=====================
Secure code execution using Docker containers.
"""

import asyncio
import time
import shlex
from typing import Optional
import docker
from docker.errors import DockerException, ContainerError, ImageNotFound

from backend.sandbox.base import SandboxClient, SandboxConfig, SandboxResult, SandboxType


class DockerSandboxClient(SandboxClient):
    """Docker-based sandbox execution"""

    def __init__(self, config: SandboxConfig):
        super().__init__(config)
        self._client: Optional[docker.DockerClient] = None
        self._sessions: dict[str, docker.models.containers.Container] = {}

    def _get_client(self) -> docker.DockerClient:
        """Get or create Docker client"""
        if self._client is None:
            self._client = docker.from_env()
        return self._client

    async def execute(
        self,
        language: str,
        code: str,
        timeout: Optional[int] = None,
        workdir: Optional[str] = None,
    ) -> SandboxResult:
        """Execute code in Docker container"""
        start_time = time.time()
        timeout = timeout or self.config.timeout
        workdir = workdir or self.config.workdir

        # Ensure image exists
        await self._ensure_image()

        client = self._get_client()

        # Build command
        if language == "python":
            cmd = ["python3", "-c", code]
        elif language == "shell":
            cmd = ["bash", "-c", code]
        elif language == "node":
            cmd = ["node", "-e", code]
        else:
            cmd = ["sh", "-c", code]

        # Container config
        container_config = {
            "image": self.config.docker_image,
            "command": cmd,
            "working_dir": workdir,
            "mem_limit": self.config.memory_limit,
            "cpu_quota": int(self.config.cpu_limit * 100000),
            "cpu_period": 100000,
            "network_disabled": not self.config.network_enabled,
            "read_only": self.config.filesystem_readonly,
            "tmpfs": {
                "/tmp": "rw,noexec,nosuid,size=100m",
                workdir: "rw,noexec,nosuid,size=100m",
            },
            "environment": self.config.environment,
            "detach": True,
            "remove": False,  # We'll remove manually after getting logs
        }

        container = None
        try:
            # Create and start container
            container = client.containers.create(**container_config)
            container.start()

            # Wait with timeout
            try:
                exit_code = await asyncio.wait_for(
                    asyncio.to_thread(container.wait),
                    timeout=timeout
                )
                exit_code = exit_code.get("StatusCode", -1)
            except asyncio.TimeoutError:
                # Kill container on timeout
                container.kill()
                duration = (time.time() - start_time) * 1000
                return SandboxResult(
                    output="",
                    error=f"Execution timed out after {timeout}s",
                    exit_code=-1,
                    duration_ms=duration,
                    timed_out=True,
                )

            # Get logs
            logs = container.logs(stdout=True, stderr=True).decode("utf-8", errors="replace")

            # Separate stdout/stderr (Docker mixes them)
            # For simplicity, return all as output
            duration = (time.time() - start_time) * 1000

            return SandboxResult(
                output=logs,
                error="" if exit_code == 0 else logs,
                exit_code=exit_code,
                duration_ms=duration,
            )

        except ImageNotFound:
            return SandboxResult(
                output="",
                error=f"Docker image not found: {self.config.docker_image}",
                exit_code=-1,
                duration_ms=(time.time() - start_time) * 1000,
            )
        except ContainerError as e:
            return SandboxResult(
                output="",
                error=f"Container error: {e}",
                exit_code=e.exit_status,
                duration_ms=(time.time() - start_time) * 1000,
            )
        except DockerException as e:
            return SandboxResult(
                output="",
                error=f"Docker error: {e}",
                exit_code=-1,
                duration_ms=(time.time() - start_time) * 1000,
            )
        except Exception as e:
            return SandboxResult(
                output="",
                error=f"Unexpected error: {e}",
                exit_code=-1,
                duration_ms=(time.time() - start_time) * 1000,
            )
        finally:
            # Cleanup container
            if container:
                try:
                    container.remove(force=True)
                except Exception:
                    pass

    async def _ensure_image(self):
        """Ensure Docker image is available"""
        client = self._get_client()
        try:
            client.images.get(self.config.docker_image)
        except ImageNotFound:
            # Pull image
            try:
                await asyncio.to_thread(
                    client.images.pull,
                    self.config.docker_image
                )
            except Exception as e:
                raise SandboxError(f"Failed to pull image: {e}")

    async def create_session(self, session_id: str) -> bool:
        """Create a persistent container session"""
        client = self._get_client()

        try:
            container = client.containers.run(
                image=self.config.docker_image,
                command=["sleep", "infinity"],
                working_dir=self.config.workdir,
                mem_limit=self.config.memory_limit,
                cpu_quota=int(self.config.cpu_limit * 100000),
                cpu_period=100000,
                network_disabled=not self.config.network_enabled,
                read_only=self.config.filesystem_readonly,
                tmpfs={
                    "/tmp": "rw,noexec,nosuid,size=100m",
                    self.config.workdir: "rw,noexec,nosuid,size=100m",
                },
                environment=self.config.environment,
                detach=True,
                remove=False,
            )
            self._sessions[session_id] = container
            return True
        except Exception as e:
            raise SandboxError(f"Failed to create session: {e}")

    async def execute_in_session(
        self,
        session_id: str,
        language: str,
        code: str,
        timeout: Optional[int] = None,
    ) -> SandboxResult:
        """Execute code in existing session"""
        container = self._sessions.get(session_id)
        if not container:
            return SandboxResult(
                output="",
                error=f"Session not found: {session_id}",
                exit_code=-1,
            )

        start_time = time.time()
        timeout = timeout or self.config.timeout

        # Build command
        if language == "python":
            cmd = ["python3", "-c", code]
        elif language == "shell":
            cmd = ["bash", "-c", code]
        else:
            cmd = ["sh", "-c", code]

        try:
            # Execute in container
            exec_result = container.exec_run(
                cmd=cmd,
                workdir=self.config.workdir,
                timeout=timeout,
                demux=True,  # Separate stdout/stderr
            )

            stdout = exec_result.output[0].decode("utf-8", errors="replace") if exec_result.output[0] else ""
            stderr = exec_result.output[1].decode("utf-8", errors="replace") if exec_result.output[1] else ""

            duration = (time.time() - start_time) * 1000

            return SandboxResult(
                output=stdout,
                error=stderr,
                exit_code=exec_result.exit_code,
                duration_ms=duration,
            )

        except Exception as e:
            return SandboxResult(
                output="",
                error=f"Execution failed: {e}",
                exit_code=-1,
                duration_ms=(time.time() - start_time) * 1000,
            )

    async def close_session(self, session_id: str) -> bool:
        """Close a session"""
        container = self._sessions.pop(session_id, None)
        if container:
            try:
                container.stop(timeout=5)
                container.remove(force=True)
                return True
            except Exception:
                return False
        return False

    async def health_check(self) -> bool:
        """Check Docker daemon health"""
        try:
            client = self._get_client()
            await asyncio.to_thread(client.ping)
            return True
        except Exception:
            return False

    async def close(self):
        """Close all sessions and client"""
        for session_id in list(self._sessions.keys()):
            await self.close_session(session_id)
        if self._client:
            self._client.close()
            self._client = None


class SandboxError(Exception):
    """Sandbox error"""
    pass