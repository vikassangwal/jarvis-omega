"""
JARVIS OMEGA - Plugins Package
================================
Official plugins for JARVIS OMEGA:
- Spotify: Music control and discovery
- Smart Home: Home Assistant integration
- Email: Gmail/Outlook management
- Calendar: Google/Outlook calendar
- Notion: Workspace and notes
- Obsidian: Knowledge vault access
"""

from .spotify import SpotifyPlugin, register_spotify_plugin
from .smart_home import SmartHomePlugin, register_smart_home_plugin
from .email_plugin import EmailPlugin, register_email_plugin
from .calendar_plugin import CalendarPlugin, register_calendar_plugin
from .notion_plugin import NotionPlugin, register_notion_plugin
from .obsidian_plugin import ObsidianPlugin, register_obsidian_plugin

from .plugin_loader import PluginLoader, PluginManifest, register_all_plugins

__all__ = [
    # Plugins
    "SpotifyPlugin",
    "SmartHomePlugin",
    "EmailPlugin",
    "CalendarPlugin",
    "NotionPlugin",
    "ObsidianPlugin",

    # Registration
    "register_spotify_plugin",
    "register_smart_home_plugin",
    "register_email_plugin",
    "register_calendar_plugin",
    "register_notion_plugin",
    "register_obsidian_plugin",

    # Loader
    "PluginLoader",
    "PluginManifest",
    "register_all_plugins",
]