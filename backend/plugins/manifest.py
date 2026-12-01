"""
JARVIS OMEGA - Plugin Manifest
Defines plugin structure, permissions, and metadata
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from enum import Enum


class PluginPermission(str, Enum):
    """Plugin permissions"""
    # System access
    FILE_READ = "file:read"
    FILE_WRITE = "file:write"
    FILE_EXECUTE = "file:execute"
    PROCESS_EXECUTE = "process:execute"
    NETWORK_ACCESS = "network:access"

    # Agent/Tool access
    TOOL_REGISTER = "tool:register"
    TOOL_EXECUTE = "tool:execute"
    AGENT_REGISTER = "agent:register"
    AGENT_EXECUTE = "agent:execute"

    # Data access
    MEMORY_READ = "memory:read"
    MEMORY_WRITE = "memory:write"
    CONFIG_READ = "config:read"
    CONFIG_WRITE = "config:write"

    # External services
    GITHUB_ACCESS = "github:access"
    BROWSER_ACCESS = "browser:access"
    SANDBOX_ACCESS = "sandbox:access"
    LLM_ACCESS = "llm:access"

    # UI/UX
    UI_RENDER = "ui:render"
    NOTIFICATION_SEND = "notification:send"

    # Admin
    PLUGIN_MANAGE = "plugin:manage"
    SYSTEM_SHUTDOWN = "system:shutdown"


class PluginType(str, Enum):
    """Plugin types"""
    TOOL = "tool"           # Provides tools
    AGENT = "agent"         # Provides agents
    HOOK = "hook"           # Event hooks
    UI = "ui"               # UI components
    INTEGRATION = "integration"  # External service integration
    THEME = "theme"         # UI themes
    EXTENSION = "extension" # VS Code style extensions


@dataclass
class PluginDependency:
    """Plugin dependency"""
    name: str
    version: str = "*"  # Semver range
    optional: bool = False
    source: str = "marketplace"  # marketplace, local, git


@dataclass
class PluginHook:
    """Plugin hook definition"""
    event: str
    handler: str  # Function name in hooks module
    priority: int = 0  # Higher = earlier execution
    async_handler: bool = True


@dataclass
class PluginManifest:
    """Plugin manifest - defines plugin metadata and capabilities"""
    # Required
    name: str
    version: str
    description: str
    author: str

    # Optional metadata
    license: str = "MIT"
    homepage: str = ""
    repository: str = ""
    keywords: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)

    # Plugin structure
    type: PluginType = PluginType.TOOL
    entry_point: str = "main.py"  # Main module
    hooks_file: str = "hooks.py"  # Event hooks

    # Permissions
    permissions: list[PluginPermission] = field(default_factory=list)

    # Dependencies
    dependencies: list[PluginDependency] = field(default_factory=list)
    python_requires: str = ">=3.11"

    # Exports
    tools: list[str] = field(default_factory=list)      # Tool names to register
    agents: list[str] = field(default_factory=list)     # Agent classes to register
    hooks: list[PluginHook] = field(default_factory=list)  # Event hooks
    ui_components: list[str] = field(default_factory=list)  # UI component names

    # Configuration
    config_schema: dict = field(default_factory=dict)  # JSON schema for config
    default_config: dict = field(default_factory=dict)

    # Runtime
    sandboxed: bool = True
    auto_load: bool = True
    hot_reload: bool = True

    @classmethod
    def from_file(cls, path: Path) -> "PluginManifest":
        """Load manifest from JSON file"""
        with open(path) as f:
            data = json.load(f)

        # Convert permissions
        permissions = [PluginPermission(p) for p in data.get("permissions", [])]

        # Convert dependencies
        dependencies = [
            PluginDependency(**d) for d in data.get("dependencies", [])
        ]

        # Convert hooks
        hooks = [PluginHook(**h) for h in data.get("hooks", [])]

        # Convert type
        plugin_type = PluginType(data.get("type", "tool"))

        return cls(
            name=data["name"],
            version=data["version"],
            description=data["description"],
            author=data["author"],
            license=data.get("license", "MIT"),
            homepage=data.get("homepage", ""),
            repository=data.get("repository", ""),
            keywords=data.get("keywords", []),
            categories=data.get("categories", []),
            type=plugin_type,
            entry_point=data.get("entry_point", "main.py"),
            hooks_file=data.get("hooks_file", "hooks.py"),
            permissions=permissions,
            dependencies=dependencies,
            python_requires=data.get("python_requires", ">=3.11"),
            tools=data.get("tools", []),
            agents=data.get("agents", []),
            hooks=hooks,
            ui_components=data.get("ui_components", []),
            config_schema=data.get("config_schema", {}),
            default_config=data.get("default_config", {}),
            sandboxed=data.get("sandboxed", True),
            auto_load=data.get("auto_load", True),
            hot_reload=data.get("hot_reload", True),
        )

    def to_file(self, path: Path):
        """Save manifest to JSON file"""
        data = {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "license": self.license,
            "homepage": self.homepage,
            "repository": self.repository,
            "keywords": self.keywords,
            "categories": self.categories,
            "type": self.type.value,
            "entry_point": self.entry_point,
            "hooks_file": self.hooks_file,
            "permissions": [p.value for p in self.permissions],
            "dependencies": [
                {"name": d.name, "version": d.version, "optional": d.optional, "source": d.source}
                for d in self.dependencies
            ],
            "python_requires": self.python_requires,
            "tools": self.tools,
            "agents": self.agents,
            "hooks": [
                {"event": h.event, "handler": h.handler, "priority": h.priority, "async_handler": h.async_handler}
                for h in self.hooks
            ],
            "ui_components": self.ui_components,
            "config_schema": self.config_schema,
            "default_config": self.default_config,
            "sandboxed": self.sandboxed,
            "auto_load": self.auto_load,
            "hot_reload": self.hot_reload,
        }
        with open(path, "w") as f:
            json.dump(data, f, indent=2)

    def validate(self) -> list[str]:
        """Validate manifest, return list of errors"""
        errors = []

        if not self.name:
            errors.append("Plugin name is required")
        if not self.version:
            errors.append("Plugin version is required")
        if not self.description:
            errors.append("Plugin description is required")
        if not self.author:
            errors.append("Plugin author is required")

        # Validate version format (basic semver)
        import re
        if not re.match(r"^\d+\.\d+\.\d+(-[a-zA-Z0-9.-]+)?(\+[a-zA-Z0-9.-]+)?$", self.version):
            errors.append("Version must be valid semver (e.g., 1.0.0)")

        # Check permissions are valid
        for perm in self.permissions:
            if perm not in PluginPermission:
                errors.append(f"Invalid permission: {perm}")

        return errors


@dataclass
class PluginInfo:
    """Runtime plugin information"""
    manifest: PluginManifest
    path: Path
    loaded: bool = False
    enabled: bool = True
    error: Optional[str] = None
    module: Any = None
    hooks_module: Any = None
    config: dict = field(default_factory=dict)
    load_time: float = 0.0
    last_reload: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "name": self.manifest.name,
            "version": self.manifest.version,
            "description": self.manifest.description,
            "author": self.manifest.author,
            "type": self.manifest.type.value,
            "loaded": self.loaded,
            "enabled": self.enabled,
            "error": self.error,
            "tools": self.manifest.tools,
            "agents": self.manifest.agents,
            "hooks": len(self.manifest.hooks),
            "permissions": [p.value for p in self.manifest.permissions],
            "load_time": self.load_time,
            "last_reload": self.last_reload,
        }