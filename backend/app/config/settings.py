"""Typed environment-driven settings for PRALAYA-X."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "PRALAYA-X"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"

    # Server
    api_v1_prefix: str = "/api/v1"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost",
            "capacitor://localhost",
        ]
    )

    # Security
    jwt_secret_key: str = Field(
        default="dev-insecure-change-me-minimum-32-bytes-key",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, ge=5, le=1440)
    rate_limit_requests_per_minute: int = Field(default=120, ge=10, le=10000)
    enable_demo_users: bool = True

    # Database
    database_url: str = "sqlite+aiosqlite:///./pralaya_dev.db"
    database_sync_url: str = "sqlite:///./pralaya_dev.db"
    enable_postgis: bool = False
    db_echo: bool = False

    # AI Providers & Live Public Feeds
    ai_provider: Literal["mock", "hybrid", "groq", "nvidia", "ollama", "openai", "anthropic"] = (
        "mock"
    )
    groq_api_keys: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    nvidia_api_keys: str = ""
    nvidia_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    # Second cloud choice. Free models by default, so it never spends money unasked.
    openrouter_api_key: str = ""
    openrouter_models: str = "nvidia/nemotron-3.5-lightning:free,google/gemma-4-31b-it:free"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    cloud_llm_api_key: str = ""
    cloud_llm_model: str = ""
    enable_live_weather: bool = True
    enable_live_osm: bool = True
    enable_live_routing: bool = True
    enable_live_hazard_feeds: bool = True
    # Analyse mobile field reports as they arrive; approval always stays with an official.
    auto_analyze_field_reports: bool = True

    # Voice Pipeline
    voice_stt_provider: Literal["mock", "hybrid", "sarvam", "local"] = "mock"
    voice_tts_provider: Literal["mock", "hybrid", "sarvam", "local"] = "mock"
    voice_vad_provider: Literal["mock", "hybrid", "silero"] = "mock"
    voice_noise_provider: Literal["mock", "rnnoise", "webrtc"] = "mock"
    sarvam_api_key: str = ""
    sarvam_api_keys: str = ""
    sarvam_api_base_url: str = "https://api.sarvam.ai"
    local_whisper_model: str = "small"
    audio_retention_enabled: bool = False
    audio_retention_max_hours: int = Field(default=24, ge=1, le=720)
    default_language: str = "te-IN"

    @staticmethod
    def _split_keys(raw: str) -> list[str]:
        return [k.strip().strip('"').strip("'") for k in raw.split(",") if k.strip()]

    def get_groq_key_pool(self) -> list[str]:
        return self._split_keys(self.groq_api_keys)

    def get_nvidia_key_pool(self) -> list[str]:
        return self._split_keys(self.nvidia_api_keys)

    def get_sarvam_key_pool(self) -> list[str]:
        keys = self._split_keys(self.sarvam_api_keys)
        single = self.sarvam_api_key.strip().strip('"').strip("'")
        if single and single not in keys:
            keys.insert(0, single)
        return keys

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_secret_in_production(cls, value: str, info) -> str:
        """Reject insecure default JWT secret keys outside development and test."""
        app_env = info.data.get("app_env", "development")
        if app_env in {"staging", "production"} and "dev-insecure" in value:
            raise ValueError("JWT_SECRET_KEY must be set to a strong secret in staging/production")
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
