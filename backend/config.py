"""
JARVIS OMEGA - Configuration Management
=========================================
Full environment, hardware detection, security flags, and system configuration.
Cross-platform compatible: Windows, macOS, Linux.
"""

from __future__ import annotations

import os
import platform
import socket
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
import json
import logging

logger = logging.getLogger("jarvis.config")


@dataclass
class HardwareInfo:
    """Hardware detection results."""
    cpu_count: int
    cpu_freq_mhz: float
    memory_total_gb: float
    memory_available_gb: float
    disk_total_gb: float
    disk_free_gb: float
    gpu_available: bool
    gpu_name: str
    gpu_memory_mb: int
    has_camera: bool
    has_microphone: bool
    platform: str
    architecture: str
    hostname: str
    mac_address: str


@dataclass
class SecurityFlags:
    """Security and privacy configuration flags."""
    zero_knowledge_mode: bool = True
    sandbox_execution: bool = True
    malware_shield: bool = True
    biometric_auth: bool = True
    encrypted_vault: bool = True
    air_gap_switch: bool = True
    panic_shredder: bool = True
    telemetry_enabled: bool = False
    cloud_api_allowed: bool = False
    auto_anonymize: bool = True


@dataclass
class OllamaConfig:
    """Ollama local LLM configuration."""
    host: str = "http://localhost:11434"
    models: list[str] = None
    default_model: str = "llama3.3:latest"
    reasoning_model: str = "deepseek-r1:latest"
    timeout: int = 300
    gpu_layers: int = -1
    context_window: int = 32768
    temperature: float = 0.7
    top_p: float = 0.9
    top_k: int = 40


@dataclass
class AudioConfig:
    """Audio processing configuration."""
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024
    vad_threshold: float = 0.5
    wake_word: str = "hey jarvis"
    wake_word_threshold: float = 0.7
    clap_detection: bool = True
    clap_threshold: float = 0.8
    vad_enabled: bool = True
    vad_sensitivity: float = 0.5


@dataclass
class VisionConfig:
    """Vision/camera configuration."""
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
class SecurityConfig:
    """Security subsystem configuration."""
    biometric_auth: bool = True
    face_recognition_model: str = "Facenet512"
    face_recognition_threshold: float = 0.6
    voiceprint_enabled: bool = True
    voiceprint_threshold: float = 0.75
    pin_length: int = 6
    vault_encryption: str = "AES-256-GCM"
    air_gap_enabled: bool = True
    panic_shredder_enabled: bool = True
    malware_sandbox: str = "docker"  # docker, e2b, firecracker
    process_watchdog: bool = True
    network_monitor: bool = True
    audit_logging: bool = True


@dataclass
class NetworkConfig:
    """Network configuration."""
    host: str = "0.0.0.0"
    port: int = 8080
    ws_port: int = 8081
    api_prefix: str = "/api/v1"
    ws_endpoint: str = "/ws"
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:3000", "http://localhost:8080", "http://127.0.0.1:3000", "http://127.0.0.1:8080"])
    rate_limit: int = 100
    rate_limit_window: int = 60


@dataclass
class PathsConfig:
    """Filesystem paths configuration."""
    base_dir: Path = Path(__file__).parent.parent
    data_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega")
    models_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega" / "models")
    logs_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega" / "logs")
    cache_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega" / "cache")
    tools_dir: Path = field(default_factory=lambda: Path(__file__).parent.parent / "tools")
    generated_tools_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega" / "tools" / "generated")
    logs_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega" / "logs")
    vault_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega" / "vault")
    temp_dir: Path = field(default_factory=lambda: Path.home() / ".jarvis-omega" / "tmp")


@dataclass
class ModelsConfig:
    """AI Models configuration."""
    stt_model: str = "large-v3"
    tts_model: str = "edge"
    yolo_model: str = "yolov8n.pt"
    face_model: str = "Facenet512"
    embedding_model: str = "all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@dataclass
