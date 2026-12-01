"""
JARVIS OMEGA - Gesture Engine
==============================
Advanced hand and body gesture recognition using MediaPipe.
Supports navigation gestures, sign language, and custom gesture training.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

try:
    import cv2
except ImportError:
    cv2 = None  # type: ignore[assignment]

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore[assignment]

logger = logging.getLogger("jarvis.senses.gesture")


# =============================================================================
# GESTURE TYPES
# =============================================================================

class GestureCategory(Enum):
    NAVIGATION = "navigation"      # rotate, zoom, pan, scroll
    CONFIRMATION = "confirmation"  # thumbs up, OK, peace
    CANCELLATION = "cancellation"  # thumbs down, X, palm stop
    CONTROL = "control"            # fist (mute), point (select), pinch (precision)
    CUSTOM = "custom"              # User-defined gestures


class Handedness(Enum):
    LEFT = "left"
    RIGHT = "right"
    BOTH = "both"


@dataclass
class HandLandmarks:
    """Normalized hand landmarks (21 points)."""
    landmarks: list[tuple[float, float, float]]  # x, y, z (0-1 normalized)
    handedness: Handedness
    confidence: float
    bbox: tuple[int, int, int, int]  # pixel coordinates


@dataclass
class BodyLandmarks:
    """Body pose landmarks (33 points)."""
    landmarks: list[tuple[float, float, float]]
    confidence: float


@dataclass
class GestureEvent:
    """Detected gesture event."""
    gesture_id: str
    name: str
    category: GestureCategory
    handedness: Handedness
    confidence: float
    timestamp: float
    hand_landmarks: HandLandmarks | None = None
    body_landmarks: BodyLandmarks | None = None
    metadata: dict = field(default_factory=dict)


# =============================================================================
# HAND GESTURE RECOGNIZER
# =============================================================================

class HandGestureRecognizer:
    """Advanced hand gesture recognition using MediaPipe."""

    def __init__(
        self,
        max_hands: int = 2,
        min_detection_confidence: float = 0.7,
        min_tracking_confidence: float = 0.5,
        model_complexity: int = 1,
    ):
        self.max_hands = max_hands
        self.min_detection_confidence = min_detection_confidence
        self.min_tracking_confidence = min_tracking_confidence
        self.model_complexity = model_complexity

        self._hands = None
        self._mp_hands = None
        self._mp_drawing = None

        # Gesture definitions with detection functions
        self.gestures = {
            # Navigation
            "rotate_cw": (GestureCategory.NAVIGATION, self._detect_rotate_cw, "Rotate clockwise"),
            "rotate_ccw": (GestureCategory.NAVIGATION, self._detect_rotate_ccw, "Rotate counter-clockwise"),
            "zoom_in": (GestureCategory.NAVIGATION, self._detect_zoom_in, "Zoom in (pinch out)"),
            "zoom_out": (GestureCategory.NAVIGATION, self._detect_zoom_out, "Zoom out (pinch in)"),
            "pan_left": (GestureCategory.NAVIGATION, self._detect_pan_left, "Pan left"),
            "pan_right": (GestureCategory.NAVIGATION, self._detect_pan_right, "Pan right"),
            "scroll_up": (GestureCategory.NAVIGATION, self._detect_scroll_up, "Scroll up"),
            "scroll_down": (GestureCategory.NAVIGATION, self._detect_scroll_down, "Scroll down"),

            # Confirmation
            "thumbs_up": (GestureCategory.CONFIRMATION, self._detect_thumbs_up, "Confirm/Yes"),
            "peace": (GestureCategory.CONFIRMATION, self._detect_peace, "Peace/Victory"),
            "ok_sign": (GestureCategory.CONFIRMATION, self._detect_ok_sign, "OK/Perfect"),

            # Cancellation
            "thumbs_down": (GestureCategory.CANCELLATION, self._detect_thumbs_down, "Reject/No"),
            "palm_stop": (GestureCategory.CANCELLATION, self._detect_palm_stop, "Stop/Halt"),
            "cross_arms": (GestureCategory.CANCELLATION, self._detect_cross_arms, "Cancel/Close"),

            # Control
            "fist": (GestureCategory.CONTROL, self._detect_fist, "Mute/Grab"),
            "point": (GestureCategory.CONTROL, self._detect_point, "Select/Point"),
            "pinch": (GestureCategory.CONTROL, self._detect_pinch, "Precision/Pick"),
            "open_palm": (GestureCategory.CONTROL, self._detect_open_palm, "Release/Show"),
            "rock": (GestureCategory.CONTROL, self._detect_rock, "Rock on"),
        }

        # Custom gestures (user-trained)
        self.custom_gestures: dict[str, tuple[GestureCategory, Callable, str]] = {}

    async def initialize(self) -> bool:
        try:
            import mediapipe as mp
            self._mp_hands = mp.solutions.hands
            self._mp_drawing = mp.solutions.drawing_utils
            self._hands = self._mp_hands.Hands(
                max_num_hands=self.max_hands,
                min_detection_confidence=self.min_detection_confidence,
                min_tracking_confidence=self.min_tracking_confidence,
                model_complexity=self.model_complexity,
            )
            logger.info("Hand gesture recognizer initialized")
            return True
        except ImportError:
            logger.warning("mediapipe not installed")
            return False
        except Exception as e:
            logger.error(f"Hand gesture init failed: {e}")
            return False

    def detect(self, frame: np.ndarray) -> list[GestureEvent]:
        """Detect gestures in frame."""
        if self._hands is None:
            return []

        events = []

        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self._hands.process(rgb)

            if results.multi_hand_landmarks:
                for idx, hand_lms in enumerate(results.multi_hand_landmarks):
                    handedness = Handedness(
                        results.multi_handedness[idx].classification[0].label.lower()
                    )

                    # Extract landmarks
                    landmarks = []
                    for lm in hand_lms.landmark:
                        landmarks.append((lm.x, lm.y, lm.z))

                    # Calculate bbox
                    h, w = frame.shape[:2]
                    x_coords = [int(lm.x * w) for lm in hand_lms.landmark]
                    y_coords = [int(lm.y * h) for lm in hand_lms.landmark]
                    bbox = (min(x_coords), min(y_coords), max(x_coords) - min(x_coords), max(y_coords) - min(y_coords))

                    hand_landmarks = HandLandmarks(
                        landmarks=landmarks,
                        handedness=handedness,
                        confidence=results.multi_handedness[idx].classification[0].score,
                        bbox=bbox,
                    )

                    # Recognize gestures
                    for name, (category, detect_fn, desc) in self.gestures.items():
                        confidence = detect_fn(landmarks)
                        if confidence > 0.7:
                            events.append(GestureEvent(
                                gesture_id=f"{name}_{handedness.value}_{int(time.time()*1000)}",
                                name=name,
                                category=category,
                                handedness=handedness,
                                confidence=confidence,
                                timestamp=time.time(),
                                hand_landmarks=hand_landmarks,
                                metadata={"description": desc},
                            ))

                    # Check custom gestures
                    for name, (category, detect_fn, desc) in self.custom_gestures.items():
                        confidence = detect_fn(landmarks)
                        if confidence > 0.7:
                            events.append(GestureEvent(
                                gesture_id=f"custom_{name}_{handedness.value}_{int(time.time()*1000)}",
                                name=name,
                                category=category,
                                handedness=handedness,
                                confidence=confidence,
                                timestamp=time.time(),
                                hand_landmarks=hand_landmarks,
                                metadata={"description": desc, "custom": True},
                            ))

        except Exception as e:
            logger.error(f"Hand gesture detection error: {e}")

        return events

    # =========================================================================
    # GESTURE DETECTION FUNCTIONS
    # =========================================================================

    # Navigation gestures
    def _detect_rotate_cw(self, lm: list) -> float:
        """Clockwise rotation: index finger circling clockwise"""
        # Simplified: check if index finger moves in circle
        index_tip = lm[8]
        index_mcp = lm[5]
        wrist = lm[0]

        # Vector from wrist to index
        vx = index_tip[0] - wrist[0]
        vy = index_tip[1] - wrist[1]

        # Check circular motion pattern (would need temporal tracking)
        # For now, detect pointing up with rotation intent
        if index_tip[1] < index_mcp[1] and abs(vx) > 0.1:
            return 0.7
        return 0.0

    def _detect_rotate_ccw(self, lm: list) -> float:
        """Counter-clockwise rotation"""
        return self._detect_rotate_cw(lm)  # Same detection, direction from temporal

    def _detect_zoom_in(self, lm: list) -> float:
        """Pinch out - thumb and index separating"""
        thumb_tip = lm[4]
        index_tip = lm[8]
        thumb_ip = lm[3]
        index_pip = lm[6]

        dist = np.sqrt((thumb_tip[0] - index_tip[0])**2 + (thumb_tip[1] - index_tip[1])**2)
        # Fingers extended
        thumb_ext = thumb_tip[1] < thumb_ip[1]
        index_ext = index_tip[1] < index_pip[1]

        if dist > 0.08 and thumb_ext and index_ext:
            return min(1.0, dist * 5)
        return 0.0

    def _detect_zoom_out(self, lm: list) -> float:
        """Pinch in - thumb and index coming together"""
        thumb_tip = lm[4]
        index_tip = lm[8]

        dist = np.sqrt((thumb_tip[0] - index_tip[0])**2 + (thumb_tip[1] - index_tip[1])**2)

        if dist < 0.04:
            return 0.9
        return 0.0

    def _detect_pan_left(self, lm: list) -> float:
        """Open palm moving left"""
        return self._detect_open_palm(lm) * 0.5

    def _detect_pan_right(self, lm: list) -> float:
        """Open palm moving right"""
        return self._detect_open_palm(lm) * 0.5

    def _detect_scroll_up(self, lm: list) -> float:
        """Two fingers up"""
        index_tip = lm[8]
        middle_tip = lm[12]
        index_pip = lm[6]
        middle_pip = lm[10]

        if index_tip[1] < index_pip[1] and middle_tip[1] < middle_pip[1]:
            return 0.8
        return 0.0

    def _detect_scroll_down(self, lm: list) -> float:
        """Two fingers down"""
        index_tip = lm[8]
        middle_tip = lm[12]
        index_pip = lm[6]
        middle_pip = lm[10]

        if index_tip[1] > index_pip[1] and middle_tip[1] > middle_pip[1]:
            return 0.8
        return 0.0

    # Confirmation gestures
    def _detect_thumbs_up(self, lm: list) -> float:
        thumb_tip = lm[4]
        thumb_ip = lm[3]
        index_tip = lm[8]

        if thumb_tip[1] < thumb_ip[1] and thumb_tip[1] < index_tip[1]:
            return 0.95
        return 0.0

    def _detect_peace(self, lm: list) -> float:
        index_tip = lm[8]
        middle_tip = lm[12]
        ring_tip = lm[16]
        pinky_tip = lm[20]
        index_pip = lm[6]
        middle_pip = lm[10]

        if (index_tip[1] < index_pip[1] and middle_tip[1] < middle_pip[1] and
            ring_tip[1] > lm[14][1] and pinky_tip[1] > lm[18][1]):
            return 0.95
        return 0.0

    def _detect_ok_sign(self, lm: list) -> float:
        thumb_tip = lm[4]
        index_tip = lm[8]

        dist = np.sqrt((thumb_tip[0] - index_tip[0])**2 + (thumb_tip[1] - index_tip[1])**2)

        if dist < 0.03:
            return 0.95
        return 0.0

    # Cancellation gestures
    def _detect_thumbs_down(self, lm: list) -> float:
        thumb_tip = lm[4]
        thumb_ip = lm[3]
        index_tip = lm[8]

        if thumb_tip[1] > thumb_ip[1] and thumb_tip[1] > index_tip[1]:
            return 0.95
        return 0.0

    def _detect_palm_stop(self, lm: list) -> float:
        """Open palm facing camera (stop gesture)"""
        tips = [lm[8], lm[12], lm[16], lm[20]]
        pips = [lm[6], lm[10], lm[14], lm[18]]

        if all(t[1] < p[1] for t, p in zip(tips, pips)):
            # All fingers extended
            return 0.9
        return 0.0

    def _detect_cross_arms(self, lm: list) -> float:
        # Would need body landmarks
        return 0.0

    # Control gestures
    def _detect_fist(self, lm: list) -> float:
        tips = [lm[8], lm[12], lm[16], lm[20]]
        pips = [lm[6], lm[10], lm[14], lm[18]]

        if all(t[1] > p[1] for t, p in zip(tips, pips)):
            return 0.95
        return 0.0

    def _detect_point(self, lm: list) -> float:
        index_tip = lm[8]
        index_pip = lm[6]
        middle_tip = lm[12]
        middle_pip = lm[10]
        ring_tip = lm[16]
        ring_pip = lm[14]

        if (index_tip[1] < index_pip[1] and
            middle_tip[1] > middle_pip[1] and
            ring_tip[1] > ring_pip[1]):
            return 0.95
        return 0.0

    def _detect_pinch(self, lm: list) -> float:
        thumb_tip = lm[4]
        index_tip = lm[8]

        dist = np.sqrt((thumb_tip[0] - index_tip[0])**2 + (thumb_tip[1] - index_tip[1])**2)

        if 0.02 < dist < 0.05:
            return 0.9
        return 0.0

    def _detect_open_palm(self, lm: list) -> float:
        tips = [lm[8], lm[12], lm[16], lm[20]]
        pips = [lm[6], lm[10], lm[14], lm[18]]

        if all(t[1] < p[1] for t, p in zip(tips, pips)):
            return 0.9
        return 0.0

    def _detect_rock(self, lm: list) -> float:
        index_tip = lm[8]
        pinky_tip = lm[20]
        middle_tip = lm[12]
        ring_tip = lm[16]

        if (index_tip[1] < lm[6][1] and pinky_tip[1] < lm[18][1] and
            middle_tip[1] > lm[10][1] and ring_tip[1] > lm[14][1]):
            return 0.9
        return 0.0

    # Custom gesture management
    def add_custom_gesture(self, name: str, detect_fn: Callable, category: GestureCategory, description: str = "") -> None:
        self.custom_gestures[name] = (category, detect_fn, description)

    def remove_custom_gesture(self, name: str) -> bool:
        if name in self.custom_gestures:
            del self.custom_gestures[name]
            return True
        return False


# =============================================================================
# BODY POSE RECOGNIZER
# =============================================================================

class BodyPoseRecognizer:
    """Body pose estimation using MediaPipe Pose."""

    def __init__(
        self,
        min_detection_confidence: float = 0.5,
        min_tracking_confidence: float = 0.5,
        model_complexity: int = 1,
    ):
        self.min_detection_confidence = min_detection_confidence
        self.min_tracking_confidence = min_tracking_confidence
        self.model_complexity = model_complexity

        self._pose = None
        self._mp_pose = None
        self._mp_drawing = None

    async def initialize(self) -> bool:
        try:
            import mediapipe as mp
            self._mp_pose = mp.solutions.pose
            self._mp_drawing = mp.solutions.drawing_utils
            self._pose = self._mp_pose.Pose(
                min_detection_confidence=self.min_detection_confidence,
                min_tracking_confidence=self.min_tracking_confidence,
                model_complexity=self.model_complexity,
            )
            logger.info("Body pose recognizer initialized")
            return True
        except ImportError:
            logger.warning("mediapipe not installed")
            return False
        except Exception as e:
            logger.error(f"Body pose init failed: {e}")
            return False

    def detect(self, frame: np.ndarray) -> BodyLandmarks | None:
        """Detect body pose landmarks."""
        if self._pose is None:
            return None

        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self._pose.process(rgb)

            if results.pose_landmarks:
                landmarks = []
                for lm in results.pose_landmarks.landmark:
                    landmarks.append((lm.x, lm.y, lm.z))

                return BodyLandmarks(
                    landmarks=landmarks,
                    confidence=1.0,  # MediaPipe doesn't provide overall confidence
                )

        except Exception as e:
            logger.error(f"Body pose detection error: {e}")

        return None


# =============================================================================
# GESTURE ENGINE (MAIN)
# =============================================================================

class GestureEngine:
    """
    Unified gesture recognition engine combining hand and body gestures.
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

        # Components
        self.hand_recognizer = HandGestureRecognizer(
            max_hands=self.config.get("max_hands", 2),
            min_detection_confidence=self.config.get("hand_detection_conf", 0.7),
            min_tracking_confidence=self.config.get("hand_tracking_conf", 0.5),
        )
        self.body_recognizer = BodyPoseRecognizer(
            min_detection_confidence=self.config.get("body_detection_conf", 0.5),
            min_tracking_confidence=self.config.get("body_tracking_conf", 0.5),
        )

        # State
        self._running = False
        self._process_task: asyncio.Task | None = None
        self._cap = None
        self._frame_id = 0

        # Callbacks
        self._gesture_callback: Callable[[GestureEvent], Any] | None = None

        # Gesture history for sequences
        self._gesture_history: list[GestureEvent] = []
        self._max_history = 50

    async def initialize(self) -> bool:
        """Initialize gesture recognizers."""
        results = []

        results.append(await self.hand_recognizer.initialize())
        results.append(await self.body_recognizer.initialize())

        success = any(results)
        if success:
            logger.info("GestureEngine initialized")
        return success

    async def start(self, camera_index: int = 0) -> None:
        """Start gesture recognition from camera."""
        if self._running:
            return

        self._running = True
        self._cap = cv2.VideoCapture(camera_index)
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self._cap.set(cv2.CAP_PROP_FPS, 30)

        if not self._cap.isOpened():
            logger.error("Failed to open camera for gesture recognition")
            return

        self._process_task = asyncio.create_task(self._process_loop())
        logger.info("GestureEngine started")

    async def stop(self) -> None:
        """Stop gesture recognition."""
        self._running = False

        if self._process_task:
            self._process_task.cancel()
            try:
                await self._process_task
            except asyncio.CancelledError:
                pass

        if self._cap:
            self._cap.release()

        logger.info("GestureEngine stopped")

    async def _process_loop(self) -> None:
        """Main gesture processing loop."""
        while self._running:
            try:
                ret, frame = self._cap.read()
                if not ret:
                    await asyncio.sleep(0.01)
                    continue

                self._frame_id += 1

                # Detect hand gestures
                hand_events = self.hand_recognizer.detect(frame)

                # Detect body pose
                body_landmarks = self.body_recognizer.detect(frame)

                # Process events
                for event in hand_events:
                    # Add body landmarks if available
                    event.body_landmarks = body_landmarks

                    # Add to history
                    self._gesture_history.append(event)
                    if len(self._gesture_history) > self._max_history:
                        self._gesture_history = self._gesture_history[-self._max_history:]

                    # Callback
                    if self._gesture_callback:
                        await self._gesture_callback(event)

                    # Broadcast
                    if self.websocket_manager:
                        await self.websocket_manager.broadcast({
                            "type": "gesture",
                            "payload": self._event_to_dict(event),
                        }, room="gestures")

                    # Event bus
                    if self.event_bus:
                        await self.event_bus.publish_sync(
                            event_type="gesture.detected",
                            source="gesture_engine",
                            payload=self._event_to_dict(event),
                        )

                await asyncio.sleep(1/30)  # ~30 FPS

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Gesture process error: {e}")
                await asyncio.sleep(0.1)

    def _event_to_dict(self, event: GestureEvent) -> dict:
        return {
            "gesture_id": event.gesture_id,
            "name": event.name,
            "category": event.category.value,
            "handedness": event.handedness.value,
            "confidence": event.confidence,
            "timestamp": event.timestamp,
            "metadata": event.metadata,
        }

    def set_gesture_callback(self, callback: Callable[[GestureEvent], Any]) -> None:
        self._gesture_callback = callback

    def add_custom_gesture(self, name: str, detect_fn: Callable, category: GestureCategory, description: str = "") -> None:
        self.hand_recognizer.add_custom_gesture(name, detect_fn, category, description)

    def get_recent_gestures(self, limit: int = 10) -> list[GestureEvent]:
        return self._gesture_history[-limit:]

    def get_gesture_sequence(self, window: float = 2.0) -> list[GestureEvent]:
        """Get gestures within time window."""
        now = time.time()
        return [
            g for g in self._gesture_history
            if now - g.timestamp <= window
        ]

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "frame_id": self._frame_id,
            "history_size": len(self._gesture_history),
            "custom_gestures": len(self.hand_recognizer.custom_gestures),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_gesture: GestureEngine | None = None


def get_gesture_engine(
    config: dict | None = None,
    websocket_manager=None,
    event_bus=None,
) -> GestureEngine:
    global _global_gesture
    if _global_gesture is None:
        _global_gesture = GestureEngine(config, websocket_manager, event_bus)
    return _global_gesture


async def init_gesture_engine(
    config: dict | None = None,
    websocket_manager=None,
    event_bus=None,
) -> GestureEngine:
    engine = get_gesture_engine(config, websocket_manager, event_bus)
    await engine.initialize()
    return engine


async def shutdown_gesture_engine() -> None:
    global _global_gesture
    if _global_gesture:
        await _global_gesture.stop()
        _global_gesture = None


__all__ = [
    "GestureEngine",
    "HandGestureRecognizer",
    "BodyPoseRecognizer",
    "GestureEvent",
    "HandLandmarks",
    "BodyLandmarks",
    "GestureCategory",
    "Handedness",
    "get_gesture_engine",
    "init_gesture_engine",
    "shutdown_gesture_engine",
]