"""
JARVIS OMEGA - Plugin Registry
Plugin discovery, indexing, versioning, and marketplace integration
"""

import asyncio
import json
import hashlib
import time
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass, field
from collections import defaultdict

from .manifest import PluginManifest, PluginInfo, PluginType, PluginPermission


@dataclass
class PluginIndexEntry:
    """Entry in plugin index"""
    name: str
    version: str
    description: str
    author: str
    type: PluginType
    permissions: list[PluginPermission]
    keywords: list[str]
    categories: list[str]
    homepage: str
    repository: str
    download_url: str
    checksum: str
    size: int
    dependencies: list[dict] = field(default_factory=list)
    python_requires: str = ">=3.11"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    downloads: int = 0
    rating: float = 0.0
    verified: bool = False


class PluginRegistry:
    """
    Local plugin registry with marketplace integration.
    Manages plugin index, versions, and installation.
    """

    def __init__(self, registry_dir: str = "./plugin_registry"):
        self.registry_dir = Path(registry_dir)
        self.registry_dir.mkdir(parents=True, exist_ok=True)

        self.index_file = self.registry_dir / "index.json"
        self.cache_dir = self.registry_dir / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self._index: dict[str, list[PluginIndexEntry]] = defaultdict(list)
        self._loaded = False

    async def initialize(self):
        """Load registry index"""
        if self.index_file.exists():
            try:
                with open(self.index_file) as f:
                    data = json.load(f)

                for name, entries in data.items():
                    for entry_data in entries:
                        entry = PluginIndexEntry(
                            name=entry_data["name"],
                            version=entry_data["version"],
                            description=entry_data["description"],
                            author=entry_data["author"],
                            type=PluginType(entry_data["type"]),
                            permissions=[PluginPermission(p) for p in entry_data["permissions"]],
                            keywords=entry_data["keywords"],
                            categories=entry_data["categories"],
                            homepage=entry_data["homepage"],
                            repository=entry_data["repository"],
                            download_url=entry_data["download_url"],
                            checksum=entry_data["checksum"],
                            size=entry_data["size"],
                            dependencies=entry_data.get("dependencies", []),
                            python_requires=entry_data.get("python_requires", ">=3.11"),
                            created_at=entry_data["created_at"],
                            updated_at=entry_data["updated_at"],
                            downloads=entry_data.get("downloads", 0),
                            rating=entry_data.get("rating", 0.0),
                            verified=entry_data.get("verified", False),
                        )
                        self._index[name].append(entry)

                # Sort versions (newest first)
                for name in self._index:
                    self._index[name].sort(key=lambda e: e.version, reverse=True)

                self._loaded = True
            except Exception as e:
                print(f"Failed to load plugin registry: {e}")

    async def save(self):
        """Save registry index"""
        data = {}
        for name, entries in self._index.items():
            data[name] = [
                {
                    "name": e.name,
                    "version": e.version,
                    "description": e.description,
                    "author": e.author,
                    "type": e.type.value,
                    "permissions": [p.value for p in e.permissions],
                    "keywords": e.keywords,
                    "categories": e.categories,
                    "homepage": e.homepage,
                    "repository": e.repository,
                    "download_url": e.download_url,
                    "checksum": e.checksum,
                    "size": e.size,
                    "dependencies": e.dependencies,
                    "python_requires": e.python_requires,
                    "created_at": e.created_at,
                    "updated_at": e.updated_at,
                    "downloads": e.downloads,
                    "rating": e.rating,
                    "verified": e.verified,
                }
                for e in entries
            ]

        with open(self.index_file, "w") as f:
            json.dump(data, f, indent=2)

    def search(
        self,
        query: str = "",
        type: Optional[PluginType] = None,
        category: Optional[str] = None,
        permission: Optional[PluginPermission] = None,
        verified_only: bool = False,
    ) -> list[PluginIndexEntry]:
        """Search plugin index"""
        results = []

        for entries in self._index.values():
            for entry in entries:
                # Only latest version
                if entry != entries[0]:
                    continue

                # Filter by query
                if query:
                    query_lower = query.lower()
                    if not any(query_lower in field.lower() for field in [
                        entry.name, entry.description, entry.author,
                        *entry.keywords, *entry.categories
                    ]):
                        continue

                # Filter by type
                if type and entry.type != type:
                    continue

                # Filter by category
                if category and category not in entry.categories:
                    continue

                # Filter by permission
                if permission and permission not in entry.permissions:
                    continue

                # Filter verified
                if verified_only and not entry.verified:
                    continue

                results.append(entry)

        # Sort by relevance (rating, downloads, recency)
        results.sort(key=lambda e: (e.rating, e.downloads, e.updated_at), reverse=True)
        return results

    def get_plugin(self, name: str, version: str = None) -> Optional[PluginIndexEntry]:
        """Get specific plugin version"""
        entries = self._index.get(name, [])
        if not entries:
            return None

        if version:
            for entry in entries:
                if entry.version == version:
                    return entry
            return None

        return entries[0]  # Latest version

    def get_latest_version(self, name: str) -> Optional[str]:
        """Get latest version of plugin"""
        entries = self._index.get(name, [])
        return entries[0].version if entries else None

    def get_all_versions(self, name: str) -> list[PluginIndexEntry]:
        """Get all versions of plugin"""
        return self._index.get(name, [])

    async def add_plugin(
        self,
        manifest: PluginManifest,
        plugin_path: Path,
        download_url: str = "",
        verified: bool = False,
    ) -> PluginIndexEntry:
        """Add plugin to registry"""
        # Calculate checksum
        checksum = self._calculate_checksum(plugin_path)
        size = self._calculate_size(plugin_path)

        entry = PluginIndexEntry(
            name=manifest.name,
            version=manifest.version,
            description=manifest.description,
            author=manifest.author,
            type=manifest.type,
            permissions=manifest.permissions,
            keywords=manifest.keywords,
            categories=manifest.categories,
            homepage=manifest.homepage,
            repository=manifest.repository,
            download_url=download_url,
            checksum=checksum,
            size=size,
            dependencies=[
                {"name": d.name, "version": d.version, "optional": d.optional}
                for d in manifest.dependencies
            ],
            python_requires=manifest.python_requires,
            verified=verified,
        )

        # Add to index
        self._index[manifest.name].append(entry)
        self._index[manifest.name].sort(key=lambda e: e.version, reverse=True)

        await self.save()
        return entry

    async def remove_plugin(self, name: str, version: str = None) -> bool:
        """Remove plugin from registry"""
        if name not in self._index:
            return False

        if version:
            self._index[name] = [e for e in self._index[name] if e.version != version]
        else:
            del self._index[name]

        await self.save()
        return True

    async def install_plugin(
        self,
        name: str,
        version: str = None,
        target_dir: str = "./plugins",
    ) -> PluginInfo:
        """Install plugin from registry"""
        entry = self.get_plugin(name, version)
        if not entry:
            raise ValueError(f"Plugin not found: {name}@{version or 'latest'}")

        # Download plugin
        if entry.download_url:
            plugin_path = await self._download_plugin(entry, target_dir)
        else:
            # Check cache
            plugin_path = await self._get_cached_plugin(entry)
            if not plugin_path:
                raise RuntimeError(f"No download URL or cached version for {name}")

        # Load manifest
        manifest_path = plugin_path / "manifest.json"
        manifest = PluginManifest.from_file(manifest_path)

        return PluginInfo(manifest=manifest, path=plugin_path, loaded=False)

    async def _download_plugin(self, entry: PluginIndexEntry, target_dir: str) -> Path:
        """Download plugin archive with SSRF validation, size cap, checksum verification, and safe unzip."""
        import aiohttp
        import io
        import zipfile
        from security.network_guard import validate_outbound_url

        validate_outbound_url(entry.download_url, allow_local=False, resolve_dns=True)

        root_dir = Path(target_dir).resolve()
        safe_name = Path(str(entry.name)).name
        if not safe_name or safe_name in (".", "..") or safe_name != entry.name:
            raise ValueError(f"Unsafe plugin name: {entry.name!r}")
        target_path = (root_dir / safe_name).resolve()
        if not target_path.is_relative_to(root_dir):
            raise ValueError(f"Plugin target path escapes plugins directory: {entry.name!r}")
        target_path.mkdir(parents=True, exist_ok=True)

        max_plugin_bytes = 50 * 1024 * 1024  # 50 MB
        timeout = aiohttp.ClientTimeout(total=60)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(entry.download_url, allow_redirects=False) as response:
                if response.status in (301, 302, 303, 307, 308):
                    raise RuntimeError(f"Plugin download redirects are disallowed for security: {response.status}")
                if response.status != 200:
                    raise RuntimeError(f"Failed to download plugin: {response.status}")

                chunks = []
                total = 0
                async for chunk in response.content.iter_chunked(65536):
                    total += len(chunk)
                    if total > max_plugin_bytes:
                        raise RuntimeError("Plugin archive exceeds 50MB security size cap")
                    chunks.append(chunk)
                content = b"".join(chunks)

                # Verify checksum
                actual_checksum = hashlib.sha256(content).hexdigest()
                if not entry.checksum or actual_checksum != entry.checksum:
                    raise RuntimeError("Checksum verification failed")

                # Save to cache
                cache_file = self.cache_dir / f"{safe_name}-{entry.version}.zip"
                cache_file.write_bytes(content)

                with zipfile.ZipFile(io.BytesIO(content)) as zf:
                    self._safe_extract_zip(zf, target_path)

        return target_path

    @staticmethod
    def _safe_extract_zip(zf, target_path: Path) -> None:
        """Safely extract zip archive preventing Zip Slip, symlinks, and decompression bombs."""
        root = target_path.resolve()
        infos = zf.infolist()
        if len(infos) > 1000:
            raise ValueError("Zip archive exceeds maximum 1000 member limit")
        total_uncompressed = 0
        max_uncompressed = 100 * 1024 * 1024
        for member in infos:
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"Unsafe zip symlink member detected: {member.filename}")
            total_uncompressed += max(0, member.file_size)
            if total_uncompressed > max_uncompressed:
                raise ValueError("Zip archive uncompressed size exceeds 100MB cap")
            dest = (root / member.filename).resolve()
            if not dest.is_relative_to(root):
                raise ValueError(f"Unsafe zip member path detected: {member.filename}")
        zf.extractall(root)

    async def _get_cached_plugin(self, entry: PluginIndexEntry) -> Optional[Path]:
        """Get plugin from cache"""
        cache_file = self.cache_dir / f"{entry.name}-{entry.version}.zip"
        if not cache_file.exists():
            return None

        import zipfile

        target_path = self.cache_dir / "extracted" / f"{entry.name}-{entry.version}"
        target_path.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(cache_file) as zf:
            self._safe_extract_zip(zf, target_path)

        return target_path

    def _calculate_checksum(self, path: Path) -> str:
        """Calculate SHA256 checksum of plugin directory"""
        hasher = hashlib.sha256()

        for file_path in sorted(path.rglob("*")):
            if file_path.is_file():
                hasher.update(file_path.read_bytes())

        return hasher.hexdigest()

    def _calculate_size(self, path: Path) -> int:
        """Calculate total size of plugin directory"""
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())

    def get_stats(self) -> dict:
        """Get registry statistics"""
        total_plugins = len(self._index)
        total_versions = sum(len(entries) for entries in self._index.values())

        by_type = defaultdict(int)
        by_category = defaultdict(int)

        for entries in self._index.values():
            for entry in entries:
                by_type[entry.type.value] += 1
                for cat in entry.categories:
                    by_category[cat] += 1

        return {
            "total_plugins": total_plugins,
            "total_versions": total_versions,
            "by_type": dict(by_type),
            "by_category": dict(by_category),
        }


