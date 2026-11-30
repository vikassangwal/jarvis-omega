"""
JARVIS OMEGA - Config Tests
============================
Tests for configuration management.
"""

import pytest
from backend.config import (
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
)


def test_jarvis_config_defaults():
    """Test JarvisConfig has sensible defaults."""
    config = JarvisConfig()
    assert config.app_name == "JARVIS OMEGA"
    assert config.version == "1.0.0"
    assert config.debug is False
    assert config.log_level == "INFO"
    assert isinstance(config.hardware, HardwareInfo)
    assert isinstance(config.security, SecurityFlags)
    assert isinstance(config.security_config, SecurityConfig)


def test_hardware_info_dataclass():
    """Test HardwareInfo dataclass."""
    hw = HardwareInfo(
        cpu_count=8,
        cpu_freq_mhz=3500.0,
        memory_total_gb=32.0,
        memory_available_gb=16.0,
        disk_total_gb=1000.0,
        disk_free_gb=500.0,
        gpu_available=True,
        gpu_name="RTX 4090",
        gpu_memory_mb=24576,
        has_camera=True,
        has_microphone=True,
        platform="Linux",
        architecture="x86_64",
        hostname="test-host",
        mac_address="aa:bb:cc:dd:ee:ff",
    )
    assert hw.cpu_count == 8
    assert hw.gpu_available is True


def test_security_flags():
    """Test SecurityFlags defaults."""
    flags = SecurityFlags()
    assert flags.zero_knowledge_mode is True
    assert flags.sandbox_execution is True
    assert flags.biometric_auth is True
    assert flags.telemetry_enabled is False
    assert flags.cloud_api_allowed is False


def test_ollama_config():
    """Test OllamaConfig."""
    ollama = OllamaConfig(
        host="http://localhost:11434",
        default_model="llama3.3:latest",
        temperature=0.7,
    )
    assert ollama.host == "http://localhost:11434"
    assert ollama.default_model == "llama3.3:latest"


def test_network_config():
    """Test NetworkConfig."""
    net = NetworkConfig(
        host="0.0.0.0",
        port=8080,
        ws_port=8081,
    )
    assert net.port == 8080
    assert net.ws_port == 8081
    assert "http://localhost:3000" in net.cors_origins


def test_config_manager_singleton():
    """Test ConfigManager is singleton."""
    mgr1 = ConfigManager()
    mgr2 = ConfigManager()
    assert mgr1 is mgr2


def test_get_config():
    """Test get_config function."""
    config = get_config()
    assert isinstance(config, JarvisConfig)
    assert config.app_name == "JARVIS OMEGA"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])