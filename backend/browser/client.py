"""
JARVIS OMEGA - Playwright Browser Client
High-level browser automation using Playwright
"""

import asyncio
from datetime import datetime
from pathlib import Path
import uuid
import os
from typing import Optional, Any
from contextlib import asynccontextmanager

try:
    from playwright.async_api import (
        async_playwright,
        Browser,
        BrowserContext,
        Page,
        Playwright,
        ElementHandle,
        Locator,
        Download,
    )
    HAS_PLAYWRIGHT = True
except ImportError:
    async_playwright = None  # type: ignore
    Browser = BrowserContext = Page = Playwright = ElementHandle = Locator = Download = Any  # type: ignore
    HAS_PLAYWRIGHT = False

from .models import (
    BrowserConfig,
    BrowserAction,
    BrowserActionType,
    BrowserSession,
    Element,
    Screenshot,
    ScrapedData,
    WaitCondition,
)


class PlaywrightBrowserClient:
    """Playwright-based browser automation client"""

    def __init__(self, config: Optional[BrowserConfig] = None):
        self.config = config or BrowserConfig()
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._session: Optional[BrowserSession] = None
        self._initialized = False

    async def initialize(self) -> BrowserSession:
        """Initialize browser and create session"""
        if self._initialized:
            return self._session

        self._playwright = await async_playwright().start()

        # Launch browser
        launch_options = {
            "headless": self.config.headless,
            "slow_mo": self.config.slow_mo,
            "devtools": self.config.devtools,
            "args": self.config.args,
            "env": self.config.env,
        }

        if self.config.proxy:
            launch_options["proxy"] = self.config.proxy

        if self.config.browser_type == "chromium":
            self._browser = await self._playwright.chromium.launch(**launch_options)
        elif self.config.browser_type == "firefox":
            self._browser = await self._playwright.firefox.launch(**launch_options)
        elif self.config.browser_type == "webkit":
            self._browser = await self._playwright.webkit.launch(**launch_options)
        else:
            raise ValueError(f"Unknown browser type: {self.config.browser_type}")

        # Create context
        context_options = {
            "viewport": self.config.viewport,
            "user_agent": self.config.user_agent,
            "locale": self.config.locale,
            "timezone_id": self.config.timezone,
            "color_scheme": self.config.color_scheme,
            "reduced_motion": self.config.reduced_motion,
            "forced_colors": self.config.forced_colors,
            "ignore_https_errors": self.config.ignore_https_errors,
            "java_script_enabled": self.config.java_script_enabled,
            "bypass_csp": self.config.bypass_csp,
        }

        if self.config.geolocation:
            context_options["geolocation"] = self.config.geolocation
            context_options["permissions"] = self.config.permissions or ["geolocation"]

        if self.config.record_video_dir:
            context_options["record_video_dir"] = self.config.record_video_dir
            if self.config.record_video_size:
                context_options["record_video_size"] = self.config.record_video_size

        self._context = await self._browser.new_context(**context_options)

        # Create page
        self._page = await self._context.new_page()

        # Set up download handling
        if self.config.downloads_path:
            self._page.on("download", self._handle_download)

        # Set up tracing
        if self.config.trace_dir:
            await self._context.tracing.start(screenshots=True, snapshots=True, sources=True)

        # Create session
        self._session = BrowserSession(
            id=str(uuid.uuid4())[:8],
            browser_type=self.config.browser_type,
            viewport=self.config.viewport,
            user_agent=self.config.user_agent or "",
        )

        self._initialized = True
        return self._session

    async def _handle_download(self, download: Download):
        """Handle file downloads safely within downloads_path"""
        if self.config.downloads_path:
            base_dir = Path(self.config.downloads_path).resolve()
            base_dir.mkdir(parents=True, exist_ok=True)
            safe_name = Path(download.suggested_filename).name or f"download_{uuid.uuid4().hex[:8]}"
            path = (base_dir / safe_name).resolve()
            await download.save_as(str(path))

    @property
    def page(self) -> Page:
        if not self._page:
            raise RuntimeError("Browser not initialized. Call initialize() first.")
        return self._page

    @property
    def context(self) -> BrowserContext:
        if not self._context:
            raise RuntimeError("Browser not initialized. Call initialize() first.")
        return self._context

    @property
    def session(self) -> Optional[BrowserSession]:
        return self._session

    async def execute(self, action: BrowserAction) -> Any:
        """Execute a browser action"""
        if not self._initialized:
            await self.initialize()

        if self._session is not None:
            self._session.last_activity = datetime.now()

        action_map = {
            BrowserActionType.GOTO: self._goto,
            BrowserActionType.CLICK: self._click,
            BrowserActionType.TYPE: self._type,
            BrowserActionType.SCROLL: self._scroll,
            BrowserActionType.SCRAPE: self._scrape,
            BrowserActionType.SCREENSHOT: self._screenshot,
            BrowserActionType.WAIT: self._wait,
            BrowserActionType.EVAL: self._eval,
            BrowserActionType.SELECT: self._select,
            BrowserActionType.HOVER: self._hover,
            BrowserActionType.DOWNLOAD: self._download,
            BrowserActionType.UPLOAD: self._upload,
            BrowserActionType.VISUAL_CLICK: self._visual_click,
            BrowserActionType.BACK: self._back,
            BrowserActionType.FORWARD: self._forward,
            BrowserActionType.REFRESH: self._refresh,
        }

        handler = action_map.get(action.action)
        if not handler:
            raise ValueError(f"Unknown action: {action.action}")

        return await handler(action)

    async def _goto(self, action: BrowserAction) -> dict:
        """Navigate to URL"""
        response = await self.page.goto(
            action.url,
            wait_until=action.wait_condition.value if action.wait_condition else "load",
            timeout=action.wait_timeout,
        )
        self._session.url = self.page.url
        self._session.title = await self.page.title()
        return {
            "url": self.page.url,
            "title": self._session.title,
            "status": response.status if response else None,
        }

    async def _click(self, action: BrowserAction) -> dict:
        """Click element"""
        if action.selector:
            await self.page.click(
                action.selector,
                timeout=action.wait_timeout,
                **action.options,
            )
        elif action.x is not None and action.y is not None:
            await self.page.mouse.click(action.x, action.y, **action.options)
        else:
            raise ValueError("Click requires selector or x,y coordinates")

        return {"success": True, "selector": action.selector, "x": action.x, "y": action.y}

    async def _type(self, action: BrowserAction) -> dict:
        """Type text into element"""
        if not action.selector:
            raise ValueError("Type requires selector")
        if not action.text:
            raise ValueError("Type requires text")

        await self.page.fill(action.selector, action.text, timeout=action.wait_timeout)
        return {"success": True, "selector": action.selector, "text": action.text}

    async def _scroll(self, action: BrowserAction) -> dict:
        """Scroll page"""
        if action.delta_y is not None:
            await self.page.mouse.wheel(0, action.delta_y)
        elif action.selector:
            await self.page.locator(action.selector).scroll_into_view_if_needed()
        else:
            await self.page.evaluate("window.scrollBy(0, window.innerHeight)")

        return {"success": True, "delta_y": action.delta_y}

    async def _scrape(self, action: BrowserAction) -> ScrapedData:
        """Scrape page content"""
        # Wait for page to be ready
        if action.wait_condition:
            await self.page.wait_for_load_state(action.wait_condition.value, timeout=action.wait_timeout)

        html = await self.page.content()
        text = await self.page.inner_text("body")
        title = await self.page.title()
        url = self.page.url

        # Extract links
        links = await self.page.evaluate("""
            () => Array.from(document.querySelectorAll('a[href]')).map(a => ({
                text: a.innerText.trim(),
                href: a.href,
                title: a.title || ''
            }))
        """)

        # Extract images
        images = await self.page.evaluate("""
            () => Array.from(document.querySelectorAll('img[src]')).map(img => ({
                src: img.src,
                alt: img.alt || '',
                width: img.naturalWidth,
                height: img.naturalHeight,
            }))
        """)

        # Extract tables
        tables = await self.page.evaluate("""
            () => Array.from(document.querySelectorAll('table')).map(table => {
                const headers = Array.from(table.querySelectorAll('th')).map(th => th.innerText.trim());
                const rows = Array.from(table.querySelectorAll('tr')).map(tr =>
                    Array.from(tr.querySelectorAll('td, th')).map(td => td.innerText.trim())
                );
                return { headers, rows };
            })
        """)

        # Extract forms
        forms = await self.page.evaluate("""
            () => Array.from(document.querySelectorAll('form')).map(form => {
                const fields = Array.from(form.querySelectorAll('input, select, textarea')).map(f => ({
                    name: f.name,
                    type: f.type || f.tagName.toLowerCase(),
                    value: f.value,
                    placeholder: f.placeholder || '',
                    required: f.required,
                }));
                return { action: form.action, method: form.method, fields };
            })
        """)

        return ScrapedData(
            url=url,
            title=title,
            html=html,
            text=text,
            links=links,
            images=images,
            tables=tables,
            forms=forms,
        )

    async def _screenshot(self, action: BrowserAction) -> Screenshot:
        """Take screenshot"""
        options = {
            "full_page": action.options.get("full_page", False),
            "type": action.options.get("format", "png"),
        }

        if action.selector:
            element = await self.page.wait_for_selector(action.selector, timeout=action.wait_timeout)
            screenshot_bytes = await element.screenshot(**options)
        else:
            screenshot_bytes = await self.page.screenshot(**options)

        # Get dimensions
        if action.options.get("full_page"):
            dimensions = await self.page.evaluate("() => ({width: document.body.scrollWidth, height: document.body.scrollHeight})")
        else:
            dimensions = await self.page.evaluate("() => ({width: window.innerWidth, height: window.innerHeight})")

        return Screenshot(
            data=screenshot_bytes,
            format=options["type"],
            width=dimensions["width"],
            height=dimensions["height"],
            full_page=options["full_page"],
        )

    async def _wait(self, action: BrowserAction) -> dict:
        """Wait for condition"""
        if action.wait_condition == WaitCondition.NETWORK_IDLE:
            await self.page.wait_for_load_state("networkidle", timeout=action.wait_timeout)
        elif action.wait_condition == WaitCondition.DOM_CONTENT_LOADED:
            await self.page.wait_for_load_state("domcontentloaded", timeout=action.wait_timeout)
        elif action.wait_condition == WaitCondition.LOAD:
            await self.page.wait_for_load_state("load", timeout=action.wait_timeout)
        elif action.wait_condition == WaitCondition.ELEMENT_VISIBLE:
            await self.page.wait_for_selector(action.selector, state="visible", timeout=action.wait_timeout)
        elif action.wait_condition == WaitCondition.ELEMENT_HIDDEN:
            await self.page.wait_for_selector(action.selector, state="hidden", timeout=action.wait_timeout)
        elif action.wait_condition == WaitCondition.FUNCTION:
            await self.page.wait_for_function(action.script, timeout=action.wait_timeout)
        else:
            await asyncio.sleep(action.wait_timeout / 1000)

        return {"success": True, "condition": action.wait_condition.value if action.wait_condition else "timeout"}

    async def _eval(self, action: BrowserAction) -> Any:
        """Evaluate JavaScript"""
        if not action.script:
            raise ValueError("Eval requires script")
        result = await self.page.evaluate(action.script)
        return {"result": result}

    async def _select(self, action: BrowserAction) -> dict:
        """Select option from dropdown"""
        if not action.selector:
            raise ValueError("Select requires selector")
        if not action.text:
            raise ValueError("Select requires option text/value")

        await self.page.select_option(action.selector, value=action.text, timeout=action.wait_timeout)
        return {"success": True, "selector": action.selector, "value": action.text}

    async def _hover(self, action: BrowserAction) -> dict:
        """Hover over element"""
        if not action.selector:
            raise ValueError("Hover requires selector")

        await self.page.hover(action.selector, timeout=action.wait_timeout)
        return {"success": True, "selector": action.selector}

    async def _download(self, action: BrowserAction) -> dict:
        """Trigger and wait for download"""
        if not action.selector:
            raise ValueError("Download requires selector")

        async with self.page.expect_download(timeout=action.wait_timeout) as download_info:
            await self.page.click(action.selector)

        download = await download_info.value
        path = ""
        if self.config.downloads_path:
            path = os.path.join(self.config.downloads_path, download.suggested_filename)
            await download.save_as(path)

        return {
            "success": True,
            "filename": download.suggested_filename,
            "url": download.url,
            "path": path,
        }

    async def _upload(self, action: BrowserAction) -> dict:
        """Upload file"""
        if not action.selector:
            raise ValueError("Upload requires selector")
        if not action.text:
            raise ValueError("Upload requires file path")

        await self.page.set_input_files(action.selector, action.text, timeout=action.wait_timeout)
        return {"success": True, "selector": action.selector, "files": action.text}

    async def _visual_click(self, action: BrowserAction) -> dict:
        """Click using visual grounding (coordinates from vision)"""
        if action.x is None or action.y is None:
            raise ValueError("Visual click requires x,y coordinates")

        await self.page.mouse.click(action.x, action.y, **action.options)
        return {"success": True, "x": action.x, "y": action.y, "visual": True}

    async def _back(self, action: BrowserAction) -> dict:
        """Go back"""
        await self.page.go_back(wait_until="load", timeout=action.wait_timeout)
        self._session.url = self.page.url
        self._session.title = await self.page.title()
        return {"url": self.page.url, "title": self._session.title}

    async def _forward(self, action: BrowserAction) -> dict:
        """Go forward"""
        await self.page.go_forward(wait_until="load", timeout=action.wait_timeout)
        self._session.url = self.page.url
        self._session.title = await self.page.title()
        return {"url": self.page.url, "title": self._session.title}

    async def _refresh(self, action: BrowserAction) -> dict:
        """Refresh page"""
        await self.page.reload(wait_until="load", timeout=action.wait_timeout)
        self._session.url = self.page.url
        self._session.title = await self.page.title()
        return {"url": self.page.url, "title": self._session.title}

    async def get_element(self, selector: str) -> Optional[Element]:
        """Get element info"""
        try:
            handle = await self.page.wait_for_selector(selector, timeout=5000)
            if not handle:
                return None

            bounding_box = await handle.bounding_box()
            tag_name = await handle.evaluate("el => el.tagName.toLowerCase()")
            text = await handle.inner_text()
            attributes = await handle.evaluate("""el => {
                const attrs = {};
                for (const attr of el.attributes) {
                    attrs[attr.name] = attr.value;
                }
                return attrs;
            }""")
            is_visible = await handle.is_visible()
            is_clickable = await handle.evaluate("""el => {
                const style = window.getComputedStyle(el);
                return style.display !== 'none' && style.visibility !== 'hidden' && el.offsetWidth > 0 && el.offsetHeight > 0;
            }""")
            is_editable = await handle.evaluate("el => !el.readOnly && !el.disabled && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable)")

            return Element(
                selector=selector,
                tag_name=tag_name,
                text=text,
                attributes=attributes,
                bounding_box=bounding_box,
                is_visible=is_visible,
                is_clickable=is_clickable,
                is_editable=is_editable,
            )
        except Exception:
            return None

    async def find_elements(self, selector: str) -> list[Element]:
        """Find all matching elements"""
        elements = []
        handles = await self.page.query_selector_all(selector)
        for handle in handles:
            try:
                bounding_box = await handle.bounding_box()
                tag_name = await handle.evaluate("el => el.tagName.toLowerCase()")
                text = await handle.inner_text()
                attributes = await handle.evaluate("""el => {
                    const attrs = {};
                    for (const attr of el.attributes) {
                        attrs[attr.name] = attr.value;
                    }
                    return attrs;
                }""")
                is_visible = await handle.is_visible()
                is_clickable = await handle.evaluate("""el => {
                    const style = window.getComputedStyle(el);
                    return style.display !== 'none' && style.visibility !== 'hidden' && el.offsetWidth > 0 && el.offsetHeight > 0;
                }""")

                elements.append(Element(
                    selector=selector,
                    tag_name=tag_name,
                    text=text,
                    attributes=attributes,
                    bounding_box=bounding_box,
                    is_visible=is_visible,
                    is_clickable=is_clickable,
                ))
            except Exception:
                continue
        return elements

    async def close(self):
        """Close browser and cleanup"""
        if self._context:
            if self.config.trace_dir:
                trace_path = os.path.join(self.config.trace_dir, f"trace-{self._session.id}.zip")
                await self._context.tracing.stop(path=trace_path)
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._initialized = False

    async def __aenter__(self):
        await self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()