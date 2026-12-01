"""
JARVIS OMEGA - Sandbox Factory
Creates and manages sandbox clients
"""

import os
from typing import Optional

from .base import SandboxClient, SandboxConfig, SandboxProvider, ResourceLimits
from .docker_sandbox import DockerSandboxClient


# Global sandbox client cache
_sandbox_clients: dict[str, SandboxClient] = {}
_default_client: Optional[SandboxClient] = None


def get_sandbox(
    provider: SandboxProvider | str = SandboxProvider.DOCKER,
    config: Optional[SandboxConfig] = None,
    **kwargs,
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

    # Normalize provider
    if isinstance(provider, str):
        provider = SandboxProvider(provider.lower())

    # Create cache key
    cache_key = f"{provider.value}:default"

    # Return cached client if exists
    if cache_key in _sandbox_clients:
        return _sandbox_clients[cache_key]

    # Build config
    if config is None:
        config = SandboxConfig(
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
                network_enabled=kwargs.get("network_enabled", False),
            ),
            environment=kwargs.get("environment", {}),
            volumes=kwargs.get("volumes", {}),
            readonly_rootfs=kwargs.get("readonly_rootfs", True),
            user=kwargs.get("user", "sandbox"),
        )

    # Create client based on provider
    if provider == SandboxProvider.DOCKER:
        client = DockerSandboxClient(config)
    elif provider == SandboxProvider.E2B:
        # Placeholder for E2B
        raise NotImplementedError("E2B sandbox not yet implemented")
    elif provider == SandboxProvider.FIRECRACKER:
        # Placeholder for Firecracker
        raise NotImplementedError("Firecracker sandbox not yet implemented")
    elif provider == SandboxProvider.LOCAL:
        # Local execution (development only)
        from .local_sandbox import LocalSandboxClient
        client = LocalSandboxClient(config)
    else:
        raise ValueError(f"Unknown sandbox provider: {provider}")

    # Cache and return
    _sandbox_clients[cache_key] = client

    if _default_client is None:
        _default_client = client

    return client


def get_default_sandbox() -> Optional[SandboxClient]:
    """Get the default cached sandbox client"""
    return _default_client


def set_default_sandbox(client: SandboxClient):
    """Set the default sandbox client"""
    global _default_client
    _default_client = client


async def close_all_sandboxes():
    """Close all cached sandbox clients"""
    global _sandbox_clients, _default_client
    for client in _sandbox_clients.values():
        await client.close()
    _sandbox_clients.clear()
    _default_client = None


# Convenience functions
def get_python_sandbox(**kwargs) -> SandboxClient:
    """Get sandbox configured for Python"""
    return get_sandbox(image=kwargs.get("image", "python:3.11-slim"), **kwargs)


def get_node_sandbox(**kwargs) -> SandboxClient:
    """Get sandbox configured for Node.js"""
    return get_sandbox(image=kwargs.get("image", "node:20-slim"), **kwargs)


def get_bash_sandbox(**kwargs) -> SandboxClient:
    """Get sandbox configured for Bash"""
    return get_sandbox(image=kwargs.get("image", "ubuntu:22.04"), **kwargs)


def get_secure_sandbox(**kwargs) -> SandboxClient:
    """Get sandbox with maximum security restrictions"""
    return get_sandbox(
        readonly_rootfs=True,
        network_enabled=False,
        cpu_quota=25000,  # 25% CPU
        memory_limit="256m",
        pids_limit=50,
        timeout=15,
        capabilities_drop=["ALL"],
        security_opt=["no-new-privileges", "apparmor=docker-default"],
        **kwargs,
    )


def get_development_sandbox(**kwargs) -> SandboxClient:
    """Get sandbox for development (less restrictions)"""
    return get_sandbox(
        readonly_rootfs=False,
        network_enabled=True,
        cpu_quota=100000,  # 100% CPU
        memory_limit="2g",
        pids_limit=200,
        timeout=120,
        **kwargs,
    )