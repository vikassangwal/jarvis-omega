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
import hmac
import json
import logging
import math
import os
import platform
import re
import secrets
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional, Sequence

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore[assignment]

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
    HARDWARE_UNAVAILABLE = "hardware_unavailable"
    MISSING_FACTOR = "missing_factor"


def _cosine_similarity(vec1: Sequence[float], vec2: Sequence[float]) -> float:
    """Compute cosine similarity with zero-norm protection and optional numpy acceleration."""
    if np is not None:
        a = np.asarray(vec1, dtype=float)
        b = np.asarray(vec2, dtype=float)
        if a.shape != b.shape or a.size == 0:
            return 0.0
        denom = float(np.linalg.norm(a) * np.linalg.norm(b))
        if denom == 0.0:
            return 0.0
        return float(np.dot(a, b) / denom)

    if len(vec1) != len(vec2) or not vec1:
        return 0.0
    dot = sum(float(x) * float(y) for x, y in zip(vec1, vec2))
    norm_a = math.sqrt(sum(float(x) * float(x) for x in vec1))
    norm_b = math.sqrt(sum(float(y) * float(y) for y in vec2))
    denom = norm_a * norm_b
    if denom == 0.0:
        return 0.0
    return dot / denom


@dataclass
class FaceEmbedding:
    """Face embedding with metadata."""
    embedding: list[float]
    model: str = "Facenet512"
    quality_score: float = 0.0
    liveness_score: float = 0.0
    liveness_verified: bool = False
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
    fingerprint_templates: list[str] = field(default_factory=list)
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

    def __init__(
        self,
        model_name: str = "Facenet512",
        threshold: float = 0.6,
        liveness_backend: Any = None,
    ):
        self.model_name = model_name
        self.threshold = threshold
        self.liveness_backend = liveness_backend
        self.last_liveness_verified: bool = False
        self._model = None
        self._detector = None

    @property
    def liveness_available(self) -> bool:
        """Whether a real liveness backend or sensor is configured."""
        return self.liveness_backend is not None

    async def initialize(self) -> bool:
        """Initialize face recognition models."""
        try:
            from deepface import DeepFace
            if np is None:
                logger.warning("numpy not available, cannot initialize DeepFace")
                return False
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

    async def extract_embedding(self, image: Any) -> FaceEmbedding | None:
        """Extract face embedding from image."""
        if self._model is None:
            await self.initialize()
        if self._model is None:
            return None

        try:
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
                liveness_score=0.0,
                liveness_verified=False,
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
        threshold = threshold if threshold is not None else self.threshold

        try:
            similarity = _cosine_similarity(embedding1, embedding2)
            return similarity >= threshold, similarity
        except Exception as e:
            logger.error(f"Face verification failed: {e}")
            return False, 0.0

    async def check_liveness(
        self,
        image: Any,
        frames: list[Any] | None = None,
        hardware_liveness_ok: bool | None = None,
    ) -> tuple[float, bool]:
        """
        Verify liveness using a configured anti-spoofing backend, hardware sensor,
        or multi-frame temporal variance. Fails closed when no real liveness signal exists.
        """
        if self.liveness_backend is not None:
            try:
                res = self.liveness_backend(image)
                if asyncio.iscoroutine(res):
                    res = await res
                if isinstance(res, tuple):
                    score, verified = float(res[0]), bool(res[1])
                else:
                    score = float(res)
                    verified = score >= 0.7
                self.last_liveness_verified = verified
                return score, verified
            except Exception as e:
                logger.error(f"Liveness backend failed: {e}")
                self.last_liveness_verified = False
                return 0.0, False

        if hardware_liveness_ok is True:
            self.last_liveness_verified = True
            return 1.0, True

        if frames and len(frames) >= 2 and np is not None:
            try:
                arr0 = np.asarray(frames[0], dtype=float)
                arr1 = np.asarray(frames[-1], dtype=float)
                if arr0.shape == arr1.shape and arr0.size > 0:
                    mean_diff = float(np.mean(np.abs(arr1 - arr0)))
                    norm_diff = mean_diff / 255.0 if float(np.max(arr0)) > 1.0 else mean_diff
                    if 0.01 <= norm_diff <= 0.5:
                        score = min(1.0, 0.6 + norm_diff)
                        verified = score >= 0.7
                        self.last_liveness_verified = verified
                        return score, verified
            except Exception as e:
                logger.error(f"Frame variance liveness check failed: {e}")

        # No real liveness model, hardware sensor, or multi-frame motion signal available.
        self.last_liveness_verified = False
        return 0.0, False

    async def detect_liveness(
        self,
        image: Any,
        frames: list[Any] | None = None,
        hardware_liveness_ok: bool | None = None,
    ) -> float:
        """Detect if face is live (returns 0.0 when no real liveness signal is available)."""
        score, _ = await self.check_liveness(
            image,
            frames=frames,
            hardware_liveness_ok=hardware_liveness_ok,
        )
        return score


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
        threshold = threshold if threshold is not None else self.threshold

        try:
            similarity = _cosine_similarity(voiceprint1, voiceprint2)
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
            mac = uuid.getnode()
            primary = ":".join(f"{b:02x}" for b in mac.to_bytes(6, "big"))

            macs: set[str] = {primary.lower()}
            import psutil

            af_link = getattr(psutil, "AF_LINK", None)
            link_families = {fam for fam in (af_link, -1, 17, 18) if fam is not None}
            for _interface, addrs in psutil.net_if_addrs().items():
                for addr in addrs:
                    if addr.family in link_families and addr.address:
                        normalized = addr.address.strip().replace("-", ":").lower()
                        if normalized and normalized != "00:00:00:00:00:00":
                            macs.add(normalized)
            return sorted(macs)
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
    """Secure PIN management with Argon2id (or PBKDF2-HMAC-SHA256 fallback)."""

    def __init__(self):
        self._hash_algorithm = "argon2id"
        self._time_cost = 3
        self._memory_cost = 65536
        self._parallelism = 4
        self._hash_length = 32
        self._salt_length = 16
        self._pbkdf2_iterations = 310_000

    def hash_pin(self, pin: str) -> tuple[str, str]:
        """Hash PIN with Argon2id, falling back to PBKDF2-HMAC-SHA256 when unavailable."""
        try:
            import argon2

            ph = argon2.PasswordHasher(
                time_cost=self._time_cost,
                memory_cost=self._memory_cost,
                parallelism=self._parallelism,
                hash_len=self._hash_length,
                salt_len=self._salt_length,
            )
            hash_str = ph.hash(pin)
            parts = hash_str.split("$")
            salt = parts[4] if len(parts) > 4 else ""
            return hash_str, salt
        except ImportError:
            salt_bytes = secrets.token_bytes(self._salt_length)
            digest = hashlib.pbkdf2_hmac(
                "sha256",
                pin.encode("utf-8"),
                salt_bytes,
                self._pbkdf2_iterations,
                dklen=self._hash_length,
            )
            salt_b64 = base64.b64encode(salt_bytes).decode("ascii")
            digest_b64 = base64.b64encode(digest).decode("ascii")
            hash_str = f"$pbkdf2-sha256${self._pbkdf2_iterations}${salt_b64}${digest_b64}"
            return hash_str, salt_b64

    def verify_pin(self, pin: str, hash_str: str) -> bool:
        """Verify PIN against Argon2 or PBKDF2-HMAC-SHA256 hash."""
        if not hash_str:
            return False

        if hash_str.startswith("$pbkdf2-sha256$"):
            try:
                _, _alg, iter_str, salt_b64, digest_b64 = hash_str.split("$", 4)
                salt_bytes = base64.b64decode(salt_b64.encode("ascii"))
                expected = base64.b64decode(digest_b64.encode("ascii"))
                actual = hashlib.pbkdf2_hmac(
                    "sha256",
                    pin.encode("utf-8"),
                    salt_bytes,
                    int(iter_str),
                    dklen=len(expected),
                )
                return hmac.compare_digest(actual, expected)
            except Exception:
                return False

        try:
            import argon2

            ph = argon2.PasswordHasher(
                time_cost=self._time_cost,
                memory_cost=self._memory_cost,
                parallelism=self._parallelism,
                hash_len=self._hash_length,
                salt_len=self._salt_length,
            )
            ph.verify(hash_str, pin)
            return True
        except Exception:
            return False


