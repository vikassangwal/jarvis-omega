"""
JARVIS OMEGA - Plugin Manager
Dynamic plugin loading, unloading, and lifecycle management
"""

import asyncio
import time
import importlib
import sys
from pathlib import Path
from typing import Any, Optional, Callable, Awaitable
from dataclasses import dataclass, field
from collections import defaultdict

from .manifest import PluginManifest, PluginInfo, PluginPermission, PluginHook
from .sandbox import load_plugin_module, PluginSandbox
from .registry import PluginRegistry
from .hot_reload import HotReloadManager


@dataclass
class PluginEvent:
    """Plugin lifecycle event"""
    name: str
    plugin_name: str
    timestamp: float = field(default_factory=time.time)
    data: dict = field(default_factory=dict)


class PluginManager:
    """
    Manages plugin lifecycle: load, unload, reload, enable, disable.
    Integrates with tool registry, agent system, and event hooks.
    """

    def __init__(
        self,
        plugins_dir: str = "./plugins",
        tool_registry=None,
        agent_registry=None,
        event_bus=None,
    ):
        self.plugins_dir = Path(plugins_dir)
        self.plugins_dir.mkdir(parents=True, exist_ok=True)

        self.tool_registry = tool_registry
        self.agent_registry = agent_registry
        self.event_bus = event_bus

        self._plugins: dict[str, PluginInfo] = {}
        self._hooks: dict[str, list[Callable]] = defaultdict(list)
        self._registry = PluginRegistry()
        self._hot_reload = HotReloadManager(self)
        self._event_listeners: dict[str, list[Callable]] = defaultdict(list)

        # System hooks
        self._system_hooks = {
            "on_startup": [],
            "on_shutdown": [],
            "on_plugin_load": [],
            "on_plugin_unload": [],
            "on_tool_call": [],
            "on_agent_task": [],
            "on_error": [],
        }

    async def initialize(self):
        """Initialize plugin system"""
        await self._registry.initialize()
        await self._hot_reload.start()
        await self.discover_plugins()
        await self.load_all_plugins()

    async def discover_plugins(self) -> list[PluginInfo]:
        """Discover plugins in plugins directory"""
        discovered = []

        for plugin_path in self.plugins_dir.iterdir():
            if not plugin_path.is_dir():
                continue

            manifest_path = plugin_path / "manifest.json"
            if not manifest_path.exists():
                continue

            try:
                manifest = PluginManifest.from_file(manifest_path)
                errors = manifest.validate()
                if errors:
                    print(f"Plugin {plugin_path.name} validation errors: {errors}")
                    continue

                info = PluginInfo(manifest=manifest, path=plugin_path)
                self._plugins[manifest.name] = info
                discovered.append(info)

            except Exception as e:
                print(f"Failed to discover plugin {plugin_path.name}: {e}")

        return discovered

    async def load_plugin(self, name: str, config: dict = None) -> PluginInfo:
        """Load a plugin by name"""
        info = self._plugins.get(name)
        if not info:
            raise ValueError(f"Plugin not found: {name}")

        if info.loaded:
            return info

        start_time = time.time()

        try:
            # Verify manifest integrity before loading
            ok_integrity, integrity_reason = info.manifest.verify_integrity(info.path)
            if not ok_integrity and (info.manifest.checksum or info.manifest.signature):
                raise RuntimeError(f"Plugin integrity check failed: {integrity_reason}")

            # Check dependencies
            await self._check_dependencies(info)

            # Load module with sandbox
            module = await asyncio.get_event_loop().run_in_executor(
                None, load_plugin_module, info.manifest, info.path
            )

            info.module = module
            info.loaded = True
            info.load_time = time.time() - start_time
            info.config = config or info.manifest.default_config.copy()

            # Register tools
            await self._register_tools(info)

            # Register agents
            await self._register_agents(info)

            # Register hooks
            await self._register_hooks(info)

            # Call on_load hook
            await self._call_plugin_hook(info, "on_load", {"config": info.config})

            # Emit event
            await self._emit_event("plugin_loaded", {"plugin": info.to_dict()})

            return info

        except Exception as e:
            info.error = str(e)
            info.loaded = False
            await self._emit_event("plugin_load_failed", {"plugin": name, "error": str(e)})
            raise

    async def unload_plugin(self, name: str) -> bool:
        """Unload a plugin"""
        info = self._plugins.get(name)
        if not info or not info.loaded:
            return False

        try:
            # Call on_unload hook
            await self._call_plugin_hook(info, "on_unload", {})

            # Unregister tools
            await self._unregister_tools(info)

            # Unregister agents
            await self._unregister_agents(info)

            # Unregister hooks
            await self._unregister_hooks(info)

            # Remove module from sys.modules
            for mod_name in list(sys.modules.keys()):
                if mod_name == name or mod_name.startswith(f"{name}."):
                    del sys.modules[mod_name]

            info.module = None
            info.hooks_module = None
            info.loaded = False

            await self._emit_event("plugin_unloaded", {"plugin": info.to_dict()})
            return True

        except Exception as e:
            info.error = str(e)
            await self._emit_event("plugin_unload_failed", {"plugin": name, "error": str(e)})
            return False

    async def reload_plugin(self, name: str) -> PluginInfo:
        """Reload a plugin (unload + load)"""
        info = self._plugins.get(name)
        if not info:
            raise ValueError(f"Plugin not found: {name}")

        config = info.config.copy()
        await self.unload_plugin(name)
        return await self.load_plugin(name, config)

    async def enable_plugin(self, name: str) -> bool:
        """Enable a plugin"""
        info = self._plugins.get(name)
        if not info:
            return False

        info.enabled = True
        if info.manifest.auto_load and not info.loaded:
            await self.load_plugin(name)
        return True

    async def disable_plugin(self, name: str) -> bool:
        """Disable a plugin"""
        info = self._plugins.get(name)
        if not info:
            return False

        info.enabled = False
        if info.loaded:
            await self.unload_plugin(name)
        return True

    async def load_all_plugins(self):
        """Load all discovered plugins that are auto_load"""
        for info in self._plugins.values():
            if info.manifest.auto_load and info.enabled:
                try:
                    await self.load_plugin(info.manifest.name)
                except Exception as e:
                    print(f"Failed to load plugin {info.manifest.name}: {e}")

    async def unload_all_plugins(self):
        """Unload all plugins"""
        for name in list(self._plugins.keys()):
            if self._plugins[name].loaded:
                await self.unload_plugin(name)

    async def _check_dependencies(self, info: PluginInfo):
        """Check and load plugin dependencies"""
        for dep in info.manifest.dependencies:
            dep_info = self._plugins.get(dep.name)
            if not dep_info:
                if not dep.optional:
                    raise RuntimeError(f"Missing required dependency: {dep.name}")
                continue

            if not dep_info.loaded:
                await self.load_plugin(dep.name)

            # Check version compatibility
            # TODO: Implement semver checking

    async def _register_tools(self, info: PluginInfo):
        """Register plugin tools with tool registry"""
        if not self.tool_registry or not info.module:
            return

        for tool_name in info.manifest.tools:
            tool_func = getattr(info.module, tool_name, None)
            if tool_func and callable(tool_func):
                description = getattr(tool_func, "__doc__", f"Plugin tool: {tool_name}") or f"Plugin tool: {tool_name}"
                try:
                    from tools.tool_registry import ToolMetadata
                    meta = ToolMetadata(name=tool_name, description=description, category="plugin")
                except Exception:
                    meta = None
                self.tool_registry.register(tool_name, tool_func, meta)
                info.module.__registered_tools__ = getattr(info.module, "__registered_tools__", [])
                info.module.__registered_tools__.append(tool_name)

    async def _unregister_tools(self, info: PluginInfo):
        """Unregister plugin tools"""
        if not self.tool_registry or not info.module:
            return

        for tool_name in getattr(info.module, "__registered_tools__", []):
            self.tool_registry.unregister(tool_name)

    async def _register_agents(self, info: PluginInfo):
        """Register plugin agents with agent registry"""
        if not self.agent_registry or not info.module:
            return

        for agent_name in info.manifest.agents:
            agent_class = getattr(info.module, agent_name, None)
            if agent_class and isinstance(agent_class, type):
                self.agent_registry.register(agent_name, agent_class)
                info.module.__registered_agents__ = getattr(info.module, "__registered_agents__", [])
                info.module.__registered_agents__.append(agent_name)

    async def _unregister_agents(self, info: PluginInfo):
        """Unregister plugin agents"""
        if not self.agent_registry or not info.module:
            return

        for agent_name in getattr(info.module, "__registered_agents__", []):
            self.agent_registry.unregister(agent_name)

    async def _register_hooks(self, info: PluginInfo):
        """Register plugin event hooks"""
        if not info.hooks_module:
            return

        for hook in info.manifest.hooks:
            handler = getattr(info.hooks_module, hook.handler, None)
            if handler and callable(handler):
                self._hooks[hook.event].append(handler)
                info.module.__registered_hooks__ = getattr(info.module, "__registered_hooks__", [])
                info.module.__registered_hooks__.append(hook.event)

    async def _unregister_hooks(self, info: PluginInfo):
        """Unregister plugin hooks"""
        if not info.module:
            return

        for event in getattr(info.module, "__registered_hooks__", []):
            if event in self._hooks:
                # Remove handlers from this plugin
                self._hooks[event] = [
                    h for h in self._hooks[event]
                    if getattr(h, "__module__", "") != info.hooks_module.__name__
                ]

    async def _call_plugin_hook(self, info: PluginInfo, hook_name: str, data: dict):
        """Call a plugin lifecycle hook"""
        if not info.module:
            return

        handler = getattr(info.module, hook_name, None)
        if handler and callable(handler):
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(data)
                else:
                    handler(data)
            except Exception as e:
                print(f"Plugin {info.manifest.name} hook {hook_name} failed: {e}")

    async def trigger_hook(self, event: str, data: dict):
        """Trigger all hooks for an event"""
        handlers = self._hooks.get(event, [])
        for handler in handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(data)
                else:
                    handler(data)
            except Exception as e:
                print(f"Hook {event} handler failed: {e}")

    def register_system_hook(self, event: str, handler: Callable):
        """Register a system-level hook"""
        if event in self._system_hooks:
            self._system_hooks[event].append(handler)

    async def trigger_system_hook(self, event: str, data: dict):
        """Trigger system hooks"""
        for handler in self._system_hooks.get(event, []):
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(data)
                else:
                    handler(data)
            except Exception as e:
                print(f"System hook {event} failed: {e}")

    def on_event(self, event: str, handler: Callable):
        """Register event listener"""
        self._event_listeners[event].append(handler)

    async def _emit_event(self, event: str, data: dict):
        """Emit event to listeners"""
        for handler in self._event_listeners.get(event, []):
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(data)
                else:
                    handler(data)
            except Exception as e:
                print(f"Event {event} listener failed: {e}")

    def get_plugin(self, name: str) -> Optional[PluginInfo]:
        """Get plugin info"""
        return self._plugins.get(name)

    def list_plugins(self) -> list[PluginInfo]:
        """List all plugins"""
        return list(self._plugins.values())

    def get_loaded_plugins(self) -> list[PluginInfo]:
        """List loaded plugins"""
        return [p for p in self._plugins.values() if p.loaded]

    def get_plugin_tools(self, name: str) -> list[str]:
        """Get tools provided by plugin"""
        info = self._plugins.get(name)
        if info and info.module:
            return getattr(info.module, "__registered_tools__", [])
        return []

    def get_plugin_agents(self, name: str) -> list[str]:
        """Get agents provided by plugin"""
        info = self._plugins.get(name)
        if info and info.module:
            return getattr(info.module, "__registered_agents__", [])
        return []

    async def shutdown(self):
        """Shutdown plugin system"""
        await self.unload_all_plugins()
        await self._hot_reload.stop()


# Global plugin manager
_plugin_manager: Optional[PluginManager] = None


def get_plugin_manager(
    plugins_dir: str = "./plugins",
    tool_registry=None,
    agent_registry=None,
    event_bus=None,
) -> PluginManager:
    """Get or create global plugin manager"""
    global _plugin_manager
    if _plugin_manager is None:
        _plugin_manager = PluginManager(plugins_dir, tool_registry, agent_registry, event_bus)
    return _plugin_manager


async def initialize_plugins(
    plugins_dir: str = "./plugins",
    tool_registry=None,
    agent_registry=None,
    event_bus=None,
) -> PluginManager:
    """Initialize plugin system"""
    manager = get_plugin_manager(plugins_dir, tool_registry, agent_registry, event_bus)
    await manager.initialize()
    return manager