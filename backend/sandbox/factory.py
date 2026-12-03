"""
JARVIS OMEGA - Sandbox Factory
Creates and manages sandbox clients with capability probing and a restricted local fallback.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import logging
import os
import shutil
import sys
import tempfile
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

from .base import (
    ExecutionResult,
    Language,
    ResourceLimits,
    SandboxClient,
    SandboxConfig,
    SandboxProvider,
)
from .docker_sandbox import DockerSandboxClient, HAS_DOCKER

logger = logging.getLogger("jarvis.sandbox.factory")

# Environment variables safe to forward to restricted local subprocesses
_SAFE_ENV_KEYS = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "COMSPEC",
    "LANG",
    "LC_ALL",
    "HOME",
    "USERPROFILE",
)


class LocalRestrictedSandbox(SandboxClient):
    """
    Restricted subprocess sandbox fallback.
    Isolates execution inside a fresh temporary directory with sanitized environment,
    path-traversal guards, and strict execution timeouts.
    """

    def __init__(self, config: SandboxConfig):
        super().__init__(config)
        self._sessions: dict[str, dict[str, Any]] = {}

    def _build_command(self, language: Language, script_path: Path, args: list[str] | None = None) -> list[str]:
        """Resolve an executable command for the target language."""
        extra_args = list(args or [])
        if language == Language.PYTHON:
            return [sys.executable, str(script_path), *extra_args]
        if language == Language.JAVASCRIPT:
            node = shutil.which("node")
            if not node:
                raise RuntimeError("Node.js runtime ('node') is not installed")
            return [node, str(script_path), *extra_args]
        if language == Language.TYPESCRIPT:
            npx = shutil.which("npx")
            if not npx:
                raise RuntimeError("TypeScript runtime ('npx ts-node') is not installed")
            return [npx, "ts-node", str(script_path), *extra_args]
        if language == Language.BASH:
            bash = shutil.which("bash")
            if not bash:
                raise RuntimeError("Bash shell ('bash') is not installed")
            return [bash, str(script_path), *extra_args]
        if language == Language.SHELL:
            shell = shutil.which("sh") or shutil.which("bash")
            if shell:
                return [shell, str(script_path), *extra_args]
            if os.name == "nt":
                cmd = os.environ.get("COMSPEC", "cmd.exe")
                return [cmd, "/c", str(script_path), *extra_args]
            raise RuntimeError("Shell interpreter ('sh') is not installed")
        raise ValueError(f"Unsupported language: {language}")

    def _build_restricted_env(self, workdir: Path, cfg: SandboxConfig) -> dict[str, str]:
        """Build a minimal environment stripped of host API keys and secrets."""
        env: dict[str, str] = {}
        for key in _SAFE_ENV_KEYS:
            val = os.environ.get(key)
            if val is not None:
                env[key] = val

        tmp_str = str(workdir)
        env["TMP"] = tmp_str
        env["TEMP"] = tmp_str
        env["TMPDIR"] = tmp_str
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"

        for key, value in (cfg.environment or {}).items():
            env[str(key)] = str(value)
        return env

    def _write_workspace_files(
        self,
        workdir: Path,
        code: str,
        language: Language,
        files: Optional[dict[str, str]] = None,
    ) -> Path:
        """Write code and auxiliary files safely within the isolated workdir."""
        lang_cfg = self._get_language_config(language)
        ext = ".bat" if (os.name == "nt" and language == Language.SHELL and not shutil.which("sh")) else lang_cfg["file_extension"]
        main_file = workdir / f"main{ext}"
        main_file.write_text(code, encoding="utf-8")

        if files:
            base_dir = workdir.resolve()
            for rel_path, content in files.items():
                target = (base_dir / rel_path.lstrip("/\\")).resolve()
                try:
                    target.relative_to(base_dir)
                except ValueError as exc:
                    raise ValueError(f"Unsafe file path outside sandbox: {rel_path}") from exc
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

        return main_file

    async def _run_in_dir(
        self,
        workdir: Path,
        code: str,
        language: Language,
        files: Optional[dict[str, str]] = None,
        args: Optional[list[str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> ExecutionResult:
        """Execute code in the specified directory under timeout and env restrictions."""
        cfg = config or self.config
        start_time = time.time()

        try:
            script_path = self._write_workspace_files(workdir, code, language, files)
            cmd = self._build_command(language, script_path, args)
        except Exception as exc:
            return ExecutionResult(
                success=False,
                error=str(exc),
                exit_code=-1,
                execution_time=time.time() - start_time,
                metadata={"provider": cfg.provider.value, "fallback": "local_restricted"},
            )

        env = self._build_restricted_env(workdir, cfg)
        timeout = max(1, int(cfg.resource_limits.timeout))

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(workdir),
                env=env,
            )
            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return ExecutionResult(
                    success=False,
                    error=f"Execution timed out after {timeout}s",
                    exit_code=-1,
                    execution_time=time.time() - start_time,
                    metadata={"provider": cfg.provider.value, "fallback": "local_restricted"},
                )

            stdout = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
            stderr = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""
            artifacts = sorted(p.name for p in workdir.iterdir() if p.is_file())
            exit_code = proc.returncode if proc.returncode is not None else -1

            return ExecutionResult(
                success=exit_code == 0,
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                execution_time=time.time() - start_time,
                artifacts=artifacts,
                metadata={"provider": cfg.provider.value, "fallback": "local_restricted"},
            )
        except Exception as exc:
            return ExecutionResult(
                success=False,
                error=f"Local sandbox execution error: {exc}",
                exit_code=-1,
                execution_time=time.time() - start_time,
                metadata={"provider": cfg.provider.value, "fallback": "local_restricted"},
            )

    async def execute(
        self,
        code: str,
        language: Language = Language.PYTHON,
        files: Optional[dict[str, str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> ExecutionResult:
        """Execute code in a fresh isolated temporary directory."""
        with tempfile.TemporaryDirectory(prefix="jarvis_sandbox_") as tmpdir:
            return await self._run_in_dir(
                Path(tmpdir),
                code=code,
                language=language,
                files=files,
                config=config,
            )

    async def execute_file(
        self,
        file_path: str,
        language: Language = Language.PYTHON,
        args: Optional[list[str]] = None,
        config: Optional[SandboxConfig] = None,
    ) -> ExecutionResult:
        """Execute a file inside a restricted temporary workspace."""
        path = Path(file_path)
        if not path.exists():
            return ExecutionResult(
                success=False,
                error=f"File not found: {file_path}",
                exit_code=-1,
            )
        code = path.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="jarvis_sandbox_") as tmpdir:
            return await self._run_in_dir(
                Path(tmpdir),
                code=code,
                language=language,
                args=args,
                config=config,
            )

    async def create_session(self, config: Optional[SandboxConfig] = None) -> str:
        """Create a persistent local sandbox session backed by a dedicated temp dir."""
        session_id = uuid.uuid4().hex[:12]
        temp_dir = tempfile.TemporaryDirectory(prefix=f"jarvis_sess_{session_id}_")
        self._sessions[session_id] = {
            "temp_dir": temp_dir,
            "path": Path(temp_dir.name),
            "config": config or self.config,
        }
        return session_id

    async def execute_in_session(
        self,
        session_id: str,
        code: str,
        language: Language = Language.PYTHON,
    ) -> ExecutionResult:
        """Execute code inside an existing persistent session workspace."""
        session = self._sessions.get(session_id)
        if not session:
            return ExecutionResult(
                success=False,
                error=f"Session not found: {session_id}",
                exit_code=-1,
            )
        return await self._run_in_dir(
            session["path"],
            code=code,
            language=language,
            config=session["config"],
        )

    async def close_session(self, session_id: str) -> bool:
        """Close and clean up a persistent session."""
        session = self._sessions.pop(session_id, None)
        if not session:
            return False
        session["temp_dir"].cleanup()
        return True

    async def list_sessions(self) -> list[str]:
        """List active session IDs."""
        return list(self._sessions.keys())

    async def health_check(self) -> bool:
        """Probe whether local subprocess Python execution is available."""
        return bool(sys.executable and Path(sys.executable).exists())

    async def pull_image(self, image: str) -> bool:
        """Local sandbox does not require container images."""
        return await self.health_check()

    async def close(self) -> None:
        """Close all open sessions."""
        for session_id in list(self._sessions.keys()):
            await self.close_session(session_id)


LocalSandboxClient = LocalRestrictedSandbox


def get_available_providers() -> dict[str, dict[str, Any]]:
    """Probe sandbox providers and report runtime availability and fallback status."""
    docker_daemon_ok = False
    docker_reason = "docker package not installed"
    if HAS_DOCKER:
        try:
            import docker as _docker_pkg  # type: ignore[import-untyped]

            client = _docker_pkg.from_env()
            try:
                client.ping()
                docker_daemon_ok = True
                docker_reason = "ok"
            finally:
                client.close()
        except Exception as exc:
            docker_reason = f"daemon unavailable: {exc}"

    e2b_sdk = bool(
        importlib.util.find_spec("e2b") or importlib.util.find_spec("e2b_code_interpreter")
    )
    e2b_key = bool(os.getenv("E2B_API_KEY"))

    firecracker_bin = shutil.which("firecracker")
    kvm_available = os.path.exists("/dev/kvm")

    local_ok = bool(sys.executable and Path(sys.executable).exists())

    return {
        SandboxProvider.DOCKER.value: {
            "available": docker_daemon_ok,
            "sdk_installed": HAS_DOCKER,
            "reason": docker_reason,
            "fallback": None if docker_daemon_ok else SandboxProvider.LOCAL.value,
        },
        SandboxProvider.E2B.value: {
            "available": e2b_sdk and e2b_key,
            "sdk_installed": e2b_sdk,
            "api_key_configured": e2b_key,
            "reason": "ok" if (e2b_sdk and e2b_key) else "E2B SDK or E2B_API_KEY missing; falls back to local",
            "fallback": SandboxProvider.LOCAL.value,
        },
        SandboxProvider.FIRECRACKER.value: {
            "available": bool(firecracker_bin and kvm_available),
            "binary_installed": bool(firecracker_bin),
            "kvm_available": kvm_available,
            "reason": "ok" if (firecracker_bin and kvm_available) else "Firecracker/KVM unavailable; falls back to local",
            "fallback": SandboxProvider.LOCAL.value,
        },
        SandboxProvider.LOCAL.value: {
            "available": local_ok,
            "isolation": "subprocess_restricted",
            "reason": "ok" if local_ok else "Python executable unavailable",
            "fallback": None,
        },
    }


# Global sandbox client cache
_sandbox_clients: dict[str, SandboxClient] = {}
_default_client: Optional[SandboxClient] = None


def _build_sandbox_config(provider: SandboxProvider, **kwargs: Any) -> SandboxConfig:
    """Construct a SandboxConfig from provider and keyword overrides."""
    return SandboxConfig(
        provider=provider,
        image=kwargs.get("image", "python:3.11-slim"),
        working_dir=kwargs.get("working_dir", "/workspace"),
        resource_limits=ResourceLimits(
            cpu_quota=kwargs.get("cpu_quota", 50000),
            cpu_period=kwargs.get("cpu_period", 100000),
            memory_limit=kwargs.get("memory_limit", "512m"),
            memory_swap_limit=kwargs.get("memory_swap_limit", "1g"),
            pids_limit=kwargs.get("pids_limit", 100),
            timeout=kwargs.get("timeout", 30),
            disk_limit=kwargs.get("disk_limit", "1g"),
            network_enabled=kwargs.get("network_enabled", False),
        ),
        environment=dict(kwargs.get("environment", {})),
        volumes=dict(kwargs.get("volumes", {})),
        entrypoint=kwargs.get("entrypoint"),
        user=kwargs.get("user", "sandbox"),
        readonly_rootfs=kwargs.get("readonly_rootfs", True),
        tmpfs=dict(kwargs.get("tmpfs", {})),
        security_opt=list(kwargs.get("security_opt", [])),
        capabilities=list(kwargs.get("capabilities", [])),
        capabilities_drop=list(kwargs.get("capabilities_drop", ["ALL"])),
    )


def _make_cache_key(provider: SandboxProvider, config: SandboxConfig) -> str:
    """Create a deterministic cache key reflecting the full resolved SandboxConfig."""
    payload = json.dumps(asdict(config), sort_keys=True, default=str)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"{provider.value}:{digest}"


def get_sandbox(
    provider: SandboxProvider | str = SandboxProvider.DOCKER,
    config: Optional[SandboxConfig] = None,
    **kwargs: Any,
) -> SandboxClient:
    """
    Get or create a sandbox client.

    Args:
        provider: Sandbox provider (docker, e2b, firecracker, local)
        config: Optional SandboxConfig
        **kwargs: Additional config parameters

    Returns:
        SandboxClient instance
    """
    global _default_client

    if isinstance(provider, str):
        provider = SandboxProvider(provider.lower())

    resolved_config = config if config is not None else _build_sandbox_config(provider, **kwargs)
    cache_key = _make_cache_key(provider, resolved_config)

    if cache_key in _sandbox_clients:
        return _sandbox_clients[cache_key]

    if provider == SandboxProvider.DOCKER:
        client: SandboxClient = DockerSandboxClient(resolved_config)
    elif provider == SandboxProvider.E2B:
        logger.warning(
            "E2B sandbox provider is not configured; falling back to LocalRestrictedSandbox"
        )
        client = LocalRestrictedSandbox(resolved_config)
    elif provider == SandboxProvider.FIRECRACKER:
        logger.warning(
            "Firecracker sandbox provider is unavailable on this host; falling back to LocalRestrictedSandbox"
        )
        client = LocalRestrictedSandbox(resolved_config)
    elif provider == SandboxProvider.LOCAL:
        client = LocalRestrictedSandbox(resolved_config)
    else:
        raise ValueError(f"Unknown sandbox provider: {provider}")

    _sandbox_clients[cache_key] = client
    if _default_client is None:
        _default_client = client

    return client


def get_default_sandbox() -> Optional[SandboxClient]:
    """Get the default cached sandbox client."""
    return _default_client


def set_default_sandbox(client: SandboxClient) -> None:
    """Set the default sandbox client."""
    global _default_client
    _default_client = client


async def close_all_sandboxes() -> None:
    """Close all cached sandbox clients."""
    global _sandbox_clients, _default_client
    for client in _sandbox_clients.values():
        close_fn = getattr(client, "close", None)
        if callable(close_fn):
            await close_fn()
    _sandbox_clients.clear()
    _default_client = None


def get_python_sandbox(**kwargs: Any) -> SandboxClient:
    """Get sandbox configured for Python."""
    return get_sandbox(image=kwargs.pop("image", "python:3.11-slim"), **kwargs)


def get_node_sandbox(**kwargs: Any) -> SandboxClient:
    """Get sandbox configured for Node.js."""
    return get_sandbox(image=kwargs.pop("image", "node:20-slim"), **kwargs)


def get_bash_sandbox(**kwargs: Any) -> SandboxClient:
    """Get sandbox configured for Bash."""
    return get_sandbox(image=kwargs.pop("image", "ubuntu:22.04"), **kwargs)


def get_secure_sandbox(**kwargs: Any) -> SandboxClient:
    """Get sandbox with maximum security restrictions."""
    defaults: dict[str, Any] = {
        "readonly_rootfs": True,
        "network_enabled": False,
        "cpu_quota": 25000,
        "memory_limit": "256m",
        "pids_limit": 50,
        "timeout": 15,
        "capabilities_drop": ["ALL"],
        "security_opt": ["no-new-privileges", "apparmor=docker-default"],
    }
    defaults.update(kwargs)
    return get_sandbox(**defaults)


def get_development_sandbox(**kwargs: Any) -> SandboxClient:
    """Get sandbox for development (less restrictions)."""
    defaults: dict[str, Any] = {
        "readonly_rootfs": False,
        "network_enabled": True,
        "cpu_quota": 100000,
        "memory_limit": "2g",
        "pids_limit": 200,
        "timeout": 120,
    }
    defaults.update(kwargs)
    return get_sandbox(**defaults)


__all__ = [
    "LocalRestrictedSandbox",
    "LocalSandboxClient",
    "get_available_providers",
    "get_sandbox",
    "get_default_sandbox",
    "set_default_sandbox",
    "close_all_sandboxes",
    "get_python_sandbox",
    "get_node_sandbox",
    "get_bash_sandbox",
    "get_secure_sandbox",
    "get_development_sandbox",
]
