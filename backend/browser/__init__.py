"""
JARVIS OMEGA - Browser Automation Package
Playwright-based browser automation with visual grounding
"""

from .client import PlaywrightBrowserClient, BrowserConfig
from .tools import register_browser_tools
from .models import BrowserAction, Element, Screenshot, BrowserSession
from .vision import VisualGrounding
from .session import BrowserSessionManager

__all__ = [
    "PlaywrightBrowserClient",
    "BrowserConfig",
    "register_browser_tools",
    "BrowserAction",
    "Element",
    "Screenshot",
    "BrowserSession",
    "VisualGrounding",
    "BrowserSessionManager",
]