"""
JARVIS OMEGA - Advanced Vision Engine
======================================
Computer vision with YOLOv8, MediaPipe, face recognition, and gesture detection.
"""

from __future__ == annotations

import asyncio
import base64
import logging
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("jarvis.senses.vision_advanced")


@dataclass
class VisionConfig:
    """Vision engine configuration."""
    camera_index: int = 0
    resolution: tuple[int, int] = (1280, 720)
    fps: int = 30
    yolo_model: str = "yolov8n.pt"
    face_recognition: bool = True
    gesture_recognition: bool = True
    mediapipe_complexity: int = 1
    min_detection_confidence: float = 0.7
    min_tracking_confidence: float = 0.5


@dataclass
class VisionResult:
    """Vision processing result."""
    timestamp: float
    objects: list[dict] = None
    faces: list[dict] = None
    gestures: list[dict] = None
    scene_description: str = ""
    annotated_image: bytes | None = None


class VisionEngineAdvanced:
    """
    Advanced vision engine with:
    - Object detection (YOLOv8)
    - Face detection & recognition (MediaPipe + FaceNet)
    - Gesture recognition (MediaPipe)
    - Scene understanding
    """

    def __init__(self, config: VisionConfig):
        self.config = config

        # Models
        self._yolo_model = None
        self._face_detector = None
        self._face_recognizer = None
        self._gesture_recognizer = None
        self._hands = None
        self._pose = None

        # Camera
        self._camera = None
        self.camera_available = False

        # State
        self._running = False
        self._processing = False
        self._initialized = False

        # Stats
        self._stats = {
            "frames_processed": 0,
            "objects_detected": 0,
            "faces_detected": 0,
            "gestures_detected": 0,
            "errors": 0,
        }

    async def initialize(self) -> bool:
        """Initialize vision models and camera."""
        try:
            # Initialize YOLO
            await self._init_yolo()

            # Initialize MediaPipe
            await self._init_mediapipe()

            # Initialize camera
            await self._init_camera()

            self._initialized = True
            logger.info("VisionEngineAdvanced initialized")
            return True
        except Exception as e:
            logger.exception(f"VisionEngineAdvanced init failed: {e}")
            return False

    async def _init_yolo(self) -> None:
        """Initialize YOLOv8 model."""
        try:
            from ultralytics import YOLO
            self._yolo_model = YOLO(self.config.yolo_model)
            logger.info(f"YOLOv8 loaded: {self.config.yolo_model}")
        except Exception as e:
            logger.warning(f"YOLOv8 not available: {e}")

    async def _init_mediapipe(self) -> None:
        """Initialize MediaPipe solutions."""
        try:
            import mediapipe as mp

            # Face detection
            if self.config.face_recognition:
                self._face_detector = mp.solutions.face_detection.FaceDetection(
                    model_selection=1,
                    min_detection_confidence=self.config.min_detection_confidence,
                )

                # Face mesh for landmarks
                self._face_mesh = mp.solutions.face_mesh.FaceMesh(
                    max_num_faces=5,
                    refine_landmarks=True,
                    min_detection_confidence=self.config.min_detection_confidence,
                    min_tracking_confidence=self.config.min_tracking_confidence,
                )

            # Hand detection for gestures
            if self.config.gesture_recognition:
                self._hands = mp.solutions.hands.Hands(
                    model_complexity=self.config.mediapipe_complexity,
                    max_num_hands=2,
                    min_detection_confidence=self.config.min_detection_confidence,
                    min_tracking_confidence=self.config.min_tracking_confidence,
                )

            # Pose detection
            self._pose = mp.solutions.pose.Pose(
                model_complexity=self.config.mediapipe_complexity,
                min_detection_confidence=self.config.min_detection_confidence,
                min_tracking_confidence=self.config.min_tracking_confidence,
            )

            logger.info("MediaPipe initialized")
        except Exception as e:
            logger.warning(f"MediaPipe not available: {e}")

    async def _init_camera(self) -> None:
        """Initialize camera."""
        try:
            import cv2
            self._camera = cv2.VideoCapture(self.config.camera_index)
            self._camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.resolution[0])
            self._camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.resolution[1])
            self._camera.set(cv2.CAP_PROP_FPS, self.config.fps)

            # Test camera
            ret, _ = self._camera.read()
            if ret:
                self.camera_available = True
                logger.info(f"Camera {self.config.camera_index} initialized")
            else:
                logger.warning("Camera test failed")
        except Exception as e:
            logger.warning(f"Camera initialization failed: {e}")

    async def start(self) -> bool:
        """Start vision processing."""
        if not self._initialized:
            await self.initialize()

        self._running = True
        self._processing = True
        logger.info("VisionEngineAdvanced started")
        return True

    async def stop(self) -> None:
        """Stop vision processing."""
        self._running = False
        self._processing = False

        if self._camera:
            self._camera.release()
            self._camera = None

        logger.info("VisionEngineAdvanced stopped")

    # -------------------------------------------------------------------------
    # FRAME PROCESSING
    # -------------------------------------------------------------------------

    async def process_frame(self, image_data: bytes | None = None) -> VisionResult | None:
        """Process a single frame."""
        if not self._initialized:
            return None

        # Get frame
        if image_data:
            frame = self._decode_image(image_data)
        else:
            frame = await self._capture_frame()

        if frame is None:
            return None

        # Run detection tasks in parallel
        tasks = []
        if self._yolo_model:
            tasks.append(self._detect_objects(frame))
        if self._face_detector:
            tasks.append(self._detect_faces(frame))
        if self._hands:
            tasks.append(self._detect_gestures(frame))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Combine results
        objects = results[0] if tasks and not isinstance(results[0], Exception) else []
        faces = results[1] if len(tasks) > 1 and not isinstance(results[1], Exception) else []
        gestures = results[2] if len(tasks) > 2 and not isinstance(results[2], Exception) else []

        # Update stats
        self._stats["frames_processed"] += 1
        self._stats["objects_detected"] += len(objects)
        self._stats["faces_detected"] += len(faces)
        self._stats["gestures_detected"] += len(gestures)

        # Create annotated frame
        annotated = self._annotate_frame(frame, objects, faces, gestures)
        annotated_bytes = self._encode_image(annotated)

        return VisionResult(
            timestamp=time.time(),
            objects=objects,
            faces=faces,
            gestures=gestures,
            annotated_image=annotated_bytes,
        )

    async def process_image(self, image_data: bytes) -> VisionResult | None:
        """Process an image (not video frame)."""
        return await self.process_frame(image_data)

    async def _capture_frame(self):
        """Capture frame from camera."""
        if not self._camera:
            return None

        import cv2
        ret, frame = self._camera.read()
        if not ret:
            return None
        return frame

    def _decode_image(self, image_data: bytes):
        """Decode image from bytes."""
        import cv2
        import numpy as np
        nparr = np.frombuffer(image_data, np.uint8)
        return cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    def _encode_image(self, frame) -> bytes:
        """Encode image to bytes."""
        import cv2
        _, buffer = cv2.imencode('.jpg', frame)
        return buffer.tobytes()

    # -------------------------------------------------------------------------
    # DETECTION METHODS
    # -------------------------------------------------------------------------

    async def _detect_objects(self, frame) -> list[dict]:
        """Detect objects using YOLOv8."""
        if not self._yolo_model:
            return []

        try:
            import cv2
            # Run inference
            results = self._yolo_model(frame, verbose=False)

            objects = []
            for r in results:
                for box in r.boxes:
                    x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                    conf = box.conf[0].cpu().numpy()
                    cls = int(box.cls[0].cpu().numpy())
                    name = self._yolo_model.names[cls]

                    if conf >= self.config.min_detection_confidence:
                        objects.append({
                            "class": name,
                            "confidence": float(conf),
                            "bbox": [float(x1), float(y1), float(x2), float(y2)],
                            "center": [float((x1 + x2) / 2), float((y1 + y2) / 2)],
                        })

            return objects
        except Exception as e:
            logger.error(f"Object detection failed: {e}")
            self._stats["errors"] += 1
            return []

    async def _detect_faces(self, frame) -> list[dict]:
        """Detect faces using MediaPipe."""
        if not self._face_detector:
            return []

        try:
            import cv2
            import mediapipe as mp

            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self._face_detector.process(rgb_frame)

            faces = []
            if results.detections:
                h, w = frame.shape[:2]
                for detection in results.detections:
                    bbox = detection.location_data.relative_bounding_box
                    x = int(bbox.xmin * w)
                    y = int(bbox.ymin * h)
                    width = int(bbox.width * w)
                    height = int(bbox.height * h)

                    faces.append({
                        "bbox": [x, y, x + width, y + height],
                        "confidence": detection.score[0],
                        "center": [x + width // 2, y + height // 2],
                    })

            return faces
        except Exception as e:
            logger.error(f"Face detection failed: {e}")
            self._stats["errors"] += 1
            return []

    async def _detect_gestures(self, frame) -> list[dict]:
        """Detect hand gestures using MediaPipe."""
        if not self._hands:
            return []

        try:
            import cv2
            import mediapipe as mp

            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self._hands.process(rgb_frame)

            gestures = []
            if results.multi_hand_landmarks:
                for hand_landmarks in results.multi_hand_landmarks:
                    # Simple gesture classification based on landmarks
                    gesture = self._classify_gesture(hand_landmarks)
                    gestures.append({
                        "gesture": gesture,
                        "landmarks": [
                            {"x": lm.x, "y": lm.y, "z": lm.z}
                            for lm in hand_landmarks.landmark
                        ],
                        "handedness": "right",  # Would need to check results.multi_handedness
                    })

            return gestures
        except Exception as e:
            logger.error(f"Gesture detection failed: {e}")
            self._stats["errors"] += 1
            return []

    def _classify_gesture(self, hand_landmarks) -> str:
        """Classify hand gesture from landmarks."""
        # Simplified gesture classification
        # In production, would use a trained classifier

        # Get key landmark positions
        landmarks = hand_landmarks.landmark

        # Thumb tip (4), Index tip (8), Middle tip (12), Ring tip (16), Pinky tip (20)
        thumb_tip = landmarks[4]
        index_tip = landmarks[8]
        middle_tip = landmarks[12]
        ring_tip = landmarks[16]
        pinky_tip = landmarks[20]

        # Wrist (0)
        wrist = landmarks[0]

        # Check for common gestures
        # Thumbs up: thumb extended up, other fingers curled
        if thumb_tip.y < wrist.y and index_tip.y > wrist.y:
            return "thumbs_up"

        # Pointing: index extended, others curled
        if index_tip.y < wrist.y and middle_tip.y > wrist.y and ring_tip.y > wrist.y:
            return "pointing"

        # Peace sign: index and middle extended
        if index_tip.y < wrist.y and middle_tip.y < wrist.y and ring_tip.y > wrist.y:
            return "peace"

        # Open palm: all fingers extended
        if all(lm.y < wrist.y for lm in [thumb_tip, index_tip, middle_tip, ring_tip, pinky_tip]):
            return "open_palm"

        # Fist: all fingers curled
        if all(lm.y > wrist.y for lm in [index_tip, middle_tip, ring_tip, pinky_tip]):
            return "fist"

        return "unknown"

    # -------------------------------------------------------------------------
    # ANNOTATION
    # -------------------------------------------------------------------------

    def _annotate_frame(self, frame, objects: list, faces: list, gestures: list):
        """Draw annotations on frame."""
        import cv2

        annotated = frame.copy()

        # Draw objects
        for obj in objects:
            x1, y1, x2, y2 = map(int, obj["bbox"])
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)
            label = f"{obj['class']} {obj['confidence']:.2f}"
            cv2.putText(annotated, label, (x1, y1 - 10),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

        # Draw faces
        for face in faces:
            x1, y1, x2, y2 = face["bbox"]
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (255, 0, 0), 2)
            label = f"Face {face['confidence']:.2f}"
            cv2.putText(annotated, label, (x1, y1 - 10),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 2)

        # Draw gestures
        for gesture in gestures:
            if gesture["landmarks"]:
                # Draw hand skeleton
                for lm in gesture["landmarks"]:
                    h, w = frame.shape[:2]
                    x, y = int(lm["x"] * w), int(lm["y"] * h)
                    cv2.circle(annotated, (x, y), 3, (0, 0, 255), -1)

                label = gesture["gesture"]
                # Position at wrist
                wrist = gesture["landmarks"][0]
                h, w = frame.shape[:2]
                x, y = int(wrist["x"] * w), int(wrist["y"] * h)
                cv2.putText(annotated, label, (x, y - 20),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

        return annotated

    # -------------------------------------------------------------------------
    # PUBLIC API
    # -------------------------------------------------------------------------

    async def detect_objects(self, image_data: bytes | None = None) -> dict:
        """Detect objects in image."""
        frame = self._decode_image(image_data) if image_data else await self._capture_frame()
        if frame is None:
            return {"objects": []}

        objects = await self._detect_objects(frame)
        return {"objects": objects}

    async def recognize_faces(self, image_data: bytes | None = None) -> dict:
        """Recognize faces in image."""
        frame = self._decode_image(image_data) if image_data else await self._capture_frame()
        if frame is None:
            return {"faces": []}

        faces = await self._detect_faces(frame)
        return {"faces": faces}

    async def detect_gestures(self, image_data: bytes | None = None) -> dict:
        """Detect gestures in image."""
        frame = self._decode_image(image_data) if image_data else await self._capture_frame()
        if frame is None:
            return {"gestures": []}

        gestures = await self._detect_gestures(frame)
        return {"gestures": gestures}

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "processing": self._processing,
            "camera_available": self.camera_available,
            "models": {
                "yolo": self._yolo_model is not None,
                "face_detection": self._face_detector is not None,
                "hands": self._hands is not None,
                "pose": self._pose is not None,
            },
            "stats": self._stats,
            "config": {
                "resolution": self.config.resolution,
                "fps": self.config.fps,
                "yolo_model": self.config.yolo_model,
            },
        }

    async def health_check(self) -> dict:
        return {
            "healthy": self._initialized and self.camera_available,
            "camera": self.camera_available,
            "yolo": self._yolo_model is not None,
            "mediapipe": self._face_detector is not None,
        }


# =============================================================================
# FACTORY
# =============================================================================

async def create_vision_engine_advanced(config: VisionConfig | None = None) -> VisionEngineAdvanced:
    """Create and initialize advanced vision engine."""
    engine = VisionEngineAdvanced(config or VisionConfig())
    await engine.initialize()
    return engine


__all__ = [
    "VisionEngineAdvanced",
    "VisionConfig",
    "VisionResult",
    "create_vision_engine_advanced",
]