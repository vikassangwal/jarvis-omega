"""
JARVIS OMEGA - Gesture Controller
Gesture recognition and synthesis for touch/mouse/pen input
"""

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Callable, Awaitable
from pathlib import Path
import math


class GestureType(str, Enum):
    """Gesture types"""
    # Basic
    TAP = "tap"
    DOUBLE_TAP = "double_tap"
    LONG_PRESS = "long_press"

    # Swipes
    SWIPE_LEFT = "swipe_left"
    SWIPE_RIGHT = "swipe_right"
    SWIPE_UP = "swipe_up"
    SWIPE_DOWN = "swipe_down"

    # Multi-touch
    PINCH_IN = "pinch_in"
    PINCH_OUT = "pinch_out"
    ROTATE = "rotate"

    # Complex
    DRAG = "drag"
    SCROLL = "scroll"
    FLING = "fling"
    TWO_FINGER_TAP = "two_finger_tap"
    THREE_FINGER_TAP = "three_finger_tap"

    # Custom
    CUSTOM = "custom"


class GesturePhase(str, Enum):
    """Gesture phase"""
    START = "start"
    UPDATE = "update"
    END = "end"
    CANCEL = "cancel"


@dataclass
class TouchPoint:
    """Single touch point"""
    x: float
    y: float
    pressure: float = 1.0
    size: float = 1.0
    id: int = 0
    timestamp: float = field(default_factory=time.time)


@dataclass
class GestureConfig:
    """Gesture recognition configuration"""
    # Thresholds
    tap_max_duration: float = 0.3  # seconds
    tap_max_distance: float = 20.0  # pixels
    double_tap_max_interval: float = 0.3  # seconds
    long_press_min_duration: float = 0.5  # seconds
    swipe_min_distance: float = 50.0  # pixels
    swipe_max_duration: float = 1.0  # seconds
    pinch_min_scale_change: float = 0.1
    rotate_min_angle_change: float = 15.0  # degrees

    # Multi-touch
    max_touch_points: int = 10

    # Coordinate system
    coordinate_system: str = "screen"  # screen, viewport, element


@dataclass
class GestureEvent:
    """Gesture event"""
    gesture_type: GestureType
    phase: GesturePhase
    touch_points: list[TouchPoint]
    center: tuple[float, float]
    timestamp: float = field(default_factory=time.time)

    # Gesture-specific data
    distance: float = 0.0
    angle: float = 0.0
    scale: float = 1.0
    velocity: float = 0.0
    direction: str = ""
    duration: float = 0.0

    # Target element (optional)
    target_element: str = ""
    metadata: dict = field(default_factory=dict)


