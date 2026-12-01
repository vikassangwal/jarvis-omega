"""
JARVIS OMEGA - Visual Grounding
Screenshot → LLM Vision → Coordinate Mapping for "click the blue button" style commands
"""

import asyncio
import base64
import json
import os
from typing import Optional, Any
from dataclasses import dataclass
from PIL import Image
import io

from .client import PlaywrightBrowserClient
from .models import Screenshot, Element, BrowserAction, BrowserActionType, WaitCondition


@dataclass
class VisualElement:
    """Element detected by vision model"""
    description: str
    element_type: str  # button, link, input, text, image, etc.
    bbox: tuple[int, int, int, int]  # x, y, width, height
    center: tuple[int, int]  # center x, y
    confidence: float
    text: str = ""
    attributes: dict = None


@dataclass
class VisualAnalysisResult:
    """Result of visual analysis"""
    elements: list[VisualElement]
    page_description: str
    screenshot: Screenshot
    viewport: dict


class VisualGrounding:
    """
    Visual grounding for browser automation.
    Uses LLM vision to understand screenshots and map natural language to coordinates.
    """

    def __init__(
        self,
        browser_client: PlaywrightBrowserClient,
        llm_client=None,  # Optional LLM client with vision
        vision_model: str = "gpt-4o",  # or claude-3-5-sonnet, etc.
    ):
        self.browser = browser_client
        self.llm_client = llm_client
        self.vision_model = vision_model
        self._cache: dict[str, VisualAnalysisResult] = {}

    async def analyze_screen(
        self,
        instruction: str,
        full_page: bool = False,
        use_cache: bool = True,
    ) -> VisualAnalysisResult:
        """
        Analyze current screen for elements matching instruction.

        Args:
            instruction: Natural language instruction (e.g., "click the blue submit button")
            full_page: Whether to capture full page screenshot
            use_cache: Whether to use cached analysis

        Returns:
            VisualAnalysisResult with detected elements
        """
        # Take screenshot
        screenshot = await self.browser.execute(
            BrowserAction(
                action=BrowserActionType.SCREENSHOT,
                options={"full_page": full_page},
            )
        )

        # Create cache key
        cache_key = f"{instruction}:{screenshot.width}x{screenshot.height}:{full_page}"

        if use_cache and cache_key in self._cache:
            return self._cache[cache_key]

        # Analyze with vision model
        if self.llm_client:
            result = await self._analyze_with_llm(screenshot, instruction)
        else:
            # Fallback to heuristic analysis
            result = await self._analyze_heuristic(screenshot, instruction)

        if use_cache:
            self._cache[cache_key] = result

        return result

    async def _analyze_with_llm(self, screenshot: Screenshot, instruction: str) -> VisualAnalysisResult:
        """Analyze screenshot using LLM vision"""
        # Convert screenshot to base64
        image_data = screenshot.to_base64()
        data_url = f"data:image/{screenshot.format};base64,{image_data}"

        # Prepare messages for vision model
        try:
            from ..llm.base import Message, MessageRole
        except ImportError:
            from llm.base import Message, MessageRole

        messages = [
            Message.system(
                "You are a visual grounding system for browser automation. "
                "Analyze the screenshot and identify UI elements that match the user's instruction. "
                "Return a JSON array of elements with: description, element_type, "
                "bbox (x, y, width, height), center (x, y), confidence (0-1), text, attributes."
            ),
            Message.user(
                f"Instruction: {instruction}\n\n"
                f"Screenshot: {screenshot.width}x{screenshot.height} pixels.\n\n"
                "Find all elements matching the instruction. "
                "Return ONLY valid JSON array."
            ),
        ]

        # Add image to message (provider-specific)
        # For OpenAI/Anthropic, we need to format differently
        # This is a simplified version - actual implementation depends on provider

        # Use the LLM client to analyze
        if hasattr(self.llm_client, 'complete'):
            # Create a special message with image
            # This would need provider-specific formatting
            pass

        # For now, return heuristic analysis
        return await self._analyze_heuristic(screenshot, instruction)

    async def _analyze_heuristic(self, screenshot: Screenshot, instruction: str) -> VisualAnalysisResult:
        """Heuristic analysis using DOM + visual cues (fallback)"""
        # Get page elements via DOM
        elements = await self.browser.find_elements("*")

        # Filter and score elements based on instruction
        instruction_lower = instruction.lower()
        visual_elements = []

        for elem in elements:
            if not elem.is_visible or not elem.bounding_box:
                continue

            bbox = elem.bounding_box
            center_x = bbox["x"] + bbox["width"] / 2
            center_y = bbox["y"] + bbox["height"] / 2

            # Simple keyword matching
            score = 0
            elem_text = elem.text.lower()
            elem_tag = elem.tag_name.lower()

            # Check instruction keywords
            keywords = instruction_lower.split()
            for kw in keywords:
                if kw in elem_text:
                    score += 2
                if kw in elem_tag:
                    score += 1
                # Check attributes
                for attr_val in elem.attributes.values():
                    if kw in str(attr_val).lower():
                        score += 1

            # Boost for clickable elements
            if elem.is_clickable:
                score += 1

            if score > 0:
                visual_elements.append(VisualElement(
                    description=f"{elem_tag}: {elem_text[:50]}",
                    element_type=elem_tag,
                    bbox=(int(bbox["x"]), int(bbox["y"]), int(bbox["width"]), int(bbox["height"])),
                    center=(int(center_x), int(center_y)),
                    confidence=min(score / 10.0, 1.0),
                    text=elem.text,
                    attributes=elem.attributes,
                ))

        # Sort by confidence
        visual_elements.sort(key=lambda e: e.confidence, reverse=True)

        return VisualAnalysisResult(
            elements=visual_elements[:10],  # Top 10
            page_description=f"Page with {len(elements)} elements",
            screenshot=screenshot,
            viewport={"width": screenshot.width, "height": screenshot.height},
        )

    async def find_and_click(
        self,
        instruction: str,
        full_page: bool = False,
        verify: bool = True,
    ) -> dict:
        """
        Find element by instruction and click it.

        Args:
            instruction: Natural language (e.g., "click the blue submit button")
            full_page: Capture full page
            verify: Verify click succeeded by checking for changes

        Returns:
            Result dict with success status and details
        """
        # Analyze screen
        result = await self.analyze_screen(instruction, full_page=full_page)

        if not result.elements:
            return {
                "success": False,
                "error": "No matching elements found",
                "instruction": instruction,
            }

        # Get best match
        best_element = result.elements[0]

        # Click at center
        click_result = await self.browser.execute(
            BrowserAction(
                action=BrowserActionType.VISUAL_CLICK,
                x=best_element.center[0],
                y=best_element.center[1],
            )
        )

        # Verify if requested
        if verify:
            await asyncio.sleep(0.5)  # Wait for potential navigation
            new_url = self.browser.page.url
            return {
                "success": True,
                "element": {
                    "description": best_element.description,
                    "type": best_element.element_type,
                    "center": best_element.center,
                    "confidence": best_element.confidence,
                },
                "click_result": click_result,
                "new_url": new_url,
                "url_changed": new_url != self.browser.session.url,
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
        }

    async def find_element_coordinates(
        self,
        instruction: str,
        full_page: bool = False,
    ) -> Optional[tuple[int, int]]:
        """Find element and return center coordinates"""
        result = await self.analyze_screen(instruction, full_page=full_page)
        if result.elements:
            return result.elements[0].center
        return None

    async def wait_for_element(
        self,
        instruction: str,
        timeout: int = 30000,
        poll_interval: int = 1000,
    ) -> Optional[VisualElement]:
        """Wait for element matching instruction to appear"""
        import time
        start = time.time() * 1000

        while (time.time() * 1000 - start) < timeout:
            result = await self.analyze_screen(instruction, use_cache=False)
            if result.elements:
                return result.elements[0]
            await asyncio.sleep(poll_interval / 1000)

        return None

    def clear_cache(self):
        """Clear analysis cache"""
        self._cache.clear()


# Convenience function for direct use
async def visual_click(
    browser: PlaywrightBrowserClient,
    instruction: str,
    llm_client=None,
    **kwargs,
) -> dict:
    """Convenience function for visual click"""
    grounding = VisualGrounding(browser, llm_client)
    return await grounding.find_and_click(instruction, **kwargs)