"""
JARVIS OMEGA - Configuration Management
=========================================
Full environment, hardware detection, security flags, and system configuration.
Cross-platform compatible: Windows, macOS, Linux.
"""

from __future__ import annotations

import logging
import os
import platform as _platform
import secrets
import socket
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("jarvis.config")


@dataclass
class HardwareInfo:
    """Hardware detection results."""
    cpu_count: int = 4
    cpu_freq_mhz: float = 0.0
    memory_total_gb: float = 8.0
    memory_available_gb: float = 4.0
    disk_total_gb: float = 256.0
    disk_free_gb: float = 100.0
    gpu_available: bool = False
    gpu_name: str = "Unknown"
    gpu_memory_mb: int = 0
    has_camera: bool = False
    has_microphone: bool = False
    platform: str = field(default_factory=_platform.system)
    architecture: str = field(default_factory=_platform.machine)
    hostname: str = field(default_factory=socket.gethostname)
    mac_address: str = "00:00:00:00:00:00"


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
    models: list[str] = field(default_factory=list)
    default_model: str = "llama3.2:latest"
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
    malware_sandbox: str = "docker"
    process_watchdog: bool = True
    network_monitor: bool = True
    audit_logging: bool = True


@dataclass
class NetworkConfig:
    """Network configuration."""
    host: str = "127.0.0.1"
    port: int = 8080
    ws_port: int = 8080
    api_prefix: str = "/api/v1"
    ws_endpoint: str = "/ws"
    cors_origins: list[str] = field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://localhost:5173",
            "http://localhost:8080",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:8080",
            "http://tauri.localhost",
            "https://tauri.localhost",
            "tauri://localhost",
            "http://127.0.0.1:8080",
        ]
    )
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
    """Main JARVIS configuration with flat compatibility accessors for services."""
    app_name: str = "JARVIS OMEGA"
    version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    workers: int = 1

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

    # External / optional integrations
    database_url: str = "sqlite+aiosqlite:///./data/jarvis.db"
    redis_url: str = "redis://localhost:6379/0"
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = ""
    chromadb_host: str = "localhost"
    chromadb_port: int = 8000
    openai_api_key: str = ""
    e2b_api_key: str = ""
    jwt_secret: str = ""
    api_key: str = ""
    require_auth: bool = True

    # Subsystem toggles
    stt_enabled: bool = False
    vision_enabled: bool = False

    # Runtime
    ollama_models: list[str] = field(default_factory=list)
    available_tools: list[str] = field(default_factory=list)
    agents: dict[str, dict[str, Any]] = field(default_factory=lambda: {
        "orchestrator": {"model": "llama3.2:latest", "temperature": 0.3},
        "executor": {"model": "llama3.2:latest", "temperature": 0.2},
        "researcher": {"model": "llama3.2:latest", "temperature": 0.4},
        "creative": {"model": "llama3.2:latest", "temperature": 0.8},
        "guardian": {"model": "llama3.2:latest", "temperature": 0.1},
        "planner": {"model": "llama3.2:latest", "temperature": 0.4},
        "toolsmith": {"model": "llama3.2:latest", "temperature": 0.3},
    })

    # Feature flags
    features: dict[str, bool] = field(default_factory=lambda: {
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

    # Flat compatibility properties expected across modules
    @property
    def host(self) -> str:
        return self.network.host

    @property
    def port(self) -> int:
        return self.network.port

    @property
    def cors_origins(self) -> list[str]:
        return self.network.cors_origins

    @property
    def ollama_host(self) -> str:
        return self.ollama.host

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def validate(self) -> list[str]:
        """Validate critical configuration values and return warnings."""
        warnings: list[str] = []
        if not self.ollama.host.startswith(("http://", "https://")):
            warnings.append(f"Invalid OLLAMA_HOST URL: {self.ollama.host}")
        if not (1 <= self.network.port <= 65535):
            warnings.append(f"Invalid PORT: {self.network.port}")
        if self.require_auth and not (self.jwt_secret or self.api_key):
            if self.environment.strip().lower() == "production":
                warnings.append(
                    "CRITICAL: require_auth=True in production but neither JWT_SECRET nor JARVIS_API_KEY is set"
                )
            else:
                warnings.append("require_auth=True but neither JWT_SECRET nor JARVIS_API_KEY is set")
        return warnings


class ConfigManager:
    """Central configuration manager with hardware detection and validation."""

    _instance: Optional["ConfigManager"] = None
    _config: Optional[JarvisConfig] = None

    def __new__(cls) -> "ConfigManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._config is not None:
            return
        self._config = self._build_config()
        self._ensure_directories()

    @property
    def config(self) -> JarvisConfig:
        assert self._config is not None
        return self._config

    def _detect_hardware(self) -> HardwareInfo:
        """Detect system hardware capabilities safely."""
        try:
            import psutil
        except ImportError:
            logger.debug("psutil not available, using fallback hardware detection")
            return self._fallback_hardware()

        try:
            cpu_count = psutil.cpu_count(logical=False) or psutil.cpu_count() or (os.cpu_count() or 4)
            cpu_freq = psutil.cpu_freq()
            cpu_freq_mhz = cpu_freq.current if cpu_freq else 0.0

            mem = psutil.virtual_memory()
            memory_total_gb = mem.total / (1024 ** 3)
            memory_available_gb = mem.available / (1024 ** 3)

            disk_root = Path.home().anchor or "/"
            disk = psutil.disk_usage(disk_root)
            disk_total_gb = disk.total / (1024 ** 3)
            disk_free_gb = disk.free / (1024 ** 3)

            gpu_available = False
            gpu_name = "Unknown"
            gpu_memory_mb = 0
            try:
                import GPUtil
                gpus = GPUtil.getGPUs()
                if gpus:
                    gpu_available = True
                    gpu_name = gpus[0].name
                    gpu_memory_mb = int(gpus[0].memoryTotal)
            except Exception:
                pass

            mac_address = ":".join(
                f"{(uuid.getnode() >> elements) & 0xff:02x}"
                for elements in range(0, 12, 2)
            [::-1])

            return HardwareInfo(
                cpu_count=cpu_count,
                cpu_freq_mhz=round(cpu_freq_mhz, 2),
                memory_total_gb=round(memory_total_gb, 2),
                memory_available_gb=round(memory_available_gb, 2),
                disk_total_gb=round(disk_total_gb, 2),
                disk_free_gb=round(disk_free_gb, 2),
                gpu_available=gpu_available,
                gpu_name=gpu_name,
                gpu_memory_mb=gpu_memory_mb,
                has_camera=False,
                has_microphone=False,
                platform=_platform.system(),
                architecture=_platform.machine(),
                hostname=socket.gethostname(),
                mac_address=mac_address,
            )
        except Exception as e:
            logger.warning(f"Hardware detection failed, using fallback: {e}")
            return self._fallback_hardware()

    def _fallback_hardware(self) -> HardwareInfo:
        """Fallback hardware detection without psutil/GPUtil."""
        mac_address = ":".join(
            f"{(uuid.getnode() >> elements) & 0xff:02x}"
            for elements in range(0, 12, 2)
        [::-1])
        return HardwareInfo(
            cpu_count=os.cpu_count() or 4,
            cpu_freq_mhz=0.0,
            memory_total_gb=8.0,
            memory_available_gb=4.0,
            disk_total_gb=256.0,
            disk_free_gb=100.0,
            gpu_available=False,
            gpu_name="Unknown",
            gpu_memory_mb=0,
            has_camera=False,
            has_microphone=False,
            platform=_platform.system(),
            architecture=_platform.machine(),
            hostname=socket.gethostname(),
            mac_address=mac_address,
        )

    def _load_env_file(self) -> dict[str, str]:
        """Load environment variables from .env file if present."""
        env_vars: dict[str, str] = {}
        env_path = Path(__file__).parent.parent / ".env"
        if env_path.exists():
            try:
                with open(env_path, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            key, value = line.split("=", 1)
                            k = key.strip()
                            v = value.strip().strip('"').strip("'")
                            os.environ.setdefault(k, v)
                            env_vars[k] = v
            except Exception as e:
                logger.warning(f"Failed reading .env file: {e}")
        return env_vars

    def _build_config(self) -> JarvisConfig:
        """Build complete configuration."""
        self._load_env_file()
        hardware = self._detect_hardware()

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

        default_model = os.getenv("OLLAMA_DEFAULT_MODEL", "llama3.2:latest")
        ollama_config = OllamaConfig(
            host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
            models=[m.strip() for m in os.getenv("OLLAMA_MODELS", "").split(",") if m.strip()],
            default_model=default_model,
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

        res_parts = [int(x.strip()) for x in os.getenv("CAMERA_RESOLUTION", "1280,720").split(",") if x.strip()]
        resolution = (res_parts[0], res_parts[1]) if len(res_parts) == 2 else (1280, 720)

        vision_config = VisionConfig(
            camera_index=int(os.getenv("CAMERA_INDEX", "0")),
            resolution=resolution,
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
            air_gap_enabled=os.getenv("AIR_GAP_SWITCH", "true").lower() == "true",
            panic_shredder_enabled=os.getenv("PANIC_SHREDDER_ENABLED", "true").lower() == "true",
            malware_sandbox=os.getenv("MALWARE_SANDBOX", "docker"),
            process_watchdog=os.getenv("PROCESS_WATCHDOG", "true").lower() == "true",
            network_monitor=os.getenv("NETWORK_MONITOR", "true").lower() == "true",
            audit_logging=os.getenv("AUDIT_LOGGING", "true").lower() == "true",
        )

        cors_raw = os.getenv(
            "CORS_ORIGINS",
            "http://localhost,https://localhost,capacitor://localhost,http://localhost:3000,http://localhost:5173,http://localhost:8080,http://127.0.0.1:3000,http://127.0.0.1:5173,http://127.0.0.1:8080,http://tauri.localhost,https://tauri.localhost,tauri://localhost",
        )
        network_config = NetworkConfig(
            host=os.getenv("HOST", "0.0.0.0"),
            port=int(os.getenv("PORT", "8080")),
            ws_port=int(os.getenv("WS_PORT", os.getenv("PORT", "8080"))),
            api_prefix=os.getenv("API_PREFIX", "/api/v1"),
            ws_endpoint=os.getenv("WS_ENDPOINT", "/ws"),
            cors_origins=[o.strip() for o in cors_raw.split(",") if o.strip()],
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

        agents_cfg = {
            "orchestrator": {"model": default_model, "temperature": 0.3},
            "executor": {"model": default_model, "temperature": 0.2},
            "researcher": {"model": default_model, "temperature": 0.4},
            "creative": {"model": default_model, "temperature": 0.8},
            "guardian": {"model": default_model, "temperature": 0.1},
            "planner": {"model": default_model, "temperature": 0.4},
            "toolsmith": {"model": default_model, "temperature": 0.3},
        }

        environment = os.getenv("ENVIRONMENT", "development")
        env_lower = environment.strip().lower()
        debug = os.getenv("DEBUG", "false").lower() == "true"
        jwt_secret = os.getenv("JWT_SECRET", "")
        api_key = os.getenv("JARVIS_API_KEY", "")
        require_auth = os.getenv("REQUIRE_AUTH", "true").lower() == "true"

        if require_auth and not (jwt_secret or api_key):
            if env_lower != "production" and (env_lower in ("development", "testing") or debug):
                jwt_secret = secrets.token_urlsafe(32)
                api_key = secrets.token_urlsafe(32)
                logger.warning(
                    "REQUIRE_AUTH=True with no JWT_SECRET or JARVIS_API_KEY in %s mode; "
                    "generated ephemeral dev/test secrets on config instance.",
                    environment,
                )
            elif env_lower == "production":
                logger.critical(
                    "CRITICAL: REQUIRE_AUTH=True in production without JWT_SECRET or JARVIS_API_KEY."
                )

        cfg = JarvisConfig(
            environment=environment,
            debug=debug,
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            workers=int(os.getenv("WORKERS", "1")),
            hardware=hardware,
            security=security_flags,
            security_config=security_config,
            audio=audio_config,
            vision=vision_config,
            ollama=ollama_config,
            network=network_config,
            paths=paths,
            models=models,
            database_url=os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./data/jarvis.db"),
            redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            neo4j_uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
            neo4j_user=os.getenv("NEO4J_USER", "neo4j"),
            neo4j_password=os.getenv("NEO4J_PASSWORD", ""),
            chromadb_host=os.getenv("CHROMADB_HOST", "localhost"),
            chromadb_port=int(os.getenv("CHROMADB_PORT", "8000")),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            e2b_api_key=os.getenv("E2B_API_KEY", ""),
            jwt_secret=jwt_secret,
            api_key=api_key,
            require_auth=require_auth,
            stt_enabled=os.getenv("STT_ENABLED", "false").lower() == "true",
            vision_enabled=os.getenv("VISION_ENABLED", "false").lower() == "true",
            ollama_models=ollama_config.models,
            agents=agents_cfg,
        )

        for warning in cfg.validate():
            logger.warning(f"Config validation: {warning}")

        return cfg

    def _ensure_directories(self) -> None:
        """Create necessary directories."""
        assert self._config is not None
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
        assert self._config is not None
        return self._config

    def reload(self) -> JarvisConfig:
        """Reload configuration from environment."""
        self._config = self._build_config()
        self._ensure_directories()
        return self._config


# Global config manager instance
config_manager = ConfigManager()


def get_config() -> JarvisConfig:
    """Get global configuration instance."""
    return config_manager.get_config()


def get_settings() -> JarvisConfig:
    """Alias for get_config() for modules importing get_settings."""
    return config_manager.get_config()


def reload_config() -> JarvisConfig:
    """Reload configuration from environment."""
    return config_manager.reload()


settings = get_config()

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
    "ConfigManager",
    "get_config",
    "get_settings",
    "reload_config",
    "config_manager",
    "settings",
]