class JarvisConfig:
    """Main JARVIS configuration."""
    app_name: str = "JARVIS OMEGA"
    version: str = "1.0.0"
    debug: bool = False
    log_level: str = "INFO"

    # Sub-configs
    hardware: HardwareInfo = field(default_factory=HardwareInfo)
    security: SecurityFlags = field(default_factory=SecurityFlags)
    security_config: SecurityConfig = field(default_factory=SecurityConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    paths: PathsConfig = field(default_factory=PathsConfig)
    models: ModelsConfig = field(default_factory=ModelsConfig)
    security_config: SecurityConfig = field(default_factory=SecurityConfig)

    # Runtime
    ollama_models: list[str] = field(default_factory=list)
    available_tools: list[str] = field(default_factory=list)

    # Feature flags
    features: dict = field(default_factory=lambda: {
        "voice": True,
        "vision": True,
        "gestures": True,
        "screen_reader": True,
        "web_search": True,
        "code_execution": True,
        "browser_automation": True,
        "file_operations": True,
        "system_control": True,
        "memory": True,
        "planning": True,
        "creative": True,
        "security": True,
        "proactive": True,
    })


class ConfigManager:
    """Central configuration manager with hardware detection and validation."""

    _instance: Optional['ConfigManager'] = None
    _config: Optional[JarvisConfig] = None

    def __new__(cls) -> 'ConfigManager':
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._config is not None:
            return
        self._config = self._load_config()

    @property
    def config(self) -> JarvisConfig:
        return self._config

    def _detect_hardware(self) -> HardwareInfo:
        """Detect system hardware capabilities."""
        try:
            import psutil
            import GPUtil
        except ImportError:
            logger.warning("psutil or GPUtil not available, using fallback detection")
            return self._fallback_hardware()

        # CPU info
        cpu_count = psutil.cpu_count(logical=False)
        cpu_freq = psutil.cpu_freq()
        cpu_freq_mhz = cpu_freq.current if cpu_freq else 0

        # Memory
        mem = psutil.virtual_memory()
        memory_total_gb = mem.total / (1024**3)
        memory_available_gb = mem.available / (1024**3)

        # Disk
        disk = psutil.disk_usage('/')
        disk_total_gb = disk.total / (1024**3)
        disk_free_gb = disk.free / (1024**3)

        # GPU
        gpu_available = False
        gpu_name = "Unknown"
        gpu_memory_mb = 0
        try:
            gpus = GPUtil.getGPUs()
            if gpus:
                gpu_available = True
                gpu_name = gpus[0].name
                gpu_memory_mb = int(gpus[0].memoryTotal)
        except Exception:
            pass

        # Camera & microphone detection
        has_camera = self._check_camera()
        has_microphone = self._check_microphone()

        # Platform info
        platform_name = platform.system()
        architecture = platform.machine()
        hostname = socket.gethostname()

        # MAC address
        mac_address = ':'.join(['{:02x}'.format((uuid.getnode() >> elements) & 0xff)
                                for elements in range(0, 2*6, 2)][::-1])

        return HardwareInfo(
            cpu_count=psutil.cpu_count(logical=False),
            cpu_freq_mhz=cpu_freq_mhz,
            memory_total_gb=round(memory_total_gb, 2),
            memory_available_gb=round(memory_available_gb, 2),
            disk_total_gb=round(disk_total_gb, 2),
            disk_free_gb=round(disk_free_gb, 2),
            gpu_available=gpu_available,
            gpu_name=gpu_name,
            gpu_memory_mb=gpu_memory_mb,
            has_camera=has_camera,
            has_microphone=has_microphone,
            platform=platform_name,
            architecture=architecture,
            hostname=hostname,
            mac_address=mac_address
        )

    def _fallback_hardware(self) -> HardwareInfo:
        """Fallback hardware detection without psutil/GPUtil."""
        return HardwareInfo(
            cpu_count=platform.processor(),
            cpu_freq_mhz=0.0,
            memory_total_gb=8.0,
            memory_available_gb=4.0,
            disk_total_gb=256.0,
            disk_free_gb=100.0,
            gpu_available=False,
            gpu_name="Unknown",
            gpu_memory_mb=0,
            has_camera=True,
            has_microphone=True,
            platform=platform.system(),
            architecture=platform.machine(),
            hostname=socket.gethostname(),
            mac_address=':'.join(['{:02x}'.format((uuid.getnode() >> elements) & 0xff)
                                for elements in range(0, 2*6, 2)][::-1])
        )

    def _check_camera(self) -> bool:
        """Check if camera is available."""
        try:
            import cv2
            cap = cv2.VideoCapture(0)
            ret, _ = cap.read()
            cap.release()
            return ret
        except Exception:
            return False

    def _check_microphone(self) -> bool:
        """Check if microphone is available."""
        try:
            import pyaudio
            p = pyaudio.PyAudio()
            count = p.get_device_count()
            p.terminate()
            return count > 0
        except Exception:
            return False

    def _load_env_file(self) -> dict:
        """Load environment variables from .env file."""
        env_vars = {}
        env_path = Path(__file__).parent.parent / ".env"
        if env_path.exists():
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        os.environ[key.strip()] = value.strip()
                        env_vars[key.strip()] = value.strip()
        return env_vars

    def _build_config(self) -> JarvisConfig:
        """Build complete configuration."""
        # Load .env file
        self._load_env_file()

        # Detect hardware
        hardware = self._detect_hardware()

        # Build sub-configs
        security_flags = SecurityFlags(
            zero_knowledge_mode=os.getenv("ZERO_KNOWLEDGE_MODE", "true").lower() == "true",
            sandbox_execution=os.getenv("SANDBOX_EXECUTION", "true").lower() == "true",
            malware_shield=os.getenv("MALWARE_SHIELD", "true").lower() == "true",
            biometric_auth=os.getenv("BIOMETRIC_AUTH", "true").lower() == "true",
            encrypted_vault=os.getenv("ENCRYPTED_VAULT", "true").lower() == "true",
            air_gap_switch=os.getenv("AIR_GAP_SWITCH", "true").lower() == "true",
            panic_shredder=os.getenv("PANIC_SHREDDER", "true").lower() == "true",
            telemetry_enabled=os.getenv("TELEMETRY_ENABLED", "false").lower() == "true",
            cloud_api_allowed=os.getenv("CLOUD_API_ALLOWED", "false").lower() == "true",
            auto_anonymize=os.getenv("AUTO_ANONYMIZE", "true").lower() == "true",
        )

        ollama_config = OllamaConfig(
            host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
            models=os.getenv("OLLAMA_MODELS", "").split(",") if os.getenv("OLLAMA_MODELS") else [],
            default_model=os.getenv("OLLAMA_DEFAULT_MODEL", "llama3.3:latest"),
            reasoning_model=os.getenv("OLLAMA_REASONING_MODEL", "deepseek-r1:latest"),
            timeout=int(os.getenv("OLLAMA_TIMEOUT", "300")),
            gpu_layers=int(os.getenv("OLLAMA_GPU_LAYERS", "-1")),
            context_window=int(os.getenv("OLLAMA_CONTEXT_WINDOW", "32768")),
            temperature=float(os.getenv("OLLAMA_TEMPERATURE", "0.7")),
            top_p=float(os.getenv("OLLAMA_TOP_P", "0.9")),
            top_k=int(os.getenv("OLLAMA_TOP_K", "40")),
        )

        audio_config = AudioConfig(
            sample_rate=int(os.getenv("AUDIO_SAMPLE_RATE", "16000")),
            channels=int(os.getenv("AUDIO_CHANNELS", "1")),
            chunk_size=int(os.getenv("AUDIO_CHUNK_SIZE", "1024")),
            vad_threshold=float(os.getenv("VAD_THRESHOLD", "0.5")),
            wake_word=os.getenv("WAKE_WORD", "hey jarvis"),
            wake_word_threshold=float(os.getenv("WAKE_WORD_THRESHOLD", "0.7")),
            clap_detection=os.getenv("CLAP_DETECTION", "true").lower() == "true",
            clap_threshold=float(os.getenv("CLAP_THRESHOLD", "0.8")),
            vad_enabled=os.getenv("VAD_ENABLED", "true").lower() == "true",
            vad_sensitivity=float(os.getenv("VAD_SENSITIVITY", "0.5")),
        )

        vision_config = VisionConfig(
            camera_index=int(os.getenv("CAMERA_INDEX", "0")),
            resolution=tuple(map(int, os.getenv("CAMERA_RESOLUTION", "1280,720").split(","))),
            fps=int(os.getenv("CAMERA_FPS", "30")),
            yolo_model=os.getenv("YOLO_MODEL", "yolov8n.pt"),
            face_recognition=os.getenv("FACE_RECOGNITION", "true").lower() == "true",
            gesture_recognition=os.getenv("GESTURE_RECOGNITION", "true").lower() == "true",
            mediapipe_complexity=int(os.getenv("MEDIAPIPE_COMPLEXITY", "1")),
            min_detection_confidence=float(os.getenv("MIN_DETECTION_CONFIDENCE", "0.7")),
            min_tracking_confidence=float(os.getenv("MIN_TRACKING_CONFIDENCE", "0.5")),
        )

        security_config = SecurityConfig(
            biometric_auth=os.getenv("BIOMETRIC_AUTH", "true").lower() == "true",
            face_recognition_model=os.getenv("FACE_RECOGNITION_MODEL", "Facenet512"),
            face_recognition_threshold=float(os.getenv("FACE_RECOGNITION_THRESHOLD", "0.6")),
            voiceprint_enabled=os.getenv("VOICEPRINT_ENABLED", "true").lower() == "true",
            voiceprint_threshold=float(os.getenv("VOICEPRINT_THRESHOLD", "0.75")),
            pin_length=int(os.getenv("PIN_LENGTH", "6")),
            vault_encryption=os.getenv("VAULT_ENCRYPTION", "AES-256-GCM"),
            air_gap_switch=os.getenv("AIR_GAP_SWITCH", "true").lower() == "true",
            panic_shredder_enabled=os.getenv("PANIC_SHREDDER_ENABLED", "true").lower() == "true",
            malware_sandbox=os.getenv("MALWARE_SANDBOX", "docker"),
            process_watchdog=os.getenv("PROCESS_WATCHDOG", "true").lower() == "true",
            network_monitor=os.getenv("NETWORK_MONITOR", "true").lower() == "true",
            audit_logging=os.getenv("AUDIT_LOGGING", "true").lower() == "true",
        )

        network_config = NetworkConfig(
            host=os.getenv("HOST", "0.0.0.0"),
            port=int(os.getenv("PORT", "8080")),
            ws_port=int(os.getenv("WS_PORT", "8081")),
            api_prefix=os.getenv("API_PREFIX", "/api/v1"),
            ws_endpoint=os.getenv("WS_ENDPOINT", "/ws"),
            cors_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:8080,http://127.0.0.1:3000,http://127.0.0.1:8080").split(","),
            rate_limit=int(os.getenv("RATE_LIMIT", "100")),
            rate_limit_window=int(os.getenv("RATE_LIMIT_WINDOW", "60")),
        )

        paths = PathsConfig()
        models = ModelsConfig(
            stt_model=os.getenv("STT_MODEL", "large-v3"),
            tts_model=os.getenv("TTS_MODEL", "edge"),
            yolo_model=os.getenv("YOLO_MODEL", "yolov8n.pt"),
            face_model=os.getenv("FACE_MODEL", "Facenet512"),
            embedding_model=os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
            reranker_model=os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"),
        )

        security_config = SecurityConfig(
            biometric_auth=os.getenv("BIOMETRIC_AUTH", "true").lower() == "true",
            face_recognition_model=os.getenv("FACE_RECOGNITION_MODEL", "Facenet512"),
            face_recognition_threshold=float(os.getenv("FACE_RECOGNITION_THRESHOLD", "0.6")),
            voiceprint_enabled=os.getenv("VOICEPRINT_ENABLED", "true").lower() == "true",
            voiceprint_threshold=float(os.getenv("VOICEPRINT_THRESHOLD", "0.75")),
            pin_length=int(os.getenv("PIN_LENGTH", "6")),
            vault_encryption=os.getenv("VAULT_ENCRYPTION", "AES-256-GCM"),
            air_gap_switch=os.getenv("AIR_GAP_SWITCH", "true").lower() == "true",
            panic_shredder_enabled=os.getenv("PANIC_SHREDDER_ENABLED", "true").lower() == "true",
            malware_sandbox=os.getenv("MALWARE_SANDBOX", "docker"),
            process_watchdog=os.getenv("PROCESS_WATCHDOG", "true").lower() == "true",
            network_monitor=os.getenv("NETWORK_MONITOR", "true").lower() == "true",
            audit_logging=os.getenv("AUDIT_LOGGING", "true").lower() == "true",
        )

        return JarvisConfig(
            hardware=HardwareInfo(
                cpu_count=os.cpu_count(logical=False) or 4,
                cpu_freq_mhz=0.0,
                memory_total_gb=8.0,
                memory_available_gb=4.0,
                disk_total_gb=256.0,
                disk_free_gb=100.0,
                gpu_available=False,
                gpu_name="Unknown",
                gpu_memory_mb=0,
                has_camera=True,
                has_microphone=True,
                platform=platform.system(),
                architecture=platform.machine(),
                hostname=socket.gethostname(),
                mac_address=':'.join(['{:02x}'.format((uuid.getnode() >> elements) & 0xff)
                                    for elements in range(0, 2*6, 2)][::-1]),
            ),
            security=SecurityFlags(),
            security_config=security_config,
            audio=AudioConfig(),
            vision=VisionConfig(),
            ollama=ollama_config,
            network=NetworkConfig(),
            paths=PathsConfig(),
            models=ModelsConfig(),
            security_config=security_config,
        )

    def _load_env_file(self) -> None:
        """Load environment variables from .env file."""
        env_path = Path(__file__).parent.parent / ".env"
        if env_path.exists():
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        os.environ[key.strip()] = value.strip()

    def _ensure_directories(self) -> None:
        """Create necessary directories."""
        dirs = [
            self._config.paths.data_dir,
            self._config.paths.models_dir,
            self._config.paths.logs_dir,
            self._config.paths.cache_dir,
            self._config.paths.vault_dir,
            self._config.paths.temp_dir,
            self._config.paths.generated_tools_dir,
        ]
        for dir_path in dirs:
            Path(dir_path).mkdir(parents=True, exist_ok=True)

    def get_config(self) -> JarvisConfig:
        """Get the current configuration."""
        return self._config

    def reload(self) -> None:
        """Reload configuration from environment."""
        self._config = self._build_config()
        self._ensure_directories()


# Global config manager instance
config_manager = ConfigManager()


def get_config() -> JarvisConfig:
    """Get global configuration instance."""
    return config_manager.get_config()


def reload_config() -> JarvisConfig:
    """Reload configuration from environment."""
    return config_manager.reload()


# Export for convenience
__all__ = [
    "JarvisConfig",
    "HardwareInfo",
    "SecurityFlags",
    "OllamaConfig",
    "AudioConfig",
    "VisionConfig",
    "SecurityConfig",
    "NetworkConfig",
    "PathsConfig",
    "ModelsConfig",
    "SecurityConfig",
    "ConfigManager",
    "get_config",
    "reload_config",
    "config_manager",
]