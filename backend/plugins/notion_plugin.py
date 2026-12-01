"""
JARVIS OMEGA - Notion Plugin
=============================
Notion integration for workspace, databases, pages, and notes management.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Optional

try:
    import aiohttp
except ImportError:
    aiohttp = None  # type: ignore[assignment]

from .plugin_loader import BasePlugin, PluginManifest, PluginToolMixin
from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("jarvis.plugins.notion")


# =============================================================================
# NOTION CLIENT
# =============================================================================

class NotionClient:
    """Notion API client."""

    BASE_URL = "https://api.notion.com/v1"
    VERSION = "2022-06-28"

    def __init__(self, token: str = ""):
        self.token = token
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def _request(
        self,
        method: str,
        endpoint: str,
        json: dict | None = None,
        params: dict | None = None,
    ) -> dict:
        if not self.token:
            raise RuntimeError("Notion token not configured")

        session = await self._get_session()
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Notion-Version": self.VERSION,
        }

        async with session.request(
            method,
            f"{self.BASE_URL}{endpoint}",
            headers=headers,
            json=json,
            params=params,
        ) as resp:
            if resp.status >= 400:
                error = await resp.text()
                raise RuntimeError(f"Notion API error {resp.status}: {error}")

            if resp.content_type == "application/json":
                return await resp.json()
            return {"status": resp.status}

    # -------------------------------------------------------------------------
    # PAGES
    # -------------------------------------------------------------------------

    async def get_page(self, page_id: str) -> dict:
        return await self._request("GET", f"/pages/{page_id}")

    async def create_page(
        self,
        parent_id: str,
        properties: dict,
        children: list[dict] | None = None,
        icon: dict | None = None,
        cover: dict | None = None,
    ) -> dict:
        parent = {"page_id": parent_id} if not parent_id.startswith("data") else {"database_id": parent_id}
        body = {
            "parent": parent,
            "properties": properties,
        }
        if children:
            body["children"] = children
        if icon:
            body["icon"] = icon
        if cover:
            body["cover"] = cover

        return await self._request("POST", "/pages", json=body)

    async def update_page(
        self,
        page_id: str,
        properties: dict | None = None,
        archived: bool | None = None,
        icon: dict | None = None,
        cover: dict | None = None,
    ) -> dict:
        body = {}
        if properties:
            body["properties"] = properties
        if archived is not None:
            body["archived"] = archived
        if icon:
            body["icon"] = icon
        if cover:
            body["cover"] = cover

        return await self._request("PATCH", f"/pages/{page_id}", json=body)

    async def delete_page(self, page_id: str) -> dict:
        return await self._request("PATCH", f"/pages/{page_id}", json={"archived": True})

    async def get_page_children(self, page_id: str, start_cursor: str | None = None) -> dict:
        params = {}
        if start_cursor:
            params["start_cursor"] = start_cursor
        return await self._request("GET", f"/blocks/{page_id}/children", params=params)

    async def append_block_children(self, block_id: str, children: list[dict]) -> dict:
        return await self._request("PATCH", f"/blocks/{block_id}/children", json={"children": children})

    # -------------------------------------------------------------------------
    # DATABASES
    # -------------------------------------------------------------------------

    async def get_database(self, database_id: str) -> dict:
        return await self._request("GET", f"/databases/{database_id}")

    async def create_database(
        self,
        parent_page_id: str,
        title: str,
        properties: dict,
        icon: dict | None = None,
        cover: dict | None = None,
    ) -> dict:
        body = {
            "parent": {"page_id": parent_page_id},
            "title": [{"type": "text", "text": {"content": title}}],
            "properties": properties,
        }
        if icon:
            body["icon"] = icon
        if cover:
            body["cover"] = cover

        return await self._request("POST", "/databases", json=body)

    async def query_database(
        self,
        database_id: str,
        filter: dict | None = None,
        sorts: list[dict] | None = None,
        page_size: int = 100,
        start_cursor: str | None = None,
    ) -> dict:
        body = {"page_size": page_size}
        if filter:
            body["filter"] = filter
        if sorts:
            body["sorts"] = sorts
        if start_cursor:
            body["start_cursor"] = start_cursor

        return await self._request("POST", f"/databases/{database_id}/query", json=body)

    async def list_databases(self, page_size: int = 100) -> dict:
        return await self._request("GET", "/databases", params={"page_size": page_size})

    # -------------------------------------------------------------------------
    # BLOCKS
    # -------------------------------------------------------------------------

    async def get_block(self, block_id: str) -> dict:
        return await self._request("GET", f"/blocks/{block_id}")

    async def update_block(self, block_id: str, block: dict) -> dict:
        return await self._request("PATCH", f"/blocks/{block_id}", json=block)

    async def delete_block(self, block_id: str) -> dict:
        return await self._request("PATCH", f"/blocks/{block_id}", json={"archived": True})

    # -------------------------------------------------------------------------
    # USERS & SEARCH
    # -------------------------------------------------------------------------

    async def get_user(self, user_id: str) -> dict:
        return await self._request("GET", f"/users/{user_id}")

    async def list_users(self) -> dict:
        return await self._request("GET", "/users")

    async def search(self, query: str, filter: dict | None = None, page_size: int = 10) -> dict:
        body = {"query": query, "page_size": page_size}
        if filter:
            body["filter"] = filter
        return await self._request("POST", "/search", json=body)


# =============================================================================
# NOTION PLUGIN
# =============================================================================

class NotionPlugin(BasePlugin, PluginToolMixin):
    """Notion integration plugin."""

    def __init__(self, config: dict | None = None, tool_registry: ToolRegistry | None = None):
        super().__init__(config, tool_registry)
        self.client = NotionClient(token=self.config.get("token", ""))

    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="notion",
            version="1.0.0",
            description="Notion integration for workspace, databases, pages, and notes management",
            author="JARVIS OMEGA Team",
            keywords=["notion", "workspace", "database", "notes", "productivity"],
            config_schema={
                "type": "object",
                "properties": {
                    "token": {"type": "string", "description": "Notion integration token"},
                },
                "required": ["token"],
            },
            required_permissions=["network", "notes"],
        )

    async def initialize(self) -> bool:
        if not self.config.get("token"):
            self.logger.warning("Notion token not configured")
            return False
        return True

    async def shutdown(self) -> None:
        await self.client.close()

    def register_tools(self, registry: ToolRegistry) -> None:
        """Register Notion tools."""

        async def notion_create_page(params: dict) -> dict:
            parent_id = params.get("parent_id", "")
            properties = params.get("properties", {})
            children = params.get("children")
            icon = params.get("icon")
            cover = params.get("cover")

            if not parent_id or not properties:
                return {"success": False, "error": "parent_id and properties required"}

            return await self.client.create_page(parent_id, properties, children, icon, cover)

        async def notion_update_page(params: dict) -> dict:
            page_id = params.get("page_id", "")
            properties = params.get("properties")
            archived = params.get("archived")
            icon = params.get("icon")
            cover = params.get("cover")

            if not page_id:
                return {"success": False, "error": "page_id required"}

            return await self.client.update_page(page_id, properties, archived, icon, cover)

        async def notion_get_page(params: dict) -> dict:
            page_id = params.get("page_id", "")
            if not page_id:
                return {"success": False, "error": "page_id required"}

            return await self.client.get_page(page_id)

        async def notion_delete_page(params: dict) -> dict:
            page_id = params.get("page_id", "")
            if not page_id:
                return {"success": False, "error": "page_id required"}

            return await self.client.delete_page(page_id)

        async def notion_get_page_children(params: dict) -> dict:
            page_id = params.get("page_id", "")
            start_cursor = params.get("start_cursor")
            if not page_id:
                return {"success": False, "error": "page_id required"}

            return await self.client.get_page_children(page_id, start_cursor)

        async def notion_append_blocks(params: dict) -> dict:
            block_id = params.get("block_id", "")
            children = params.get("children", [])
            if not block_id or not children:
                return {"success": False, "error": "block_id and children required"}

            return await self.client.append_block_children(block_id, children)

        async def notion_create_database(params: dict) -> dict:
            parent_page_id = params.get("parent_page_id", "")
            title = params.get("title", "")
            properties = params.get("properties", {})
            icon = params.get("icon")
            cover = params.get("cover")

            if not parent_page_id or not title or not properties:
                return {"success": False, "error": "parent_page_id, title, and properties required"}

            return await self.client.create_database(parent_page_id, title, properties, icon, cover)

        async def notion_get_database(params: dict) -> dict:
            database_id = params.get("database_id", "")
            if not database_id:
                return {"success": False, "error": "database_id required"}

            return await self.client.get_database(database_id)

        async def notion_query_database(params: dict) -> dict:
            database_id = params.get("database_id", "")
            filter_dict = params.get("filter")
            sorts = params.get("sorts")
            page_size = params.get("page_size", 100)
            start_cursor = params.get("start_cursor")

            if not database_id:
                return {"success": False, "error": "database_id required"}

            return await self.client.query_database(database_id, filter_dict, sorts, page_size, start_cursor)

        async def notion_list_databases(params: dict) -> dict:
            page_size = params.get("page_size", 100)
            return await self.client.list_databases(page_size)

        async def notion_search(params: dict) -> dict:
            query = params.get("query", "")
            filter_dict = params.get("filter")
            page_size = params.get("page_size", 10)

            if not query:
                return {"success": False, "error": "query required"}

            return await self.client.search(query, filter_dict, page_size)

        async def notion_append_blocks(params: dict) -> dict:
            block_id = params.get("block_id", "")
            children = params.get("children", [])
            if not block_id or not children:
                return {"success": False, "error": "block_id and children required"}

            return await self.client.append_block_children(block_id, children)

        async def notion_get_block(params: dict) -> dict:
            block_id = params.get("block_id", "")
            if not block_id:
                return {"success": False, "error": "block_id required"}

            return await self.client.get_block(block_id)

        async def notion_update_block(params: dict) -> dict:
            block_id = params.get("block_id", "")
            block = params.get("block", {})
            if not block_id or not block:
                return {"success": False, "error": "block_id and block required"}

            return await self.client.update_block(block_id, block)

        async def notion_delete_block(params: dict) -> dict:
            block_id = params.get("block_id", "")
            if not block_id:
                return {"success": False, "error": "block_id required"}

            return await self.client.delete_block(block_id)

        async def notion_list_users(params: dict) -> dict:
            return await self.client.list_users()

        async def notion_get_user(params: dict) -> dict:
            user_id = params.get("user_id", "")
            if not user_id:
                return {"success": False, "error": "user_id required"}

            return await self.client.get_user(user_id)

        tools = [
            ("notion_create_page", notion_create_page, "Create page", [
                ToolParameter("parent_id", "string", "Parent page or database ID", required=True),
                ToolParameter("properties", "object", "Page properties", required=True),
                ToolParameter("children", "array", "Block children"),
                ToolParameter("icon", "object", "Page icon"),
                ToolParameter("cover", "object", "Page cover"),
            ]),
            ("notion_update_page", notion_update_page, "Update page", [
                ToolParameter("page_id", "string", "Page ID", required=True),
                ToolParameter("properties", "object", "Page properties"),
                ToolParameter("archived", "boolean", "Archive page"),
                ToolParameter("icon", "object", "Page icon"),
                ToolParameter("cover", "object", "Page cover"),
            ]),
            ("notion_get_page", notion_get_page, "Get page", [
                ToolParameter("page_id", "string", "Page ID", required=True),
            ]),
            ("notion_delete_page", notion_delete_page, "Delete (archive) page", [
                ToolParameter("page_id", "string", "Page ID", required=True),
            ]),
            ("notion_get_page_children", notion_get_page_children, "Get page blocks", [
                ToolParameter("page_id", "string", "Page ID", required=True),
                ToolParameter("start_cursor", "string", "Pagination cursor"),
            ]),
            ("notion_append_blocks", notion_append_blocks, "Append blocks to page", [
                ToolParameter("block_id", "string", "Block ID", required=True),
                ToolParameter("children", "array", "Block children", required=True),
            ]),
            ("notion_create_database", notion_create_database, "Create database", [
                ToolParameter("parent_page_id", "string", "Parent page ID", required=True),
                ToolParameter("title", "string", "Database title", required=True),
                ToolParameter("properties", "object", "Database properties", required=True),
                ToolParameter("icon", "object", "Database icon"),
                ToolParameter("cover", "object", "Database cover"),
            ]),
            ("notion_get_database", notion_get_database, "Get database", [
                ToolParameter("database_id", "string", "Database ID", required=True),
            ]),
            ("notion_query_database", notion_query_database, "Query database", [
                ToolParameter("database_id", "string", "Database ID", required=True),
                ToolParameter("filter", "object", "Filter object"),
                ToolParameter("sorts", "array", "Sort objects"),
                ToolParameter("page_size", "integer", "Page size", default=100),
                ToolParameter("start_cursor", "string", "Pagination cursor"),
            ]),
            ("notion_list_databases", notion_list_databases, "List databases", [
                ToolParameter("page_size", "integer", "Page size", default=100),
            ]),
            ("notion_search", notion_search, "Search Notion", [
                ToolParameter("query", "string", "Search query", required=True),
                ToolParameter("filter", "object", "Filter object"),
                ToolParameter("page_size", "integer", "Results per page", default=10),
            ]),
            ("notion_get_block", notion_get_block, "Get block", [
                ToolParameter("block_id", "string", "Block ID", required=True),
            ]),
            ("notion_update_block", notion_update_block, "Update block", [
                ToolParameter("block_id", "string", "Block ID", required=True),
                ToolParameter("block", "object", "Block data", required=True),
            ]),
            ("notion_delete_block", notion_delete_block, "Delete (archive) block", [
                ToolParameter("block_id", "string", "Block ID", required=True),
            ]),
            ("notion_list_users", notion_list_users, "List workspace users", []),
            ("notion_get_user", notion_get_user, "Get user", [
                ToolParameter("user_id", "string", "User ID", required=True),
            ]),
        ]

        for name, func, desc, params in tools:
            metadata = ToolMetadata(
                name=name,
                description=desc,
                category="notion",
                parameters=params,
                returns={"type": "object"},
                sandboxed=True,
                requires_approval=False,
                tags=["notion", "workspace", "database", "notes"],
            )
            registry.register(name, func, metadata)


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def create_rich_text(text: str, annotations: dict | None = None, href: str | None = None) -> dict:
    """Create rich text object."""
    obj = {"type": "text", "text": {"content": text}}
    if annotations:
        obj["annotations"] = annotations
    if href:
        obj["text"]["link"] = {"url": href}
    return obj

def create_title_property(text: str) -> dict:
    """Create title property."""
    return {"title": [create_rich_text(text)]}

def create_rich_text_property(text: str) -> dict:
    """Create rich text property."""
    return {"rich_text": [create_rich_text(text)]}

def create_number_property(number: float) -> dict:
    """Create number property."""
    return {"number": number}

def create_select_property(name: str) -> dict:
    """Create select property."""
    return {"select": {"name": name}}

def create_multi_select_property(names: list[str]) -> dict:
    """Create multi-select property."""
    return {"multi_select": [{"name": n} for n in names]}

def create_date_property(start: str, end: str | None = None, time_zone: str | None = None) -> dict:
    """Create date property."""
    date_obj = {"start": start}
    if end:
        date_obj["end"] = end
    if time_zone:
        date_obj["time_zone"] = time_zone
    return {"date": date_obj}

def create_checkbox_property(checked: bool) -> dict:
    """Create checkbox property."""
    return {"checkbox": checked}

def create_url_property(url: str) -> dict:
    """Create URL property."""
    return {"url": url}

def create_email_property(email: str) -> dict:
    """Create email property."""
    return {"email": email}

def create_phone_property(phone: str) -> dict:
    """Create phone property."""
    return {"phone_number": phone}

def create_files_property(files: list[dict]) -> dict:
    """Create files property."""
    return {"files": files}

def create_relation_property(ids: list[str]) -> dict:
    """Create relation property."""
    return {"relation": [{"id": id} for id in ids]}

def create_formula_property(expression: str) -> dict:
    """Create formula property."""
    return {"formula": {"expression": expression}}

def create_rollup_property(relation_id: str, rollup_property: str, function: str) -> dict:
    """Create rollup property."""
    return {
        "rollup": {
            "relation_property_name": relation_id,
            "rollup_property_name": rollup_property,
            "function": function,
        }
    }

def create_heading_block(text: str, level: int = 1) -> dict:
    """Create heading block."""
    return {
        "type": f"heading_{level}",
        f"heading_{level}": {"rich_text": [create_rich_text(text)]},
    }

def create_paragraph_block(text: str) -> dict:
    """Create paragraph block."""
    return {
        "type": "paragraph",
        "paragraph": {"rich_text": [create_rich_text(text)]},
    }

def create_bulleted_list_block(text: str) -> dict:
    """Create bulleted list block."""
    return {
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": [create_rich_text(text)]},
    }

def create_numbered_list_block(text: str) -> dict:
    """Create numbered list block."""
    return {
        "type": "numbered_list_item",
        "numbered_list_item": {"rich_text": [create_rich_text(text)]},
    }

def create_to_do_block(text: str, checked: bool = False) -> dict:
    """Create to-do block."""
    return {
        "type": "to_do",
        "to_do": {"rich_text": [create_rich_text(text)], "checked": checked},
    }

def create_code_block(code: str, language: str = "plain text") -> dict:
    """Create code block."""
    return {
        "type": "code",
        "code": {"rich_text": [create_rich_text(code)], "language": language},
    }

def create_divider_block() -> dict:
    """Create divider block."""
    return {"type": "divider", "divider": {}}

def create_quote_block(text: str) -> dict:
    """Create quote block."""
    return {
        "type": "quote",
        "quote": {"rich_text": [create_rich_text(text)]},
    }

def create_callout_block(text: str, icon: str = "💡", color: str = "default") -> dict:
    """Create callout block."""
    return {
        "type": "callout",
        "callout": {"rich_text": [create_rich_text(text)], "icon": {"type": "emoji", "emoji": icon}, "color": color},
    }

def create_image_block(url: str, caption: str | None = None) -> dict:
    """Create image block."""
    return {
        "type": "image",
        "image": {"type": "external", "external": {"url": url}, "caption": [create_rich_text(caption)] if caption else []},
    }

def create_bookmark_block(url: str) -> dict:
    """Create bookmark block."""
    return {"type": "bookmark", "bookmark": {"url": url}}

def create_video_block(url: str) -> dict:
    """Create video block."""
    return {"type": "video", "video": {"type": "external", "external": {"url": url}}}

def create_pdf_block(url: str) -> dict:
    """Create PDF block."""
    return {"type": "pdf", "pdf": {"type": "external", "external": {"url": url}}}

# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "NotionPlugin",
    "NotionClient",
    "register_notion_plugin",

    # Helper functions
    "create_rich_text",
    "create_title_property",
    "create_rich_text_property",
    "create_number_property",
    "create_select_property",
    "create_multi_select_property",
    "create_date_property",
    "create_checkbox_property",
    "create_url_property",
    "create_email_property",
    "create_phone_property",
    "create_files_property",
    "create_relation_property",
    "create_formula_property",
    "create_rollup_property",
    "create_heading_block",
    "create_paragraph_block",
    "create_bulleted_list_block",
    "create_numbered_list_block",
    "create_to_do_block",
    "create_code_block",
    "create_divider_block",
    "create_quote_block",
    "create_callout_block",
    "create_image_block",
    "create_bookmark_block",
    "create_video_block",
    "create_pdf_block",
]