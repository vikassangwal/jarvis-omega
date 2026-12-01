"""
JARVIS OMEGA - Visual Grounding
Screenshot → LLM Vision → Element Detection → Coordinate Mapping
Enables "click the blue button" style natural language browser automation
"""

import asyncio
import base64
import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional
from pathlib import Path
from PIL import Image
import io

from .models import Screenshot
try:
    from ..browser.models import Element, BrowserAction, BrowserActionType
except ImportError:
    Element = Any  # type: ignore
    BrowserAction = Any  # type: ignore
    BrowserActionType = Any  # type: ignore


@dataclass
class VisualElement:
    """UI element detected by vision model"""
    description: str
    element_type: str  # button, link, input, text, image, icon, menu, dropdown, checkbox, radio
    bbox: tuple[int, int, int, int]  # x, y, width, height
    center: tuple[int, int]  # center x, y
    confidence: float  # 0-1
    text: str = ""
    attributes: dict = field(default_factory=dict)
    selector_hint: str = ""  # CSS selector hint for browser automation


@dataclass
class VisualAnalysisResult:
    """Result of visual analysis"""
    elements: list[VisualElement]
    page_description: str
    screenshot: Screenshot
    viewport: dict
    analysis_time: float


class VisualGrounding:
    """
    Visual grounding for browser and desktop automation.
    Uses LLM vision to understand screenshots and map natural language to coordinates.
    """

    def __init__(
        self,
        llm_client=None,  # LLM client with vision capability
        vision_model: str = "gpt-4o",  # or claude-3-5-sonnet, gemini-pro-vision
        cache_ttl: float = 5.0,  # Cache analysis for 5 seconds
    ):
        self.llm_client = llm_client
        self.vision_model = vision_model
        self.cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, VisualAnalysisResult]] = {}

    def set_llm_client(self, client):
        """Set LLM client for vision analysis"""
        self.llm_client = client

    async def analyze_screen(
        self,
        screenshot: Screenshot,
        instruction: str,
        context: dict = None,
        use_cache: bool = True,
    ) -> VisualAnalysisResult:
        """
        Analyze screenshot for elements matching instruction.

        Args:
            screenshot: Screenshot to analyze
            instruction: Natural language instruction (e.g., "click the blue submit button")
            context: Additional context (page URL, previous actions, etc.)
            use_cache: Whether to use cached analysis

        Returns:
            VisualAnalysisResult with detected elements
        """
        start_time = time.time()

        # Create cache key
        cache_key = self._create_cache_key(screenshot, instruction, context)

        if use_cache and cache_key in self._cache:
            cached_time, cached_result = self._cache[cache_key]
            if time.time() - cached_time < self.cache_ttl:
                return cached_result

        # Analyze with vision model
        if self.llm_client:
            result = await self._analyze_with_llm(screenshot, instruction, context)
        else:
            # Fallback to heuristic analysis
            result = await self._analyze_heuristic(screenshot, instruction)

        result.analysis_time = time.time() - start_time

        if use_cache:
            self._cache[cache_key] = (time.time(), result)

        return result

    def _create_cache_key(
        self,
        screenshot: Screenshot,
        instruction: str,
        context: dict = None,
    ) -> str:
        """Create cache key for analysis"""
        import hashlib
        content = f"{instruction}:{screenshot.width}x{screenshot.height}:{context or ''}"
        return hashlib.md5(content.encode()).hexdigest()

    async def _analyze_with_llm(
        self,
        screenshot: Screenshot,
        instruction: str,
        context: dict = None,
    ) -> VisualAnalysisResult:
        """Analyze screenshot using LLM vision"""
        # Convert screenshot to base64
        image_data = screenshot.to_base64()
        data_url = f"data:image/{screenshot.format};base64,{image_data}"

        # Prepare context
        ctx = context or {}
        page_url = ctx.get("page_url", "unknown")
        previous_actions = ctx.get("previous_actions", [])

        # Build prompt
        prompt = self._build_vision_prompt(instruction, page_url, previous_actions)

        # Call LLM with vision
        try:
            from ..llm.base import Message, MessageRole

            messages = [
                Message.system(
                    "You are a visual grounding system for UI automation. "
                    "Analyze the screenshot and identify ALL UI elements that match the user's instruction. "
                    "Return a JSON array of elements with: description, element_type, "
                    "bbox (x, y, width, height), center (x, y), confidence (0-1), text, attributes, selector_hint."
                ),
                Message.user([
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}}
                ]),
            ]

            response = await self.llm_client.complete(messages)

            # Parse JSON response
            elements_data = json.loads(response.content)

            elements = []
            for elem_data in elements_data:
                elements.append(VisualElement(
                    description=elem_data.get("description", ""),
                    element_type=elem_data.get("element_type", "unknown"),
                    bbox=tuple(elem_data.get("bbox", [0, 0, 0, 0])),
                    center=tuple(elem_data.get("center", [0, 0])),
                    confidence=elem_data.get("confidence", 0.5),
                    text=elem_data.get("text", ""),
                    attributes=elem_data.get("attributes", {}),
                    selector_hint=elem_data.get("selector_hint", ""),
                ))

            return VisualAnalysisResult(
                elements=elements,
                page_description=f"Page: {page_url}",
                screenshot=screenshot,
                viewport={"width": screenshot.width, "height": screenshot.height},
                analysis_time=0,
            )

        except Exception as e:
            # Fallback to heuristic
            return await self._analyze_heuristic(screenshot, instruction)

    def _build_vision_prompt(
        self,
        instruction: str,
        page_url: str,
        previous_actions: list,
    ) -> str:
        """Build prompt for vision model"""
        action_context = ""
        if previous_actions:
            action_context = f"\nPrevious actions: {', '.join(previous_actions[-5:])}"

        return f"""Page URL: {page_url}{action_context}

Instruction: "{instruction}"

Find ALL UI elements matching this instruction. Be comprehensive - include buttons, links, inputs, icons, text, etc.

Return ONLY a JSON array. Each element must have:
- description: Human-readable description
- element_type: button|link|input|text|image|icon|menu|dropdown|checkbox|radio|tab|other
- bbox: [x, y, width, height] in pixels
- center: [center_x, center_y] in pixels
- confidence: 0.0-1.0
- text: Visible text content (if any)
- attributes: {{id, class, name, type, placeholder, aria-label, etc.}}
- selector_hint: CSS selector hint for automation (e.g., "button.submit-btn", "#login-form input[name='email']")

Example:
[
  {{
    "description": "Blue submit button at bottom of form",
    "element_type": "button",
    "bbox": [450, 600, 120, 40],
    "center": [510, 620],
    "confidence": 0.95,
    "text": "Submit",
    "attributes": {{"type": "submit", "class": "btn btn-primary"}},
    "selector_hint": "button.btn-primary[type='submit']"
  }}
]"""

    async def _analyze_heuristic(
        self,
        screenshot: Screenshot,
        instruction: str,
    ) -> VisualAnalysisResult:
        """Heuristic analysis using DOM + visual cues (fallback)"""
        # This would integrate with browser client to get DOM elements
        # For now, return empty result
        return VisualAnalysisResult(
            elements=[],
            page_description="Heuristic analysis not fully implemented",
            screenshot=screenshot,
            viewport={"width": screenshot.width, "height": screenshot.height},
            analysis_time=0,
        )

    async def find_and_click(
        self,
        browser_client,
        instruction: str,
        screenshot: Screenshot = None,
        verify: bool = True,
        max_retries: int = 3,
    ) -> dict:
        """
        Find element by instruction and click it.

        Args:
            browser_client: PlaywrightBrowserClient instance
            instruction: Natural language instruction
            screenshot: Optional screenshot (will capture if not provided)
            verify: Verify click succeeded
            max_retries: Max retry attempts

        Returns:
            Result dict with success status and details
        """
        for attempt in range(max_retries):
            # Capture screenshot if not provided
            if screenshot is None:
                screenshot = await browser_client.execute(
                    BrowserAction(action=BrowserActionType.SCREENSHOT)
                )

            # Analyze screen
            result = await self.analyze_screen(screenshot, instruction)

            if not result.elements:
                return {
                    "success": False,
                    "error": "No matching elements found",
                    "instruction": instruction,
                    "attempt": attempt + 1,
                }

            # Get best match
            best_element = result.elements[0]

            # Click at center
            click_result = await browser_client.execute(
                BrowserAction(
                    action=BrowserActionType.VISUAL_CLICK,
                    x=best_element.center[0],
                    y=best_element.center[1],
                )
            )

            # Verify if requested
            if verify:
                await asyncio.sleep(0.5)  # Wait for potential navigation
                new_url = browser_client.page.url
                url_changed = new_url != browser_client.session.url

                return {
                    "success": True,
                    "element": {
                        "description": best_element.description,
                        "type": best_element.element_type,
                        "center": best_element.center,
                        "confidence": best_element.confidence,
                        "selector_hint": best_element.selector_hint,
                    },
                    "click_result": click_result,
                    "new_url": new_url,
                    "url_changed": url_changed,
                    "attempt": attempt + 1,
                }

            return {
                "success": True,
                "element": {
                    "description": best_element.description,
                    "type": best_element.element_type,
                    "center": best_element.center,
                    "confidence": best_element.confidence,
                },
                "click_result": click_result,
                "attempt": attempt + 1,
            }

        return {
            "success": False,
            "error": f"Failed after {max_retries} attempts",
            "instruction": instruction,
        }

    async def find_element_coordinates(
        self,
        screenshot: Screenshot,
        instruction: str,
    ) -> Optional[tuple[int, int]]:
        """Find element and return center coordinates"""
        result = await self.analyze_screen(screenshot, instruction)
        if result.elements:
            return result.elements[0].center
        return None

    async def wait_for_element(
        self,
        browser_client,
        instruction: str,
        timeout: int = 30000,
        poll_interval: int = 1000,
    ) -> Optional[VisualElement]:
        """Wait for element matching instruction to appear"""
        start_time = time.time()

        while (time.time() - start_time) * 1000 < timeout:
            screenshot = await browser_client.execute(
                BrowserAction(action=BrowserActionType.SCREENSHOT)
            )
            result = await self.analyze_screen(screenshot, instruction, use_cache=False)
            if result.elements:
                return result.elements[0]
            await asyncio.sleep(poll_interval / 1000)

        return None

    def clear_cache(self):
        """Clear analysis cache"""
        self._cache.clear()

    def get_cache_stats(self) -> dict:
        """Get cache statistics"""
        return {
            "size": len(self._cache),
            "ttl": self.cache_ttl,
        }


# Convenience function for direct use
async def visual_click(
    browser_client,
    instruction: str,
    llm_client=None,
    **kwargs,
) -> dict:
    """Convenience function for visual click"""
    grounding = VisualGrounding(llm_client)
    return await grounding.find_and_click(browser_client, instruction, **kwargs)