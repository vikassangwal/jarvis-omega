"""
JARVIS OMEGA - Plugin Marketplace
High-level marketplace operations: search, install, update, publish
"""

import asyncio
import shutil
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass

from .registry import PluginRegistry, PluginMarketplace as MarketplaceClient, PluginIndexEntry
from .manifest import PluginManifest, PluginInfo
from .plugin_manager import PluginManager


@dataclass
class InstallResult:
    """Plugin installation result"""
    success: bool
    plugin_name: str
    version: str
    path: str
    error: str = ""
    dependencies_installed: list[str] = None

    def __post_init__(self):
        if self.dependencies_installed is None:
            self.dependencies_installed = []


@dataclass
class UpdateResult:
    """Plugin update result"""
    success: bool
    plugin_name: str
    old_version: str
    new_version: str
    error: str = ""


class PluginMarketplace:
    """
    High-level plugin marketplace operations.
    Integrates registry, manager, and marketplace client.
    """

    def __init__(
        self,
        plugin_manager: PluginManager,
        registry: PluginRegistry = None,
        marketplace_client: MarketplaceClient = None,
    ):
        self.plugin_manager = plugin_manager
        self.registry = registry or plugin_manager._registry
        self.marketplace = marketplace_client or plugin_manager._registry  # type: ignore

    async def search(
        self,
        query: str = "",
        type: str = None,
        category: str = None,
        verified_only: bool = False,
        limit: int = 20,
    ) -> list[PluginIndexEntry]:
        """Search for plugins"""
        from .manifest import PluginType, PluginPermission

        plugin_type = PluginType(type) if type else None
        permission = PluginPermission(category) if category else None  # Note: category != permission

        # Search local registry
        results = self.registry.search(
            query=query,
            type=plugin_type,
            category=category,
            permission=permission,
            verified_only=verified_only,
        )

        # If marketplace client available, also search remote
        try:
            if hasattr(self.marketplace, '_search_remote'):
                remote_results = await self.marketplace.search(query, plugin_type, category)
                # Merge
                seen = set()
                merged = []
                for entry in list(results) + list(remote_results):
                    key = f"{entry.name}@{entry.version}"
                    if key not in seen:
                        seen.add(key)
                        merged.append(entry)
                results = merged
        except Exception:
            pass

        return results[:limit]

    async def get_plugin_info(self, name: str) -> Optional[PluginIndexEntry]:
        """Get detailed plugin information"""
        return self.registry.get_plugin(name)

    async def install(
        self,
        name: str,
        version: str = None,
        config: dict = None,
    ) -> InstallResult:
        """Install plugin from marketplace/registry"""
        try:
            # Install from registry
            info = await self.registry.install_plugin(name, version)

            # Load dependencies first
            deps_installed = []
            for dep in info.manifest.dependencies:
                if not dep.optional:
                    dep_info = self.plugin_manager._plugins.get(dep.name)
                    if not dep_info or not dep_info.loaded:
                        await self.install(dep.name, dep.version)
                        deps_installed.append(dep.name)

            # Load plugin
            loaded_info = await self.plugin_manager.load_plugin(name, config)

            return InstallResult(
                success=True,
                plugin_name=name,
                version=loaded_info.manifest.version,
                path=str(loaded_info.path),
                dependencies_installed=deps_installed,
            )

        except Exception as e:
            return InstallResult(
                success=False,
                plugin_name=name,
                version=version or "unknown",
                path="",
                error=str(e),
            )

    async def uninstall(self, name: str) -> bool:
        """Uninstall plugin"""
        # Unload if loaded
        if name in self.plugin_manager._plugins:
            info = self.plugin_manager._plugins[name]
            if info.loaded:
                await self.plugin_manager.unload_plugin(name)

        # Remove from registry
        await self.registry.remove_plugin(name)

        # Remove plugin directory
        plugin_dir = self.plugin_manager.plugins_dir / name
        if plugin_dir.exists():
            shutil.rmtree(plugin_dir)

        return True

    async def update(self, name: str) -> UpdateResult:
        """Update plugin to latest version"""
        info = self.plugin_manager._plugins.get(name)
        if not info:
            return UpdateResult(
                success=False,
                plugin_name=name,
                old_version="unknown",
                new_version="unknown",
                error="Plugin not installed",
            )

        old_version = info.manifest.version
        latest_version = self.registry.get_latest_version(name)

        if not latest_version or latest_version == old_version:
            return UpdateResult(
                success=False,
                plugin_name=name,
                old_version=old_version,
                new_version=old_version,
                error="Already at latest version",
            )

        try:
            # Backup config
            config = info.config.copy()

            # Uninstall old version
            await self.uninstall(name)

            # Install new version
            result = await self.install(name, latest_version, config)

            if result.success:
                return UpdateResult(
                    success=True,
                    plugin_name=name,
                    old_version=old_version,
                    new_version=latest_version,
                )
            else:
                return UpdateResult(
                    success=False,
                    plugin_name=name,
                    old_version=old_version,
                    new_version=latest_version,
                    error=result.error,
                )

        except Exception as e:
            return UpdateResult(
                success=False,
                plugin_name=name,
                old_version=old_version,
                new_version=latest_version or "unknown",
                error=str(e),
            )

    async def update_all(self) -> list[UpdateResult]:
        """Update all installed plugins"""
        results = []
        for name in self.plugin_manager._plugins:
            if self.plugin_manager._plugins[name].enabled:
                result = await self.update(name)
                results.append(result)
        return results

    async def list_installed(self) -> list[PluginInfo]:
        """List installed plugins"""
        return self.plugin_manager.list_plugins()

    async def list_available_updates(self) -> list[dict]:
        """List plugins with available updates"""
        updates = []
        for name, info in self.plugin_manager._plugins.items():
            latest = self.registry.get_latest_version(name)
            if latest and latest != info.manifest.version:
                updates.append({
                    "name": name,
                    "current_version": info.manifest.version,
                    "latest_version": latest,
                })
        return updates

    async def publish(
        self,
        plugin_path: str,
        api_key: str,
    ) -> dict:
        """Publish plugin to marketplace"""
        path = Path(plugin_path)
        if not path.exists():
            return {"success": False, "error": "Plugin path not found"}

        # Validate manifest
        manifest_path = path / "manifest.json"
        if not manifest_path.exists():
            return {"success": False, "error": "manifest.json not found"}

        manifest = PluginManifest.from_file(manifest_path)
        errors = manifest.validate()
        if errors:
            return {"success": False, "error": f"Manifest validation failed: {errors}"}

        # Publish via marketplace client
        if hasattr(self.marketplace, 'publish_plugin'):
            return await self.marketplace.publish_plugin(path, api_key)

        return {"success": False, "error": "Marketplace publishing not configured"}

    async def create_plugin_template(
        self,
        name: str,
        plugin_type: str = "tool",
        author: str = "",
        description: str = "",
        target_dir: str = "./plugins",
    ) -> Path:
        """Create a new plugin from template"""
        from .manifest import PluginType, PluginPermission

        target_path = Path(target_dir) / name
        target_path.mkdir(parents=True, exist_ok=True)

        # Create manifest
        manifest = PluginManifest(
            name=name,
            version="0.1.0",
            description=description or f"A {plugin_type} plugin for JARVIS OMEGA",
            author=author or "Unknown",
            type=PluginType(plugin_type),
            entry_point="main.py",
            hooks_file="hooks.py",
            permissions=[],
            tools=[],
            agents=[],
        )

        manifest.to_file(target_path / "manifest.json")

        # Create main.py
        main_template = f'''"""
{name} - {manifest.description}
"""

from typing import Any, Dict


async def {name}_tool(param: str) -> Dict[str, Any]:
    """Example tool function"""
    return {{"result": f"Hello from {name}: {{param}}"}}
'''

        (target_path / "main.py").write_text(main_template)

        # Create hooks.py
        hooks_template = f'''"""
{name} - Event hooks
"""

from typing import Any, Dict


async def on_load(data: Dict[str, Any]):
    """Called when plugin is loaded"""
    print(f"{name} loaded with config: {{data.get('config', {{}})}}")


async def on_unload(data: Dict[str, Any]):
    """Called when plugin is unloaded"""
    print(f"{name} unloaded")


async def on_startup(data: Dict[str, Any]):
    """Called on system startup"""
    pass


async def on_shutdown(data: Dict[str, Any]):
    """Called on system shutdown"""
    pass
'''

        (target_path / "hooks.py").write_text(hooks_template)

        # Create README.md
        readme_template = f'''# {name}

{manifest.description}

## Installation

```bash
# Install via JARVIS OMEGA plugin manager
jarvis plugin install {name}
```

## Usage

This plugin provides tools and hooks for JARVIS OMEGA.

## Configuration

No configuration required.

## Author

{author}
'''

        (target_path / "README.md").write_text(readme_template)

        return target_path


# Convenience functions
async def install_plugin(
    name: str,
    version: str = None,
    config: dict = None,
    plugins_dir: str = "./plugins",
) -> InstallResult:
    """Install plugin using global managers"""
    from .plugin_manager import get_plugin_manager, initialize_plugins
    from .registry import get_plugin_registry

    manager = await initialize_plugins(plugins_dir)
    registry = get_plugin_registry()

    marketplace = PluginMarketplace(manager, registry)
    return await marketplace.install(name, version, config)


async def search_plugins(
    query: str = "",
    **kwargs,
) -> list[PluginIndexEntry]:
    """Search plugins using global managers"""
    from .plugin_manager import get_plugin_manager, initialize_plugins
    from .registry import get_plugin_registry

    manager = await initialize_plugins()
    registry = get_plugin_registry()

    marketplace = PluginMarketplace(manager, registry)
    return await marketplace.search(query, **kwargs)