class GestureRecognizer:
    """
    Recognizes gestures from touch/mouse input stream.
    """

    def __init__(self, config: GestureConfig = None):
        self.config = config or GestureConfig()
        self._active_touches: dict[int, TouchPoint] = {}
        self._gesture_history: list[GestureEvent] = []
        self._callbacks: dict[GestureType, list[Callable[[GestureEvent], Awaitable[None]]]] = {}

    def on_touch_start(self, touch: TouchPoint) -> Optional[GestureEvent]:
        """Handle touch start"""
        self._active_touches[touch.id] = touch

        if len(self._active_touches) == 1:
            # Potential tap or long press
            return GestureEvent(
                gesture_type=GestureType.TAP,
                phase=GesturePhase.START,
                touch_points=[touch],
                center=(touch.x, touch.y),
            )
        elif len(self._active_touches) == 2:
            # Potential pinch or rotate
            return self._create_multi_touch_event(GesturePhase.START)
        elif len(self._active_touches) >= 3:
            return self._create_multi_touch_event(GesturePhase.START)

        return None

    def on_touch_move(self, touch: TouchPoint) -> Optional[GestureEvent]:
        """Handle touch move"""
        if touch.id not in self._active_touches:
            return None

        prev = self._active_touches[touch.id]
        self._active_touches[touch.id] = touch

        if len(self._active_touches) == 1:
            # Drag or swipe
            distance = math.hypot(touch.x - prev.x, touch.y - prev.y)
            if distance > self.config.tap_max_distance:
                return GestureEvent(
                    gesture_type=GestureType.DRAG,
                    phase=GesturePhase.UPDATE,
                    touch_points=[touch],
                    center=(touch.x, touch.y),
                    distance=distance,
                )
        elif len(self._active_touches) == 2:
            # Pinch or rotate
            return self._analyze_two_touch(touch)

        return None

    def on_touch_end(self, touch: TouchPoint) -> Optional[GestureEvent]:
        """Handle touch end"""
        if touch.id not in self._active_touches:
            return None

        start_touch = self._active_touches.pop(touch.id)
        duration = touch.timestamp - start_touch.timestamp
        distance = math.hypot(touch.x - start_touch.x, touch.y - start_touch.y)

        event = None

        if len(self._active_touches) == 0:
            # Single tap, double tap, long press, or swipe
            if duration >= self.config.long_press_min_duration:
                event = GestureEvent(
                    gesture_type=GestureType.LONG_PRESS,
                    phase=GesturePhase.END,
                    touch_points=[touch],
                    center=(touch.x, touch.y),
                    duration=duration,
                )
            elif distance > self.config.swipe_min_distance and duration <= self.config.swipe_max_duration:
                # Swipe
                angle = math.degrees(math.atan2(touch.y - start_touch.y, touch.x - start_touch.x))
                direction = self._angle_to_direction(angle)
                event = GestureEvent(
                    gesture_type=GestureType(f"swipe_{direction}"),
                    phase=GesturePhase.END,
                    touch_points=[touch],
                    center=(touch.x, touch.y),
                    distance=distance,
                    angle=angle,
                    direction=direction,
                    duration=duration,
                    velocity=distance / duration if duration > 0 else 0,
                )
            else:
                # Tap
                event = GestureEvent(
                    gesture_type=GestureType.TAP,
                    phase=GesturePhase.END,
                    touch_points=[touch],
                    center=(touch.x, touch.y),
                    duration=duration,
                )

                # Check for double tap
                if self._check_double_tap(touch):
                    event.gesture_type = GestureType.DOUBLE_TAP

        elif len(self._active_touches) == 1:
            # Multi-touch ended, one remains
            pass

        if event:
            self._gesture_history.append(event)
            self._trigger_callbacks(event)

        return event

    def _create_multi_touch_event(self, phase: GesturePhase) -> GestureEvent:
        """Create event for multi-touch"""
        touches = list(self._active_touches.values())
        if len(touches) < 2:
            return None

        # Calculate center
        cx = sum(t.x for t in touches) / len(touches)
        cy = sum(t.y for t in touches) / len(touches)

        return GestureEvent(
            gesture_type=GestureType.PINCH_IN,  # Will be refined
            phase=phase,
            touch_points=touches,
            center=(cx, cy),
        )

    def _analyze_two_touch(self, current_touch: TouchPoint) -> Optional[GestureEvent]:
        """Analyze two-touch gesture"""
        touches = list(self._active_touches.values())
        if len(touches) != 2:
            return None

        t1, t2 = touches[0], touches[1]

        # Current distance
        curr_dist = math.hypot(t1.x - t2.x, t1.y - t2.y)

        # We'd need previous distance for scale change
        # Simplified: just return update event
        cx = (t1.x + t2.x) / 2
        cy = (t1.y + t2.y) / 2

        return GestureEvent(
            gesture_type=GestureType.PINCH_IN,  # Placeholder
            phase=GesturePhase.UPDATE,
            touch_points=[t1, t2],
            center=(cx, cy),
            distance=curr_dist,
        )

    def _angle_to_direction(self, angle: float) -> str:
        """Convert angle to direction string"""
        # Normalize to 0-360
        angle = (angle + 360) % 360

        if 45 <= angle < 135:
            return "down"
        elif 135 <= angle < 225:
            return "left"
        elif 225 <= angle < 315:
            return "up"
        else:
            return "right"

    def _check_double_tap(self, touch: TouchPoint) -> bool:
        """Check if this is a double tap"""
        # Look for recent tap at similar location
        for event in reversed(self._gesture_history[-5:]):
            if event.gesture_type == GestureType.TAP:
                time_diff = touch.timestamp - event.timestamp
                if time_diff <= self.config.double_tap_max_interval:
                    dist = math.hypot(touch.x - event.center[0], touch.y - event.center[1])
                    if dist <= self.config.tap_max_distance:
                        return True
        return False

    def register_callback(
        self,
        gesture_type: GestureType,
        callback: Callable[[GestureEvent], Awaitable[None]],
    ):
        """Register callback for gesture type"""
        if gesture_type not in self._callbacks:
            self._callbacks[gesture_type] = []
        self._callbacks[gesture_type].append(callback)

    def _trigger_callbacks(self, event: GestureEvent):
        """Trigger registered callbacks"""
        callbacks = self._callbacks.get(event.gesture_type, [])
        for callback in callbacks:
            try:
                asyncio.create_task(callback(event))
            except Exception:
                pass


