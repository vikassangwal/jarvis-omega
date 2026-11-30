"""
JARVIS-OMEGA Configuration
==========================
Centralized configuration management.
"""

import os
from dataclasses import dataclass, field
from typing import Optional
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Application settings"""

    # Environment
    environment: str = Field(default="development", alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # LLM Configuration
    llm_default_provider: str = Field(default="ollama", alias="LLM_DEFAULT_PROVIDER")
    llm_default_model: str = Field(default="llama3.3:latest", alias="LLM_DEFAULT_MODEL")
    llm_ollama_host: str = Field(default="http://localhost:11434", alias="OLLAMA_HOST")
    llm_openai_api_key: Optional[str] = Field(default=None, alias="OPENAI_API_KEY")
    llm_openai_org_id: Optional[str] = Field(default=None, alias="OPENAI_ORG_ID")
    llm_anthropic_api_key: Optional[str] = Field(default=None, alias="ANTHROPIC_API_KEY")

    # Embedding model
    embedding_provider: str = Field(default="ollama", alias="EMBEDDING_PROVIDER")
    embedding_model: str = Field(default="nomic-embed-text:latest", alias="EMBEDDING_MODEL")

    # Reasoning model (for complex tasks)
    reasoning_provider: str = Field(default="ollama", alias="REASONING_PROVIDER")
    reasoning_model: str = Field(default="deepseek-r1:latest", alias="REASONING_MODEL")

    # Database
    database_url: str = Field(default="sqlite:///./jarvis.db", alias="DATABASE_URL")
    redis_url: str = Field(default="redis://localhost:6379", alias="REDIS_URL")

    # Vector Database
    chromadb_host: str = Field(default="localhost", alias="CHROMADB_HOST")
    chromadb_port: int = Field(default=8000, alias="CHROMADB_PORT")

    # Graph Database
    neo4j_uri: str = Field(default="bolt://localhost:7687", alias="NEO4J_URI")
    neo4j_user: str = Field(default="neo4j", alias="NEO4J_USER")
    neo4j_password: str = Field(default="password", alias="NEO4J_PASSWORD")

    # API Server
    api_host: str = Field(default="0.0.0.0", alias="API_HOST")
    api_port: int = Field(default=8080, alias="API_PORT")
    ws_port: int = Field(default=8081, alias="WS_PORT")

    # Security
    secret_key: str = Field(default="change-me-in-production", alias="SECRET_KEY")
    jwt_secret: str = Field(default="change-me-in-production", alias="JWT_SECRET")
    encryption_key: str = Field(default="", alias="ENCRYPTION_KEY")

    # Sandbox
    sandbox_type: str = Field(default="docker", alias="SANDBOX_TYPE")  # docker, e2b, firecracker
    sandbox_docker_image: str = Field(default="python:3.11-slim", alias="SANDBOX_DOCKER_IMAGE")
    sandbox_timeout: int = Field(default=30, alias="SANDBOX_TIMEOUT")
    sandbox_memory_limit: str = Field(default="512m", alias="SANDBOX_MEMORY_LIMIT")
    sandbox_cpu_limit: float = Field(default=1.0, alias="SANDBOX_CPU_LIMIT")

    # GitHub
    github_token: Optional[str] = Field(default=None, alias="GITHUB_TOKEN")
    github_app_id: Optional[str] = Field(default=None, alias="GITHUB_APP_ID")
    github_app_private_key: Optional[str] = Field(default=None, alias="GITHUB_APP_PRIVATE_KEY")

    # Browser
    browser_type: str = Field(default="playwright", alias="BROWSER_TYPE")
    browser_headless: bool = Field(default=True, alias="BROWSER_HEADLESS")

    # Voice
    stt_model: str = Field(default="large-v3", alias="STT_MODEL")
    tts_model: str = Field(default="edge", alias="TTS_MODEL")
    elevenlabs_api_key: Optional[str] = Field(default=None, alias="ELEVENLABS_API_KEY")

    # Monitoring
    prometheus_enabled: bool = Field(default=True, alias="PROMETHEUS_ENABLED")
    grafana_password: Optional[str] = Field(default=None, alias="GRAFANA_PASSWORD")

    # Plugin System
    plugin_enabled: bool = Field(default=True, alias="PLUGIN_ENABLED")
    plugin_directory: str = Field(default="./plugins", alias="PLUGIN_DIRECTORY")

    # Hot Reload
    hot_reload_enabled: bool = Field(default=True, alias="HOT_RELOAD_ENABLED")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


# Global settings instance
settings = Settings()


@dataclass
class LLMConfig:
    """LLM-specific configuration"""
    default_provider: str = "ollama"
    default_model: str = "llama3.3:latest"
    ollama_host: str = "http://localhost:11434"
    openai_api_key: Optional[str] = None
    openai_org_id: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    embedding_provider: str = "ollama"
    embedding_model: str = "nomic-embed-text:latest"
    reasoning_provider: str = "ollama"
    reasoning_model: str = "deepseek-r1:latest"


@dataclass
class SandboxConfig:
    """Sandbox configuration"""
    type: str = "docker"
    docker_image: str = "python:3.11-slim"
    timeout: int = 30
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    network_enabled: bool = False
    filesystem_readonly: bool = True


@dataclass
class GitHubConfig:
    """GitHub configuration"""
    token: Optional[str] = None
    app_id: Optional[str] = None
    app_private_key: Optional[str] = None
    webhook_secret: Optional[str] = None


@dataclass
class BrowserConfig:
    """Browser configuration"""
    type: str = "playwright"
    headless: bool = True
    viewport_width: int = 1280
    viewport_height: int = 720
    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


@dataclass
class VoiceConfig:
    """Voice configuration"""
    stt_model: str = "large-v3"
    tts_model: str = "edge"
    elevenlabs_api_key: Optional[str] = None
    wake_words: list[str] = field(default_factory=lambda: ["hey jarvis", "hey vision"])
    vad_threshold: float = 0.5
    silence_timeout: float = 3.0


def get_llm_config() -> LLMConfig:
    """Get LLM configuration from settings"""
    return LLMConfig(
        default_provider=settings.llm_default_provider,
        default_model=settings.llm_default_model,
        ollama_host=settings.llm_ollama_host,
        openai_api_key=settings.llm_openai_api_key,
        openai_org_id=settings.llm_openai_org_id,
        anthropic_api_key=settings.llm_anthropic_api_key,
        embedding_provider=settings.embedding_provider,
        embedding_model=settings.embedding_model,
        reasoning_provider=settings.reasoning_provider,
        reasoning_model=settings.reasoning_model,
    )


def get_sandbox_config() -> SandboxConfig:
    """Get sandbox configuration from settings"""
    return SandboxConfig(
        type=settings.sandbox_type,
        docker_image=settings.sandbox_docker_image,
        timeout=settings.sandbox_timeout,
        memory_limit=settings.sandbox_memory_limit,
        cpu_limit=settings.sandbox_cpu_limit,
    )


def get_github_config() -> GitHubConfig:
    """Get GitHub configuration from settings"""
    return GitHubConfig(
        token=settings.github_token,
        app_id=settings.github_app_id,
        app_private_key=settings.github_app_private_key,
    )


def get_browser_config() -> BrowserConfig:
    """Get browser configuration from settings"""
    return BrowserConfig(
        type=settings.browser_type,
        headless=settings.browser_headless,
    )


def get_voice_config() -> VoiceConfig:
    """Get voice configuration from settings"""
    return VoiceConfig(
        stt_model=settings.stt_model,
        tts_model=settings.tts_model,
        elevenlabs_api_key=settings.elevenlabs_api_key,
    )