"""
JARVIS OMEGA - Vision Engine
=============================
Unified vision engine wrapper for VisionEngineAdvanced.
This is the main entry point imported by main.py for vision capabilities.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger("jarvis.senses.vision_engine")


@dataclass
class VisionEngineConfig:
    """Configuration for the vision engine."""
    camera_index: int = 0
    resolution: tuple[int, int] = (1280, 720)
    fps: int = 30
    yolo_model: str = "yolov8n.pt"
    face_recognition: bool = True
    gesture_recognition: bool = True
    mediapipe_complexity: int = 1
    min_detection_confidence: float = 0.7
    min_tracking_confidence: float = 0.5
    auto_start: bool = False


class VisionEngine:
    """
    Unified vision engine that wraps VisionEngineAdvanced for:
    - Object detection (YOLOv8)
    - Face recognition (MediaPipe + FaceNet)
    - Gesture recognition (MediaPipe)
    - Scene understanding
    - Real-time video processing
    """

    def __init__(
        self,
        websocket_manager: Any = None,
        event_bus: Any = None,
        config: VisionEngineConfig | None = None,
    ):
        self.websocket_manager = websocket_manager
        self.event_bus = event_bus
        self.config = config or VisionEngineConfig()

        # Core engine
        self._engine = None

        # State
        self._running = False
        self._processing = False
        self._background_tasks: set[asyncio.Task] = set()

        # Stats
        self._stats = {
            "frames_processed": 0,
            "objects_detected": 0,
            "faces_recognized": 0,
            "gestures_detected": 0,
            "errors": 0,
        }

        logger.info("VisionEngine initialized")

    async def start(self) -> bool:
        """Start the vision engine."""
        try:
            self._running = True

            # Initialize the advanced vision engine
            await self._init_engine()

            # Start processing loop if auto_start
            if self.config.auto_start:
                await self.start_processing()

            logger.info("✅ VisionEngine started successfully")
            return True

        except Exception as e:
            logger.exception(f"VisionEngine startup failed: {e}")
            self._running = False
            return False

    async def stop(self) -> None:
        """Stop the vision engine."""
        self._running = False
        self._processing = False

        # Cancel background tasks
        for task in self._background_tasks:
            task.cancel()
        if self._background_tasks:
            await asyncio.gather(*self._background_tasks, return_exceptions=True)

        # Stop core engine
        if self._engine:
            await self._engine.stop()

        logger.info("✅ VisionEngine stopped")

    async def _init_engine(self) -> None:
        """Initialize the underlying VisionEngineAdvanced."""
        try:
            from senses.vision_engine_advanced import VisionEngineAdvanced, VisionConfig
            vision_config = VisionConfig(
                camera_index=self.config.camera_index,
                resolution=self.config.resolution,
                fps=self.config.fps,
                yolo_model=self.config.yolo_model,
                face_recognition=self.config.face_recognition,
                gesture_recognition=self.config.gesture_recognition,
                mediapipe_complexity=self.config.mediapipe_complexity,
                min_detection_confidence=self.config.min_detection_confidence,
                min_tracking_confidence=self.config.min_tracking_confidence,
            )
            self._engine = VisionEngineAdvanced(vision_config)
            await self._engine.initialize()
            logger.info("✅ VisionEngineAdvanced initialized")
        except Exception as e:
            logger.warning(f"VisionEngineAdvanced init failed: {e}")

    async def start_processing(self) -> None:
        """Start continuous frame processing."""
        self._processing = True
        task = asyncio.create_task(self._processing_loop())
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        logger.info("Vision engine: Started processing")

    async def stop_processing(self) -> None:
        """Stop continuous frame processing."""
        self._processing = False
        logger.info("Vision engine: Stopped processing")

    async def _processing_loop(self) -> None:
        """Background loop for continuous frame processing."""
        while self._running and self._processing:
            try:
                if self._engine:
                    result = await self._engine.process_frame()
                    if result:
                        await self._handle_vision_result(result)

                await asyncio.sleep(1.0 / self.config.fps)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Vision processing loop error: {e}")
                self._stats["errors"] += 1
                await asyncio.sleep(1)

    async def _handle_vision_result(self, result: dict) -> None:
        """Handle vision processing results."""
        self._stats["frames_processed"] += 1

        # Count detections
        if result.get("objects"):
            self._stats["objects_detected"] += len(result["objects"])
        if result.get("faces"):
            self._stats["faces_recognized"] += len(result["faces"])
        if result.get("gestures"):
            self._stats["gestures_detected"] += len(result["gestures"])

        # Emit event
        if self.event_bus:
            await self.event_bus.emit("vision.frame_processed", {
                "result": result,
                "timestamp": time.time(),
            })

        # Broadcast to HUD
        if self.websocket_manager:
            await self.websocket_manager.broadcast({
                "type": "vision_update",
                "payload": result,
            }, room="hud")

    # -------------------------------------------------------------------------
    # PUBLIC API
    # -------------------------------------------------------------------------

    async def process_frame(self, payload: dict | None = None) -> dict:
        """Process a single frame (from WebSocket or camera)."""
        try:
            if not self._engine:
                return {"error": "Vision engine not initialized"}

            # If payload contains image data, process it
            if payload and payload.get("image"):
                image_data = payload["image"]
                if isinstance(image_data, str):
                    # Base64 encoded image
                    import base64
                    image_bytes = base64.b64decode(image_data)
                else:
                    image_bytes = image_data

                result = await self._engine.process_image(image_bytes)
            else:
                # Process from camera
                result = await self._engine.process_frame()

            return result or {}

        except Exception as e:
            logger.error(f"Frame processing error: {e}")
            self._stats["errors"] += 1
            return {"error": str(e)}

    async def detect_objects(self, image_data: bytes | str | None = None) -> dict:
        """Detect objects in an image."""
        try:
            if not self._engine:
                return {"error": "Vision engine not initialized"}

            if image_data:
                if isinstance(image_data, str):
                    import base64
                    image_bytes = base64.b64decode(image_data)
                else:
                    image_bytes = image_data
                result = await self._engine.detect_objects(image_bytes)
            else:
                result = await self._engine.detect_objects()

            if result and result.get("objects"):
                self._stats["objects_detected"] += len(result["objects"])

            return result or {"objects": []}

        except Exception as e:
            logger.error(f"Object detection error: {e}")
            self._stats["errors"] += 1
            return {"error": str(e)}

    async def recognize_faces(self, image_data: bytes | str | None = None) -> dict:
        """Recognize faces in an image."""
        try:
            if not self._engine:
                return {"error": "Vision engine not initialized"}

            if not self.config.face_recognition:
                return {"error": "Face recognition not enabled"}

            if image_data:
                if isinstance(image_data, str):
                    import base64
                    image_bytes = base64.b64decode(image_data)
                else:
                    image_bytes = image_data
                result = await self._engine.recognize_faces(image_bytes)
            else:
                result = await self._engine.recognize_faces()

            if result and result.get("faces"):
                self._stats["faces_recognized"] += len(result["faces"])

            return result or {"faces": []}

        except Exception as e:
            logger.error(f"Face recognition error: {e}")
            self._stats["errors"] += 1
            return {"error": str(e)}

    async def detect_gestures(self, image_data: bytes | str | None = None) -> dict:
        """Detect gestures in an image."""
        try:
            if not self._engine:
                return {"error": "Vision engine not initialized"}

            if not self.config.gesture_recognition:
                return {"error": "Gesture recognition not enabled"}

            if image_data:
                if isinstance(image_data, str):
                    import base64
                    image_bytes = base64.b64decode(image_data)
                else:
                    image_bytes = image_data
                result = await self._engine.detect_gestures(image_bytes)
            else:
                result = await self._engine.detect_gestures()

            if result and result.get("gestures"):
                self._stats["gestures_detected"] += len(result["gestures"])

            return result or {"gestures": []}

        except Exception as e:
            logger.error(f"Gesture detection error: {e}")
            self._stats["errors"] += 1
            return {"error": str(e)}

    def get_status(self) -> dict:
        """Get vision engine status."""
        return {
            "running": self._running,
            "processing": self._processing,
            "stats": self._stats,
            "config": {
                "camera_index": self.config.camera_index,
                "resolution": self.config.resolution,
                "fps": self.config.fps,
                "yolo_model": self.config.yolo_model,
                "face_recognition": self.config.face_recognition,
                "gesture_recognition": self.config.gesture_recognition,
            },
            "engine_initialized": self._engine is not None,
        }

    async def health_check(self) -> dict:
        """Health check for monitoring."""
        healthy = self._running and self._engine is not None

        return {
            "healthy": healthy,
            "running": self._running,
            "engine_initialized": self._engine is not None,
            "camera_available": self._engine.camera_available if self._engine else False,
        }


# =============================================================================
# FACTORY FUNCTION
# =============================================================================

async def create_vision_engine(
    websocket_manager: Any = None,
    event_bus: Any = None,
    config: VisionEngineConfig | None = None,
) -> VisionEngine:
    """Factory to create and initialize vision engine."""
    engine = VisionEngine(
        websocket_manager=websocket_manager,
        event_bus=event_bus,
        config=config,
    )
    await engine.start()
    return engine


__all__ = [
    "VisionEngine",
    "VisionEngineConfig",
    "create_vision_engine",
]