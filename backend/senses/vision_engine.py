"""
JARVIS OMEGA - Vision Engine
=============================
Real-time computer vision with YOLOv8 object detection, DeepFace recognition,
MediaPipe gestures, and scene understanding. Supports webcam, screen capture,
and mobile camera streams.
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

logger = logging.getLogger("jarvis.senses.vision")


# =============================================================================
# VISION TYPES
# =============================================================================

class VisionMode(Enum):
    OBJECT_DETECTION = "object_detection"
    FACE_RECOGNITION = "face_recognition"
    GESTURE_RECOGNITION = "gesture_recognition"
    SCENE_UNDERSTANDING = "scene_understanding"
    OCR = "ocr"
    POSE_ESTIMATION = "pose_estimation"


@dataclass
class DetectedObject:
    """Detected object in frame."""
    class_id: int
    class_name: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, w, h
    center: tuple[int, int]


@dataclass
class FaceDetection:
    """Detected face with recognition."""
    bbox: tuple[int, int, int, int]
    landmarks: list[tuple[int, int]] | None = None
    identity: str | None = None
    confidence: float = 0.0
    embedding: list[float] | None = None
    age: int | None = None
    gender: str | None = None
    emotion: str | None = None


@dataclass
class GestureDetection:
    """Detected hand gesture."""
    gesture_name: str
    confidence: float
    hand_landmarks: list[tuple[float, float, float]]  # x, y, z normalized
    handedness: str  # Left/Right
    bbox: tuple[int, int, int, int]


@dataclass
class VisionResult:
    """Complete vision analysis result."""
    timestamp: float
    frame_id: int
    objects: list[DetectedObject] = field(default_factory=list)
    faces: list[FaceDetection] = field(default_factory=list)
    gestures: list[GestureDetection] = field(default_factory=list)
    scene_description: str = ""
    text_regions: list[dict] = field(default_factory=list)
    pose_keypoints: list[dict] | None = None
    processing_time: float = 0.0


# =============================================================================
# YOLO DETECTOR
# =============================================================================

class YOLODetector:
    """YOLOv8 object detection."""

    def __init__(
        self,
        model_path: str = "yolov8n.pt",
        confidence: float = 0.5,
        iou: float = 0.45,
        device: str = "auto",
    ):
        self.model_path = model_path
        self.confidence = confidence
        self.iou = iou
        self.device = device
        self._model = None
        self._class_names = {}

    async def initialize(self) -> bool:
        try:
            from ultralytics import YOLO
            import torch

            if self.device == "auto":
                self.device = "cuda" if torch.cuda.is_available() else "cpu"

            self._model = YOLO(self.model_path)
            self._model.to(self.device)
            self._class_names = self._model.names
            logger.info(f"YOLOv8 initialized: {self.model_path} on {self.device}")
            return True

        except ImportError:
            logger.warning("ultralytics not installed")
            return False
        except Exception as e:
            logger.error(f"YOLO init failed: {e}")
            return False

    def detect(self, frame: np.ndarray) -> list[DetectedObject]:
        """Detect objects in frame."""
        if self._model is None:
            return []

        try:
            results = self._model(frame, conf=self.confidence, iou=self.iou, verbose=False)

            objects = []
            for r in results:
                boxes = r.boxes
                if boxes is not None:
                    for box in boxes:
                        x1, y1, x2, y2 = map(int, box.xyxy[0])
                        conf = float(box.conf[0])
                        cls = int(box.cls[0])

                        objects.append(DetectedObject(
                            class_id=cls,
                            class_name=self._class_names.get(cls, f"class_{cls}"),
                            confidence=conf,
                            bbox=(x1, y1, x2 - x1, y2 - y1),
                            center=((x1 + x2) // 2, (y1 + y2) // 2),
                        ))

            return objects

        except Exception as e:
            logger.error(f"YOLO detection error: {e}")
            return []


# =============================================================================
# FACE RECOGNIZER (DeepFace)
# =============================================================================

class FaceRecognizer:
    """Face detection and recognition using DeepFace."""

    def __init__(
        self,
        detector_backend: str = "opencv",
        recognition_model: str = "Facenet512",
        recognition_threshold: float = 0.6,
    ):
        self.detector_backend = detector_backend
        self.recognition_model = recognition_model
        self.recognition_threshold = recognition_threshold
        self._known_faces: dict[str, list[float]] = {}  # name -> embedding

    async def initialize(self) -> bool:
        try:
            from deepface import DeepFace
            self._DeepFace = DeepFace
            logger.info(f"DeepFace initialized with {self.recognition_model}")
            return True
        except ImportError:
            logger.warning("deepface not installed")
            return False
        except Exception as e:
            logger.error(f"DeepFace init failed: {e}")
            return False

    def enroll_face(self, name: str, image: np.ndarray) -> bool:
        """Enroll a face for recognition."""
        try:
            embedding = self._DeepFace.represent(
                image,
                model_name=self.recognition_model,
                detector_backend=self.detector_backend,
                enforce_detection=True,
            )[0]["embedding"]

            self._known_faces[name] = embedding
            logger.info(f"Enrolled face: {name}")
            return True

        except Exception as e:
            logger.error(f"Face enrollment failed: {e}")
            return False

    def detect_and_recognize(self, frame: np.ndarray) -> list[FaceDetection]:
        """Detect and recognize faces in frame."""
        if not hasattr(self, '_DeepFace'):
            return []

        try:
            # Detect faces
            faces = self._DeepFace.extract_faces(
                frame,
                detector_backend=self.detector_backend,
                enforce_detection=False,
                align=True,
            )

            detections = []

            for face in faces:
                facial_area = face.get("facial_area", {})
                x, y, w, h = facial_area.get("x", 0), facial_area.get("y", 0), facial_area.get("w", 0), facial_area.get("h", 0)

                # Get embedding
                embedding_obj = self._DeepFace.represent(
                    face["face"],
                    model_name=self.recognition_model,
                    detector_backend="skip",  # Already detected
                    enforce_detection=False,
                )

                if not embedding_obj:
                    continue

                embedding = embedding_obj[0]["embedding"]

                # Recognize
                identity = None
                best_dist = float('inf')

                for name, known_emb in self._known_faces.items():
                    dist = self._cosine_distance(embedding, known_emb)
                    if dist < best_dist and dist < self.recognition_threshold:
                        best_dist = dist
                        identity = name

                detections.append(FaceDetection(
                    bbox=(x, y, w, h),
                    identity=identity,
                    confidence=1.0 - best_dist if identity else 0.0,
                    embedding=embedding,
                ))

            return detections

        except Exception as e:
            logger.error(f"Face recognition error: {e}")
            return []

    def _cosine_distance(self, emb1: list[float], emb2: list[float]) -> float:
        """Compute cosine distance between embeddings."""
        a = np.array(emb1)
        b = np.array(emb2)
        return 1.0 - (np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

    def get_enrolled_faces(self) -> list[str]:
        return list(self._known_faces.keys())

    def remove_face(self, name: str) -> bool:
        if name in self._known_faces:
            del self._known_faces[name]
            return True
        return False


# =============================================================================
# GESTURE RECOGNIZER (MediaPipe)
# =============================================================================

class GestureRecognizer:
    """Hand gesture recognition using MediaPipe."""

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

        # Gesture definitions
        self.gestures = {
            "thumbs_up": self._is_thumbs_up,
            "thumbs_down": self._is_thumbs_down,
            "peace": self._is_peace,
            "fist": self._is_fist,
            "open_palm": self._is_open_palm,
            "pointing": self._is_pointing,
            "ok_sign": self._is_ok_sign,
            "rock": self._is_rock,
        }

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
            logger.info("MediaPipe Hands initialized")
            return True
        except ImportError:
            logger.warning("mediapipe not installed")
            return False
        except Exception as e:
            logger.error(f"MediaPipe init failed: {e}")
            return False

    def detect_gestures(self, frame: np.ndarray) -> list[GestureDetection]:
        """Detect hand gestures in frame."""
        if self._hands is None:
            return []

        try:
            # Convert BGR to RGB
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self._hands.process(rgb_frame)

            gestures = []

            if results.multi_hand_landmarks:
                for idx, hand_landmarks in enumerate(results.multi_hand_landmarks):
                    handedness = results.multi_handedness[idx].classification[0].label

                    # Extract landmarks
                    landmarks = []
                    for lm in hand_landmarks.landmark:
                        landmarks.append((lm.x, lm.y, lm.z))

                    # Recognize gesture
                    gesture_name, confidence = self._recognize_gesture(landmarks)

                    # Calculate bbox
                    h, w = frame.shape[:2]
                    x_coords = [int(lm.x * w) for lm in hand_landmarks.landmark]
                    y_coords = [int(lm.y * h) for lm in hand_landmarks.landmark]
                    bbox = (min(x_coords), min(y_coords), max(x_coords) - min(x_coords), max(y_coords) - min(y_coords))

                    gestures.append(GestureDetection(
                        gesture_name=gesture_name,
                        confidence=confidence,
                        hand_landmarks=landmarks,
                        handedness=handedness,
                        bbox=bbox,
                    ))

            return gestures

        except Exception as e:
            logger.error(f"Gesture detection error: {e}")
            return []

    def _recognize_gesture(self, landmarks: list[tuple[float, float, float]]) -> tuple[str, float]:
        """Recognize gesture from landmarks."""
        best_gesture = "unknown"
        best_confidence = 0.0

        for name, check_fn in self.gestures.items():
            confidence = check_fn(landmarks)
            if confidence > best_confidence:
                best_confidence = confidence
                best_gesture = name

        return best_gesture, best_confidence

    # Gesture detection functions (simplified)
    def _is_thumbs_up(self, lm: list) -> float:
        thumb_tip = lm[4]
        thumb_ip = lm[3]
        index_tip = lm[8]
        if thumb_tip[1] < thumb_ip[1] and thumb_tip[1] < index_tip[1]:
            return 0.9
        return 0.0

    def _is_thumbs_down(self, lm: list) -> float:
        thumb_tip = lm[4]
        thumb_ip = lm[3]
        index_tip = lm[8]
        if thumb_tip[1] > thumb_ip[1] and thumb_tip[1] > index_tip[1]:
            return 0.9
        return 0.0

    def _is_peace(self, lm: list) -> float:
        index_tip = lm[8]
        middle_tip = lm[12]
        ring_tip = lm[16]
        pinky_tip = lm[20]
        index_pip = lm[6]
        middle_pip = lm[10]

        if (index_tip[1] < index_pip[1] and middle_tip[1] < middle_pip[1] and
            ring_tip[1] > lm[14][1] and pinky_tip[1] > lm[18][1]):
            return 0.9
        return 0.0

    def _is_fist(self, lm: list) -> float:
        tips = [lm[8], lm[12], lm[16], lm[20]]
        pips = [lm[6], lm[10], lm[14], lm[18]]
        if all(t[1] > p[1] for t, p in zip(tips, pips)):
            return 0.8
        return 0.0

    def _is_open_palm(self, lm: list) -> float:
        tips = [lm[8], lm[12], lm[16], lm[20]]
        pips = [lm[6], lm[10], lm[14], lm[18]]
        if all(t[1] < p[1] for t, p in zip(tips, pips)):
            return 0.8
        return 0.0

    def _is_pointing(self, lm: list) -> float:
        index_tip = lm[8]
        index_pip = lm[6]
        middle_tip = lm[12]
        middle_pip = lm[10]
        if index_tip[1] < index_pip[1] and middle_tip[1] > middle_pip[1]:
            return 0.8
        return 0.0

    def _is_ok_sign(self, lm: list) -> float:
        thumb_tip = lm[4]
        index_tip = lm[8]
        dist = np.sqrt((thumb_tip[0] - index_tip[0])**2 + (thumb_tip[1] - index_tip[1])**2)
        if dist < 0.05:
            return 0.8
        return 0.0

    def _is_rock(self, lm: list) -> float:
        index_tip = lm[8]
        pinky_tip = lm[20]
        middle_tip = lm[12]
        ring_tip = lm[16]
        index_pip = lm[6]
        pinky_pip = lm[18]

        if (index_tip[1] < index_pip[1] and pinky_tip[1] < pinky_pip[1] and
            middle_tip[1] > lm[10][1] and ring_tip[1] > lm[14][1]):
            return 0.8
        return 0.0


# =============================================================================
# OCR ENGINE
# =============================================================================

class OCREngine:
    """Optical Character Recognition using Tesseract."""

    def __init__(self, languages: str = "eng+hin"):
        self.languages = languages
        self._tesseract_available = False

    async def initialize(self) -> bool:
        try:
            import pytesseract
            self._tesseract = pytesseract
            # Test
            pytesseract.get_tesseract_version()
            self._tesseract_available = True
            logger.info("Tesseract OCR initialized")
            return True
        except Exception:
            logger.warning("Tesseract not available")
            return False

    def extract_text(self, frame: np.ndarray) -> list[dict]:
        """Extract text regions from frame."""
        if not self._tesseract_available:
            return []

        try:
            # Convert to grayscale
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            # Get detailed data
            data = self._tesseract.image_to_data(gray, lang=self.languages, output_type=self._tesseract.Output.DICT)

            regions = []
            n_boxes = len(data['text'])

            for i in range(n_boxes):
                if int(data['conf'][i]) > 30 and data['text'][i].strip():
                    regions.append({
                        "text": data['text'][i],
                        "confidence": data['conf'][i],
                        "bbox": (data['left'][i], data['top'][i], data['width'][i], data['height'][i]),
                        "block_num": data['block_num'][i],
                        "line_num": data['line_num'][i],
                    })

            return regions

        except Exception as e:
            logger.error(f"OCR error: {e}")
            return []


# =============================================================================
# VISION ENGINE (MAIN)
# =============================================================================

class VisionEngine:
    """
    Unified vision engine coordinating all vision capabilities.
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
        self.camera_index = self.config.get("camera_index", 0)
        self.resolution = tuple(self.config.get("resolution", [1280, 720]))
        self.fps = self.config.get("fps", 30)

        # Components
        self.yolo = YOLODetector(
            model_path=self.config.get("yolo_model", "yolov8n.pt"),
            confidence=self.config.get("yolo_confidence", 0.5),
        )
        self.face_recognizer = FaceRecognizer(
            detector_backend=self.config.get("face_detector", "opencv"),
            recognition_model=self.config.get("face_model", "Facenet512"),
            recognition_threshold=self.config.get("face_threshold", 0.6),
        )
        self.gesture_recognizer = GestureRecognizer(
            max_hands=self.config.get("max_hands", 2),
            min_detection_confidence=self.config.get("gesture_detection_conf", 0.7),
            min_tracking_confidence=self.config.get("gesture_tracking_conf", 0.5),
        )
        self.ocr = OCREngine(languages=self.config.get("ocr_languages", "eng+hin"))

        # Active modes
        self.active_modes: set[VisionMode] = set()

        # Camera
        self._cap = None
        self._running = False
        self._process_task: asyncio.Task | None = None
        self._frame_id = 0

        # Callbacks
        self._frame_callback: Callable[[VisionResult], Any] | None = None

    async def initialize(self) -> bool:
        """Initialize all vision components."""
        results = []

        results.append(await self.yolo.initialize())
        results.append(await self.face_recognizer.initialize())
        results.append(await self.gesture_recognizer.initialize())
        results.append(await self.ocr.initialize())

        success = any(results)  # At least one working
        if success:
            logger.info("VisionEngine initialized")
        return success

    def set_modes(self, modes: list[VisionMode]) -> None:
        """Set active vision modes."""
        self.active_modes = set(modes)

    def add_mode(self, mode: VisionMode) -> None:
        self.active_modes.add(mode)

    def remove_mode(self, mode: VisionMode) -> None:
        self.active_modes.discard(mode)

    async def start(self) -> None:
        """Start vision processing."""
        if self._running:
            return
        if cv2 is None:
            logger.warning("OpenCV (cv2) not installed; camera loop disabled")
            return

        self._running = True

        # Open camera
        self._cap = cv2.VideoCapture(self.camera_index)
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.resolution[0])
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.resolution[1])
        self._cap.set(cv2.CAP_PROP_FPS, self.fps)

        if not self._cap.isOpened():
            logger.error("Failed to open camera")
            self._running = False
            return

        # Start processing loop
        self._process_task = asyncio.create_task(self._process_loop())
        logger.info("VisionEngine started")

    async def process_frame(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Process a single incoming frame payload (e.g. from WebSocket)."""
        if cv2 is None or np is None:
            return {"status": "error", "error": "OpenCV/NumPy not installed"}
        frame_b64 = payload.get("frame") or payload.get("image_base64") or payload.get("data")
        if not frame_b64:
            return {"status": "error", "error": "frame data is required"}
        try:
            raw = base64.b64decode(frame_b64.split(",")[-1])
            arr = np.frombuffer(raw, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is None:
                return {"status": "error", "error": "Invalid image frame"}
            self._frame_id += 1
            start = time.time()
            result = await self._analyze_frame(frame)
            result.timestamp = time.time()
            result.frame_id = self._frame_id
            result.processing_time = time.time() - start
            return {"status": "ok", **self._result_to_dict(result)}
        except Exception as e:
            logger.error(f"process_frame error: {e}")
            return {"status": "error", "error": str(e)}

    async def stop(self) -> None:
        """Stop vision processing."""
        self._running = False

        if self._process_task:
            self._process_task.cancel()
            try:
                await self._process_task
            except asyncio.CancelledError:
                pass

        if self._cap:
            self._cap.release()

        logger.info("VisionEngine stopped")

    async def _process_loop(self) -> None:
        """Main vision processing loop."""
        while self._running:
            try:
                ret, frame = self._cap.read()
                if not ret:
                    await asyncio.sleep(0.01)
                    continue

                self._frame_id += 1
                start = time.time()

                # Run active vision modes
                result = await self._analyze_frame(frame)

                result.timestamp = time.time()
                result.frame_id = self._frame_id
                result.processing_time = time.time() - start

                # Callback
                if self._frame_callback:
                    await self._frame_callback(result)

                # Broadcast via WebSocket
                if self.websocket_manager:
                    await self.websocket_manager.broadcast({
                        "type": "vision_result",
                        "payload": self._result_to_dict(result),
                    }, room="vision")

                # Emit event
                if self.event_bus:
                    await self.event_bus.publish_sync(
                        event_type="vision.frame_processed",
                        source="vision_engine",
                        payload=self._result_to_dict(result),
                    )

                # Control FPS
                await asyncio.sleep(max(0, 1.0 / self.fps - (time.time() - start)))

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Vision process error: {e}")
                await asyncio.sleep(0.1)

    async def _analyze_frame(self, frame: np.ndarray) -> VisionResult:
        """Analyze frame with active modes."""
        result = VisionResult(timestamp=0, frame_id=0)

        # Object detection
        if VisionMode.OBJECT_DETECTION in self.active_modes:
            result.objects = self.yolo.detect(frame)

        # Face recognition
        if VisionMode.FACE_RECOGNITION in self.active_modes:
            result.faces = self.face_recognizer.detect_and_recognize(frame)

        # Gesture recognition
        if VisionMode.GESTURE_RECOGNITION in self.active_modes:
            result.gestures = self.gesture_recognizer.detect_gestures(frame)

        # OCR
        if VisionMode.OCR in self.active_modes:
            result.text_regions = self.ocr.extract_text(frame)

        return result

    def _result_to_dict(self, result: VisionResult) -> dict:
        return {
            "timestamp": result.timestamp,
            "frame_id": result.frame_id,
            "processing_time": result.processing_time,
            "objects": [
                {
                    "class_id": obj.class_id,
                    "class_name": obj.class_name,
                    "confidence": obj.confidence,
                    "bbox": obj.bbox,
                    "center": obj.center,
                }
                for obj in result.objects
            ],
            "faces": [
                {
                    "bbox": face.bbox,
                    "identity": face.identity,
                    "confidence": face.confidence,
                    "age": face.age,
                    "gender": face.gender,
                    "emotion": face.emotion,
                }
                for face in result.faces
            ],
            "gestures": [
                {
                    "gesture_name": g.gesture_name,
                    "confidence": g.confidence,
                    "handedness": g.handedness,
                    "bbox": g.bbox,
                }
                for g in result.gestures
            ],
            "text_regions": result.text_regions,
        }

    def set_frame_callback(self, callback: Callable[[VisionResult], Any]) -> None:
        self._frame_callback = callback

    def enroll_face(self, name: str, image: np.ndarray) -> bool:
        return self.face_recognizer.enroll_face(name, image)

    def get_enrolled_faces(self) -> list[str]:
        return self.face_recognizer.get_enrolled_faces()

    def remove_face(self, name: str) -> bool:
        return self.face_recognizer.remove_face(name)

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "active_modes": [m.value for m in self.active_modes],
            "camera_index": self.camera_index,
            "resolution": self.resolution,
            "fps": self.fps,
            "frame_id": self._frame_id,
            "enrolled_faces": len(self.face_recognizer.get_enrolled_faces()),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_vision: VisionEngine | None = None


def get_vision_engine(
    config: dict | None = None,
    websocket_manager=None,
    event_bus=None,
) -> VisionEngine:
    global _global_vision
    if _global_vision is None:
        _global_vision = VisionEngine(config, websocket_manager, event_bus)
    return _global_vision


async def init_vision_engine(
    config: dict | None = None,
    websocket_manager=None,
    event_bus=None,
) -> VisionEngine:
    engine = get_vision_engine(config, websocket_manager, event_bus)
    await engine.initialize()
    return engine


async def shutdown_vision_engine() -> None:
    global _global_vision
    if _global_vision:
        await _global_vision.stop()
        _global_vision = None


__all__ = [
    "VisionEngine",
    "YOLODetector",
    "FaceRecognizer",
    "GestureRecognizer",
    "OCREngine",
    "DetectedObject",
    "FaceDetection",
    "GestureDetection",
    "VisionResult",
    "VisionMode",
    "get_vision_engine",
    "init_vision_engine",
    "shutdown_vision_engine",
]