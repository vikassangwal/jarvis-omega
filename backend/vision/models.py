"""
JARVIS OMEGA - Vision Models
Shared data models for vision module
"""

from dataclasses import dataclass, field
from typing import Any, Optional
from datetime import datetime
import base64


@dataclass
class Screenshot:
    """Screenshot data"""
    data: bytes
    format: str = "png"
    width: int = 0
    height: int = 0
    full_page: bool = False
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: dict = field(default_factory=dict)

    def to_base64(self) -> str:
        return base64.b64encode(self.data).decode("utf-8")

    def to_data_url(self) -> str:
        return f"data:image/{self.format};base64,{self.to_base64()}"

    def save(self, path: str):
        with open(path, "wb") as f:
            f.write(self.data)

    @classmethod
    def from_file(cls, path: str) -> "Screenshot":
        with open(path, "rb") as f:
            data = f.read()
        return cls(data=data, format=path.split(".")[-1])

    @classmethod
    def from_pil(cls, image) -> "Screenshot":
        import io
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return cls(
            data=buf.getvalue(),
            format="png",
            width=image.width,
            height=image.height,
        )


@dataclass
class Viewport:
    """Viewport information"""
    width: int
    height: int
    scale: float = 1.0
    scroll_x: int = 0
    scroll_y: int = 0


@dataclass
class VisualElement:
    """UI element detected by vision"""
    element_type: str  # button, link, input, text, image, icon, etc.
    bbox: tuple[int, int, int, int]  # x, y, width, height
    center: tuple[int, int]  # center x, y
    confidence: float
    text: str = ""
    attributes: dict = field(default_factory=dict)
    selector_hint: str = ""
    description: str = ""


@dataclass
class VisualAnalysisResult:
    """Result of visual analysis"""
    elements: list[VisualElement]
    page_description: str
    screenshot: Screenshot
    viewport: Viewport
    analysis_time: float = 0.0


@dataclass
class MobileConfig:
    """Mobile automation configuration"""
    platform: str = "android"  # android, ios
    device_name: str = ""
    platform_version: str = ""
    app_package: str = ""
    app_activity: str = ""
    bundle_id: str = ""
    app_path: str = ""
    appium_url: str = "http://localhost:4723"
    automation_name: str = ""
    no_reset: bool = True
    full_reset: bool = False
    new_command_timeout: int = 300


@dataclass
class MobileElement:
    """Mobile UI element"""
    element_id: str
    selector: str
    selector_type: str
    text: str = ""
    bounds: dict = field(default_factory=dict)
    center: tuple[int, int] = (0, 0)
    enabled: bool = True
    visible: bool = True
    clickable: bool = False
    attributes: dict = field(default_factory=dict)


@dataclass
class MobileActionResult:
    """Result of mobile action"""
    success: bool
    action: str
    element: Optional[MobileElement] = None
    screenshot: Optional[bytes] = None
    error: str = ""
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())


@dataclass
class OCRConfig:
    """OCR configuration"""
    engine: str = "tesseract"  # tesseract, paddleocr, google_vision, aws_textract, azure_vision
    language: str = "eng"
    languages: list[str] = field(default_factory=lambda: ["eng"])
    tesseract_path: str = ""
    tesseract_config: str = "--oem 3 --psm 6"
    paddle_use_angle_cls: bool = True
    paddle_lang: str = "en"


@dataclass
class OCRResult:
    """OCR result"""
    text: str
    confidence: float
    blocks: list[dict] = field(default_factory=list)
    lines: list[dict] = field(default_factory=list)
    words: list[dict] = field(default_factory=list)
    language: str = ""
    processing_time: float = 0.0
    engine: str = ""
    image_size: tuple[int, int] = (0, 0)
    error: str = ""


@dataclass
class GestureConfig:
    """Gesture recognition configuration"""
    tap_max_duration: float = 0.3
    tap_max_distance: float = 20.0
    double_tap_max_interval: float = 0.3
    long_press_min_duration: float = 0.5
    swipe_min_distance: float = 50.0
    swipe_max_duration: float = 1.0
    pinch_min_scale_change: float = 0.1
    rotate_min_angle_change: float = 15.0
    max_touch_points: int = 10


@dataclass
class TouchPoint:
    """Single touch point"""
    x: float
    y: float
    pressure: float = 1.0
    size: float = 1.0
    id: int = 0
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())


@dataclass
class GestureEvent:
    """Gesture event"""
    gesture_type: str
    phase: str  # start, update, end, cancel
    touch_points: list[TouchPoint]
    center: tuple[float, float]
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())
    distance: float = 0.0
    angle: float = 0.0
    scale: float = 1.0
    velocity: float = 0.0
    direction: str = ""
    duration: float = 0.0
    target_element: str = ""
    metadata: dict = field(default_factory=dict)