"""
JARVIS OMEGA - Screen Reader
=============================
Real-time screen capture, OCR, and UI parsing using mss and OmniParser.
Reads code errors, browser content, chat messages, and any on-screen text.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, AsyncGenerator, Callable, Optional

try:
    import cv2
except ImportError:
    cv2 = None  # type: ignore[assignment]

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore[assignment]

logger = logging.getLogger("jarvis.senses.screen")


# =============================================================================
# SCREEN READER TYPES
# =============================================================================

class CaptureSource(Enum):
    FULL_SCREEN = "full_screen"
    WINDOW = "window"
    REGION = "region"
    MONITOR = "monitor"


@dataclass
class ScreenRegion:
    """Screen capture region."""
    left: int
    top: int
    width: int
    height: int
    monitor: int = 0


@dataclass
class TextRegion:
    """Extracted text region."""
    text: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, w, h
    line_num: int = 0
    block_num: int = 0


@dataclass
class UIElement:
    """Parsed UI element."""
    element_type: str  # button, input, text, link, image, etc.
    text: str
    bbox: tuple[int, int, int, int]
    confidence: float
    attributes: dict = field(default_factory=dict)


@dataclass
class ScreenCapture:
    """Screen capture result."""
    timestamp: float
    frame_id: int
    image: np.ndarray
    source: CaptureSource
    region: ScreenRegion | None = None
    text_regions: list[TextRegion] = field(default_factory=list)
    ui_elements: list[UIElement] = field(default_factory=list)
    processing_time: float = 0.0


# =============================================================================
# SCREEN CAPTURER (MSS)
# =============================================================================

class ScreenCapturer:
    """High-performance screen capture using mss."""

    def __init__(self):
        self._sct = None
        self._monitors = []

    async def initialize(self) -> bool:
        try:
            import mss
            self._sct = mss.mss()
            self._monitors = self._sct.monitors
            logger.info(f"Screen capturer initialized: {len(self._monitors)} monitors")
            return True
        except ImportError:
            logger.warning("mss not installed")
            return False
        except Exception as e:
            logger.error(f"Screen capturer init failed: {e}")
            return False

    def capture(self, region: ScreenRegion | None = None) -> np.ndarray | None:
        """Capture screen region."""
        if self._sct is None:
            return None

        try:
            if region:
                monitor = {
                    "left": region.left,
                    "top": region.top,
                    "width": region.width,
                    "height": region.height,
                }
            else:
                # Capture all monitors
                monitor = self._monitors[0]

            screenshot = self._sct.grab(monitor)
            img = np.array(screenshot)
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
            return img

        except Exception as e:
            logger.error(f"Screen capture error: {e}")
            return None

    def capture_monitor(self, monitor_index: int) -> np.ndarray | None:
        """Capture specific monitor."""
        if monitor_index < len(self._monitors):
            monitor = self._monitors[monitor_index]
            screenshot = self._sct.grab(monitor)
            img = np.array(screenshot)
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
            return img
        return None

    def get_monitors(self) -> list[dict]:
        """Get monitor information."""
        return [
            {
                "index": i,
                "left": m["left"],
                "top": m["top"],
                "width": m["width"],
                "height": m["height"],
            }
            for i, m in enumerate(self._monitors)
        ]


# =============================================================================
# OCR PROCESSOR
# =============================================================================

class ScreenOCR:
    """OCR optimized for screen content."""

    def __init__(self, languages: str = "eng"):
        self.languages = languages
        self._tesseract = None

    async def initialize(self) -> bool:
        try:
            import pytesseract
            self._tesseract = pytesseract
            pytesseract.get_tesseract_version()
            logger.info("Screen OCR initialized")
            return True
        except Exception as e:
            logger.warning(f"Tesseract not available: {e}")
            return False

    def extract_text(self, image: np.ndarray) -> list[TextRegion]:
        """Extract text with positions."""
        if self._tesseract is None:
            return []

        try:
            # Preprocess for better OCR
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            # Increase contrast
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(gray)

            # Get detailed data
            data = self._tesseract.image_to_data(
                enhanced,
                lang=self.languages,
                output_type=self._tesseract.Output.DICT,
            )

            regions = []
            n_boxes = len(data['text'])

            for i in range(n_boxes):
                text = data['text'][i].strip()
                conf = int(data['conf'][i])

                if conf > 30 and text:
                    regions.append(TextRegion(
                        text=text,
                        confidence=conf / 100.0,
                        bbox=(
                            data['left'][i],
                            data['top'][i],
                            data['width'][i],
                            data['height'][i],
                        ),
                        line_num=data['line_num'][i],
                        block_num=data['block_num'][i],
                    ))

            return regions

        except Exception as e:
            logger.error(f"Screen OCR error: {e}")
            return []

    def extract_text_full(self, image: np.ndarray) -> str:
        """Extract all text as single string."""
        if self._tesseract is None:
            return ""

        try:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            text = self._tesseract.image_to_string(gray, lang=self.languages)
            return text.strip()
        except Exception:
            return ""


# =============================================================================
# UI PARSER (OmniParser-style)
# =============================================================================

class UIParser:
    """Parse UI elements from screen using heuristic + ML approach."""

    def __init__(self):
        self._yolo_ui = None
        self._element_types = [
            "button", "input", "link", "text", "image", "icon",
            "menu", "tab", "checkbox", "radio", "dropdown", "slider",
            "progress", "card", "modal", "tooltip", "header", "footer",
        ]

    async def initialize(self) -> bool:
        # Try to load UI detection model
        try:
            from ultralytics import YOLO
            # Would use a specialized UI detection model
            # self._yolo_ui = YOLO("omniparser_icon_detect.pt")
            logger.info("UI Parser initialized (heuristic mode)")
            return True
        except Exception:
            logger.info("UI Parser initialized (heuristic mode only)")
            return True

    def parse_ui(self, image: np.ndarray, text_regions: list[TextRegion]) -> list[UIElement]:
        """Parse UI elements from image and text regions."""
        elements = []

        # Heuristic parsing based on text regions and visual features
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

        # Find contours for potential UI elements
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < 100 or area > 50000:
                continue

            x, y, w, h = cv2.boundingRect(contour)
            aspect_ratio = w / h if h > 0 else 0

            # Classify element type based on shape and text
            element_type = self._classify_element(contour, (x, y, w, h), text_regions, aspect_ratio)

            # Find associated text
            element_text = self._find_associated_text((x, y, w, h), text_regions)

            elements.append(UIElement(
                element_type=element_type,
                text=element_text,
                bbox=(x, y, w, h),
                confidence=0.7,
                attributes={"area": area, "aspect_ratio": aspect_ratio},
            ))

        # Also create elements from text regions directly
        for region in text_regions:
            x, y, w, h = region.bbox
            elements.append(UIElement(
                element_type="text",
                text=region.text,
                bbox=(x, y, w, h),
                confidence=region.confidence,
                attributes={"line_num": region.line_num, "block_num": region.block_num},
            ))

        return elements

    def _classify_element(
        self,
        contour: np.ndarray,
        bbox: tuple[int, int, int, int],
        text_regions: list[TextRegion],
        aspect_ratio: float,
    ) -> str:
        """Classify UI element type."""
        x, y, w, h = bbox
        area = cv2.contourArea(contour)

        # Button-like: rectangular, moderate aspect ratio
        if 0.3 < aspect_ratio < 3.0 and 500 < area < 10000:
            # Check if has button-like text
            for region in text_regions:
                if self._bbox_contains(bbox, region.bbox):
                    text = region.text.lower()
                    if any(kw in text for kw in ["click", "submit", "button", "ok", "cancel", "save", "send"]):
                        return "button"

        # Input-like: wide, short
        if aspect_ratio > 3.0 and h < 50:
            return "input"

        # Link-like: has underline or specific color
        # Simplified
        if aspect_ratio > 2.0:
            return "link"

        # Icon-like: square, small
        if 0.8 < aspect_ratio < 1.2 and area < 1000:
            return "icon"

        return "unknown"

    def _bbox_contains(self, outer: tuple, inner: tuple) -> bool:
        ox, oy, ow, oh = outer
        ix, iy, iw, ih = inner
        return ox <= ix and oy <= iy and (ox + ow) >= (ix + iw) and (oy + oh) >= (iy + ih)

    def _find_associated_text(self, bbox: tuple, text_regions: list[TextRegion]) -> str:
        """Find text associated with UI element."""
        texts = []
        for region in text_regions:
            if self._bbox_contains(bbox, region.bbox) or self._bbox_overlaps(bbox, region.bbox):
                texts.append(region.text)
        return " ".join(texts)

    def _bbox_overlaps(self, a: tuple, b: tuple) -> bool:
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        return not (ax + aw < bx or bx + bw < ax or ay + ah < by or by + bh < ay)


# =============================================================================
# SCREEN READER (MAIN)
# =============================================================================

class ScreenReader:
    """
    Unified screen reading engine combining capture, OCR, and UI parsing.
    """

    def __init__(
        self,
        config: dict | None = None,
        websocket_manager=None,
        event_bus=None,
    ):
        self.config = config or {}
        self.websocket_manager = websocket_manager
        self.event_bus = event_bus

        # Configuration
        self.capture_interval = self.config.get("capture_interval", 1.0)  # seconds
        self.ocr_languages = self.config.get("ocr_languages", "eng")
        self.auto_capture = self.config.get("auto_capture", True)
        self.capture_source = CaptureSource(self.config.get("capture_source", "full_screen"))
        self.capture_region = None
        if "capture_region" in self.config:
            r = self.config["capture_region"]
            self.capture_region = ScreenRegion(r["left"], r["top"], r["width"], r["height"], r.get("monitor", 0))

        # Components
        self.capturer = ScreenCapturer()
        self.ocr = ScreenOCR(languages=self.ocr_languages)
        self.ui_parser = UIParser()

        # State
        self._running = False
        self._capture_task: asyncio.Task | None = None
        self._frame_id = 0
        self._last_capture: ScreenCapture | None = None

        # Callbacks
        self._capture_callback: Callable[[ScreenCapture], Any] | None = None

    async def initialize(self) -> bool:
        """Initialize all components."""
        results = []

        results.append(await self.capturer.initialize())
        results.append(await self.ocr.initialize())
        results.append(await self.ui_parser.initialize())

        success = any(results)
        if success:
            logger.info("ScreenReader initialized")
        return success

    def set_capture_region(self, region: ScreenRegion) -> None:
        self.capture_region = region
        self.capture_source = CaptureSource.REGION

    def set_capture_source(self, source: CaptureSource, monitor: int = 0) -> None:
        self.capture_source = source
        if source == CaptureSource.MONITOR:
            self.capture_region = ScreenRegion(0, 0, 0, 0, monitor)

    async def start(self) -> None:
        """Start continuous screen reading."""
        if self._running:
            return

        self._running = True

        if self.auto_capture:
            self._capture_task = asyncio.create_task(self._capture_loop())

        logger.info("ScreenReader started")

    async def stop(self) -> None:
        """Stop screen reading."""
        self._running = False

        if self._capture_task:
            self._capture_task.cancel()
            try:
                await self._capture_task
            except asyncio.CancelledError:
                pass

        logger.info("ScreenReader stopped")

    async def _capture_loop(self) -> None:
        """Continuous capture and analysis loop."""
        while self._running:
            try:
                start = time.time()

                # Capture screen
                capture = await self.capture_once()

                if capture:
                    # Callback
                    if self._capture_callback:
                        await self._capture_callback(capture)

                    # Broadcast
                    if self.websocket_manager:
                        await self.websocket_manager.broadcast({
                            "type": "screen_capture",
                            "payload": self._capture_to_dict(capture),
                        }, room="screen")

                    # Event
                    if self.event_bus:
                        await self.event_bus.publish_sync(
                            event_type="screen.capture",
                            source="screen_reader",
                            payload=self._capture_to_dict(capture),
                        )

                # Control interval
                elapsed = time.time() - start
                await asyncio.sleep(max(0, self.capture_interval - elapsed))

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Screen capture loop error: {e}")
                await asyncio.sleep(1)

    async def capture_once(self) -> ScreenCapture | None:
        """Capture and analyze screen once."""
        start = time.time()

        # Capture image
        if self.capture_source == CaptureSource.REGION and self.capture_region:
            image = self.capturer.capture(self.capture_region)
        elif self.capture_source == CaptureSource.MONITOR:
            image = self.capturer.capture_monitor(self.capture_region.monitor if self.capture_region else 0)
        else:
            image = self.capturer.capture()

        if image is None:
            return None

        self._frame_id += 1

        # OCR
        text_regions = self.ocr.extract_text(image)

        # UI parsing
        ui_elements = self.ui_parser.parse_ui(image, text_regions)

        capture = ScreenCapture(
            timestamp=time.time(),
            frame_id=self._frame_id,
            image=image,
            source=self.capture_source,
            region=self.capture_region,
            text_regions=text_regions,
            ui_elements=ui_elements,
            processing_time=time.time() - start,
        )

        self._last_capture = capture
        return capture

    def _capture_to_dict(self, capture: ScreenCapture) -> dict:
        return {
            "timestamp": capture.timestamp,
            "frame_id": capture.frame_id,
            "processing_time": capture.processing_time,
            "source": capture.source.value,
            "region": {
                "left": capture.region.left,
                "top": capture.region.top,
                "width": capture.region.width,
                "height": capture.region.height,
            } if capture.region else None,
            "text_regions": [
                {
                    "text": t.text,
                    "confidence": t.confidence,
                    "bbox": t.bbox,
                }
                for t in capture.text_regions
            ],
            "ui_elements": [
                {
                    "type": e.element_type,
                    "text": e.text,
                    "bbox": e.bbox,
                    "confidence": e.confidence,
                }
                for e in capture.ui_elements
            ],
        }

    def set_capture_callback(self, callback: Callable[[ScreenCapture], Any]) -> None:
        self._capture_callback = callback

    def get_last_capture(self) -> ScreenCapture | None:
        return self._last_capture

    def get_text_content(self) -> str:
        """Get all text from last capture as single string."""
        if self._last_capture:
            return " ".join([t.text for t in self._last_capture.text_regions])
        return ""

    def find_text(self, query: str) -> list[TextRegion]:
        """Find text regions matching query."""
        if not self._last_capture:
            return []

        query_lower = query.lower()
        return [
            t for t in self._last_capture.text_regions
            if query_lower in t.text.lower()
        ]

    def find_ui_element(self, element_type: str, text_query: str = "") -> list[UIElement]:
        """Find UI elements by type and optional text."""
        if not self._last_capture:
            return []

        results = [
            e for e in self._last_capture.ui_elements
            if e.element_type == element_type
        ]

        if text_query:
            query_lower = text_query.lower()
            results = [e for e in results if query_lower in e.text.lower()]

        return results

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "capture_interval": self.capture_interval,
            "capture_source": self.capture_source.value,
            "frame_id": self._frame_id,
            "ocr_languages": self.ocr_languages,
            "last_capture_time": self._last_capture.timestamp if self._last_capture else None,
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_screen: ScreenReader | None = None


def get_screen_reader(
    config: dict | None = None,
    websocket_manager=None,
    event_bus=None,
) -> ScreenReader:
    global _global_screen
    if _global_screen is None:
        _global_screen = ScreenReader(config, websocket_manager, event_bus)
    return _global_screen


async def init_screen_reader(
    config: dict | None = None,
    websocket_manager=None,
    event_bus=None,
) -> ScreenReader:
    reader = get_screen_reader(config, websocket_manager, event_bus)
    await reader.initialize()
    return reader


async def shutdown_screen_reader() -> None:
    global _global_screen
    if _global_screen:
        await _global_screen.stop()
        _global_screen = None


__all__ = [
    "ScreenReader",
    "ScreenCapturer",
    "ScreenOCR",
    "UIParser",
    "ScreenCapture",
    "ScreenRegion",
    "TextRegion",
    "UIElement",
    "CaptureSource",
    "get_screen_reader",
    "init_screen_reader",
    "shutdown_screen_reader",
]