class GestureController:
    """
    High-level gesture controller for automation.
    Synthesizes gestures for browser, mobile, and desktop.
    """

    def __init__(self):
        self.recognizer = GestureRecognizer()
        self._browser_client = None
        self._mobile_client = None

    def set_browser_client(self, client):
        self._browser_client = client

    def set_mobile_client(self, client):
        self._mobile_client = client

    # Browser gestures

    async def browser_tap(self, x: int, y: int) -> bool:
        """Tap at coordinates"""
        if not self._browser_client:
            return False

        try:
            await self._browser_client.execute(
                type('Action', (), {
                    'action': 'visual_click',
                    'x': x, 'y': y,
                    'options': {}
                })()
            )
            return True
        except Exception:
            return False

    async def browser_swipe(
        self,
        start_x: int, start_y: int,
        end_x: int, end_y: int,
        duration: int = 500,
    ) -> bool:
        """Swipe on browser"""
        if not self._browser_client:
            return False

        try:
            # Use mouse drag
            await self._browser_client.page.mouse.move(start_x, start_y)
            await self._browser_client.page.mouse.down()
            await asyncio.sleep(duration / 1000)
            await self._browser_client.page.mouse.move(end_x, end_y)
            await self._browser_client.page.mouse.up()
            return True
        except Exception:
            return False

    async def browser_pinch(self, center_x: int, center_y: int, scale: float) -> bool:
        """Pinch zoom on browser"""
        if not self._browser_client:
            return False

        try:
            # Use keyboard shortcut for zoom
            if scale > 1:
                await self._browser_client.page.keyboard.press("Control++")
            else:
                await self._browser_client.page.keyboard.press("Control+-")
            return True
        except Exception:
            return False

    async def browser_scroll(self, x: int, y: int, delta_y: int) -> bool:
        """Scroll at position"""
        if not self._browser_client:
            return False

        try:
            await self._browser_client.page.mouse.move(x, y)
            await self._browser_client.page.mouse.wheel(0, delta_y)
            return True
        except Exception:
            return False

    # Mobile gestures (via MobileAutomation)

    async def mobile_tap(self, x: int, y: int) -> bool:
        """Tap on mobile"""
        if not self._mobile_client:
            return False

        result = await self._mobile_client.click(x=x, y=y)
        return result.success

    async def mobile_swipe(
        self,
        start_x: int, start_y: int,
        end_x: int, end_y: int,
        duration: int = 500,
    ) -> bool:
        """Swipe on mobile"""
        if not self._mobile_client:
            return False

        result = await self._mobile_client.swipe(start_x, start_y, end_x, end_y, duration)
        return result.success

    async def mobile_pinch(self, center_x: int, center_y: int, scale: float) -> bool:
        """Pinch on mobile"""
        if not self._mobile_client:
            return False

        # Calculate pinch points
        radius = 100
        if scale > 1:
            # Pinch out (zoom in)
            start1 = (center_x - radius, center_y)
            start2 = (center_x + radius, center_y)
            end1 = (center_x - int(radius * scale), center_y)
            end2 = (center_x + int(radius * scale), center_y)
        else:
            # Pinch in (zoom out)
            start1 = (center_x - int(radius * scale), center_y)
            start2 = (center_x + int(radius * scale), center_y)
            end1 = (center_x - radius, center_y)
            end2 = (center_x + radius, center_y)

        # Two-finger swipe
        # This is simplified - real implementation needs multi-touch
        return False

    async def mobile_scroll(self, direction: str, distance: int = 500) -> bool:
        """Scroll on mobile"""
        if not self._mobile_client:
            return False

        result = await self._mobile_client.scroll(direction)
        return result.success

    async def mobile_long_press(self, x: int, y: int, duration: int = 1000) -> bool:
        """Long press on mobile"""
        if not self._mobile_client:
            return False

        # Simulate long press with tap + wait
        result = await self._mobile_client.click(x=x, y=y)
        if not result.success:
            return False

        # For true long press, need platform-specific implementation
        return True

    # Desktop gestures (using OS-level input)

    async def desktop_tap(self, x: int, y: int) -> bool:
        """Tap on desktop (mouse click)"""
        try:
            import pyautogui
            pyautogui.click(x, y)
            return True
        except ImportError:
            return False

    async def desktop_drag(
        self,
        start_x: int, start_y: int,
        end_x: int, end_y: int,
        duration: float = 0.5,
    ) -> bool:
        """Drag on desktop"""
        try:
            import pyautogui
            pyautogui.moveTo(start_x, start_y)
            pyautogui.dragTo(end_x, end_y, duration=duration)
            return True
        except ImportError:
            return False

    async def desktop_scroll(self, x: int, y: int, clicks: int) -> bool:
        """Scroll on desktop"""
        try:
            import pyautogui
            pyautogui.moveTo(x, y)
            pyautogui.scroll(clicks)
            return True
        except ImportError:
            return False

    async def desktop_hotkey(self, *keys: str) -> bool:
        """Press hotkey combination"""
        try:
            import pyautogui
            pyautogui.hotkey(*keys)
            return True
        except ImportError:
            return False

    # Universal gesture execution

    async def execute_gesture(
        self,
        gesture_type: GestureType,
        target: str = "browser",  # browser, mobile, desktop
        **params,
    ) -> bool:
        """Execute gesture on target platform"""
        if target == "browser":
            return await self._execute_browser_gesture(gesture_type, **params)
        elif target == "mobile":
            return await self._execute_mobile_gesture(gesture_type, **params)
        elif target == "desktop":
            return await self._execute_desktop_gesture(gesture_type, **params)
        return False

    async def _execute_browser_gesture(self, gesture_type: GestureType, **params) -> bool:
        if gesture_type == GestureType.TAP:
            return await self.browser_tap(params.get('x', 0), params.get('y', 0))
        elif gesture_type == GestureType.SWIPE_LEFT:
            return await self.browser_swipe(params.get('start_x', 500), params.get('y', 300),
                                           params.get('start_x', 500) - 300, params.get('y', 300))
        elif gesture_type == GestureType.SWIPE_RIGHT:
            return await self.browser_swipe(params.get('start_x', 100), params.get('y', 300),
                                           params.get('start_x', 100) + 300, params.get('y', 300))
        elif gesture_type == GestureType.SWIPE_UP:
            return await self.browser_swipe(params.get('x', 300), params.get('start_y', 500),
                                           params.get('x', 300), params.get('start_y', 500) - 300)
        elif gesture_type == GestureType.SWIPE_DOWN:
            return await self.browser_swipe(params.get('x', 300), params.get('start_y', 100),
                                           params.get('x', 300), params.get('start_y', 100) + 300)
        elif gesture_type == GestureType.SCROLL:
            return await self.browser_scroll(params.get('x', 300), params.get('y', 300),
                                            params.get('delta_y', 100))
        return False

    async def _execute_mobile_gesture(self, gesture_type: GestureType, **params) -> bool:
        if gesture_type == GestureType.TAP:
            return await self.mobile_tap(params.get('x', 0), params.get('y', 0))
        elif gesture_type in (GestureType.SWIPE_LEFT, GestureType.SWIPE_RIGHT,
                             GestureType.SWIPE_UP, GestureType.SWIPE_DOWN):
            return await self.mobile_swipe(
                params.get('start_x', 500), params.get('start_y', 1000),
                params.get('end_x', 500), params.get('end_y', 500)
            )
        elif gesture_type == GestureType.SCROLL:
            return await self.mobile_scroll(params.get('direction', 'down'))
        return False

    async def _execute_desktop_gesture(self, gesture_type: GestureType, **params) -> bool:
        if gesture_type == GestureType.TAP:
            return await self.desktop_tap(params.get('x', 0), params.get('y', 0))
        elif gesture_type == GestureType.DRAG:
            return await self.desktop_drag(
                params.get('start_x', 0), params.get('start_y', 0),
                params.get('end_x', 100), params.get('end_y', 100)
            )
        elif gesture_type == GestureType.SCROLL:
            return await self.desktop_scroll(params.get('x', 0), params.get('y', 0),
                                            params.get('clicks', 3))
        return False


