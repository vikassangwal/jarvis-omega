"""
Sandbox Factory
===============
Factory for creating sandbox clients.
"""

import os
from typing import Optional
from backend.sandbox.base import SandboxClient, SandboxConfig, SandboxType
from backend.sandbox.docker_sandbox import DockerSandboxClient
from backend.config import get_sandbox_config


class SandboxFactory:
    """Factory for creating sandbox clients"""

    def __init__(self):
        self._client: Optional[SandboxClient] = None
        self._config: Optional[SandboxConfig] = None

    def create_client(self, config: Optional[SandboxConfig] = None) -> SandboxClient:
        """Create sandbox client"""
        if config is None:
            config = get_sandbox_config()

        self._config = config

        if config.type == SandboxType.DOCKER:
            self._client = DockerSandboxClient(config)
        elif config.type == SandboxType.LOCAL:
            # For development only - unsafe!
            from backend.sandbox.local_sandbox import LocalSandboxClient
            self._client = LocalSandboxClient(config)
        else:
            raise ValueError(f"Unsupported sandbox type: {config.type}")

        return self._client

    def get_client(self) -> Optional[SandboxClient]:
        """Get existing client"""
        return self._client

    async def close(self):
        """Close client"""
        if self._client:
            await self._client.close()
            self._client = None


# Global factory instance
_factory: Optional[SandboxFactory] = None


def get_sandbox_factory() -> SandboxFactory:
    """Get global factory instance"""
    global _factory
    if _factory is None:
        _factory = SandboxFactory()
    return _factory


def get_sandbox(config: Optional[SandboxConfig] = None) -> SandboxClient:
    """
    Get sandbox client - main entry point.

    Args:
        config: Optional sandbox configuration

    Returns:
        SandboxClient instance
    """
    factory = get_sandbox_factory()

    if factory._client is None:
        return factory.create_client(config)

    return factory._client


async def close_sandbox():
    """Close sandbox client"""
    factory = get_sandbox_factory()
    await factory.close()