# Marketplace integration
MARKETPLACE_URL = "https://plugins.jarvis-omega.io/api"


class PluginMarketplace:
    """Marketplace client for discovering and installing plugins"""

    def __init__(self, registry: PluginRegistry, api_url: str = MARKETPLACE_URL):
        self.registry = registry
        self.api_url = api_url
        self._session = None

    async def search(
        self,
        query: str = "",
        type: Optional[PluginType] = None,
        category: Optional[str] = None,
        page: int = 1,
        per_page: int = 20,
    ) -> list[PluginIndexEntry]:
        """Search marketplace"""
        # Try local first
        local_results = self.registry.search(query, type, category)

        # Try remote
        try:
            remote_results = await self._search_remote(query, type, category, page, per_page)
            # Merge and deduplicate
            seen = set()
            for entry in local_results + remote_results:
                key = f"{entry.name}@{entry.version}"
                if key not in seen:
                    seen.add(key)
                    yield entry
        except Exception:
            # Fallback to local only
            for entry in local_results:
                yield entry

    async def _search_remote(
        self,
        query: str,
        type: Optional[PluginType],
        category: Optional[str],
        page: int,
        per_page: int,
    ) -> list[PluginIndexEntry]:
        """Search remote marketplace"""
        import aiohttp

        params = {
            "q": query,
            "page": page,
            "per_page": per_page,
        }
        if type:
            params["type"] = type.value
        if category:
            params["category"] = category

        async with aiohttp.ClientSession() as session:
            async with session.get(f"{self.api_url}/plugins/search", params=params) as response:
                if response.status != 200:
                    return []

                data = await response.json()
                results = []

                for item in data.get("plugins", []):
                    entry = PluginIndexEntry(
                        name=item["name"],
                        version=item["version"],
                        description=item["description"],
                        author=item["author"],
                        type=PluginType(item["type"]),
                        permissions=[PluginPermission(p) for p in item["permissions"]],
                        keywords=item["keywords"],
                        categories=item["categories"],
                        homepage=item.get("homepage", ""),
                        repository=item.get("repository", ""),
                        download_url=item["download_url"],
                        checksum=item["checksum"],
                        size=item["size"],
                        dependencies=item.get("dependencies", []),
                        python_requires=item.get("python_requires", ">=3.11"),
                        created_at=item["created_at"],
                        updated_at=item["updated_at"],
                        downloads=item.get("downloads", 0),
                        rating=item.get("rating", 0.0),
                        verified=item.get("verified", False),
                    )
                    results.append(entry)

                return results

    async def get_plugin_details(self, name: str) -> Optional[PluginIndexEntry]:
        """Get detailed plugin info from marketplace"""
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.get(f"{self.api_url}/plugins/{name}") as response:
                if response.status != 200:
                    return None

                item = await response.json()
                return PluginIndexEntry(
                    name=item["name"],
                    version=item["version"],
                    description=item["description"],
                    author=item["author"],
                    type=PluginType(item["type"]),
                    permissions=[PluginPermission(p) for p in item["permissions"]],
                    keywords=item["keywords"],
                    categories=item["categories"],
                    homepage=item.get("homepage", ""),
                    repository=item.get("repository", ""),
                    download_url=item["download_url"],
                    checksum=item["checksum"],
                    size=item["size"],
                    dependencies=item.get("dependencies", []),
                    python_requires=item.get("python_requires", ">=3.11"),
                    created_at=item["created_at"],
                    updated_at=item["updated_at"],
                    downloads=item.get("downloads", 0),
                    rating=item.get("rating", 0.0),
                    verified=item.get("verified", False),
                )

    async def publish_plugin(
        self,
        plugin_path: Path,
        api_key: str,
    ) -> dict:
        """Publish plugin to marketplace"""
        import aiohttp
        import zipfile
        import io

        # Create zip
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_path in plugin_path.rglob("*"):
                if file_path.is_file():
                    arcname = file_path.relative_to(plugin_path)
                    zf.write(file_path, arcname)

        zip_buffer.seek(0)

        # Upload
        data = aiohttp.FormData()
        data.add_field("file", zip_buffer, filename=f"{plugin_path.name}.zip")
        data.add_field("api_key", api_key)

        async with aiohttp.ClientSession() as session:
            async with session.post(f"{self.api_url}/plugins/publish", data=data) as response:
                return await response.json()


# Global registry
_plugin_registry: Optional[PluginRegistry] = None
_plugin_marketplace: Optional[PluginMarketplace] = None


def get_plugin_registry(registry_dir: str = "./plugin_registry") -> PluginRegistry:
    """Get or create global plugin registry"""
    global _plugin_registry
    if _plugin_registry is None:
        _plugin_registry = PluginRegistry(registry_dir)
    return _plugin_registry


def get_plugin_marketplace(registry: PluginRegistry = None) -> PluginMarketplace:
    """Get or create global plugin marketplace"""
    global _plugin_marketplace
    if _plugin_marketplace is None:
        _plugin_marketplace = PluginMarketplace(registry or get_plugin_registry())
    return _plugin_marketplace