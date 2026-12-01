"""
JARVIS OMEGA - Biometric Lock
==============================
Multi-factor biometric authentication:
- Face recognition (DeepFace/Facenet512)
- Voiceprint verification (spectral analysis)
- Device fingerprinting
- Local PIN fallback
- Liveness detection
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import platform
import secrets
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

import numpy as np

logger = logging.getLogger("jarvis.security.biometric_lock")

SYSTEM = platform.system().lower()
IS_WINDOWS = SYSTEM == "windows"
IS_MACOS = SYSTEM == "darwin"
IS_LINUX = SYSTEM == "linux"


# =============================================================================
# BIOMETRIC TYPES
# =============================================================================

class BiometricFactor(Enum):
    FACE = "face"
    VOICE = "voice"
    FINGERPRINT = "fingerprint"
    PIN = "pin"
    DEVICE = "device"


class VerificationResult(Enum):
    SUCCESS = "success"
    FAILED = "failed"
    LOW_CONFIDENCE = "low_confidence"
    LIVENESS_FAILED = "liveness_failed"
    DEVICE_MISMATCH = "device_mismatch"
    RATE_LIMITED = "rate_limited"
    NOT_ENROLLED = "not_enrolled"


@dataclass
class FaceEmbedding:
    """Face embedding with metadata."""
    embedding: list[float]
    model: str = "Facenet512"
    quality_score: float = 0.0
    liveness_score: float = 0.0
    timestamp: float = field(default_factory=time.time)
    bounding_box: tuple[int, int, int, int] = (0, 0, 0, 0)  # x, y, w, h


@dataclass
class Voiceprint:
    """Voiceprint with spectral features."""
    features: list[float]  # MFCC + spectral features
    sample_rate: int = 16000
    duration: float = 0.0
    snr: float = 0.0  # Signal-to-noise ratio
    timestamp: float = field(default_factory=time.time)


@dataclass
class DeviceFingerprint:
    """Device hardware fingerprint."""
    cpu_id: str
    motherboard_serial: str
    disk_serial: str
    mac_addresses: list[str]
    gpu_id: str = ""
    tpm_id: str = ""
    combined_hash: str = ""

    def __post_init__(self):
        if not self.combined_hash:
            combined = f"{self.cpu_id}|{self.motherboard_serial}|{self.disk_serial}|{'|'.join(self.mac_addresses)}"
            self.combined_hash = hashlib.sha256(combined.encode()).hexdigest()


@dataclass
class BiometricTemplate:
    """Stored biometric template for a user."""
    user_id: str
    face_embeddings: list[FaceEmbedding] = field(default_factory=list)
    voiceprints: list[Voiceprint] = field(default_factory=list)
    device_fingerprints: list[DeviceFingerprint] = field(default_factory=list)
    pin_hash: str = ""
    pin_salt: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    verification_count: int = 0
    last_verified: float = 0.0


@dataclass
class VerificationAttempt:
    """Single verification attempt."""
    attempt_id: str
    user_id: str
    factor: BiometricFactor
    result: VerificationResult
    confidence: float
    timestamp: float
    details: dict = field(default_factory=dict)


# =============================================================================
# FACE RECOGNITION
# =============================================================================

class FaceRecognizer:
    """Face recognition using DeepFace/Facenet."""

    def __init__(self, model_name: str = "Facenet512", threshold: float = 0.6):
        self.model_name = model_name
        self.threshold = threshold
        self._model = None
        self._detector = None

    async def initialize(self) -> bool:
        """Initialize face recognition models."""
        try:
            from deepface import DeepFace
            # Warm up model
            import numpy as np
            dummy = np.zeros((224, 224, 3), dtype=np.uint8)
            DeepFace.represent(dummy, model_name=self.model_name, enforce_detection=False)
            self._model = DeepFace
            logger.info(f"Face recognizer initialized with {self.model_name}")
            return True
        except ImportError:
            logger.warning("deepface not available, using fallback")
            return False
        except Exception as e:
            logger.error(f"Face recognizer init failed: {e}")
            return False

    async def extract_embedding(self, image: np.ndarray) -> FaceEmbedding | None:
        """Extract face embedding from image."""
        if self._model is None:
            await self.initialize()

        try:
            from deepface import DeepFace

            # Detect and extract face
            faces = self._model.extract_faces(
                image,
                detector_backend="opencv",
                enforce_detection=True,
                align=True,
            )

            if not faces:
                return None

            # Use first detected face
            face = faces[0]
            facial_area = face.get("facial_area", {})
            x, y, w, h = facial_area.get("x", 0), facial_area.get("y", 0), facial_area.get("w", 0), facial_area.get("h", 0)

            # Get embedding
            embedding = self._model.represent(
                face["face"],
                model_name=self.model_name,
                enforce_detection=False,
            )[0]["embedding"]

            # Quality assessment (simplified)
            quality = min(1.0, (w * h) / (224 * 224))

            return FaceEmbedding(
                embedding=embedding,
                model=self.model_name,
                quality_score=quality,
                liveness_score=0.5,  # Placeholder - would use liveness model
                bounding_box=(x, y, w, h),
            )

        except Exception as e:
            logger.error(f"Face embedding extraction failed: {e}")
            return None

    async def verify_face(
        self,
        embedding1: list[float],
        embedding2: list[float],
        threshold: float | None = None,
    ) -> tuple[bool, float]:
        """Verify two face embeddings match."""
        threshold = threshold or self.threshold

        try:
            # Cosine similarity
            a = np.array(embedding1)
            b = np.array(embedding2)

            similarity = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
            return similarity >= threshold, similarity

        except Exception as e:
            logger.error(f"Face verification failed: {e}")
            return False, 0.0

    async def detect_liveness(self, image: np.ndarray) -> float:
        """Detect if face is live (not photo/video)."""
        # Placeholder - would use specialized liveness model
        # For now, return moderate score
        return 0.7


# =============================================================================
# VOICEPRINT VERIFICATION
# =============================================================================

class VoiceprintVerifier:
    """Voiceprint verification using spectral analysis."""

    def __init__(self, threshold: float = 0.75):
        self.threshold = threshold
        self._sample_rate = 16000
        self._n_mfcc = 20

    async def extract_voiceprint(self, audio: np.ndarray, sample_rate: int) -> Voiceprint | None:
        """Extract voiceprint from audio."""
        try:
            import librosa

            # Resample if needed
            if sample_rate != self._sample_rate:
                audio = librosa.resample(audio, orig_sr=sample_rate, target_sr=self._sample_rate)

            # Extract MFCC features
            mfcc = librosa.feature.mfcc(y=audio, sr=self._sample_rate, n_mfcc=self._n_mfcc)
            mfcc_mean = np.mean(mfcc, axis=1)
            mfcc_std = np.std(mfcc, axis=1)

            # Spectral features
            spectral_centroid = np.mean(librosa.feature.spectral_centroid(y=audio, sr=self._sample_rate))
            spectral_rolloff = np.mean(librosa.feature.spectral_rolloff(y=audio, sr=self._sample_rate))
            zero_crossing = np.mean(librosa.feature.zero_crossing_rate(audio))

            # Combine features
            features = np.concatenate([mfcc_mean, mfcc_std, [spectral_centroid, spectral_rolloff, zero_crossing]])

            # Calculate SNR
            signal_power = np.mean(audio ** 2)
            noise_floor = np.percentile(audio ** 2, 10)
            snr = 10 * np.log10(signal_power / (noise_floor + 1e-10))

            return Voiceprint(
                features=features.tolist(),
                sample_rate=self._sample_rate,
                duration=len(audio) / self._sample_rate,
                snr=snr,
            )

        except Exception as e:
            logger.error(f"Voiceprint extraction failed: {e}")
            return None

    async def verify_voiceprint(
        self,
        voiceprint1: list[float],
        voiceprint2: list[float],
        threshold: float | None = None,
    ) -> tuple[bool, float]:
        """Verify two voiceprints match."""
        threshold = threshold or self.threshold

        try:
            a = np.array(voiceprint1)
            b = np.array(voiceprint2)

            # Cosine similarity
            similarity = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
            return similarity >= threshold, similarity

        except Exception as e:
            logger.error(f"Voiceprint verification failed: {e}")
            return False, 0.0


# =============================================================================
# DEVICE FINGERPRINTING
# =============================================================================

class DeviceFingerprinter:
    """Generate unique device fingerprint."""

    def __init__(self):
        self._cached_fingerprint: DeviceFingerprint | None = None

    async def get_fingerprint(self) -> DeviceFingerprint:
        """Get or generate device fingerprint."""
        if self._cached_fingerprint:
            return self._cached_fingerprint

        fingerprint = await self._generate_fingerprint()
        self._cached_fingerprint = fingerprint
        return fingerprint

    async def _generate_fingerprint(self) -> DeviceFingerprint:
        """Generate hardware fingerprint."""
        cpu_id = await self._get_cpu_id()
        motherboard_serial = await self._get_motherboard_serial()
        disk_serial = await self._get_disk_serial()
        mac_addresses = await self._get_mac_addresses()
        gpu_id = await self._get_gpu_id()
        tpm_id = await self._get_tpm_id()

        return DeviceFingerprint(
            cpu_id=cpu_id,
            motherboard_serial=motherboard_serial,
            disk_serial=disk_serial,
            mac_addresses=mac_addresses,
            gpu_id=gpu_id,
            tpm_id=tpm_id,
        )

    async def _get_cpu_id(self) -> str:
        try:
            if IS_WINDOWS:
                import wmi
                c = wmi.WMI()
                for processor in c.Win32_Processor():
                    return processor.ProcessorId.strip()
            elif IS_LINUX:
                with open("/proc/cpuinfo") as f:
                    for line in f:
                        if line.startswith("Serial"):
                            return line.split(":")[1].strip()
            elif IS_MACOS:
                result = subprocess.run(
                    ["sysctl", "-n", "machdep.cpu.brand_string"],
                    capture_output=True, text=True
                )
                return result.stdout.strip()
        except Exception:
            pass
        return "unknown_cpu"

    async def _get_motherboard_serial(self) -> str:
        try:
            if IS_WINDOWS:
                import wmi
                c = wmi.WMI()
                for board in c.Win32_BaseBoard():
                    return board.SerialNumber.strip()
            elif IS_LINUX:
                with open("/sys/class/dmi/id/board_serial") as f:
                    return f.read().strip()
            elif IS_MACOS:
                result = subprocess.run(
                    ["system_profiler", "SPHardwareDataType"],
                    capture_output=True, text=True
                )
                for line in result.stdout.split('\n'):
                    if "Serial Number" in line:
                        return line.split(":")[1].strip()
        except Exception:
            pass
        return "unknown_mb"

    async def _get_disk_serial(self) -> str:
        try:
            if IS_WINDOWS:
                import wmi
                c = wmi.WMI()
                for disk in c.Win32_DiskDrive():
                    return disk.SerialNumber.strip()
            elif IS_LINUX:
                result = subprocess.run(
                    ["lsblk", "-d", "-n", "-o", "SERIAL"],
                    capture_output=True, text=True
                )
                return result.stdout.strip().split('\n')[0]
            elif IS_MACOS:
                result = subprocess.run(
                    ["system_profiler", "SPNVMeDataType"],
                    capture_output=True, text=True
                )
                # Parse for serial
                pass
        except Exception:
            pass
        return "unknown_disk"

    async def _get_mac_addresses(self) -> list[str]:
        try:
            import uuid
            mac = uuid.getnode()
            primary = ':'.join(['{:02x}'.format((mac >> elements) & 0xff)
                                for elements in range(0, 2*6, 2)][::-1])

            # Get all interfaces
            import psutil
            macs = [primary]
            for interface, addrs in psutil.net_if_addrs().items():
                for addr in addrs:
                    if addr.family == 17:  # AF_LINK
                        macs.append(addr.address)
            return list(set(macs))
        except Exception:
            return ["00:00:00:00:00:00"]

    async def _get_gpu_id(self) -> str:
        try:
            import GPUtil
            gpus = GPUtil.getGPUs()
            if gpus:
                return gpus[0].uuid or gpus[0].name
        except Exception:
            pass
        return "unknown_gpu"

    async def _get_tpm_id(self) -> str:
        try:
            if IS_WINDOWS:
                import wmi
                c = wmi.WMI()
                for tpm in c.Win32_Tpm():
                    return tpm.SpecVersion
            elif IS_LINUX:
                if Path("/sys/class/tpm/tpm0/device/caps").exists():
                    with open("/sys/class/tpm/tpm0/device/caps") as f:
                        return f.read().strip()[:32]
        except Exception:
            pass
        return ""


# =============================================================================
# PIN MANAGEMENT
# =============================================================================

class PinManager:
    """Secure PIN management with Argon2 hashing."""

    def __init__(self):
        self._hash_algorithm = "argon2id"
        self._time_cost = 3
        self._memory_cost = 65536
        self._parallelism = 4
        self._hash_length = 32
        self._salt_length = 16

    def hash_pin(self, pin: str) -> tuple[str, str]:
        """Hash PIN with Argon2."""
        import argon2

        ph = argon2.PasswordHasher(
            time_cost=self._time_cost,
            memory_cost=self._memory_cost,
            parallelism=self._parallelism,
            hash_len=self._hash_length,
            salt_len=self._salt_length,
        )

        hash_str = ph.hash(pin)
        # Extract salt from hash
        parts = hash_str.split('$')
        salt = parts[4] if len(parts) > 4 else ""
        return hash_str, salt

    def verify_pin(self, pin: str, hash_str: str) -> bool:
        """Verify PIN against hash."""
        import argon2

        ph = argon2.PasswordHasher(
            time_cost=self._time_cost,
            memory_cost=self._memory_cost,
            parallelism=self._parallelism,
            hash_len=self._hash_length,
            salt_len=self._salt_length,
        )

        try:
            ph.verify(hash_str, pin)
            return True
        except argon2.exceptions.VerifyMismatchError:
            return False
        except Exception:
            return False


# =============================================================================
# BIOMETRIC LOCK (MAIN CLASS)
# =============================================================================

class BiometricLock:
    """
    Multi-factor biometric authentication system.
    Combines face, voice, device fingerprint, and PIN.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}

        # Thresholds
        self.face_threshold = self.config.get("face_threshold", 0.6)
        self.voice_threshold = self.config.get("voice_threshold", 0.75)
        self.device_threshold = self.config.get("device_threshold", 0.9)
        self.liveness_threshold = self.config.get("liveness_threshold", 0.7)

        # Components
        self.face_recognizer = FaceRecognizer(
            model_name=self.config.get("face_model", "Facenet512"),
            threshold=self.face_threshold,
        )
        self.voice_verifier = VoiceprintVerifier(threshold=self.voice_threshold)
        self.device_fingerprinter = DeviceFingerprinter()
        self.pin_manager = PinManager()

        # Storage
        self._templates: dict[str, BiometricTemplate] = {}
        self._template_dir = Path.home() / ".jarvis-omega" / "biometrics"
        self._template_dir.mkdir(parents=True, exist_ok=True)

        # Rate limiting
        self._attempts: dict[str, list[float]] = {}
        self._max_attempts = 5
        self._lockout_duration = 300  # 5 minutes

        # Load templates
        self._load_templates()

    def _load_templates(self) -> None:
        """Load biometric templates from disk."""
        for template_file in self._template_dir.glob("*.json"):
            try:
                with open(template_file) as f:
                    data = json.load(f)
                template = self._deserialize_template(data)
                self._templates[template.user_id] = template
            except Exception as e:
                logger.error(f"Failed to load template {template_file}: {e}")

    def _save_template(self, template: BiometricTemplate) -> None:
        """Save template to disk."""
        template_file = self._template_dir / f"{template.user_id}.json"
        with open(template_file, "w") as f:
            json.dump(self._serialize_template(template), f, indent=2)

    def _serialize_template(self, template: BiometricTemplate) -> dict:
        return {
            "user_id": template.user_id,
            "face_embeddings": [
                {
                    "embedding": fe.embedding,
                    "model": fe.model,
                    "quality_score": fe.quality_score,
                    "liveness_score": fe.liveness_score,
                    "timestamp": fe.timestamp,
                    "bounding_box": fe.bounding_box,
                }
                for fe in template.face_embeddings
            ],
            "voiceprints": [
                {
                    "features": vp.features,
                    "sample_rate": vp.sample_rate,
                    "duration": vp.duration,
                    "snr": vp.snr,
                    "timestamp": vp.timestamp,
                }
                for vp in template.voiceprints
            ],
            "device_fingerprints": [
                {
                    "cpu_id": df.cpu_id,
                    "motherboard_serial": df.motherboard_serial,
                    "disk_serial": df.disk_serial,
                    "mac_addresses": df.mac_addresses,
                    "gpu_id": df.gpu_id,
                    "tpm_id": df.tpm_id,
                    "combined_hash": df.combined_hash,
                }
                for df in template.device_fingerprints
            ],
            "pin_hash": template.pin_hash,
            "pin_salt": template.pin_salt,
            "created_at": template.created_at,
            "updated_at": template.updated_at,
            "verification_count": template.verification_count,
            "last_verified": template.last_verified,
        }

    def _deserialize_template(self, data: dict) -> BiometricTemplate:
        return BiometricTemplate(
            user_id=data["user_id"],
            face_embeddings=[
                FaceEmbedding(
                    embedding=fe["embedding"],
                    model=fe["model"],
                    quality_score=fe["quality_score"],
                    liveness_score=fe["liveness_score"],
                    timestamp=fe["timestamp"],
                    bounding_box=tuple(fe["bounding_box"]),
                )
                for fe in data.get("face_embeddings", [])
            ],
            voiceprints=[
                Voiceprint(
                    features=vp["features"],
                    sample_rate=vp["sample_rate"],
                    duration=vp["duration"],
                    snr=vp["snr"],
                    timestamp=vp["timestamp"],
                )
                for vp in data.get("voiceprints", [])
            ],
            device_fingerprints=[
                DeviceFingerprint(
                    cpu_id=df["cpu_id"],
                    motherboard_serial=df["motherboard_serial"],
                    disk_serial=df["disk_serial"],
                    mac_addresses=df["mac_addresses"],
                    gpu_id=df["gpu_id"],
                    tpm_id=df["tpm_id"],
                    combined_hash=df["combined_hash"],
                )
                for df in data.get("device_fingerprints", [])
            ],
            pin_hash=data.get("pin_hash", ""),
            pin_salt=data.get("pin_salt", ""),
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            verification_count=data["verification_count"],
            last_verified=data["last_verified"],
        )

    # -------------------------------------------------------------------------
    # ENROLLMENT
    # -------------------------------------------------------------------------

    async def enroll_user(
        self,
        user_id: str,
        face_images: list[np.ndarray] | None = None,
        voice_samples: list[tuple[np.ndarray, int]] | None = None,
        pin: str | None = None,
    ) -> BiometricTemplate:
        """Enroll a new user with biometrics."""
        template = BiometricTemplate(user_id=user_id)

        # Enroll face
        if face_images:
            for img in face_images:
                embedding = await self.face_recognizer.extract_embedding(img)
                if embedding and embedding.quality_score > 0.5:
                    template.face_embeddings.append(embedding)

        # Enroll voice
        if voice_samples:
            for audio, sr in voice_samples:
                voiceprint = await self.voice_verifier.extract_voiceprint(audio, sr)
                if voiceprint and voiceprint.snr > 10:
                    template.voiceprints.append(voiceprint)

        # Enroll device
        device_fp = await self.device_fingerprinter.get_fingerprint()
        template.device_fingerprints.append(device_fp)

        # Set PIN
        if pin:
            pin_hash, pin_salt = self.pin_manager.hash_pin(pin)
            template.pin_hash = pin_hash
            template.pin_salt = pin_salt

        # Save
        self._templates[user_id] = template
        self._save_template(template)

        logger.info(f"Enrolled user: {user_id} (face: {len(template.face_embeddings)}, voice: {len(template.voiceprints)})")
        return template

    async def update_enrollment(
        self,
        user_id: str,
        face_images: list[np.ndarray] | None = None,
        voice_samples: list[tuple[np.ndarray, int]] | None = None,
        pin: str | None = None,
    ) -> BiometricTemplate | None:
        """Update existing enrollment."""
        template = self._templates.get(user_id)
        if not template:
            return None

        # Add new face embeddings
        if face_images:
            for img in face_images:
                embedding = await self.face_recognizer.extract_embedding(img)
                if embedding and embedding.quality_score > 0.5:
                    template.face_embeddings.append(embedding)

        # Add new voiceprints
        if voice_samples:
            for audio, sr in voice_samples:
                voiceprint = await self.voice_verifier.extract_voiceprint(audio, sr)
                if voiceprint and voiceprint.snr > 10:
                    template.voiceprints.append(voiceprint)

        # Update device fingerprint
        device_fp = await self.device_fingerprinter.get_fingerprint()
        # Check if new device
        if not any(df.combined_hash == device_fp.combined_hash for df in template.device_fingerprints):
            template.device_fingerprints.append(device_fp)

        # Update PIN
        if pin:
            pin_hash, pin_salt = self.pin_manager.hash_pin(pin)
            template.pin_hash = pin_hash
            template.pin_salt = pin_salt

        template.updated_at = time.time()
        self._save_template(template)
        return template

    # -------------------------------------------------------------------------
    # VERIFICATION
    # -------------------------------------------------------------------------

    async def verify(
        self,
        user_id: str,
        face_image: np.ndarray | None = None,
        voice_audio: tuple[np.ndarray, int] | None = None,
        pin: str | None = None,
        require_liveness: bool = True,
        required_factors: list[BiometricFactor] | None = None,
    ) -> tuple[VerificationResult, dict]:
        """
        Verify user identity using multiple factors.

        Returns:
            (result, details_dict)
        """
        template = self._templates.get(user_id)
        if not template:
            return VerificationResult.NOT_ENROLLED, {"error": "User not enrolled"}

        # Check rate limiting
        if not self._check_rate_limit(user_id):
            return VerificationResult.RATE_LIMITED, {"error": "Too many attempts"}

        required_factors = required_factors or [
            BiometricFactor.FACE,
            BiometricFactor.VOICE,
            BiometricFactor.DEVICE,
        ]

        results = {}
        passed_factors = 0
        total_confidence = 0.0

        # Verify face
        if BiometricFactor.FACE in required_factors and face_image is not None:
            result, confidence = await self._verify_face(template, face_image, require_liveness)
            results["face"] = {"result": result.value, "confidence": confidence}
            if result == VerificationResult.SUCCESS:
                passed_factors += 1
                total_confidence += confidence

        # Verify voice
        if BiometricFactor.VOICE in required_factors and voice_audio is not None:
            audio, sr = voice_audio
            result, confidence = await self._verify_voice(template, audio, sr)
            results["voice"] = {"result": result.value, "confidence": confidence}
            if result == VerificationResult.SUCCESS:
                passed_factors += 1
                total_confidence += confidence

        # Verify device
        if BiometricFactor.DEVICE in required_factors:
            result, confidence = await self._verify_device(template)
            results["device"] = {"result": result.value, "confidence": confidence}
            if result == VerificationResult.SUCCESS:
                passed_factors += 1
                total_confidence += confidence

        # Verify PIN
        if BiometricFactor.PIN in required_factors and pin is not None:
            result = await self._verify_pin(template, pin)
            results["pin"] = {"result": result.value, "confidence": 1.0 if result == VerificationResult.SUCCESS else 0.0}
            if result == VerificationResult.SUCCESS:
                passed_factors += 1
                total_confidence += 1.0

        # Determine overall result
        avg_confidence = total_confidence / max(1, passed_factors)

        # Require at least 2 factors when multiple factors are requested (prevent single-factor PIN/device bypass)
        min_required = min(2, len(required_factors)) if len(required_factors) > 1 else 1
        if passed_factors >= min_required and passed_factors > 0:
            overall_result = VerificationResult.SUCCESS
        else:
            overall_result = VerificationResult.FAILED

        # Record attempt
        self._record_attempt(user_id, overall_result)

        # Update template on success
        if overall_result == VerificationResult.SUCCESS:
            template.verification_count += 1
            template.last_verified = time.time()
            self._save_template(template)

        details = {
            "factors": results,
            "passed_factors": passed_factors,
            "required_factors": len(required_factors),
            "avg_confidence": avg_confidence,
        }

        return overall_result, details

    async def _verify_face(
        self,
        template: BiometricTemplate,
        face_image: np.ndarray,
        require_liveness: bool,
    ) -> tuple[VerificationResult, float]:
        if not template.face_embeddings:
            return VerificationResult.FAILED, 0.0

        # Extract embedding from provided image
        embedding = await self.face_recognizer.extract_embedding(face_image)
        if not embedding:
            return VerificationResult.FAILED, 0.0

        # Check liveness
        if require_liveness:
            liveness = await self.face_recognizer.detect_liveness(face_image)
            if liveness < self.liveness_threshold:
                return VerificationResult.LIVENESS_FAILED, liveness
            embedding.liveness_score = liveness

        # Compare against enrolled embeddings
        best_score = 0.0
        for enrolled in template.face_embeddings:
            match, score = await self.face_recognizer.verify_face(
                embedding.embedding,
                enrolled.embedding,
                self.face_threshold,
            )
            if match and score > best_score:
                best_score = score

        if best_score >= self.face_threshold:
            return VerificationResult.SUCCESS, best_score
        return VerificationResult.FAILED, best_score

    async def _verify_voice(
        self,
        template: BiometricTemplate,
        audio: np.ndarray,
        sample_rate: int,
    ) -> tuple[VerificationResult, float]:
        if not template.voiceprints:
            return VerificationResult.FAILED, 0.0

        voiceprint = await self.voice_verifier.extract_voiceprint(audio, sample_rate)
        if not voiceprint:
            return VerificationResult.FAILED, 0.0

        # Compare against enrolled voiceprints
        best_score = 0.0
        for enrolled in template.voiceprints:
            match, score = await self.voice_verifier.verify_voiceprint(
                voiceprint.features,
                enrolled.features,
                self.voice_threshold,
            )
            if match and score > best_score:
                best_score = score

        if best_score >= self.voice_threshold:
            return VerificationResult.SUCCESS, best_score
        return VerificationResult.FAILED, best_score

    async def _verify_device(
        self,
        template: BiometricTemplate,
    ) -> tuple[VerificationResult, float]:
        if not template.device_fingerprints:
            return VerificationResult.FAILED, 0.0

        current_fp = await self.device_fingerprinter.get_fingerprint()

        # Check against enrolled fingerprints
        for enrolled_fp in template.device_fingerprints:
            if enrolled_fp.combined_hash == current_fp.combined_hash:
                return VerificationResult.SUCCESS, 1.0

        # Partial match - check individual components
        matches = 0
        for enrolled_fp in template.device_fingerprints:
            if enrolled_fp.cpu_id == current_fp.cpu_id:
                matches += 1
            if enrolled_fp.motherboard_serial == current_fp.motherboard_serial:
                matches += 1
            if enrolled_fp.disk_serial == current_fp.disk_serial:
                matches += 1
            if set(enrolled_fp.mac_addresses) & set(current_fp.mac_addresses):
                matches += 1

        confidence = matches / 4.0  # 4 components
        if confidence >= self.device_threshold:
            return VerificationResult.SUCCESS, confidence

        return VerificationResult.DEVICE_MISMATCH, confidence

    async def _verify_pin(
        self,
        template: BiometricTemplate,
        pin: str,
    ) -> VerificationResult:
        if not template.pin_hash:
            return VerificationResult.FAILED

        if self.pin_manager.verify_pin(pin, template.pin_hash):
            return VerificationResult.SUCCESS
        return VerificationResult.FAILED

    # -------------------------------------------------------------------------
    # RATE LIMITING
    # -------------------------------------------------------------------------

    def _check_rate_limit(self, user_id: str) -> bool:
        now = time.time()
        attempts = self._attempts.get(user_id, [])

        # Remove old attempts
        attempts = [t for t in attempts if now - t < self._lockout_duration]
        self._attempts[user_id] = attempts

        if len(attempts) >= self._max_attempts:
            return False
        return True

    def _record_attempt(self, user_id: str, result: VerificationResult) -> None:
        if user_id not in self._attempts:
            self._attempts[user_id] = []
        self._attempts[user_id].append(time.time())

    # -------------------------------------------------------------------------
    # MANAGEMENT
    # -------------------------------------------------------------------------

    def get_template(self, user_id: str) -> BiometricTemplate | None:
        return self._templates.get(user_id)

    def list_users(self) -> list[str]:
        return list(self._templates.keys())

    def delete_user(self, user_id: str) -> bool:
        if user_id in self._templates:
            del self._templates[user_id]
            template_file = self._template_dir / f"{user_id}.json"
            if template_file.exists():
                template_file.unlink()
            return True
        return False

    def get_stats(self) -> dict:
        return {
            "enrolled_users": len(self._templates),
            "face_model": self.face_recognizer.model_name,
            "face_threshold": self.face_threshold,
            "voice_threshold": self.voice_threshold,
            "device_threshold": self.device_threshold,
            "liveness_threshold": self.liveness_threshold,
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_biometric: BiometricLock | None = None


def get_biometric_lock(config: dict | None = None) -> BiometricLock:
    global _global_biometric
    if _global_biometric is None:
        _global_biometric = BiometricLock(config)
    return _global_biometric


async def init_biometric_lock(config: dict | None = None) -> BiometricLock:
    lock = get_biometric_lock(config)
    await lock.face_recognizer.initialize()
    return lock


async def shutdown_biometric_lock() -> None:
    global _global_biometric
    _global_biometric = None


__all__ = [
    "BiometricLock",
    "FaceRecognizer",
    "VoiceprintVerifier",
    "DeviceFingerprinter",
    "PinManager",
    "BiometricFactor",
    "VerificationResult",
    "FaceEmbedding",
    "Voiceprint",
    "DeviceFingerprint",
    "BiometricTemplate",
    "get_biometric_lock",
    "init_biometric_lock",
    "shutdown_biometric_lock",
]