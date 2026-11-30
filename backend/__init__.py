"""
JARVIS OMEGA - Backend Package
===============================
Main backend package with all components.
"""

from .config import (
    JarvisConfig,
    HardwareInfo,
    SecurityFlags,
    OllamaConfig,
    AudioConfig,
    VisionConfig,
    SecurityConfig,
    NetworkConfig,
    PathsConfig,
    ModelsConfig,
    ConfigManager,
    get_config,
    reload_config,
    config_manager,
)

from .main import app, app_state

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
    "reload_config",
    "config_manager",
    "app",
    "app_state",
]

__version__ = "1.0.0"