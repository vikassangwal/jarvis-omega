"""
JARVIS OMEGA - Built-in Tools Package
======================================
"""

from __future__ import annotations

import logging

from tools.tool_registry import ToolRegistry

logger = logging.getLogger("jarvis.tools.builtin")

from .file_tools import (
    register_file_tools,
    WorkspaceManager,
    get_workspace,
    set_workspace_root,
)

from .web_tools import (
    register_web_tools,
    WebTools,
    SearchResult,
)

from .system_tools import (
    register_system_tools,
)

from .browser_tools import (
    register_browser_tools,
    BrowserTools,
)

from .media_tools import (
    register_media_tools,
    MediaProcessor,
)

from .communication_tools import (
    register_communication_tools,
    EmailClient,
    SMSClient,
    PushNotificationClient,
    ChatPlatformClient,
)

from .evolution_tools import (
    register_evolution_tools,
)

def register_all_builtin_tools(registry: ToolRegistry) -> None:
    """Register all built-in tool categories."""
    register_file_tools(registry)
    register_web_tools(registry)
    register_system_tools(registry)
    register_browser_tools(registry)
    register_media_tools(registry)
    register_communication_tools(registry)
    register_evolution_tools(registry)
    logger.info("All built-in tools registered")


__all__ = [
    # File tools
    "register_file_tools",
    "WorkspaceManager",
    "get_workspace",
    "set_workspace_root",

    # Web tools
    "register_web_tools",
    "WebTools",
    "SearchResult",

    # System tools
    "register_system_tools",

    # Browser tools
    "register_browser_tools",
    "BrowserTools",

    # Media tools
    "register_media_tools",
    "MediaProcessor",

    # Communication tools
    "register_communication_tools",
    "EmailClient",
    "SMSClient",
    "PushNotificationClient",
    "ChatPlatformClient",

    # Evolution & RAG tools
    "register_evolution_tools",

    # Combined
    "register_all_builtin_tools",
]