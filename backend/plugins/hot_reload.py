"""
JARVIS OMEGA - Hot Reload Manager
File watching and graceful plugin reloading without restart
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Callable, Awaitable
from dataclasses import dataclass, field

if TYPE_CHECKING:
    from .plugin_manager import PluginManager, PluginInfo
try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler, FileModifiedEvent, FileCreatedEvent, FileDeletedEvent
    WATCHDOG_AVAILABLE = True
except ImportError:
    WATCHDOG_AVAILABLE = False
    Observer = None
    FileModifiedEvent = Any
    FileCreatedEvent = Any
    FileDeletedEvent = Any

    class FileSystemEventHandler:
        pass

from .manifest import PluginManifest


@dataclass
class ReloadEvent:
    """Plugin reload event"""
    plugin_name: str
    event_type: str  # modified, created, deleted
    file_path: str
    timestamp: float = field(default_factory=time.time)
    success: bool = True
    error: str = ""


class PluginFileHandler(FileSystemEventHandler):
    """File system event handler for plugin directories"""

    def __init__(self, hot_reload_manager: "HotReloadManager", loop: Optional[asyncio.AbstractEventLoop] = None):
        self.manager = hot_reload_manager
        self._loop = loop
        self._debounce_timers: dict[str, asyncio.TimerHandle] = {}

    def on_modified(self, event: FileModifiedEvent):
        if not event.is_directory:
            self._schedule_reload(event.src_path, "modified")

    def on_created(self, event: FileCreatedEvent):
        if not event.is_directory:
            self._schedule_reload(event.src_path, "created")

    def on_deleted(self, event: FileDeletedEvent):
        if not event.is_directory:
            self._schedule_reload(event.src_path, "deleted")

    def _schedule_reload(self, file_path: str, event_type: str):
        """Debounce reload events safely from the watchdog thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def enqueue_debounce():
            if file_path in self._debounce_timers:
                self._debounce_timers[file_path].cancel()

            async def delayed_reload():
                await self.manager._handle_file_change(file_path, event_type)

            self._debounce_timers[file_path] = loop.call_later(
                0.5, lambda: asyncio.ensure_future(delayed_reload(), loop=loop)
            )

        loop.call_soon_threadsafe(enqueue_debounce)


class HotReloadManager:
    """
    Manages hot reloading of plugins.
    Watches plugin directories and reloads plugins on file changes.
    """

    def __init__(self, plugin_manager: PluginManager):
        self.plugin_manager = plugin_manager
        self._observer: Optional[Observer] = None
        self._handler: Optional[PluginFileHandler] = None
        self._running = False
        self._watched_paths: dict[str, Path] = {}  # plugin_name -> path
        self._reload_callbacks: list[Callable[[ReloadEvent], Awaitable[None]]] = []
        self._debounce_tasks: dict[str, asyncio.Task] = {}

    async def start(self):
        """Start file watching"""
        if self._running or not WATCHDOG_AVAILABLE:
            return

        self._observer = Observer()
        self._handler = PluginFileHandler(self, loop=asyncio.get_running_loop())
        self._running = True

        # Watch all plugin directories
        for plugin_name, info in self.plugin_manager._plugins.items():
            await self._watch_plugin(plugin_name, info.path)

        self._observer.start()

    async def stop(self):
        """Stop file watching"""
        if not self._running:
            return

        self._running = False

        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None

        # Cancel debounce tasks
        for task in self._debounce_tasks.values():
            task.cancel()
        self._debounce_tasks.clear()

    async def _watch_plugin(self, plugin_name: str, plugin_path: Path):
        """Add plugin directory to watch list"""
        if plugin_name in self._watched_paths:
            return

        self._watched_paths[plugin_name] = plugin_path
        if self._observer and self._handler:
            self._observer.schedule(self._handler, str(plugin_path), recursive=True)

    async def unwatch_plugin(self, plugin_name: str):
        """Remove plugin from watch list"""
        if plugin_name in self._watched_paths:
            path = self._watched_paths.pop(plugin_name)
            if self._observer and self._handler:
                # Note: watchdog doesn't support unscheduling easily
                # We just stop watching by not handling events for this path
                pass

    async def _handle_file_change(self, file_path: str, event_type: str):
        """Handle file system change event"""
        # Find which plugin this file belongs to
        plugin_name = self._find_plugin_for_file(file_path)
        if not plugin_name:
            return

        info = self.plugin_manager._plugins.get(plugin_name)
        if not info or not info.manifest.hot_reload:
            return

        # Check if it's a relevant file
        if not self._is_relevant_file(file_path, info):
            return

        reload_event = ReloadEvent(
            plugin_name=plugin_name,
            event_type=event_type,
            file_path=file_path,
        )

        try:
            if event_type == "deleted":
                # For deleted files, check if it's critical
                if self._is_critical_file(file_path, info):
                    await self._reload_plugin(plugin_name)
            else:
                # Modified or created
                await self._reload_plugin(plugin_name)

            reload_event.success = True

        except Exception as e:
            reload_event.success = False
            reload_event.error = str(e)

        # Notify callbacks
        for callback in self._reload_callbacks:
            try:
                await callback(reload_event)
            except Exception:
                pass

    def _find_plugin_for_file(self, file_path: str) -> Optional[str]:
        """Find which plugin a file belongs to"""
        file_path = Path(file_path).resolve()

        for plugin_name, plugin_path in self._watched_paths.items():
            try:
                file_path.relative_to(plugin_path.resolve())
                return plugin_name
            except ValueError:
                continue

        return None

    def _is_relevant_file(self, file_path: str, info: PluginInfo) -> bool:
        """Check if file change should trigger reload"""
        path = Path(file_path)
        name = path.name

        # Always reload on manifest changes
        if name == "manifest.json":
            return True

        # Reload on Python files
        if name.endswith(".py"):
            return True

        # Reload on config files
        if name.endswith((".json", ".yaml", ".yml", ".toml")):
            return True

        return False

    def _is_critical_file(self, file_path: str, info: PluginInfo) -> bool:
        """Check if deleted file is critical (entry point, manifest)"""
        path = Path(file_path)
        name = path.name

        critical_files = {
            info.manifest.entry_point,
            "manifest.json",
            info.manifest.hooks_file,
        }

        return name in critical_files

    async def _reload_plugin(self, plugin_name: str):
        """Reload a plugin gracefully"""
        info = self.plugin_manager._plugins.get(plugin_name)
        if not info:
            return

        # Preserve config
        config = info.config.copy()

        # Unload and reload
        await self.plugin_manager.unload_plugin(plugin_name)
        await self.plugin_manager.load_plugin(plugin_name, config)

        # Update last reload time
        info.last_reload = time.time()

    def on_reload(self, callback: Callable[[ReloadEvent], Awaitable[None]]):
        """Register reload event callback"""
        self._reload_callbacks.append(callback)

    def get_watched_plugins(self) -> list[str]:
        """Get list of watched plugin names"""
        return list(self._watched_paths.keys())

    def is_watching(self, plugin_name: str) -> bool:
        """Check if plugin is being watched"""
        return plugin_name in self._watched_paths


# Convenience functions
async def enable_hot_reload(plugin_manager: PluginManager) -> HotReloadManager:
    """Enable hot reload for plugin manager"""
    manager = HotReloadManager(plugin_manager)
    await manager.start()
    return manager


async def disable_hot_reload(manager: HotReloadManager):
    """Disable hot reload"""
    await manager.stop()