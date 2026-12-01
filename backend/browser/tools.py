"""
JARVIS OMEGA - Browser Tools Registration
ToolRegistry integration for browser automation
"""

from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from playwright.async_api import Page
else:
    from .client import Page

from .client import PlaywrightBrowserClient
from .models import (
    BrowserAction,
    BrowserActionType,
    BrowserConfig,
    BrowserSession,
    ScrapedData,
    Screenshot,
    Element,
    WaitCondition,
)


# Global browser client instance
_browser_client: Optional[PlaywrightBrowserClient] = None


def get_browser_client(config: Optional[BrowserConfig] = None) -> PlaywrightBrowserClient:
    """Get or create global browser client"""
    global _browser_client
    if _browser_client is None:
        _browser_client = PlaywrightBrowserClient(config)
    return _browser_client


async def initialize_browser(config: Optional[BrowserConfig] = None) -> BrowserSession:
    """Initialize browser and return session"""
    client = get_browser_client(config)
    return await client.initialize()


async def close_browser():
    """Close global browser client"""
    global _browser_client
    if _browser_client:
        await _browser_client.close()
        _browser_client = None


# Tool implementations for ToolRegistry

async def browser_goto(
    url: str,
    wait_until: str = "load",
    timeout: int = 30000,
) -> dict:
    """Navigate to a URL"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.GOTO,
        url=url,
        wait_condition=WaitCondition(wait_until),
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_click(
    selector: Optional[str] = None,
    x: Optional[int] = None,
    y: Optional[int] = None,
    timeout: int = 30000,
    **options,
) -> dict:
    """Click an element by selector or coordinates"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.CLICK,
        selector=selector,
        x=x,
        y=y,
        wait_timeout=timeout,
        options=options,
    )
    return await client.execute(action)


async def browser_type(
    selector: str,
    text: str,
    timeout: int = 30000,
) -> dict:
    """Type text into an input element"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.TYPE,
        selector=selector,
        text=text,
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_scroll(
    delta_y: Optional[int] = None,
    selector: Optional[str] = None,
) -> dict:
    """Scroll the page or element into view"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.SCROLL,
        delta_y=delta_y,
        selector=selector,
    )
    return await client.execute(action)


async def browser_scrape(
    wait_until: str = "networkidle",
    timeout: int = 30000,
) -> ScrapedData:
    """Scrape current page content"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.SCRAPE,
        wait_condition=WaitCondition(wait_until),
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_screenshot(
    selector: Optional[str] = None,
    full_page: bool = False,
    format: str = "png",
) -> Screenshot:
    """Take a screenshot of page or element"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.SCREENSHOT,
        selector=selector,
        options={"full_page": full_page, "format": format},
    )
    return await client.execute(action)


async def browser_wait(
    condition: str = "networkidle",
    selector: Optional[str] = None,
    timeout: int = 30000,
    script: Optional[str] = None,
) -> dict:
    """Wait for a condition"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.WAIT,
        selector=selector,
        wait_condition=WaitCondition(condition),
        wait_timeout=timeout,
        script=script,
    )
    return await client.execute(action)


async def browser_eval(
    script: str,
) -> Any:
    """Evaluate JavaScript on the page"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.EVAL,
        script=script,
    )
    return await client.execute(action)


async def browser_select(
    selector: str,
    value: str,
    timeout: int = 30000,
) -> dict:
    """Select an option from a dropdown"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.SELECT,
        selector=selector,
        text=value,
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_hover(
    selector: str,
    timeout: int = 30000,
) -> dict:
    """Hover over an element"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.HOVER,
        selector=selector,
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_download(
    selector: str,
    timeout: int = 60000,
) -> dict:
    """Click and wait for download"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.DOWNLOAD,
        selector=selector,
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_upload(
    selector: str,
    file_paths: list[str] | str,
    timeout: int = 30000,
) -> dict:
    """Upload file(s) to an input"""
    client = get_browser_client()
    paths = file_paths if isinstance(file_paths, list) else [file_paths]
    action = BrowserAction(
        action=BrowserActionType.UPLOAD,
        selector=selector,
        text=paths,
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_visual_click(
    x: int,
    y: int,
    **options,
) -> dict:
    """Click at visual coordinates (from vision grounding)"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.VISUAL_CLICK,
        x=x,
        y=y,
        options=options,
    )
    return await client.execute(action)


async def browser_back(
    wait_until: str = "load",
    timeout: int = 30000,
) -> dict:
    """Go back in history"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.BACK,
        wait_condition=WaitCondition(wait_until),
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_forward(
    wait_until: str = "load",
    timeout: int = 30000,
) -> dict:
    """Go forward in history"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.FORWARD,
        wait_condition=WaitCondition(wait_until),
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_refresh(
    wait_until: str = "load",
    timeout: int = 30000,
) -> dict:
    """Refresh the page"""
    client = get_browser_client()
    action = BrowserAction(
        action=BrowserActionType.REFRESH,
        wait_condition=WaitCondition(wait_until),
        wait_timeout=timeout,
    )
    return await client.execute(action)


async def browser_get_element(
    selector: str,
) -> Optional[Element]:
    """Get element information"""
    client = get_browser_client()
    return await client.get_element(selector)


async def browser_find_elements(
    selector: str,
) -> list[Element]:
    """Find all elements matching selector"""
    client = get_browser_client()
    return await client.find_elements(selector)


async def browser_get_session() -> Optional[BrowserSession]:
    """Get current browser session"""
    client = get_browser_client()
    return client.session


def register_browser_tools(tool_registry):
    """Register all browser tools with the ToolRegistry"""
    tools = [
        ("browser_goto", browser_goto, "Navigate to a URL"),
        ("browser_click", browser_click, "Click an element by selector or coordinates"),
        ("browser_type", browser_type, "Type text into an input element"),
        ("browser_scroll", browser_scroll, "Scroll the page or element into view"),
        ("browser_scrape", browser_scrape, "Scrape current page content"),
        ("browser_screenshot", browser_screenshot, "Take a screenshot of page or element"),
        ("browser_wait", browser_wait, "Wait for a condition"),
        ("browser_eval", browser_eval, "Evaluate JavaScript on the page"),
        ("browser_select", browser_select, "Select an option from a dropdown"),
        ("browser_hover", browser_hover, "Hover over an element"),
        ("browser_download", browser_download, "Click and wait for download"),
        ("browser_upload", browser_upload, "Upload file(s) to an input"),
        ("browser_visual_click", browser_visual_click, "Click at visual coordinates from vision"),
        ("browser_back", browser_back, "Go back in history"),
        ("browser_forward", browser_forward, "Go forward in history"),
        ("browser_refresh", browser_refresh, "Refresh the page"),
        ("browser_get_element", browser_get_element, "Get element information"),
        ("browser_find_elements", browser_find_elements, "Find all elements matching selector"),
        ("browser_get_session", browser_get_session, "Get current browser session"),
    ]

    try:
        from ..tools.tool_registry import ToolMetadata
    except ImportError:
        from tools.tool_registry import ToolMetadata

    for name, func, description in tools:
        tool_registry.register(
            name,
            func,
            ToolMetadata(name=name, description=description, category="browser"),
        )

    return tools