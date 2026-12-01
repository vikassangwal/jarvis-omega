"""
JARVIS OMEGA - Docker Sandbox Client
Secure code execution using Docker containers
"""

import asyncio
import base64
try:
    import docker
    HAS_DOCKER = True
except ImportError:
    docker = None  # type: ignore
    HAS_DOCKER = False
import os
import tempfile
import uuid
import json
import time
from typing import Optional, Any, AsyncIterator
from pathlib import Path

from .base import (
    SandboxClient,
    SandboxConfig,
    ExecutionResult,
    SandboxProvider,
    Language,
    ResourceLimits,
)
from .security import SecurityPolicy, NetworkPolicy, FilesystemPolicy


class DockerSandboxClient(SandboxClient):
    """Docker-based sandbox execution client"""

    def __init__(self, config: SandboxConfig):
        super().__init__(config)
        self._client: Optional[Any] = None
        self._sessions: dict[str, Any] = {}
        self._security_policy = SecurityPolicy()
        self._network_policy = NetworkPolicy()
        self._filesystem_policy = FilesystemPolicy()

    async def _get_client(self) -> Any:
        """Get or create Docker client"""
        if not HAS_DOCKER or docker is None:
            raise RuntimeError("docker package is not installed")
        if self._client is None:
            # Run in thread pool since docker-py is synchronous
            loop = asyncio.get_event_loop()
            self._client = await loop.run_in_executor(None, docker.from_env)
        return self._client

    async def _ensure_image(self, image: str) -> bool:
        """Ensure image is available locally"""
        client = await self._get_client()
        try:
            # Check if image exists locally
            await asyncio.get_event_loop().run_in_executor(
                None, client.images.get, image
            )
            return True
        except docker.errors.ImageNotFound:
            # Pull image
            try:
                await asyncio.get_event_loop().run_in_executor(
                    None, client.images.pull, image
                )
                return True
            except Exception:
                return False
        except Exception:
            return False

    def _build_container_config(
        self,
        code: str,
        language: Language,
        files: Optional[dict[str, str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> dict:
        """Build Docker container configuration"""
        cfg = config or self.config
        lang_config = self._get_language_config(language)

        # Create temporary directory with code and files
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir_path = Path(tmpdir)

            # Write main code file
            main_file = tmpdir_path / lang_config["filename"]
            main_file.write_text(code)

            # Write additional files safely within tmpdir_path
            if files:
                base_dir = tmpdir_path.resolve()
                for filepath, content in files.items():
                    file_path = (base_dir / filepath.lstrip("/\\")).resolve()
                    try:
                        file_path.relative_to(base_dir)
                    except ValueError:
                        raise ValueError(f"Unsafe file path outside sandbox: {filepath}")
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    file_path.write_text(content)

            # Build volumes dict
            volumes = {
                str(tmpdir_path): {
                    "bind": cfg.working_dir,
                    "mode": "ro" if cfg.readonly_rootfs else "rw",
                }
            }

            # Add user volumes
            for host_path, container_path in cfg.volumes.items():
                volumes[host_path] = {"bind": container_path, "mode": "rw"}

            # Resource limits
            limits = cfg.resource_limits
            host_config = {
                "cpu_quota": limits.cpu_quota,
                "cpu_period": limits.cpu_period,
                "mem_limit": limits.memory_limit,
                "memswap_limit": limits.memory_swap_limit,
                "pids_limit": limits.pids_limit,
                "network_mode": "none" if not limits.network_enabled else "bridge",
                "read_only": cfg.readonly_rootfs,
                "tmpfs": cfg.tmpfs or {"/tmp": "size=100m"},
                "security_opt": cfg.security_opt or ["no-new-privileges"],
                "cap_drop": cfg.capabilities_drop,
                "cap_add": cfg.capabilities,
                "user": cfg.user,
                "working_dir": cfg.working_dir,
            }

            # Entry command
            if language in (Language.PYTHON, Language.JAVASCRIPT, Language.TYPESCRIPT):
                command = lang_config["command"] + [code]
            else:
                command = lang_config["command"] + [code]

            return {
                "image": cfg.image,
                "command": command,
                "volumes": volumes,
                "host_config": host_config,
                "environment": cfg.environment,
                "working_dir": cfg.working_dir,
                "entrypoint": cfg.entrypoint,
                "detach": True,
                "remove": False,  # We'll remove manually after getting logs
            }

    async def execute(
        self,
        code: str,
        language: Language = Language.PYTHON,
        files: Optional[dict[str, str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> ExecutionResult:
        """Execute code in a new container"""
        cfg = config or self.config
        start_time = time.time()

        # Ensure image exists
        if not await self._ensure_image(cfg.image):
            return ExecutionResult(
                success=False,
                error=f"Image '{cfg.image}' not available and could not be pulled",
                exit_code=-1,
            )

        client = await self._get_client()

        # Create temporary directory for this execution
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir_path = Path(tmpdir)
            lang_config = self._get_language_config(language)

            # Write main code file
            main_file = tmpdir_path / lang_config["filename"]
            main_file.write_text(code)

            # Write additional files safely within tmpdir_path
            if files:
                base_dir = tmpdir_path.resolve()
                for filepath, content in files.items():
                    file_path = (base_dir / filepath.lstrip("/\\")).resolve()
                    try:
                        file_path.relative_to(base_dir)
                    except ValueError:
                        raise ValueError(f"Unsafe file path outside sandbox: {filepath}")
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    file_path.write_text(content)

            # Build volumes
            volumes = {
                str(tmpdir_path): {
                    "bind": cfg.working_dir,
                    "mode": "ro" if cfg.readonly_rootfs else "rw",
                }
            }

            for host_path, container_path in cfg.volumes.items():
                volumes[host_path] = {"bind": container_path, "mode": "rw"}

            # Resource limits
            limits = cfg.resource_limits
            host_config = client.api.create_host_config(
                cpu_quota=limits.cpu_quota,
                cpu_period=limits.cpu_period,
                mem_limit=limits.memory_limit,
                memswap_limit=limits.memory_swap_limit,
                pids_limit=limits.pids_limit,
                network_mode="none" if not limits.network_enabled else "bridge",
                read_only=cfg.readonly_rootfs,
                tmpfs=cfg.tmpfs or {"/tmp": "size=100m"},
                security_opt=cfg.security_opt or ["no-new-privileges"],
                cap_drop=cfg.capabilities_drop,
                cap_add=cfg.capabilities,
                user=cfg.user,
                working_dir=cfg.working_dir,
            )

            # Create and start container
            try:
                container = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: client.containers.create(
                        image=cfg.image,
                        command=lang_config["command"] + [code],
                        volumes=volumes,
                        host_config=host_config,
                        environment=cfg.environment,
                        working_dir=cfg.working_dir,
                        entrypoint=cfg.entrypoint,
                        detach=True,
                    ),
                )

                # Start container
                await asyncio.get_event_loop().run_in_executor(None, container.start)

                # Wait for completion with timeout
                try:
                    exit_code = await asyncio.wait_for(
                        asyncio.get_event_loop().run_in_executor(None, container.wait),
                        timeout=limits.timeout,
                    )
                    exit_code = exit_code.get("StatusCode", -1)
                except asyncio.TimeoutError:
                    await asyncio.get_event_loop().run_in_executor(None, container.kill)
                    await asyncio.get_event_loop().run_in_executor(None, container.remove, True)
                    return ExecutionResult(
                        success=False,
                        error=f"Execution timed out after {limits.timeout}s",
                        exit_code=-1,
                        execution_time=time.time() - start_time,
                    )

                # Get logs
                stdout_bytes = await asyncio.get_event_loop().run_in_executor(
                    None, container.logs, True, False, False
                )
                stderr_bytes = await asyncio.get_event_loop().run_in_executor(
                    None, container.logs, False, True, False
                )

                stdout = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
                stderr = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""

                # Get stats for resource usage
                try:
                    stats = await asyncio.get_event_loop().run_in_executor(
                        None, lambda: container.stats(stream=False)
                    )
                    memory_used = stats.get("memory_stats", {}).get("usage", 0)
                    cpu_used = self._calculate_cpu_percent(stats)
                except Exception:
                    memory_used = 0
                    cpu_used = 0.0

                # Collect artifacts (files created in working dir before container cleanup)
                artifacts = [p.name for p in tmpdir_path.iterdir()]

                # Cleanup
                await asyncio.get_event_loop().run_in_executor(None, container.remove, True)

                execution_time = time.time() - start_time

                return ExecutionResult(
                    success=exit_code == 0,
                    stdout=stdout,
                    stderr=stderr,
                    exit_code=exit_code,
                    execution_time=execution_time,
                    memory_used=memory_used,
                    cpu_used=cpu_used,
                    artifacts=artifacts,
                )

            except docker.errors.DockerException as e:
                return ExecutionResult(
                    success=False,
                    error=f"Docker error: {str(e)}",
                    exit_code=-1,
                    execution_time=time.time() - start_time,
                )
            except Exception as e:
                return ExecutionResult(
                    success=False,
                    error=f"Execution error: {str(e)}",
                    exit_code=-1,
                    execution_time=time.time() - start_time,
                )

    def _calculate_cpu_percent(self, stats: dict) -> float:
        """Calculate CPU percentage from Docker stats"""
        try:
            cpu_stats = stats.get("cpu_stats", {})
            precpu_stats = stats.get("precpu_stats", {})

            cpu_delta = cpu_stats.get("cpu_usage", {}).get("total_usage", 0) - \
                       precpu_stats.get("cpu_usage", {}).get("total_usage", 0)
            system_delta = cpu_stats.get("system_cpu_usage", 0) - \
                          precpu_stats.get("system_cpu_usage", 0)

            if system_delta > 0 and cpu_delta > 0:
                num_cpus = len(cpu_stats.get("cpu_usage", {}).get("percpu_usage", [1]))
                return (cpu_delta / system_delta) * num_cpus * 100.0
        except Exception:
            pass
        return 0.0

    async def execute_file(
        self,
        file_path: str,
        language: Language = Language.PYTHON,
        args: Optional[list[str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> ExecutionResult:
        """Execute a file in sandbox"""
        path = Path(file_path)
        if not path.exists():
            return ExecutionResult(
                success=False,
                error=f"File not found: {file_path}",
                exit_code=-1,
            )

        code = path.read_text()
        return await self.execute(code, language, config=config)

    async def create_session(self, config: Optional[SandboxConfig] = None) -> str:
        """Create a persistent session (container)"""
        cfg = config or self.config
        session_id = str(uuid.uuid4())[:12]

        client = await self._get_client()

        if not await self._ensure_image(cfg.image):
            raise RuntimeError(f"Image '{cfg.image}' not available")

        # Create persistent container
        limits = cfg.resource_limits
        host_config = client.api.create_host_config(
            cpu_quota=limits.cpu_quota,
            cpu_period=limits.cpu_period,
            mem_limit=limits.memory_limit,
            memswap_limit=limits.memory_swap_limit,
            pids_limit=limits.pids_limit,
            network_mode="none" if not limits.network_enabled else "bridge",
            read_only=cfg.readonly_rootfs,
            tmpfs=cfg.tmpfs or {"/tmp": "size=100m"},
            security_opt=cfg.security_opt or ["no-new-privileges"],
            cap_drop=cfg.capabilities_drop,
            cap_add=cfg.capabilities,
            user=cfg.user,
            working_dir=cfg.working_dir,
        )

        container = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: client.containers.create(
                image=cfg.image,
                command=["sleep", "infinity"],  # Keep alive
                volumes={},
                host_config=host_config,
                environment=cfg.environment,
                working_dir=cfg.working_dir,
                entrypoint=cfg.entrypoint,
                detach=True,
            ),
        )

        await asyncio.get_event_loop().run_in_executor(None, container.start)
        self._sessions[session_id] = container

        return session_id

    async def execute_in_session(
        self,
        session_id: str,
        code: str,
        language: Language = Language.PYTHON,
    ) -> ExecutionResult:
        """Execute code in existing session"""
        container = self._sessions.get(session_id)
        if not container:
            return ExecutionResult(
                success=False,
                error=f"Session not found: {session_id}",
                exit_code=-1,
            )

        start_time = time.time()
        lang_config = self._get_language_config(language)

        try:
            # Write code safely via base64 to prevent heredoc injection
            filename = f"/tmp/exec_{uuid.uuid4().hex[:8]}{lang_config['file_extension']}"
            encoded = base64.b64encode(code.encode("utf-8")).decode("ascii")
            write_cmd = ["sh", "-c", f"printf '%s' '{encoded}' | base64 -d > {filename}"]
            exec_result = await asyncio.get_event_loop().run_in_executor(
                None, lambda: container.exec_run(write_cmd, workdir="/tmp")
            )

            if exec_result.exit_code != 0:
                return ExecutionResult(
                    success=False,
                    error=f"Failed to write code: {exec_result.output.decode()}",
                    exit_code=-1,
                    execution_time=time.time() - start_time,
                )

            # Execute the file
            exec_cmd = lang_config["command"] + [filename]
            exec_result = await asyncio.wait_for(
                asyncio.get_event_loop().run_in_executor(
                    None, lambda: container.exec_run(exec_cmd, workdir="/tmp")
                ),
                timeout=30,
            )

            stdout = exec_result.output.decode("utf-8", errors="replace") if exec_result.output else ""

            return ExecutionResult(
                success=exec_result.exit_code == 0,
                stdout=stdout,
                stderr="",
                exit_code=exec_result.exit_code,
                execution_time=time.time() - start_time,
            )

        except Exception as e:
            return ExecutionResult(
                success=False,
                error=f"Session execution error: {str(e)}",
                exit_code=-1,
                execution_time=time.time() - start_time,
            )

    async def close_session(self, session_id: str) -> bool:
        """Close a session"""
        container = self._sessions.pop(session_id, None)
        if container:
            try:
                await asyncio.get_event_loop().run_in_executor(None, container.kill)
                await asyncio.get_event_loop().run_in_executor(None, container.remove, True)
                return True
            except Exception:
                return False
        return False

    async def list_sessions(self) -> list[str]:
        """List active sessions"""
        return list(self._sessions.keys())

    async def health_check(self) -> bool:
        """Check if Docker is available"""
        try:
            client = await self._get_client()
            await asyncio.get_event_loop().run_in_executor(None, client.ping)
            return True
        except Exception:
            return False

    async def pull_image(self, image: str) -> bool:
        """Pull Docker image"""
        try:
            client = await self._get_client()
            await asyncio.get_event_loop().run_in_executor(None, client.images.pull, image)
            return True
        except Exception:
            return False

    async def close(self):
        """Close all sessions and client"""
        for session_id in list(self._sessions.keys()):
            await self.close_session(session_id)
        if self._client:
            await asyncio.get_event_loop().run_in_executor(None, self._client.close)
            self._client = None