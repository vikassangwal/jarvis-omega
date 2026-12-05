"""
JARVIS OMEGA - Browser Tools
=============================
Built-in tools for browser automation using Playwright:
- Navigate, click, type, scroll
- Extract content, take screenshots
- Handle forms, downloads
- Execute JavaScript
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter
from tools.builtin.file_tools import get_workspace
from security.network_guard import SSRFBlockedError, redact_secrets, validate_outbound_url

logger = logging.getLogger("vega.tools.browser")


# =============================================================================
# BROWSER TOOLS IMPLEMENTATION
# =============================================================================

class BrowserTools:
    """Browser automation tools using Playwright with Chromium sandboxing and per-user/session context isolation."""

    def __init__(self):
        self._browser = None
        self._contexts: dict[tuple[str, str], Any] = {}
        self._pages: dict[tuple[str, str], Any] = {}
        self._playwright = None

    @staticmethod
    def _scope_key(params: dict | None = None) -> tuple[str, str]:
        p = params or {}
        return (
            str(p.get("_user_id") or p.get("user_id") or "default"),
            str(p.get("_session_id") or p.get("session_id") or "default"),
        )

    @staticmethod
    def _is_local_network_permitted() -> bool:
        try:
            from security.security_governance import (
                PermissionCategory,
                PermissionDecision,
                get_security_governance,
            )

            rule = get_security_governance().get_rule(PermissionCategory.LOCAL_NETWORK)
            return rule.decision in (
                PermissionDecision.ALLOW,
                PermissionDecision.ALLOW_SESSION,
                PermissionDecision.ALLOW_TIMED,
            )
        except Exception:
            return False

    async def _get_browser(self, headless: bool = True):
        """Get or create sandboxed Chromium instance."""
        if self._browser and self._browser.is_connected():
            return self._browser

        try:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()
            # Chromium OS sandbox MUST remain enabled (do NOT pass --no-sandbox)
            self._browser = await self._playwright.chromium.launch(
                headless=headless,
                args=[
                    "--disable-dev-shm-usage",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
            )
            return self._browser
        except ImportError:
            raise RuntimeError("Playwright not installed. Run: pip install playwright && playwright install chromium")

    async def _get_context(self, headless: bool = True, viewport: dict = None, scope: tuple[str, str] = ("default", "default")):
        """Get or create isolated browser context bound to (user_id, session_id)."""
        browser = await self._get_browser(headless)

        existing = self._contexts.get(scope)
        if existing is not None:
            return existing

        context = await browser.new_context(
            viewport=viewport or {"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            locale="en-US",
            timezone_id="America/New_York",
        )

        # Enforce SSRF network policy on every navigation and subresource request
        async def _route_guard(route):
            req_url = route.request.url
            if req_url.startswith(("http://", "https://")):
                try:
                    validate_outbound_url(
                        req_url,
                        allow_local=self._is_local_network_permitted(),
                        resolve_dns=True,
                    )
                except SSRFBlockedError:
                    await route.abort()
                    return
            await route.continue_()

        await context.route("**/*", _route_guard)
        context.on("console", lambda msg: logger.debug(f"Browser console [{scope[0]}]: {msg.text}"))
        context.on("pageerror", lambda err: logger.error(f"Page error [{scope[0]}]: {err}"))

        self._contexts[scope] = context
        return context

    async def _get_page(self, headless: bool = True, viewport: dict = None, scope: tuple[str, str] = ("default", "default")):
        """Get or create page inside isolated user/session context."""
        context = await self._get_context(headless, viewport, scope=scope)

        page = self._pages.get(scope)
        if page is not None and not page.is_closed():
            return page

        page = await context.new_page()
        self._pages[scope] = page
        return page

    async def close_scope(self, scope: tuple[str, str]):
        """Close a specific user/session context without touching other sessions."""
        page = self._pages.pop(scope, None)
        if page is not None and not page.is_closed():
            await page.close()
        ctx = self._contexts.pop(scope, None)
        if ctx is not None:
            await ctx.close()

    async def close(self):
        """Close all browser contexts and cleanup."""
        for scope in list(self._contexts.keys()):
            await self.close_scope(scope)
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._browser = None
        self._playwright = None


_browser_tools = BrowserTools()


# =============================================================================
# TOOL WRAPPERS
# =============================================================================

async def browser_navigate(params: dict) -> dict:
    """Navigate to a URL."""
    url = params.get("url", "")
    wait_until = params.get("wait_until", "networkidle")
    timeout = params.get("timeout", 30000)
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    if not url:
        return {"success": False, "error": "URL required"}

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        validated = validate_outbound_url(
            url,
            allow_local=_browser_tools._is_local_network_permitted(),
        )
        page = await _browser_tools._get_page(headless, scope=scope)
        response = await page.goto(validated.url, wait_until=wait_until, timeout=timeout)

        return {
            "success": True,
            "url": page.url,
            "title": await page.title(),
            "status": response.status if response else None,
        }
    except SSRFBlockedError as e:
        return {"success": False, "error": f"SSRF blocked: {e}"}
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_click(params: dict) -> dict:
    """Click an element."""
    selector = params.get("selector", "")
    button = params.get("button", "left")
    click_count = params.get("click_count", 1)
    delay = params.get("delay", 0)
    position = params.get("position")
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    if not selector:
        return {"success": False, "error": "Selector required"}

    try:
        page = await _browser_tools._get_page(headless, scope=scope)

        if position:
            await page.click(selector, button=button, click_count=click_count, delay=delay, position=position)
        else:
            await page.click(selector, button=button, click_count=click_count, delay=delay)

        return {"success": True, "selector": selector}
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_type(params: dict) -> dict:
    """Type text into an element."""
    selector = params.get("selector", "")
    text = params.get("text", "")
    delay = params.get("delay", 50)
    clear = params.get("clear", True)
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    if not selector:
        return {"success": False, "error": "Selector required"}

    try:
        page = await _browser_tools._get_page(headless, scope=scope)

        if clear:
            await page.fill(selector, "")
        await page.type(selector, text, delay=delay)

        return {"success": True, "selector": selector, "length": len(text)}
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_fill(params: dict) -> dict:
    """Fill a form field."""
    selector = params.get("selector", "")
    value = params.get("value", "")
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    if not selector:
        return {"success": False, "error": "Selector required"}

    try:
        page = await _browser_tools._get_page(headless, scope=scope)
        await page.fill(selector, value)

        return {"success": True, "selector": selector, "length": len(value)}
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_scroll(params: dict) -> dict:
    """Scroll the page."""
    direction = params.get("direction", "down")
    amount = params.get("amount", 500)
    selector = params.get("selector")
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    try:
        page = await _browser_tools._get_page(headless, scope=scope)

        if selector:
            await page.locator(selector).scroll_into_view_if_needed()
        else:
            if direction == "down":
                await page.mouse.wheel(0, amount)
            elif direction == "up":
                await page.mouse.wheel(0, -amount)
            elif direction == "left":
                await page.mouse.wheel(-amount, 0)
            elif direction == "right":
                await page.mouse.wheel(amount, 0)

        return {"success": True, "direction": direction}
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_screenshot(params: dict) -> dict:
    """Take a screenshot."""
    output = params.get("output", "screenshot.png")
    full_page = params.get("full_page", False)
    selector = params.get("selector")
    viewport = params.get("viewport")
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    try:
        workspace = get_workspace()
        output_path = workspace.resolve_path(output)
        workspace.ensure_parent(output_path)

        page = await _browser_tools._get_page(headless, viewport, scope=scope)

        if viewport:
            await page.set_viewport_size(viewport)

        if selector:
            element = page.locator(selector)
            await element.screenshot(path=str(output_path))
        else:
            await page.screenshot(path=str(output_path), full_page=full_page)

        return {
            "success": True,
            "path": str(output_path),
            "size": output_path.stat().st_size,
        }
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_extract(params: dict) -> dict:
    """Extract content from page."""
    selectors = params.get("selectors", {})
    attributes = params.get("attributes", {})
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    try:
        page = await _browser_tools._get_page(headless, scope=scope)

        result = {"success": True, "url": page.url, "title": await page.title(), "data": {}}

        for field, selector in selectors.items():
            attr = attributes.get(field, "textContent")
            elements = await page.locator(selector).all()

            if attr == "textContent":
                values = [await el.text_content() for el in elements]
            elif attr == "innerHTML":
                values = [await el.inner_html() for el in elements]
            elif attr == "outerHTML":
                values = [await el.evaluate("el => el.outerHTML") for el in elements]
            else:
                values = [await el.get_attribute(attr) for el in elements]

            result["data"][field] = values[0] if len(values) == 1 else values

        return result
    except Exception as e:
        return {"success": False, "error": str(e)}


async def browser_evaluate(params: dict) -> dict:
    """Execute JavaScript in browser context."""
    script = params.get("script", "")
    args = params.get("args", [])
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    if not script:
        return {"success": False, "error": "Script required"}

    try:
        page = await _browser_tools._get_page(headless, scope=scope)
        result = await page.evaluate(script, *args)

        return {"success": True, "result": result}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def browser_wait(params: dict) -> dict:
    """Wait for condition."""
    condition = params.get("condition", "load")
    selector = params.get("selector")
    timeout = params.get("timeout", 30000)
    state = params.get("state", "visible")
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    try:
        page = await _browser_tools._get_page(headless, scope=scope)

        if condition == "load":
            await page.wait_for_load_state("networkidle", timeout=timeout)
        elif condition == "selector":
            if not selector:
                return {"success": False, "error": "Selector required for wait condition"}
            await page.wait_for_selector(selector, state=state, timeout=timeout)
        elif condition == "function":
            if not selector:
                return {"success": False, "error": "Function required for wait condition"}
            await page.wait_for_function(selector, timeout=timeout)
        elif condition == "url":
            if not selector:
                return {"success": False, "error": "URL pattern required"}
            await page.wait_for_url(selector, timeout=timeout)

        return {"success": True, "condition": condition}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def browser_download(params: dict) -> dict:
    """Handle file download."""
    url = params.get("url", "")
    output = params.get("output", "download")
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    if not url:
        return {"success": False, "error": "URL required"}

    try:
        validated = validate_outbound_url(
            url,
            allow_local=_browser_tools._is_local_network_permitted(),
        )
        workspace = get_workspace()
        output_path = workspace.resolve_path(output)
        workspace.ensure_parent(output_path)

        page = await _browser_tools._get_page(headless, scope=scope)

        async with page.expect_download() as download_info:
            await page.goto(validated.url)

        download = await download_info.value
        await download.save_as(str(output_path))

        return {
            "success": True,
            "path": str(output_path),
            "size": output_path.stat().st_size,
            "filename": download.suggested_filename,
        }
    except (SSRFBlockedError, PermissionError) as e:
        return {"success": False, "error": str(e)}
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_pdf(params: dict) -> dict:
    """Generate PDF from page."""
    output = params.get("output", "page.pdf")
    format = params.get("format", "A4")
    print_background = params.get("print_background", True)
    margin = params.get("margin", {"top": "1cm", "right": "1cm", "bottom": "1cm", "left": "1cm"})
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    try:
        workspace = get_workspace()
        output_path = workspace.resolve_path(output)
        workspace.ensure_parent(output_path)

        page = await _browser_tools._get_page(headless, scope=scope)
        await page.pdf(
            path=str(output_path),
            format=format,
            print_background=print_background,
            margin=margin,
        )

        return {
            "success": True,
            "path": str(output_path),
            "size": output_path.stat().st_size,
        }
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_cookies(params: dict) -> dict:
    """Manage cookies inside the isolated user/session browser context."""
    action = params.get("action", "get")
    cookies = params.get("cookies", [])
    urls = params.get("urls", [])
    headless = params.get("headless", True)
    scope = _browser_tools._scope_key(params)

    try:
        context = await _browser_tools._get_context(headless, scope=scope)

        if action == "get":
            all_cookies = await context.cookies(urls)
            return {"success": True, "cookies": all_cookies}

        elif action == "set":
            await context.add_cookies(cookies)
            return {"success": True, "count": len(cookies)}

        elif action == "clear":
            await context.clear_cookies()
            return {"success": True}

        else:
            return {"success": False, "error": f"Unknown action: {action}"}

    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def browser_close(params: dict) -> dict:
    """Close browser context for the active session (or all if global)."""
    if params.get("_user_id") or params.get("_session_id"):
        await _browser_tools.close_scope(_browser_tools._scope_key(params))
    else:
        await _browser_tools.close()
    return {"success": True, "message": "Browser closed"}


# =============================================================================
# REGISTRATION
# =============================================================================

def register_browser_tools(registry: ToolRegistry) -> None:
    tools = [
        ("browser_navigate", browser_navigate, "Navigate to a URL", [
            ToolParameter("url", "string", "URL to navigate to", required=True),
            ToolParameter("wait_until", "string", "Wait condition: load, domcontentloaded, networkidle", default="networkidle"),
            ToolParameter("timeout", "integer", "Timeout in milliseconds", default=30000),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("browser_click", browser_click, "Click an element", [
            ToolParameter("selector", "string", "CSS selector", required=True),
            ToolParameter("button", "string", "Mouse button: left, right, middle", default="left"),
            ToolParameter("click_count", "integer", "Number of clicks", default=1),
            ToolParameter("delay", "integer", "Delay between clicks (ms)", default=0),
            ToolParameter("position", "object", "Click position: {x, y}"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("browser_type", browser_type, "Type text into an element", [
            ToolParameter("selector", "string", "CSS selector", required=True),
            ToolParameter("text", "string", "Text to type", required=True),
            ToolParameter("delay", "integer", "Delay between keystrokes (ms)", default=50),
            ToolParameter("clear", "boolean", "Clear field first", default=True),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("browser_fill", browser_fill, "Fill a form field", [
            ToolParameter("selector", "string", "CSS selector", required=True),
            ToolParameter("value", "string", "Value to fill", required=True),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("browser_scroll", browser_scroll, "Scroll the page", [
            ToolParameter("direction", "string", "Direction: up, down, left, right", default="down"),
            ToolParameter("amount", "integer", "Scroll amount in pixels", default=500),
            ToolParameter("selector", "string", "Scroll element into view"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("browser_screenshot", browser_screenshot, "Take a screenshot", [
            ToolParameter("output", "string", "Output path", default="screenshot.png"),
            ToolParameter("full_page", "boolean", "Capture full page", default=False),
            ToolParameter("selector", "string", "Screenshot specific element"),
            ToolParameter("viewport", "object", "Viewport size: {width, height}"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("browser_extract", browser_extract, "Extract content from page", [
            ToolParameter("selectors", "object", "Field -> CSS selector mapping", required=True),
            ToolParameter("attributes", "object", "Field -> attribute to extract (textContent, innerHTML, outerHTML, href, etc.)"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("browser_evaluate", browser_evaluate, "Execute JavaScript in browser", [
            ToolParameter("script", "string", "JavaScript code to execute", required=True),
            ToolParameter("args", "array", "Arguments to pass to script"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("browser_wait", browser_wait, "Wait for condition", [
            ToolParameter("condition", "string", "Wait condition: load, selector, function, url", default="load"),
            ToolParameter("selector", "string", "Selector or function for wait"),
            ToolParameter("timeout", "integer", "Timeout in milliseconds", default=30000),
            ToolParameter("state", "string", "Selector state: visible, hidden, attached, detached", default="visible"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("browser_download", browser_download, "Download a file", [
            ToolParameter("url", "string", "Download URL", required=True),
            ToolParameter("output", "string", "Output path", default="download"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("browser_pdf", browser_pdf, "Generate PDF from page", [
            ToolParameter("output", "string", "Output path", default="page.pdf"),
            ToolParameter("format", "string", "Paper format: A4, A3, Letter, Legal", default="A4"),
            ToolParameter("print_background", "boolean", "Print background graphics", default=True),
            ToolParameter("margin", "object", "Page margins"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("browser_cookies", browser_cookies, "Manage cookies", [
            ToolParameter("action", "string", "Action: get, set, clear", default="get"),
            ToolParameter("cookies", "array", "Cookies to set (for set action)"),
            ToolParameter("urls", "array", "URLs to filter cookies (for get action)"),
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("browser_close", browser_close, "Close browser", [
            ToolParameter("headless", "boolean", "Run in headless mode", default=True),
        ], {"requires_approval": False, "sandboxed": True}),
    ]

    for name, func, desc, params, extra in tools:
        metadata = ToolMetadata(
            name=name,
            description=desc,
            category="browser",
            parameters=params,
            returns={"type": "object"},
            sandboxed=extra.get("sandboxed", True),
            requires_approval=extra.get("requires_approval", False),
            tags=["browser", "automation", "playwright"],
        )
        registry.register(name, func, metadata)

    logger.info("Registered browser tools")


__all__ = [
    "register_browser_tools",
    "BrowserTools",
]