# =============================================================================
# BIOMETRIC LOCK (MAIN CLASS)
# =============================================================================

class BiometricLock:
    """
    Multi-factor biometric authentication system.
    Combines face, voice, fingerprint, device fingerprint, and PIN.
    """

    _USER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,127}$")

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
            liveness_backend=self.config.get("liveness_backend"),
        )
        self.voice_verifier = VoiceprintVerifier(threshold=self.voice_threshold)
        self.device_fingerprinter = DeviceFingerprinter()
        self.pin_manager = PinManager()
        self.fingerprint_backend = self.config.get("fingerprint_backend")

        # Storage & optional encryption/HMAC protection
        self._templates: dict[str, BiometricTemplate] = {}
        template_dir = self.config.get("template_dir")
        self._template_dir = Path(template_dir) if template_dir else (Path.home() / ".jarvis-omega" / "biometrics")
        self._template_dir.mkdir(parents=True, exist_ok=True)
        self._fernet = self._init_fernet(
            self.config.get("encryption_key") or os.environ.get("JARVIS_BIOMETRIC_KEY")
        )
        raw_hmac = self.config.get("hmac_key") or os.environ.get("JARVIS_BIOMETRIC_HMAC_KEY")
        self._hmac_key: bytes | None = (
            raw_hmac.encode("utf-8") if isinstance(raw_hmac, str) else raw_hmac
        )

        # Rate limiting
        self._attempts: dict[str, list[float]] = {}
        self._max_attempts = int(self.config.get("max_attempts", 5))
        self._lockout_duration = int(self.config.get("lockout_duration", 300))

        # Load templates
        self._load_templates()

    @staticmethod
    def _init_fernet(encryption_key: bytes | str | None):
        """Initialize Fernet cipher for encrypted template storage."""
        if not encryption_key:
            return None
        try:
            from cryptography.fernet import Fernet
        except ImportError as exc:
            raise RuntimeError("cryptography package is required for encrypted biometric templates") from exc
        key_bytes = encryption_key.encode("utf-8") if isinstance(encryption_key, str) else encryption_key
        try:
            return Fernet(key_bytes)
        except Exception:
            derived = base64.urlsafe_b64encode(hashlib.sha256(key_bytes).digest())
            return Fernet(derived)

    def _validate_user_id(self, user_id: str) -> str:
        """Validate user_id against path traversal and unsafe characters."""
        if (
            not isinstance(user_id, str)
            or not user_id
            or ".." in user_id
            or "/" in user_id
            or "\\" in user_id
            or "\x00" in user_id
            or not self._USER_ID_RE.match(user_id)
        ):
            raise ValueError(f"Invalid user_id: {user_id!r}")
        return user_id

    def _get_template_path(self, user_id: str) -> Path:
        """Resolve template file path safely inside template_dir."""
        safe_id = self._validate_user_id(user_id)
        base_dir = self._template_dir.resolve()
        candidate = (base_dir / f"{safe_id}.json").resolve()
        if candidate.parent != base_dir:
            raise ValueError(f"Template path escapes storage directory: {user_id!r}")
        return candidate

    def _load_templates(self) -> None:
        """Load biometric templates from disk (supports encrypted, HMAC-signed, and legacy JSON)."""
        for template_file in self._template_dir.glob("*.json"):
            try:
                with open(template_file, "r", encoding="utf-8") as f:
                    raw = json.load(f)

                if isinstance(raw, dict) and raw.get("encrypted"):
                    if not self._fernet:
                        logger.error(f"Encrypted template {template_file} cannot be loaded without encryption_key")
                        continue
                    decrypted = self._fernet.decrypt(raw["ciphertext"].encode("utf-8"))
                    data = json.loads(decrypted.decode("utf-8"))
                elif isinstance(raw, dict) and raw.get("signed"):
                    payload_json = raw["payload"]
                    if not self._hmac_key:
                        logger.error(f"Signed template {template_file} rejected without hmac_key")
                        continue
                    expected = hmac.new(self._hmac_key, payload_json.encode("utf-8"), hashlib.sha256).hexdigest()
                    if not hmac.compare_digest(expected, raw.get("hmac", "")):
                        logger.error(f"HMAC verification failed for template {template_file}")
                        continue
                    data = json.loads(payload_json)
                else:
                    data = raw

                self._validate_user_id(data["user_id"])
                template = self._deserialize_template(data)
                self._templates[template.user_id] = template
            except Exception as e:
                logger.error(f"Failed to load template {template_file}: {e}")

    def _save_template(self, template: BiometricTemplate) -> None:
        """Save template to disk, encrypting or HMAC-signing when configured."""
        template_file = self._get_template_path(template.user_id)
        serialized = self._serialize_template(template)

        if self._fernet is not None:
            plaintext = json.dumps(serialized).encode("utf-8")
            ciphertext = self._fernet.encrypt(plaintext).decode("utf-8")
            envelope: Any = {"encrypted": True, "version": 1, "ciphertext": ciphertext}
        elif self._hmac_key is not None:
            payload_json = json.dumps(serialized, sort_keys=True)
            tag = hmac.new(self._hmac_key, payload_json.encode("utf-8"), hashlib.sha256).hexdigest()
            envelope = {"signed": True, "version": 1, "hmac": tag, "payload": payload_json}
        else:
            envelope = serialized

        with open(template_file, "w", encoding="utf-8") as f:
            json.dump(envelope, f, indent=2)

    def _serialize_template(self, template: BiometricTemplate) -> dict:
        return {
            "user_id": template.user_id,
            "face_embeddings": [
                {
                    "embedding": fe.embedding,
                    "model": fe.model,
                    "quality_score": fe.quality_score,
                    "liveness_score": fe.liveness_score,
                    "liveness_verified": fe.liveness_verified,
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
            "fingerprint_templates": template.fingerprint_templates,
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
                    liveness_score=fe.get("liveness_score", 0.0),
                    liveness_verified=fe.get("liveness_verified", False),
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
                    gpu_id=df.get("gpu_id", ""),
                    tpm_id=df.get("tpm_id", ""),
                    combined_hash=df.get("combined_hash", ""),
                )
                for df in data.get("device_fingerprints", [])
            ],
            fingerprint_templates=list(data.get("fingerprint_templates", [])),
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
        face_images: list[Any] | None = None,
        voice_samples: list[tuple[Any, int]] | None = None,
        pin: str | None = None,
        fingerprint_templates: list[str] | None = None,
    ) -> BiometricTemplate:
        """Enroll a new user with biometrics."""
        safe_user_id = self._validate_user_id(user_id)
        template = BiometricTemplate(user_id=safe_user_id)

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

        # Enroll fingerprint templates if provided
        if fingerprint_templates:
            template.fingerprint_templates.extend(fingerprint_templates)

        # Enroll device
        device_fp = await self.device_fingerprinter.get_fingerprint()
        template.device_fingerprints.append(device_fp)

        # Set PIN
        if pin:
            pin_hash, pin_salt = self.pin_manager.hash_pin(pin)
            template.pin_hash = pin_hash
            template.pin_salt = pin_salt

        # Save
        self._templates[safe_user_id] = template
        self._save_template(template)

        logger.info(f"Enrolled user: {safe_user_id} (face: {len(template.face_embeddings)}, voice: {len(template.voiceprints)})")
        return template

    async def update_enrollment(
        self,
        user_id: str,
        face_images: list[Any] | None = None,
        voice_samples: list[tuple[Any, int]] | None = None,
        pin: str | None = None,
    ) -> BiometricTemplate | None:
        """Update existing enrollment."""
        safe_user_id = self._validate_user_id(user_id)
        template = self._templates.get(safe_user_id)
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
        face_image: Any | None = None,
        voice_audio: tuple[Any, int] | None = None,
        pin: str | None = None,
        require_liveness: bool = True,
        required_factors: list[BiometricFactor] | None = None,
        fingerprint_sample: Any | None = None,
        waived_factors: list[BiometricFactor] | set[BiometricFactor] | None = None,
    ) -> tuple[VerificationResult, dict]:
        """
        Verify user identity strictly enforcing all required factors unless
        explicitly waived by policy. DEVICE alone is never permitted.

        Returns:
            (result, details_dict)
        """
        try:
            safe_user_id = self._validate_user_id(user_id)
        except ValueError as exc:
            return VerificationResult.FAILED, {"error": str(exc)}

        template = self._templates.get(safe_user_id)
        if not template:
            return VerificationResult.NOT_ENROLLED, {"error": "User not enrolled"}

        # Check rate limiting
        if not self._check_rate_limit(safe_user_id):
            return VerificationResult.RATE_LIMITED, {"error": "Too many attempts"}

        factors_list = (
            list(dict.fromkeys(required_factors))
            if required_factors is not None
            else [BiometricFactor.FACE, BiometricFactor.VOICE, BiometricFactor.DEVICE]
        )
        waived_set = set(waived_factors or ())
        active_factors = [f for f in factors_list if f not in waived_set]

        if not active_factors:
            return VerificationResult.FAILED, {"error": "At least one non-waived authentication factor is required"}

        if set(active_factors) == {BiometricFactor.DEVICE}:
            return VerificationResult.FAILED, {
                "error": "DEVICE factor alone is insufficient for authentication",
                "factors": {"device": {"result": VerificationResult.FAILED.value, "confidence": 0.0}},
            }

        results: dict[str, Any] = {}
        for waived in waived_set:
            if waived in factors_list:
                results[waived.value] = {"result": "waived", "confidence": 0.0}

        passed_factors = 0
        total_confidence = 0.0
        failure_results: list[VerificationResult] = []
        liveness_verified = False

        for factor in active_factors:
            if factor == BiometricFactor.FACE:
                if face_image is None:
                    res, conf = VerificationResult.MISSING_FACTOR, 0.0
                else:
                    res, conf = await self._verify_face(template, face_image, require_liveness)
                    liveness_verified = self.face_recognizer.last_liveness_verified
                results["face"] = {
                    "result": res.value,
                    "confidence": conf,
                    "liveness_verified": liveness_verified if face_image is not None else False,
                }
            elif factor == BiometricFactor.VOICE:
                if voice_audio is None:
                    res, conf = VerificationResult.MISSING_FACTOR, 0.0
                else:
                    audio, sr = voice_audio
                    res, conf = await self._verify_voice(template, audio, sr)
                results["voice"] = {"result": res.value, "confidence": conf}
            elif factor == BiometricFactor.DEVICE:
                res, conf = await self._verify_device(template)
                results["device"] = {"result": res.value, "confidence": conf}
            elif factor == BiometricFactor.PIN:
                if pin is None:
                    res = VerificationResult.MISSING_FACTOR
                    conf = 0.0
                else:
                    res = await self._verify_pin(template, pin)
                    conf = 1.0 if res == VerificationResult.SUCCESS else 0.0
                results["pin"] = {"result": res.value, "confidence": conf}
            elif factor == BiometricFactor.FINGERPRINT:
                res, conf = await self._verify_fingerprint(template, fingerprint_sample)
                results["fingerprint"] = {"result": res.value, "confidence": conf}
            else:
                res, conf = VerificationResult.FAILED, 0.0
                results[factor.value] = {"result": res.value, "confidence": conf}

            if res == VerificationResult.SUCCESS:
                passed_factors += 1
                total_confidence += conf
            else:
                failure_results.append(res)

        avg_confidence = total_confidence / max(1, passed_factors)

        if not failure_results and passed_factors == len(active_factors):
            overall_result = VerificationResult.SUCCESS
        elif len(failure_results) == 1 and failure_results[0] in {
            VerificationResult.LIVENESS_FAILED,
            VerificationResult.HARDWARE_UNAVAILABLE,
            VerificationResult.DEVICE_MISMATCH,
        }:
            overall_result = failure_results[0]
        else:
            overall_result = VerificationResult.FAILED

        # Record attempt (only failed attempts accumulate toward lockout; success clears failures)
        self._record_attempt(safe_user_id, overall_result)

        # Update template on success
        if overall_result == VerificationResult.SUCCESS:
            template.verification_count += 1
            template.last_verified = time.time()
            self._save_template(template)

        details = {
            "factors": results,
            "passed_factors": passed_factors,
            "required_factors": len(active_factors),
            "avg_confidence": avg_confidence,
            "liveness_verified": liveness_verified,
        }

        return overall_result, details

    async def _verify_face(
        self,
        template: BiometricTemplate,
        face_image: Any,
        require_liveness: bool,
    ) -> tuple[VerificationResult, float]:
        if not template.face_embeddings:
            return VerificationResult.FAILED, 0.0

        # Check liveness before trusting face match
        liveness_score = 0.0
        liveness_ok = False
        if require_liveness:
            liveness_score, liveness_ok = await self.face_recognizer.check_liveness(face_image)
            if not liveness_ok or liveness_score < self.liveness_threshold:
                return VerificationResult.LIVENESS_FAILED, liveness_score
        else:
            self.face_recognizer.last_liveness_verified = False

        # Extract embedding from provided image
        embedding = await self.face_recognizer.extract_embedding(face_image)
        if not embedding:
            return VerificationResult.FAILED, 0.0

        if require_liveness:
            embedding.liveness_score = liveness_score
            embedding.liveness_verified = liveness_ok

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
        audio: Any,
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

    async def _verify_fingerprint(
        self,
        template: BiometricTemplate,
        fingerprint_sample: Any | None,
    ) -> tuple[VerificationResult, float]:
        """Verify fingerprint via configured hardware/OS sensor; fail with HARDWARE_UNAVAILABLE if absent."""
        if self.fingerprint_backend is None:
            return VerificationResult.HARDWARE_UNAVAILABLE, 0.0

        if fingerprint_sample is None:
            return VerificationResult.MISSING_FACTOR, 0.0

        try:
            res = self.fingerprint_backend(template, fingerprint_sample)
            if asyncio.iscoroutine(res):
                res = await res
            if isinstance(res, tuple):
                ok, conf = bool(res[0]), float(res[1])
            else:
                ok, conf = bool(res), (1.0 if res else 0.0)
            return (VerificationResult.SUCCESS if ok else VerificationResult.FAILED), conf
        except Exception as e:
            logger.error(f"Fingerprint verification failed: {e}")
            return VerificationResult.FAILED, 0.0

    async def _verify_device(
        self,
        template: BiometricTemplate,
    ) -> tuple[VerificationResult, float]:
        if not template.device_fingerprints:
            return VerificationResult.FAILED, 0.0

        current_fp = await self.device_fingerprinter.get_fingerprint()
        current_macs = {m.lower() for m in current_fp.mac_addresses}

        best_confidence = 0.0
        for enrolled_fp in template.device_fingerprints:
            if enrolled_fp.combined_hash == current_fp.combined_hash:
                return VerificationResult.SUCCESS, 1.0

            # Compute component similarity per enrolled device separately
            matches = 0
            if enrolled_fp.cpu_id == current_fp.cpu_id:
                matches += 1
            if enrolled_fp.motherboard_serial == current_fp.motherboard_serial:
                matches += 1
            if enrolled_fp.disk_serial == current_fp.disk_serial:
                matches += 1
            enrolled_macs = {m.lower() for m in enrolled_fp.mac_addresses}
            if enrolled_macs & current_macs:
                matches += 1

            best_confidence = max(best_confidence, matches / 4.0)

        if best_confidence >= self.device_threshold:
            return VerificationResult.SUCCESS, best_confidence

        return VerificationResult.DEVICE_MISMATCH, best_confidence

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

        # Prune expired failure timestamps
        attempts = [t for t in attempts if now - t < self._lockout_duration]
        if attempts:
            self._attempts[user_id] = attempts
        else:
            self._attempts.pop(user_id, None)

        return len(attempts) < self._max_attempts

    def _record_attempt(self, user_id: str, result: VerificationResult) -> None:
        if result == VerificationResult.SUCCESS:
            self._attempts.pop(user_id, None)
            return
        if result in (VerificationResult.RATE_LIMITED, VerificationResult.NOT_ENROLLED):
            return
        self._attempts.setdefault(user_id, []).append(time.time())

    # -------------------------------------------------------------------------
    # MANAGEMENT
    # -------------------------------------------------------------------------

    def get_template(self, user_id: str) -> BiometricTemplate | None:
        return self._templates.get(user_id)

    def list_users(self) -> list[str]:
        return list(self._templates.keys())

    def delete_user(self, user_id: str) -> bool:
        template_file = self._get_template_path(user_id)
        if user_id in self._templates:
            del self._templates[user_id]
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
            "liveness_available": self.face_recognizer.liveness_available,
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