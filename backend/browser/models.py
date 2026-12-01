"""
JARVIS OMEGA - Browser Models
Data models for browser automation
"""

from dataclasses import dataclass, field
from typing import Optional, Any
from enum import Enum
from datetime import datetime
import base64


class BrowserActionType(str, Enum):
    """Types of browser actions"""
    GOTO = "goto"
    CLICK = "click"
    TYPE = "type"
    SCROLL = "scroll"
    SCRAPE = "scrape"
    SCREENSHOT = "screenshot"
    WAIT = "wait"
    EVAL = "eval"
    SELECT = "select"
    HOVER = "hover"
    DOWNLOAD = "download"
    UPLOAD = "upload"
    VISUAL_CLICK = "visual_click"
    BACK = "back"
    FORWARD = "forward"
    REFRESH = "refresh"


class WaitCondition(str, Enum):
    """Wait conditions"""
    NETWORK_IDLE = "networkidle"
    DOM_CONTENT_LOADED = "domcontentloaded"
    LOAD = "load"
    ELEMENT_VISIBLE = "element_visible"
    ELEMENT_HIDDEN = "element_hidden"
    FUNCTION = "function"


@dataclass
class BrowserAction:
    """Browser action to execute"""
    action: BrowserActionType
    url: Optional[str] = None
    selector: Optional[str] = None
    text: Optional[str] = None
    x: Optional[int] = None
    y: Optional[int] = None
    delta_y: Optional[int] = None
    script: Optional[str] = None
    wait_condition: Optional[WaitCondition] = None
    wait_timeout: int = 30000
    options: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "action": self.action.value,
            "url": self.url,
            "selector": self.selector,
            "text": self.text,
            "x": self.x,
            "y": self.y,
            "delta_y": self.delta_y,
            "script": self.script,
            "wait_condition": self.wait_condition.value if self.wait_condition else None,
            "wait_timeout": self.wait_timeout,
            "options": self.options,
        }


@dataclass
class Element:
    """DOM element representation"""
    selector: str
    tag_name: str
    text: str = ""
    attributes: dict = field(default_factory=dict)
    bounding_box: Optional[dict] = None  # {x, y, width, height}
    is_visible: bool = True
    is_clickable: bool = False
    is_editable: bool = False
    xpath: Optional[str] = None
    css_path: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "selector": self.selector,
            "tag_name": self.tag_name,
            "text": self.text,
            "attributes": self.attributes,
            "bounding_box": self.bounding_box,
            "is_visible": self.is_visible,
            "is_clickable": self.is_clickable,
            "is_editable": self.is_editable,
            "xpath": self.xpath,
            "css_path": self.css_path,
        }


@dataclass
class Screenshot:
    """Screenshot data"""
    data: bytes
    format: str = "png"
    width: int = 0
    height: int = 0
    full_page: bool = False
    timestamp: datetime = field(default_factory=datetime.now)

    def to_base64(self) -> str:
        return base64.b64encode(self.data).decode("utf-8")

    def to_data_url(self) -> str:
        return f"data:image/{self.format};base64,{self.to_base64()}"

    def save(self, path: str):
        with open(path, "wb") as f:
            f.write(self.data)


@dataclass
class BrowserSession:
    """Browser session state"""
    id: str
    browser_type: str  # chromium, firefox, webkit
    url: str = "about:blank"
    title: str = ""
    viewport: dict = field(default_factory=lambda: {"width": 1280, "height": 720})
    user_agent: str = ""
    cookies: list[dict] = field(default_factory=list)
    local_storage: dict = field(default_factory=dict)
    session_storage: dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    last_activity: datetime = field(default_factory=datetime.now)
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "browser_type": self.browser_type,
            "url": self.url,
            "title": self.title,
            "viewport": self.viewport,
            "user_agent": self.user_agent,
            "cookies": self.cookies,
            "local_storage": self.local_storage,
            "session_storage": self.session_storage,
            "created_at": self.created_at.isoformat(),
            "last_activity": self.last_activity.isoformat(),
            "metadata": self.metadata,
        }


@dataclass
class BrowserConfig:
    """Browser configuration"""
    browser_type: str = "chromium"  # chromium, firefox, webkit
    headless: bool = True
    viewport: dict = field(default_factory=lambda: {"width": 1280, "height": 720})
    user_agent: Optional[str] = None
    locale: str = "en-US"
    timezone: str = "UTC"
    permissions: list[str] = field(default_factory=list)
    geolocation: Optional[dict] = None
    color_scheme: str = "light"
    reduced_motion: str = "no-preference"
    forced_colors: str = "none"
    proxy: Optional[dict] = None
    ignore_https_errors: bool = False
    java_script_enabled: bool = True
    bypass_csp: bool = False
    slow_mo: int = 0
    devtools: bool = False
    args: list[str] = field(default_factory=list)
    env: dict = field(default_factory=dict)
    downloads_path: Optional[str] = None
    record_video_dir: Optional[str] = None
    record_video_size: Optional[dict] = None
    trace_dir: Optional[str] = None


@dataclass
class ScrapedData:
    """Scraped page data"""
    url: str
    title: str
    html: str
    text: str
    links: list[dict] = field(default_factory=list)
    images: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    forms: list[dict] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "title": self.title,
            "html": self.html,
            "text": self.text,
            "links": self.links,
            "images": self.images,
            "tables": self.tables,
            "forms": self.forms,
            "metadata": self.metadata,
            "timestamp": self.timestamp.isoformat(),
        }