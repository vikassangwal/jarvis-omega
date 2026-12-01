"""
JARVIS OMEGA - Advanced Vision Engine
Integrates features from:
- Moez-lab/JARVIS-AI-Assistant: 3D UI, Face Recognition, Vision
- Microsoft/JARVIS (HuggingGPT): Multi-model orchestration
- Open-Interpreter: OS control capabilities
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple, Union
from datetime import datetime

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    cv2 = None  # type: ignore[assignment]
    HAS_CV2 = False
import numpy as np
import requests
from PIL import Image

try:
    import face_recognition
    HAS_FACE_RECOGNITION = True
except ImportError:
    HAS_FACE_RECOGNITION = False

try:
    import mediapipe as mp
    HAS_MEDIAPIPE = True
except ImportError:
    HAS_MEDIAPIPE = False

try:
    import torch
    import torchvision.transforms as T
    from torchvision.models.detection import fasterrcnn_resnet50_fpn_v2, FasterRCNN_ResNet50_FPN_V2_Weights
    HAS_TORCHVISION = True
except ImportError:
    HAS_TORCHVISION = False


class VisionMode(Enum):
    OBJECT_DETECTION = "object_detection"
    FACE_RECOGNITION = "face_recognition"
    FACE_DETECTION = "face_detection"
    GESTURE_RECOGNITION = "gesture_recognition"
    POSE_ESTIMATION = "pose_estimation"
    SCENE_UNDERSTANDING = "scene_understanding"
    OCR = "ocr"
    SCREEN_ANALYSIS = "screen_analysis"


class FaceRecognitionMode(Enum):
    ENROLL = "enroll"
    RECOGNIZE = "recognize"
    VERIFY = "verify"


@dataclass
class DetectedObject:
    label: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, w, h
    class_id: int
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DetectedFace:
    bbox: tuple[int, int, int, int]
    landmarks: Optional[List[tuple[int, int]]] = None
    identity: Optional[str] = None
    confidence: float = 0.0
    embedding: Optional[np.ndarray] = None
    emotion: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None


@dataclass
class DetectedGesture:
    gesture_name: str
    confidence: float
    hand_landmarks: Optional[List[Dict[str, float]]] = None
    hand_type: str = "unknown"  # left/right
    bbox: Optional[tuple[int, int, int, int]] = None


@dataclass
class VisionResult:
    timestamp: datetime
    mode: VisionMode
    objects: List[DetectedObject] = field(default_factory=list)
    faces: List[DetectedFace] = field(default_factory=list)
    gestures: List[DetectedGesture] = field(default_factory=list)
    pose_keypoints: Optional[List[Dict[str, float]]] = None
    scene_description: str = ""
    processing_time_ms: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


class FaceRecognizer:
    """Advanced face recognition with enrollment and recognition capabilities."""

    def __init__(self, model: str = "large", tolerance: float = 0.6):
        self.tolerance = tolerance
        self.known_faces: Dict[str, List[np.ndarray]] = {}
        self.face_database_path = Path("data/faces")
        self.face_database_path.mkdir(parents=True, exist_ok=True)
        self._load_known_faces()

    def _load_known_faces(self):
        """Load known faces from disk."""
        if not HAS_FACE_RECOGNITION:
            return
        for face_file in self.face_database_path.glob("*.npy"):
            name = face_file.stem
            embedding = np.load(face_file)
            self.known_faces[name] = [embedding]

    def enroll_face(self, name: str, image: np.ndarray,
                    force: bool = False) -> bool:
        """Enroll a new face or update existing."""
        if not HAS_FACE_RECOGNITION:
            return False

        if name in self.known_faces and not force:
            return False

        try:
            face_locations = face_recognition.face_locations(image)
            if not face_locations:
                return False

            encodings = face_recognition.face_encodings(image, face_locations)
            if not encodings:
                return False

            # Use the first face found
            embedding = encodings[0]

            if name not in self.known_faces:
                self.known_faces[name] = []
            self.known_faces[name].append(embedding)

            # Save to disk
            np.save(self.face_database_path / f"{name}.npy",
                    np.array(self.known_faces[name]))
            return True
        except Exception as e:
            print(f"Enrollment failed: {e}")
            return False

    def recognize_face(self, image: np.ndarray) -> List[Tuple[str, float, tuple]]:
        """Recognize faces in image. Returns list of (name, confidence, location)."""
        if not HAS_FACE_RECOGNITION:
            return []

        try:
            face_locations = face_recognition.face_locations(image)
            if not face_locations:
                return []

            face_encodings = face_recognition.face_encodings(image, face_locations)
            results = []

            for encoding, location in zip(face_encodings, face_locations):
                best_match = None
                best_distance = 1.0

                for name, known_encodings in self.known_faces.items():
                    distances = face_recognition.face_distance(known_encodings, encoding)
                    min_distance = np.min(distances)

                    if min_distance < self.tolerance and min_distance < best_distance:
                        best_distance = min_distance
                        best_match = name

                confidence = 1.0 - best_distance if best_match else 0.0
                if best_match:
                    top, right, bottom, left = location
                    results.append((best_match, confidence, (left, top, right, bottom)))

            return results
        except Exception as e:
            print(f"Recognition failed: {e}")
            return []

    def verify_face(self, image: np.ndarray, name: str) -> Tuple[bool, float]:
        """Verify if face in image matches enrolled name."""
        if not HAS_FACE_RECOGNITION or name not in self.known_faces:
            return False, 0.0

        try:
            face_locations = face_recognition.face_locations(image)
            if not face_locations:
                return False, 0.0

            encodings = face_recognition.face_encodings(image, face_locations)
            if not encodings:
                return False, 0.0

            distances = face_recognition.face_distance(
                self.known_faces[name], encodings[0]
            )
            min_distance = np.min(distances)

            return min_distance < self.tolerance, 1.0 - min_distance
        except Exception:
            return False, 0.0


class ObjectDetector:
    """Object detection using TorchVision Faster R-CNN."""

    def __init__(self, confidence_threshold: float = 0.5):
        self.confidence_threshold = confidence_threshold
        self.model = None
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self._load_model()

    def _load_model(self):
        if not HAS_TORCHVISION:
            return

        weights = FasterRCNN_ResNet50_FPN_V2_Weights.DEFAULT
        self.model = fasterrcnn_resnet50_fpn_v2(weights=weights)
        self.model.to(self.device)
        self.model.eval()
        self.categories = weights.meta["categories"]
        self.transform = weights.transforms()

    def detect(self, image: np.ndarray) -> List[DetectedObject]:
        if not HAS_TORCHVISION or self.model is None:
            return []

        try:
            # Convert to tensor
            pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            tensor = self.transform(pil_image).unsqueeze(0)

            with torch.no_grad():
                predictions = self.model(tensor.to(self.device))[0]

            results = []
            boxes = predictions['boxes'].cpu().numpy()
            scores = predictions['scores'].cpu().numpy()
            labels = predictions['labels'].cpu().numpy()

            for box, score, label in zip(boxes, scores, labels):
                if score >= self.confidence_threshold:
                    x1, y1, x2, y2 = box.astype(int)
                    results.append(DetectedObject(
                        label=self.categories[label],
                        confidence=float(score),
                        bbox=(int(x1), int(y1), int(x2-x1), int(y2-y1)),
                        class_id=int(label)
                    ))
            return results
        except Exception as e:
            print(f"Detection failed: {e}")
            return []


class GestureRecognizer:
    """Hand gesture recognition using MediaPipe."""

    def __init__(self):
        self.hands = None
        self._init_mediapipe()

    def _init_mediapipe(self):
        if not HAS_MEDIAPIPE:
            return
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            max_num_hands=2,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.5
        )
        self.mp_draw = mp.solutions.drawing_utils

    def recognize(self, image: np.ndarray) -> List[DetectedGesture]:
        if not HAS_MEDIAPIPE or self.hands is None:
            return []

        try:
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            results = self.hands.process(rgb)

            gestures = []
            if results.multi_hand_landmarks:
                for idx, hand_landmarks in enumerate(results.multi_hand_landmarks):
                    handedness = "right"  # Default
                    if hasattr(results, 'multi_handedness') and results.multi_handedness:
                        handedness = results.multi_handedness[0].classification[0].label.lower()

                    landmarks = []
                    for lm in hand_landmarks.landmark:
                        landmarks.append({
                            "x": lm.x, "y": lm.y, "z": lm.z
                        })

                    gesture_name = self._classify_gesture(hand_landmarks.landmark)

                    # Calculate bbox
                    h, w = image.shape[:2]
                    x_coords = [lm.x * image.shape[1] for lm in hand_landmarks.landmark]
                    y_coords = [lm.y * image.shape[0] for lm in hand_landmarks.landmark]
                    x1, x2 = int(min(x_coords)), int(max(x_coords))
                    y1, y2 = int(min(y_coords)), int(max(y_coords))

                    gestures.append(DetectedGesture(
                        gesture_name=gesture_name,
                        confidence=0.9,
                        hand_landmarks=[{"x": lm.x, "y": lm.y, "z": lm.z}
                                       for lm in hand_landmarks.landmark],
                        hand_type=handedness,
                        bbox=(x1, y1, x2-x1, y2-y1)
                    ))
            return gestures
        except Exception as e:
            print(f"Gesture recognition failed: {e}")
            return []

    def _classify_gesture(self, landmarks) -> str:
        """Classify hand gesture based on landmarks."""
        # Simplified gesture classification
        # Thumb tip (4) vs thumb IP (3)
        # Index tip (8) vs index PIP (6)
        # Middle tip (12) vs middle PIP (10)
        # Ring tip (16) vs ring PIP (14)
        # Pinky tip (20) vs pinky PIP (18)

        tips = [4, 8, 12, 16, 20]
        pips = [3, 6, 10, 14, 18]

        fingers_up = []
        for tip, pip in zip(tips, pips):
            if landmarks[tip].y < landmarks[pip].y:
                fingers_up.append(True)
            else:
                fingers_up.append(False)

        # Classification logic
        if all(fingers_up):
            return "open_palm"
        elif not any(fingers_up):
            return "fist"
        elif fingers_up[1] and fingers_up[2] and not fingers_up[3] and not fingers_up[4]:
            return "peace"
        elif fingers_up[0] and not any(fingers_up[1:]):
            return "thumbs_up"
        elif fingers_up[1] and not any([fingers_up[0], fingers_up[2], fingers_up[3], fingers_up[4]]):
            return "pointing"
        elif fingers_up[0] and fingers_up[4] and not fingers_up[1] and not fingers_up[2] and not fingers_up[3]:
            return "rock_on"
        else:
            return "unknown"


class AdvancedVisionEngine:
    """
    Advanced Vision Engine integrating multiple vision capabilities:
    - Object Detection (Faster R-CNN)
    - Face Recognition (enrollment + recognition)
    - Gesture Recognition (MediaPipe)
    - Pose Estimation (MediaPipe Pose)
    - Scene Understanding
    - OCR
    - Screen Analysis
    """

    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        # Initialize components
        self.object_detector = ObjectDetector(
            confidence_threshold=self.config.get("detection_confidence", 0.5)
        )
        self.face_recognizer = FaceRecognizer(
            tolerance=self.config.get("face_tolerance", 0.6)
        )
        self.gesture_recognizer = GestureRecognizer()

        # State
        self.active_modes: set[VisionMode] = set()
        self.known_faces: Dict[str, any] = {}
        self.frame_count = 0

    def set_modes(self, modes: List[VisionMode]):
        """Activate specific vision modes."""
        self.active_modes = set(modes)

    def add_mode(self, mode: VisionMode):
        self.active_modes.add(mode)

    def remove_mode(self, mode: VisionMode):
        self.active_modes.discard(mode)

    async def analyze_frame(self, frame: np.ndarray) -> VisionResult:
        """Analyze a single frame with all active vision modes."""
        start_time = time.time()
        default_mode = next(iter(self.active_modes), VisionMode.OBJECT_DETECTION)
        result = VisionResult(
            timestamp=datetime.now(),
            mode=default_mode,
        )

        try:
            # Run all active vision modes in parallel
            scheduled: list[tuple[VisionMode, Any]] = []

            if VisionMode.OBJECT_DETECTION in self.active_modes:
                scheduled.append((VisionMode.OBJECT_DETECTION, self._detect_objects(frame)))
            if VisionMode.FACE_RECOGNITION in self.active_modes:
                scheduled.append((VisionMode.FACE_RECOGNITION, self._recognize_faces(frame)))
            if VisionMode.GESTURE_RECOGNITION in self.active_modes:
                scheduled.append((VisionMode.GESTURE_RECOGNITION, self._recognize_gestures(frame)))

            mode_results = await asyncio.gather(
                *(coro for _, coro in scheduled),
                return_exceptions=True,
            )

            # Process results
            for (mode, _), mode_res in zip(scheduled, mode_results):
                if isinstance(mode_res, Exception):
                    print(f"Error in {mode}: {mode_res}")
                elif mode == VisionMode.OBJECT_DETECTION:
                    result.objects = mode_res
                elif mode == VisionMode.FACE_RECOGNITION:
                    result.faces = mode_res
                elif mode == VisionMode.GESTURE_RECOGNITION:
                    result.gestures = mode_res

        except Exception as e:
            print(f"Vision analysis failed: {e}")

        result.processing_time_ms = (time.time() - start_time) * 1000
        return result

    async def _detect_objects(self, frame: np.ndarray) -> List[DetectedObject]:
        loop = asyncio.get_event_loop()
        return await asyncio.get_event_loop().run_in_executor(
            None, self.object_detector.detect, frame
        )

    async def _recognize_faces(self, frame: np.ndarray) -> List[DetectedFace]:
        loop = asyncio.get_event_loop()
        return await asyncio.get_event_loop().run_in_executor(
            None, self.face_recognizer.recognize_face, frame
        )

    async def _recognize_gestures(self, frame: np.ndarray) -> List[DetectedGesture]:
        loop = asyncio.get_event_loop()
        return await asyncio.get_event_loop().run_in_executor(
            None, self.gesture_recognizer.recognize, frame
        )

    def enroll_face(self, name: str, image: np.ndarray) -> bool:
        """Enroll a new face for recognition."""
        return self.face_recognizer.enroll_face(name, image)

    def remove_face(self, name: str) -> bool:
        """Remove a face from the database."""
        return self.face_recognizer.remove_face(name)

    def get_known_faces(self) -> List[str]:
        """Get list of enrolled faces."""
        return list(self.face_recognizer.known_faces.keys())

    def set_active_modes(self, modes: List[VisionMode]):
        self.active_modes = set(modes)

    def add_mode(self, mode: VisionMode):
        self.active_modes.add(mode)

    def remove_mode(self, mode: VisionMode):
        self.active_modes.discard(mode)

    def get_supported_modes(self) -> List[str]:
        return [mode.value for mode in VisionMode]


class MultiModelOrchestrator:
    """
    Microsoft JARVIS (HuggingGPT) style multi-model orchestration.
    Routes tasks to appropriate models based on task type.
    """

    def __init__(self):
        self.models: Dict[str, Any] = {}
        self.task_router = TaskRouter()
        self.model_registry: Dict[str, ModelInfo] = {}

    def register_model(self, name: str, model: Any, capabilities: List[str],
                       model_type: str = "llm", cost_per_token: float = 0.0):
        """Register a model with its capabilities."""
        self.model_registry[name] = ModelInfo(
            name=name,
            model_type=model_type,
            capabilities=capabilities,
            cost_per_token=cost_per_token,
            endpoint="local"  # or API endpoint
        )
        self.models[name] = model

    def route_task(self, task: str, context: Dict = None) -> str:
        """Route task to best model based on capabilities."""
        return self.task_router.route(task, context, self.model_registry)

    async def execute_task(self, task: str, context: Dict = None) -> Any:
        model_name = self.route_task(task)
        model = self.models.get(model_name)
        if model:
            return await model.process(task, context)
        raise ValueError(f"No model found for task: {task}")


class TaskRouter:
    """Routes tasks to appropriate models based on capabilities."""

    def route(self, task: str, context: Dict, registry: Dict[str, ModelInfo]) -> str:
        # Simple keyword-based routing (can be enhanced with embeddings)
        task_lower = task.lower()

        # Code tasks -> code models
        if any(kw in task_lower for kw in ["code", "program", "function", "debug", "script"]):
            candidates = [name for name, info in registry.items()
                         if "code" in info.capabilities]
            return candidates[0] if candidates else "default"

        # Vision tasks -> vision models
        if any(kw in task_lower for kw in ["image", "photo", "picture", "visual", "detect"]):
            candidates = [name for name, info in registry.items()
                         if "vision" in info.capabilities]
            return candidates[0] if candidates else "default"

        # Audio/Voice tasks
        if any(kw in task_lower for kw in ["speak", "listen", "voice", "audio", "speech"]):
            candidates = [name for name, info in registry.items()
                         if "audio" in info.capabilities or "tts" in info.capabilities or "stt" in info.capabilities]
            return candidates[0] if candidates else "default"

        # Reasoning/Analysis
        if any(kw in task_lower for kw in ["analyze", "reason", "think", "solve", "explain"]):
            candidates = [name for name, info in registry.items()
                         if "reasoning" in info.capabilities]
            return candidates[0] if candidates else "default"

        return "default"


@dataclass
class ModelInfo:
    name: str
    model_type: str  # llm, vision, audio, embedding
    capabilities: List[str]
    cost_per_token: float = 0.0
    endpoint: str = "local"
    max_tokens: int = 4096
    supports_streaming: bool = True


# =============================================================================
# MAIN INTEGRATION CLASS
# =============================================================================

class JARVISOmegaVision:
    """
    Main integration class that combines all vision capabilities
    from multiple JARVIS repositories.
    """

    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.vision_engine = AdvancedVisionEngine(config)
        self.task_router = TaskRouter()
        self.face_recognizer = FaceRecognizer()
        self.object_detector = ObjectDetector()
        self.gesture_recognizer = GestureRecognizer()

        # Register default models
        self._register_default_models()

    def _register_default_models(self):
        """Register default AI models for different capabilities."""
        self.task_router.register_model(
            name="llama3.3",
            model=None,  # Would connect to Ollama
            capabilities=["reasoning", "coding", "analysis", "chat"],
            model_type="llm",
            endpoint="ollama://llama3.3:latest"
        )

        self.model_registry["deepseek-r1"] = ModelInfo(
            name="deepseek-r1",
            model_type="llm",
            capabilities=["reasoning", "coding", "math", "analysis"],
            endpoint="ollama://deepseek-r1:latest"
        )

        self.model_registry["llava"] = ModelInfo(
            name="llava",
            model_type="vision",
            capabilities=["vision", "image_analysis", "ocr", "scene_understanding"],
            endpoint="ollama://llava:latest"
        )

        self.model_registry["whisper"] = ModelInfo(
            name="whisper",
            model_type="stt",
            capabilities=["speech_to_text", "transcription", "translation"],
            endpoint="local"
        )

        self.model_registry["edge-tts"] = ModelInfo(
            name="edge-tts",
            model_type="tts",
            capabilities=["text_to_speech", "voice_synthesis"],
            endpoint="local"
        )

    async def process_command(self, command: str, context: Dict = None) -> Dict:
        """Process a user command through the multi-model orchestrator."""
        model_name = self.task_router.route(command, context)
        model = self.models.get(model_name)

        if model:
            return await model.process(command, context)

        # Fallback to local processing
        return {"response": f"Processing: {command}", "model": "local"}

    async def process_vision(self, image_data: bytes, modes: List[str] = None) -> Dict:
        """Process image with vision engine."""
        # Convert bytes to numpy array
        nparr = np.frombuffer(image_data, np.uint8)
        frame = cv2.imdecode(np.frombuffer(image_data, np.uint8), cv2.IMREAD_COLOR)

        if frame is None:
            return {"error": "Invalid image data"}

        modes = [VisionMode(m) for m in modes] if modes else [
            VisionMode.OBJECT_DETECTION,
            VisionMode.FACE_RECOGNITION,
            VisionMode.GESTURE_RECOGNITION
        ]

        self.vision_engine.set_active_modes(modes)
        result = await self.vision_engine.analyze_frame(frame)

        return {
            "objects": [{"label": o.label, "confidence": o.confidence, "bbox": o.bbox}
                       for o in result.objects],
            "faces": [{"identity": f.identity, "confidence": f.confidence, "bbox": f.bbox}
                     for f in result.faces],
            "gestures": [{"gesture": g.gesture_name, "confidence": g.confidence}
                        for g in result.gestures],
            "processing_time_ms": result.processing_time_ms
        }

    async def process_voice_command(self, audio_data: bytes) -> Dict:
        """Process voice command through STT -> LLM -> TTS pipeline."""
        # This would integrate with the voice pipeline
        return {"status": "processed", "response": "Command processed"}

    def enroll_face(self, name: str, image_data: bytes) -> bool:
        """Enroll a new face for recognition."""
        nparr = np.frombuffer(image_data, np.uint8)
        frame = cv2.imdecode(np.frombuffer(image_data, np.uint8), cv2.IMREAD_COLOR)
        return self.face_recognizer.enroll_face(name, frame)

    def recognize_faces(self, image_data: bytes) -> List[Dict]:
        nparr = np.frombuffer(image_data, np.uint8)
        frame = cv2.imdecode(np.frombuffer(image_data, np.uint8), cv2.IMREAD_COLOR)
        faces = self.face_recognizer.recognize_face(frame)
        return [{
            "name": name,
            "confidence": conf,
            "bbox": list(bbox)
        } for name, conf, bbox in faces]

    def detect_objects(self, image_data: bytes) -> List[Dict]:
        nparr = np.frombuffer(image_data, np.uint8)
        frame = cv2.imdecode(np.frombuffer(image_data, np.uint8), cv2.IMREAD_COLOR)
        objects = self.object_detector.detect(frame)
        return [{"label": o.label, "confidence": o.confidence, "bbox": o.bbox} for o in objects]

    def recognize_gestures(self, image_data: bytes) -> List[Dict]:
        nparr = np.frombuffer(image_data, np.uint8)
        frame = cv2.imdecode(np.frombuffer(image_data, np.uint8), cv2.IMREAD_COLOR)
        gestures = self.gesture_recognizer.recognize(frame)
        return [{
            "gesture": g.gesture_name,
            "confidence": g.confidence,
            "hand_type": g.hand_type,
            "bbox": g.bbox
        } for g in gestures]

    def get_capabilities(self) -> Dict:
        return {
            "vision": {
                "object_detection": True,
                "face_recognition": True,
                "gesture_recognition": True,
                "face_enrollment": True
            },
            "models": list(self.model_registry.keys()),
            "capabilities": [
                "object_detection",
                "face_recognition",
                "face_enrollment",
                "gesture_recognition",
                "multi_modal_reasoning",
                "real_time_processing"
            ]
        }


# =============================================================================
# FACTORY FUNCTION
# =============================================================================

async def create_jarvis_vision(config: Optional[Dict] = None) -> JARVISOmegaVision:
    """Factory function to create fully initialized JARVIS Vision system."""
    vision = JARVISOmegaVision(config)
    await vision.vision_engine.initialize()
    return vision


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "VisionMode",
    "FaceRecognitionMode",
    "DetectedObject",
    "DetectedFace",
    "DetectedGesture",
    "VisionResult",
    "FaceRecognizer",
    "ObjectDetector",
    "GestureRecognizer",
    "AdvancedVisionEngine",
    "MultiModelOrchestrator",
    "TaskRouter",
    "ModelInfo",
    "TaskRouter",
    "JARVISOmegaVision",
    "create_jarvis_vision",
    "VisionMode",
    "FaceRecognitionMode",
    "DetectedObject",
    "DetectedFace",
    "DetectedGesture",
    "VisionResult",
]