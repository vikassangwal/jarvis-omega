"""
JARVIS OMEGA - Plugin Loader
=============================
Dynamic plugin loading, management, and sandboxing.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter
from .manifest import (
    PluginDependency,
    PluginHook,
    PluginManifest,
    PluginPermission,
    PluginType,
)
from .sandbox import PluginSandbox, load_plugin_module

logger = logging.getLogger("jarvis.plugins.loader")


class BasePlugin:
    """Base class for all JARVIS plugins."""

    def __init__(self, config: dict | None = None, tool_registry: ToolRegistry | None = None):
        self.config = config or {}
        self.tool_registry = tool_registry
        self.enabled = False
        self.logger = logging.getLogger(f"jarvis.plugins.{self.__class__.__name__}")

    async def initialize(self) -> bool:
        """Initialize plugin. Override in subclass."""
        return True

    async def shutdown(self) -> None:
        """Shutdown plugin. Override in subclass."""
        pass

    async def enable(self) -> bool:
        """Enable plugin."""
        if not self.enabled:
            success = await self.initialize()
            if success:
                self.enabled = True
                self.logger.info(f"Plugin enabled")
        return self.enabled

    async def disable(self) -> bool:
        """Disable plugin."""
        if self.enabled:
            await self.shutdown()
            self.enabled = False
            self.logger.info(f"Plugin disabled")
        return not self.enabled

    def get_manifest(self) -> PluginManifest:
        """Get plugin manifest. Override in subclass."""
        raise NotImplementedError

    def get_config_schema(self) -> dict:
        """Get configuration schema. Override in subclass."""
        return self.get_manifest().config_schema

    def validate_config(self, config: dict) -> tuple[bool, list[str]]:
        """Validate configuration against schema."""
        schema = self.get_config_schema()
        errors = []

        # Check required fields
        required = schema.get("required", [])
        for field in required:
            if field not in config:
                errors.append(f"Missing required config: {field}")

        # Check types
        properties = schema.get("properties", {})
        for key, value in config.items():
            if key in properties:
                expected_type = properties[key].get("type")
                if expected_type == "string" and not isinstance(value, str):
                    errors.append(f"Config '{key}' must be string")
                elif expected_type == "integer" and not isinstance(value, int):
                    errors.append(f"Config '{key}' must be integer")
                elif expected_type == "boolean" and not isinstance(value, bool):
                    errors.append(f"Config '{key}' must be boolean")

        return len(errors) == 0, errors


class PluginLoader:
    """Dynamic plugin loader and manager."""

    def __init__(
        self,
        plugin_dirs: list[str] | None = None,
        tool_registry: ToolRegistry | None = None,
    ):
        self.tool_registry = tool_registry
        self.plugin_dirs = plugin_dirs or [
            str(Path(__file__).parent),
            str(Path.home() / ".jarvis-omega" / "plugins"),
        ]
        self._plugins: dict[str, BasePlugin] = {}
        self._manifests: dict[str, PluginManifest] = {}
        self._modules: dict[str, Any] = {}

    def discover_plugins(self) -> list[str]:
        """Discover available plugins in plugin directories."""
        discovered = []

        for plugin_dir in self.plugin_dirs:
            plugin_path = Path(plugin_dir)
            if not plugin_path.exists():
                continue

            # Look for Python packages with manifest
            for item in plugin_path.iterdir():
                if item.is_dir() and not item.name.startswith("_"):
                    manifest_file = item / "manifest.json"
                    if manifest_file.exists():
                        try:
                            manifest = PluginManifest.from_file(manifest_file)
                            errors = manifest.validate()
                            if errors:
                                logger.warning(f"Manifest validation errors for {item.name}: {errors}")
                                continue
                            self._manifests[item.name] = manifest
                            discovered.append(item.name)
                        except Exception as e:
                            logger.warning(f"Failed to load manifest for {item.name}: {e}")

        return discovered

    async def load_plugin(
        self,
        plugin_name: str,
        config: dict | None = None,
    ) -> BasePlugin | None:
        """Load and initialize a plugin."""
        if plugin_name in self._plugins:
            logger.warning(f"Plugin {plugin_name} already loaded")
            return self._plugins[plugin_name]

        # Check if built-in plugin
        if plugin_name in BUILTIN_PLUGINS:
            return await self._load_builtin_plugin(plugin_name, config)

        # Load from module
        return await self._load_module_plugin(plugin_name, config)

    async def _load_builtin_plugin(
        self,
        plugin_name: str,
        config: dict | None,
    ) -> BasePlugin | None:
        """Load a built-in plugin."""
        try:
            plugin_class = BUILTIN_PLUGINS[plugin_name]
            plugin = plugin_class(config, self.tool_registry)

            valid, errors = plugin.validate_config(config or {})
            if not valid:
                logger.error(f"Plugin {plugin_name} config invalid: {errors}")
                return None

            if await plugin.enable():
                self._plugins[plugin_name] = plugin
                logger.info(f"Loaded built-in plugin: {plugin_name}")
                return plugin

        except Exception as e:
            logger.error(f"Failed to load built-in plugin {plugin_name}: {e}")

        return None

    async def _load_module_plugin(
        self,
        plugin_name: str,
        config: dict | None,
    ) -> BasePlugin | None:
        """Load plugin from Python module using the canonical PluginSandbox."""
        try:
            module = None
            manifest = self._manifests.get(plugin_name)
            for plugin_dir in self.plugin_dirs:
                plugin_path = Path(plugin_dir) / plugin_name
                if plugin_path.exists():
                    if manifest is None:
                        manifest_file = plugin_path / "manifest.json"
                        if manifest_file.exists():
                            manifest = PluginManifest.from_file(manifest_file)
                            self._manifests[plugin_name] = manifest
                    if manifest is not None:
                        ok_integrity, integrity_reason = manifest.verify_integrity(plugin_path)
                        if not ok_integrity and (manifest.checksum or manifest.signature):
                            logger.error(f"Plugin integrity verification failed for {plugin_name}: {integrity_reason}")
                            return None
                        module = load_plugin_module(manifest, plugin_path)
                    else:
                        logger.error(f"Missing manifest.json for untrusted plugin: {plugin_name}")
                        return None
                    break

            if not module:
                logger.error(f"Plugin module not found: {plugin_name}")
                return None

            # Get plugin class
            plugin_class = None
            if manifest:
                for name, obj in inspect.getmembers(module, inspect.isclass):
                    if name == manifest.entry_point or name.endswith("Plugin"):
                        plugin_class = obj
                        break

            if not plugin_class:
                for name in ["Plugin", f"{plugin_name.title()}Plugin", f"{plugin_name.capitalize()}Plugin"]:
                    if hasattr(module, name):
                        plugin_class = getattr(module, name)
                        break

            if not plugin_class:
                logger.error(f"Plugin class not found in {plugin_name}")
                return None

            # Instantiate
            plugin = plugin_class(config, self.tool_registry)

            valid, errors = plugin.validate_config(config or {})
            if not valid:
                logger.error(f"Plugin {plugin_name} config invalid: {errors}")
                return None

            if await plugin.enable():
                self._plugins[plugin_name] = plugin
                self._modules[plugin_name] = module
                logger.info(f"Loaded plugin: {plugin_name}")
                return plugin

        except Exception as e:
            logger.error(f"Failed to load plugin {plugin_name}: {e}")

        return None

    async def unload_plugin(self, plugin_name: str) -> bool:
        """Unload and disable a plugin."""
        if plugin_name in self._plugins:
            plugin = self._plugins[plugin_name]
            await plugin.disable()
            del self._plugins[plugin_name]
            logger.info(f"Unloaded plugin: {plugin_name}")
            return True
        return False

    def get_plugin(self, plugin_name: str) -> BasePlugin | None:
        """Get loaded plugin."""
        return self._plugins.get(plugin_name)

    def list_plugins(self) -> list[dict]:
        """List all available and loaded plugins."""
        plugins = []

        # Built-in
        for name in BUILTIN_PLUGINS:
            manifest = self._manifests.get(name)
            plugins.append({
                "name": name,
                "version": manifest.version if manifest else "unknown",
                "description": manifest.description if manifest else "Built-in plugin",
                "loaded": name in self._plugins,
                "builtin": True,
            })

        # Discovered
        for name, manifest in self._manifests.items():
            if name not in BUILTIN_PLUGINS:
                plugins.append({
                    "name": name,
                    "version": manifest.version,
                    "description": manifest.description,
                    "loaded": name in self._plugins,
                    "builtin": False,
                })

        return plugins

    async def reload_plugin(self, plugin_name: str, config: dict | None = None) -> BasePlugin | None:
        """Reload a plugin."""
        await self.unload_plugin(plugin_name)
        return await self.load_plugin(plugin_name, config)


# =============================================================================
# BUILT-IN PLUGIN REGISTRY
# =============================================================================

# Lazy built-in plugin registry to avoid circular imports with sibling plugin modules
BUILTIN_PLUGINS: dict[str, type[BasePlugin]] = {}


def _load_builtin_plugins() -> dict[str, type[BasePlugin]]:
    """Populate BUILTIN_PLUGINS on first use so importing individual plugins never hits cycles."""
    if not BUILTIN_PLUGINS:
        from .spotify import SpotifyPlugin
        from .smart_home import SmartHomePlugin
        from .email_plugin import EmailPlugin
        from .calendar_plugin import CalendarPlugin
        from .notion_plugin import NotionPlugin
        from .obsidian_plugin import ObsidianPlugin

        BUILTIN_PLUGINS.update({
            "spotify": SpotifyPlugin,
            "smart_home": SmartHomePlugin,
            "email": EmailPlugin,
            "calendar": CalendarPlugin,
            "notion": NotionPlugin,
            "obsidian": ObsidianPlugin,
        })
    return BUILTIN_PLUGINS


# =============================================================================
# REGISTRATION HELPERS
# =============================================================================

def register_spotify_plugin(registry: ToolRegistry, config: dict | None = None) -> SpotifyPlugin:
    plugin = SpotifyPlugin(config)
    return plugin


def register_smart_home_plugin(registry: ToolRegistry, config: dict | None = None) -> SmartHomePlugin:
    plugin = SmartHomePlugin(config)
    return plugin


def register_email_plugin(registry: ToolRegistry, config: dict | None = None) -> EmailPlugin:
    plugin = EmailPlugin(config)
    return plugin


def register_calendar_plugin(registry: ToolRegistry, config: dict | None = None) -> CalendarPlugin:
    plugin = CalendarPlugin(config)
    return plugin


def register_notion_plugin(registry: ToolRegistry, config: dict | None = None) -> NotionPlugin:
    plugin = NotionPlugin(config)
    return plugin


def register_obsidian_plugin(registry: ToolRegistry, config: dict | None = None) -> ObsidianPlugin:
    plugin = ObsidianPlugin(config)
    return plugin


async def register_all_plugins(
    registry: ToolRegistry,
    configs: dict[str, dict] | None = None,
) -> dict[str, BasePlugin]:
    """Register all built-in plugins with the tool registry."""
    configs = configs or {}
    loaded = {}

    for name, plugin_class in BUILTIN_PLUGINS.items():
        config = configs.get(name, {})
        plugin = plugin_class(config, registry)

        valid, errors = plugin.validate_config(config)
        if not valid:
            logger.error(f"Plugin {name} config invalid: {errors}")
            continue

        if await plugin.enable():
            loaded[name] = plugin
            logger.info(f"Registered plugin: {name}")
        else:
            logger.error(f"Failed to enable plugin: {name}")

    return loaded


# =============================================================================
# PLUGIN BASE CLASSES FOR EXTERNAL PLUGINS
# =============================================================================

class PluginToolMixin:
    """Mixin for plugins that register tools."""

    def register_tools(self, registry: ToolRegistry) -> None:
        """Register plugin tools. Override in subclass."""
        pass

    def unregister_tools(self, registry: ToolRegistry) -> None:
        """Unregister plugin tools. Override in subclass."""
        pass


class PluginEventMixin:
    """Mixin for plugins that handle events."""

    async def on_event(self, event_type: str, data: dict) -> None:
        """Handle event. Override in subclass."""
        pass

    async def on_startup(self) -> None:
        """Called on plugin startup."""
        pass

    async def on_shutdown(self) -> None:
        """Called on plugin shutdown."""
        pass


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "PluginLoader",
    "PluginManifest",
    "PluginSandbox",
    "BasePlugin",
    "PluginToolMixin",
    "PluginEventMixin",
    "register_all_plugins",
    "register_spotify_plugin",
    "register_smart_home_plugin",
    "register_email_plugin",
    "register_calendar_plugin",
    "register_notion_plugin",
    "register_obsidian_plugin",
]