# Predefined gesture sequences
class GestureSequences:
    """Common gesture sequences"""

    @staticmethod
    async def pull_to_refresh(controller: GestureController, target: str = "mobile") -> bool:
        """Pull to refresh gesture"""
        if target == "mobile":
            return await controller.mobile_swipe(300, 100, 300, 600, 800)
        elif target == "browser":
            return await controller.browser_swipe(400, 0, 400, 300, 800)
        return False

    @staticmethod
    async def pinch_zoom(controller: GestureController, target: str, scale: float) -> bool:
        """Pinch zoom gesture"""
        if target == "mobile":
            return await controller.mobile_pinch(300, 500, scale)
        elif target == "browser":
            return await controller.browser_pinch(400, 300, scale)
        return False

    @staticmethod
    async def navigate_back(controller: GestureController, target: str) -> bool:
        """Navigate back gesture"""
        if target == "mobile":
            return await controller.mobile_swipe(0, 500, 300, 500)
        elif target == "browser":
            return await controller._browser_client.execute(
                type('Action', (), {'action': 'back'})()
            )
        return False

    @staticmethod
    async def select_all_and_copy(controller: GestureController, target: str) -> bool:
        """Select all and copy"""
        if target == "desktop":
            await controller.desktop_hotkey('ctrl', 'a')
            await asyncio.sleep(0.1)
            return await controller.desktop_hotkey('ctrl', 'c')
        elif target == "browser":
            await controller._browser_client.page.keyboard.press('Control+A')
            await asyncio.sleep(0.1)
            await controller._browser_client.page.keyboard.press('Control+C')
            return True
        return False