"""
JARVIS OMEGA - Obsidian Plugin
===============================
Obsidian integration for local knowledge vault access, search, and management.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from .plugin_loader import BasePlugin, PluginManifest, PluginToolMixin
from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("jarvis.plugins.obsidian")


# =============================================================================
# OBSIDIAN CLIENT
# =============================================================================

@dataclass
class ObsidianConfig:
    vault_path: str = ""
    api_port: int = 27123
    api_token: str = ""
    use_local_api: bool = False


class ObsidianClient:
    """Obsidian vault access via Local REST API or direct file system."""

    def __init__(self, config: ObsidianConfig):
        self.config = config
        self._session: Optional[Any] = None
        self._vault_path = Path(config.vault_path).expanduser() if config.vault_path else None
        self._api_available = False
        self._file_index: dict[str, dict] = {}
        self._indexed = False

    async def initialize(self) -> bool:
        """Initialize Obsidian client."""
        # Try local REST API first
        if self.config.use_local_api and self.config.api_token:
            try:
                import aiohttp
                self._session = aiohttp.ClientSession()
                headers = {"Authorization": f"Bearer {self.config.api_token}"}
                async with self._session.get(
                    f"http://localhost:{self.config.api_port}/health",
                    headers=headers,
                ) as resp:
                    if resp.status == 200:
                        self._api_available = True
                        logger.info("Obsidian Local REST API connected")
            except Exception:
                pass

        # Fallback to file system
        if self._vault_path and self._vault_path.exists():
            await self._build_file_index()
            logger.info(f"Obsidian vault indexed: {len(self._file_index)} files")
            return True

        return False

    async def close(self) -> None:
        if self._session:
            await self._session.close()

    async def _build_file_index(self) -> None:
        """Build index of all markdown files in vault."""
        self._file_index = {}
        if not self._vault_path:
            return

        for md_file in self._vault_path.rglob("*.md"):
            try:
                rel_path = md_file.relative_to(self._vault_path)
                stat = md_file.stat()
                content = md_file.read_text(encoding="utf-8", errors="ignore")

                # Extract frontmatter
                frontmatter, body = self._parse_frontmatter(content)

                # Extract links
                links = self._extract_links(body)

                # Extract tags
                tags = self._extract_tags(body, frontmatter)

                self._file_index[str(rel_path)] = {
                    "path": str(rel_path),
                    "absolute_path": str(md_file),
                    "name": md_file.stem,
                    "content": body,
                    "raw_content": content,
                    "frontmatter": frontmatter,
                    "links": links,
                    "tags": tags,
                    "size": stat.st_size,
                    "created": stat.st_ctime,
                    "modified": stat.st_mtime,
                    "word_count": len(body.split()),
                }
            except Exception as e:
                logger.warning(f"Failed to index {md_file}: {e}")

        self._indexed = True

    def _parse_frontmatter(self, content: str) -> tuple[dict, str]:
        """Parse YAML frontmatter."""
        if content.startswith("---"):
            try:
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    import yaml
                    frontmatter = yaml.safe_load(parts[1]) or {}
                    body = parts[2].lstrip()
                    return frontmatter, body
            except Exception:
                pass
        return {}, content

    def _extract_links(self, content: str) -> list[dict]:
        """Extract wiki-links and markdown links."""
        links = []

        # Wiki-links [[page]] or [[page|alias]]
        wiki_links = re.findall(r'\[\[([^\]]+)\]\]', content)
        for link in wiki_links:
            parts = link.split("|", 1)
            links.append({
                "type": "wikilink",
                "target": parts[0].strip(),
                "alias": parts[1].strip() if len(parts) > 1 else None,
            })

        # Markdown links [text](url)
        md_links = re.findall(r'\[([^\]]+)\]\(([^)]+)\)', content)
        for text, url in md_links:
            links.append({
                "type": "markdown",
                "target": url,
                "text": text,
            })

        return links

    def _extract_tags(self, content: str, frontmatter: dict) -> list[str]:
        """Extract tags from content and frontmatter."""
        tags = set()

        # Frontmatter tags
        if "tags" in frontmatter:
            fm_tags = frontmatter["tags"]
            if isinstance(fm_tags, list):
                tags.update(fm_tags)
            elif isinstance(fm_tags, str):
                tags.update([t.strip() for t in fm_tags.split(",")])

        # Inline tags #tag
        inline_tags = re.findall(r'#(\w[\w/-]*)', content)
        tags.update(inline_tags)

        return list(tags)

    # -------------------------------------------------------------------------
    # API METHODS
    # -------------------------------------------------------------------------

    async def _api_request(self, method: str, endpoint: str, json: dict | None = None) -> dict:
        if not self._api_available:
            raise RuntimeError("Obsidian Local REST API not available")

        import aiohttp
        if self._session is None:
            self._session = aiohttp.ClientSession()

        headers = {"Authorization": f"Bearer {self.config.api_token}"}
        async with self._session.request(
            method,
            f"http://localhost:{self.config.api_port}{endpoint}",
            headers=headers,
            json=json,
        ) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"Obsidian API error {resp.status}: {await resp.text()}")
            return await resp.json()

    # -------------------------------------------------------------------------
    # VAULT OPERATIONS
    # -------------------------------------------------------------------------

    def get_file(self, path: str) -> dict | None:
        """Get file by path."""
        return self._file_index.get(path)

    def search_files(
        self,
        query: str,
        limit: int = 50,
        tags: list[str] | None = None,
    ) -> list[dict]:
        """Search files by content, name, or tags."""
        query_lower = query.lower()
        results = []

        for path, file_info in self._file_index.items():
            if tags and not any(tag in file_info["tags"] for tag in tags):
                continue

            # Search in name, content, tags
            searchable = f"{file_info['name']} {file_info['content']} {' '.join(file_info['tags'])}".lower()
            if query_lower in searchable:
                results.append(file_info)

        # Sort by relevance (exact name matches first)
        results.sort(
            key=lambda f: (
                query_lower not in f["name"].lower(),
                query_lower not in " ".join(f["tags"]).lower(),
                -f["modified"],
            )
        )

        return results[:limit]

    def get_file_content(self, path: str) -> str | None:
        """Get full file content."""
        file_info = self._file_index.get(path)
        return file_info["content"] if file_info else None

    def get_file_metadata(self, path: str) -> dict | None:
        """Get file metadata."""
        file_info = self._file_index.get(path)
        if not file_info:
            return None
        return {
            "path": file_info["path"],
            "name": file_info["name"],
            "frontmatter": file_info["frontmatter"],
            "tags": file_info["tags"],
            "links": file_info["links"],
            "size": file_info["size"],
            "created": file_info["created"],
            "modified": file_info["modified"],
            "word_count": file_info["word_count"],
        }

    def list_files(
        self,
        folder: str = "",
        limit: int = 100,
        sort_by: str = "modified",
    ) -> list[dict]:
        """List files in folder."""
        files = []
        folder_path = folder.strip("/") if folder else ""

        for path, file_info in self._file_index.items():
            if folder_path and not path.startswith(folder_path + "/"):
                continue
            files.append(file_info)

        if sort_by == "modified":
            files.sort(key=lambda f: f["modified"], reverse=True)
        elif sort_by == "created":
            files.sort(key=lambda f: f["created"], reverse=True)
        elif sort_by == "name":
            files.sort(key=lambda f: f["name"])
        elif sort_by == "size":
            files.sort(key=lambda f: f["size"], reverse=True)

        return files[:limit]

    def get_backlinks(self, target_path: str) -> list[dict]:
        """Get files that link to target."""
        backlinks = []
        for path, file_info in self._file_index.items():
            for link in file_info["links"]:
                if link["type"] == "wikilink" and link["target"] == Path(target_path).stem:
                    backlinks.append({
                        "source": path,
                        "alias": link.get("alias"),
                    })
        return backlinks

    def get_outgoing_links(self, path: str) -> list[dict]:
        """Get outgoing links from file."""
        file_info = self._file_index.get(path)
        return file_info["links"] if file_info else []

    def get_tags(self) -> dict[str, int]:
        """Get all tags with counts."""
        tag_counts = {}
        for file_info in self._file_index.values():
            for tag in file_info["tags"]:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
        return dict(sorted(tag_counts.items(), key=lambda x: x[1], reverse=True))

    def get_graph_data(self) -> dict:
        """Get graph data for visualization."""
        nodes = []
        edges = []

        for path, file_info in self._file_index.items():
            nodes.append({
                "id": path,
                "label": file_info["name"],
                "tags": file_info["tags"],
                "size": min(file_info["word_count"] // 100 + 5, 50),
            })

            for link in file_info["links"]:
                if link["type"] == "wikilink":
                    target_path = None
                    # Find target file
                    for p, f in self._file_index.items():
                        if f["name"] == link["target"] or p == link["target"]:
                            target_path = p
                            break
                    if target_path:
                        edges.append({
                            "source": path,
                            "target": target_path,
                            "type": "wikilink",
                        })

        return {"nodes": nodes, "edges": edges}

    # -------------------------------------------------------------------------
    # FILE OPERATIONS
    # -------------------------------------------------------------------------

    def _resolve_vault_path(self, rel_path: str) -> Path:
        """Canonicalize a relative path strictly inside the Obsidian vault root."""
        if not self._vault_path:
            raise ValueError("Obsidian vault path is not configured")
        vault_root = Path(self._vault_path).resolve()
        candidate = (vault_root / str(rel_path or "")).resolve()
        if not candidate.is_relative_to(vault_root) or candidate == vault_root:
            raise PermissionError(f"Obsidian path escapes vault root: {rel_path!r}")
        return candidate

    def create_file(self, path: str, content: str, frontmatter: dict | None = None) -> bool:
        """Create new file strictly inside vault."""
        if not self._vault_path:
            return False

        try:
            file_path = self._resolve_vault_path(path)
            file_path.parent.mkdir(parents=True, exist_ok=True)

            if frontmatter:
                import yaml
                content = "---\n" + yaml.dump(frontmatter) + "---\n\n" + content

            file_path.write_text(content, encoding="utf-8")
            asyncio.create_task(self._build_file_index())
            return True
        except Exception as e:
            logger.error(f"Create file failed: {e}")
            return False

    def update_file(self, path: str, content: str, frontmatter: dict | None = None) -> bool:
        """Update file content."""
        return self.create_file(path, content, frontmatter)

    def delete_file(self, path: str) -> bool:
        """Delete file strictly inside vault."""
        if not self._vault_path:
            return False

        try:
            file_path = self._resolve_vault_path(path)
            file_path.unlink()
            asyncio.create_task(self._build_file_index())
            return True
        except Exception as e:
            logger.error(f"Delete file failed: {e}")
            return False

    def move_file(self, source: str, destination: str) -> bool:
        """Move/rename file strictly inside vault."""
        if not self._vault_path:
            return False

        try:
            src_path = self._resolve_vault_path(source)
            dst_path = self._resolve_vault_path(destination)
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            src_path.rename(dst_path)
            asyncio.create_task(self._build_file_index())
            return True
        except Exception as e:
            logger.error(f"Move file failed: {e}")
            return False

    def get_daily_note(self, date: str | None = None) -> dict | None:
        """Get daily note by date."""
        if not date:
            date = time.strftime("%Y-%m-%d")
        # Try common daily note formats
        for fmt in ["%Y-%m-%d", "%Y%m%d", "%Y-%m-%d"]:
            try:
                date_str = time.strftime(fmt, time.strptime(date, "%Y-%m-%d"))
            except ValueError:
                continue
            for path in [f"Daily Notes/{date_str}.md", f"daily/{date_str}.md", f"{date_str}.md"]:
                file_info = self.get_file(path)
                if file_info:
                    return file_info
        return None

    def get_vault_stats(self) -> dict:
        """Get vault statistics."""
        total_files = len(self._file_index)
        total_words = sum(f["word_count"] for f in self._file_index.values())
        total_size = sum(f["size"] for f in self._file_index.values())
        total_links = sum(len(f["links"]) for f in self._file_index.values())
        all_tags = set()
        for f in self._file_index.values():
            all_tags.update(f["tags"])

        return {
            "total_files": total_files,
            "total_words": total_words,
            "total_size_bytes": total_size,
            "total_links": total_links,
            "unique_tags": len(all_tags),
            "api_available": self._api_available,
        }


# =============================================================================
# OBSIDIAN PLUGIN
# =============================================================================

class ObsidianPlugin(BasePlugin, PluginToolMixin):
    """Obsidian integration plugin."""

    def __init__(self, config: dict | None = None, tool_registry: ToolRegistry | None = None):
        super().__init__(config, tool_registry)
        self.client = ObsidianClient(ObsidianConfig(
            vault_path=self.config.get("vault_path", ""),
            api_port=self.config.get("api_port", 27123),
            api_token=self.config.get("api_token", ""),
            use_local_api=self.config.get("use_local_api", False),
        ))

    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="obsidian",
            version="1.0.0",
            description="Obsidian integration for local knowledge vault access, search, and management",
            author="JARVIS OMEGA Team",
            keywords=["obsidian", "vault", "notes", "knowledge", "markdown", "pkm"],
            config_schema={
                "type": "object",
                "properties": {
                    "vault_path": {"type": "string", "description": "Path to Obsidian vault"},
                    "api_port": {"type": "integer", "default": 27123},
                    "api_token": {"type": "string", "description": "Local REST API token"},
                    "use_local_api": {"type": "boolean", "default": False},
                },
                "required": ["vault_path"],
            },
            required_permissions=["filesystem", "notes"],
        )

    async def initialize(self) -> bool:
        return await self.client.initialize()

    async def shutdown(self) -> None:
        await self.client.close()

    def register_tools(self, registry: ToolRegistry) -> None:
        """Register Obsidian tools."""

        async def obsidian_search(params: dict) -> dict:
            query = params.get("query", "")
            limit = params.get("limit", 50)
            tags = params.get("tags")

            if not query:
                return {"success": False, "error": "query required"}

            results = self.client.search_files(query, limit, tags)
            return {"success": True, "results": results, "count": len(results)}

        async def obsidian_get_file(params: dict) -> dict:
            path = params.get("path", "")
            if not path:
                return {"success": False, "error": "path required"}

            file_info = self.client.get_file(path)
            if not file_info:
                return {"success": False, "error": "File not found"}

            return {"success": True, "file": file_info}

        async def obsidian_get_content(params: dict) -> dict:
            path = params.get("path", "")
            if not path:
                return {"success": False, "error": "path required"}

            content = self.client.get_file_content(path)
            if content is None:
                return {"success": False, "error": "File not found"}

            return {"success": True, "content": content}

        async def obsidian_get_metadata(params: dict) -> dict:
            path = params.get("path", "")
            if not path:
                return {"success": False, "error": "path required"}

            metadata = self.client.get_file_metadata(path)
            if not metadata:
                return {"success": False, "error": "File not found"}

            return {"success": True, "metadata": metadata}

        async def obsidian_list_files(params: dict) -> dict:
            folder = params.get("folder", "")
            limit = params.get("limit", 100)
            sort_by = params.get("sort_by", "modified")

            files = self.client.list_files(folder, limit, sort_by)
            return {"success": True, "files": files, "count": len(files)}

        async def obsidian_get_backlinks(params: dict) -> dict:
            target = params.get("target", "")
            if not target:
                return {"success": False, "error": "target required"}

            backlinks = self.client.get_backlinks(target)
            return {"success": True, "backlinks": backlinks, "count": len(backlinks)}

        async def obsidian_get_outgoing_links(params: dict) -> dict:
            path = params.get("path", "")
            if not path:
                return {"success": False, "error": "path required"}

            links = self.client.get_outgoing_links(path)
            return {"success": True, "links": links}

        async def obsidian_get_tags(params: dict) -> dict:
            tags = self.client.get_tags()
            return {"success": True, "tags": tags, "count": len(tags)}

        async def obsidian_get_graph(params: dict) -> dict:
            graph = self.client.get_graph_data()
            return {"success": True, "graph": graph}

        async def obsidian_get_vault_stats(params: dict) -> dict:
            stats = self.client.get_vault_stats()
            return {"success": True, "stats": stats}

        async def obsidian_create_file(params: dict) -> dict:
            path = params.get("path", "")
            content = params.get("content", "")
            frontmatter = params.get("frontmatter")

            if not path:
                return {"success": False, "error": "path required"}

            success = self.client.create_file(path, content, frontmatter)
            return {"success": success}

        async def obsidian_update_file(params: dict) -> dict:
            path = params.get("path", "")
            content = params.get("content", "")
            frontmatter = params.get("frontmatter")

            if not path:
                return {"success": False, "error": "path required"}

            success = self.client.update_file(path, content, frontmatter)
            return {"success": success}

        async def obsidian_delete_file(params: dict) -> dict:
            path = params.get("path", "")
            if not path:
                return {"success": False, "error": "path required"}

            success = self.client.delete_file(path)
            return {"success": success}

        async def obsidian_move_file(params: dict) -> dict:
            source = params.get("source", "")
            destination = params.get("destination", "")

            if not source or not destination:
                return {"success": False, "error": "source and destination required"}

            success = self.client.move_file(source, destination)
            return {"success": success}

        async def obsidian_get_daily_note(params: dict) -> dict:
            date = params.get("date")
            note = self.client.get_daily_note(date)
            return {"success": True, "note": note} if note else {"success": False, "error": "Daily note not found"}

        async def obsidian_get_recent(params: dict) -> dict:
            limit = params.get("limit", 10)
            files = self.client.list_files(sort_by="modified", limit=limit)
            return {"success": True, "files": files, "count": len(files)}

        async def obsidian_tag_search(params: dict) -> dict:
            tag = params.get("tag", "")
            limit = params.get("limit", 50)

            if not tag:
                return {"success": False, "error": "tag required"}

            results = self.client.search_files("", limit, tags=[tag])
            return {"success": True, "results": results, "count": len(results)}

        async def obsidian_get_folder_structure(params: dict) -> dict:
            folder = params.get("folder", "")
            limit = params.get("limit", 100)

            files = self.client.list_files(folder, limit=limit)
            # Build tree structure
            tree = {}
            for f in files:
                parts = f["path"].split("/")
                current = tree
                for part in parts[:-1]:
                    if part not in current:
                        current[part] = {}
                    current = current[part]
                current[parts[-1]] = f

            return {"success": True, "structure": tree}

        tools = [
            ("obsidian_search", obsidian_search, "Search vault", [
                ToolParameter("query", "string", "Search query", required=True),
                ToolParameter("limit", "integer", "Max results", default=50),
                ToolParameter("tags", "array", "Filter by tags"),
            ]),
            ("obsidian_get_file", obsidian_get_file, "Get file info", [
                ToolParameter("path", "string", "File path", required=True),
            ]),
            ("obsidian_get_content", obsidian_get_content, "Get file content", [
                ToolParameter("path", "string", "File path", required=True),
            ]),
            ("obsidian_get_metadata", obsidian_get_metadata, "Get file metadata", [
                ToolParameter("path", "string", "File path", required=True),
            ]),
            ("obsidian_list_files", obsidian_list_files, "List files", [
                ToolParameter("folder", "string", "Folder path"),
                ToolParameter("limit", "integer", "Max results", default=100),
                ToolParameter("sort_by", "string", "Sort by: modified, created, name, size", default="modified"),
            ]),
            ("obsidian_get_backlinks", obsidian_get_backlinks, "Get backlinks", [
                ToolParameter("target", "string", "Target file or page name", required=True),
            ]),
            ("obsidian_get_outgoing_links", obsidian_get_outgoing_links, "Get outgoing links", [
                ToolParameter("path", "string", "File path", required=True),
            ]),
            ("obsidian_get_tags", obsidian_get_tags, "Get all tags", []),
            ("obsidian_get_graph", obsidian_get_graph, "Get vault graph", []),
            ("obsidian_get_vault_stats", obsidian_get_vault_stats, "Get vault statistics", []),
            ("obsidian_create_file", obsidian_create_file, "Create file", [
                ToolParameter("path", "string", "File path", required=True),
                ToolParameter("content", "string", "File content", default=""),
                ToolParameter("frontmatter", "object", "Frontmatter data"),
            ]),
            ("obsidian_update_file", obsidian_update_file, "Update file", [
                ToolParameter("path", "string", "File path", required=True),
                ToolParameter("content", "string", "File content"),
                ToolParameter("frontmatter", "object", "Frontmatter data"),
            ]),
            ("obsidian_delete_file", obsidian_delete_file, "Delete file", [
                ToolParameter("path", "string", "File path", required=True),
            ]),
            ("obsidian_move_file", obsidian_move_file, "Move/rename file", [
                ToolParameter("source", "string", "Source path", required=True),
                ToolParameter("destination", "string", "Destination path", required=True),
            ]),
            ("obsidian_get_daily_note", obsidian_get_daily_note, "Get daily note", [
                ToolParameter("date", "string", "Date (YYYY-MM-DD)"),
            ]),
            ("obsidian_get_recent", obsidian_get_recent, "Get recent files", [
                ToolParameter("limit", "integer", "Max results", default=10),
            ]),
            ("obsidian_tag_search", obsidian_tag_search, "Search by tag", [
                ToolParameter("tag", "string", "Tag name", required=True),
                ToolParameter("limit", "integer", "Max results", default=50),
            ]),
            ("obsidian_get_folder_structure", obsidian_get_folder_structure, "Get folder tree", [
                ToolParameter("folder", "string", "Folder path"),
                ToolParameter("limit", "integer", "Max files", default=100),
            ]),
        ]

        for name, func, desc, params in tools:
            metadata = ToolMetadata(
                name=name,
                description=desc,
                category="obsidian",
                parameters=params,
                returns={"type": "object"},
                sandboxed=True,
                requires_approval=False,
                tags=["obsidian", "vault", "notes", "markdown", "pkm"],
            )
            registry.register(name, func, metadata)


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "ObsidianPlugin",
    "ObsidianClient",
    "ObsidianConfig",
    "register_obsidian_plugin",
]