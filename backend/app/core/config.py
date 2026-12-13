"""Centralized application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Air sync AI"
    APP_SUBTITLE: str = "Intelligent Airline Disruption Recovery Platform"
    APP_ENV: str = "development"
    DEBUG: bool = True

    SECRET_KEY: str = Field(
        default="airsync-ai-hackathon-dev-secret-key-change-in-prod-32bytes"
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:5174,http://127.0.0.1:5174,http://localhost:3000"
    )

    # Databases
    DATABASE_URL: str = "postgresql+psycopg2://airsync:airsync_pass@localhost:5432/airsync"
    FALLBACK_SQLITE_URL: str = f"sqlite:///{(ROOT_DIR / 'backend' / 'airsync_local.db').as_posix()}"
    ALLOW_LOCAL_DB_FALLBACK: bool = False
    DB_CONNECT_TIMEOUT_SECONDS: int = 8
    DB_SSL_MODE: str = "require"

    MONGODB_URI: str = ""
    MONGODB_DATABASE: str = ""
    MONGODB_DB: str = "airsync_baggage"
    MONGODB_TIMEOUT_MS: int = 5000
    ALLOW_LOCAL_BAGGAGE_FALLBACK: bool = False

    REDIS_URL: str = "redis://localhost:6379/0"

    KAFKA_BOOTSTRAP_SERVERS: str = "localhost:9092"
    KAFKA_ENABLED: bool = True

    # Legacy SOAP integration
    LEGACY_SOAP_URL: str = "http://localhost:8090/ws/reservations"
    LEGACY_SOAP_USERNAME: str = "airsync_adapter"
    LEGACY_SOAP_PASSWORD: str = "legacy-demo-secret"
    LEGACY_SOAP_TIMEOUT_SECONDS: float = 5.0

    # OAG External Flight Data APIs (Flight Info, Connections, Master Data)
    OAG_ENABLED: bool = True
    OAG_BASE_URL: str = "https://api.oag.com"
    OAG_FLIGHT_INFO_API_KEY: str = ""
    OAG_FLIGHT_INFO_SECONDARY_KEY: str = ""
    OAG_CONNECTIONS_API_KEY: str = ""
    OAG_CONNECTIONS_SECONDARY_KEY: str = ""
    OAG_MASTER_DATA_API_KEY: str = ""
    OAG_MASTER_DATA_SECONDARY_KEY: str = ""
    OAG_TIMEOUT_SECONDS: float = 8.0
    OAG_CACHE_TTL_SECONDS: int = 300
    OAG_MAX_CALLS_PER_MINUTE: int = 20

    # LLM & Embedding abstraction
    LLM_PROVIDER: Literal["openrouter", "google"] = "openrouter"
    LLM_MODEL: str = "nvidia/nemotron-3.5-lightning:free"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    LLM_TIMEOUT_SECONDS: float = 25.0
    LLM_MAX_RETRIES: int = 2
    LLM_TEMPERATURE: float = 0.2

    EMBEDDING_PROVIDER: Literal["openrouter", "nvidia", "google"] = "openrouter"
    EMBEDDING_MODEL: str = "nvidia/nemotron-3.5-embed-1b:free"
    EMBEDDING_DIMENSIONS: int = 1024
    NVIDIA_API_KEY: str = ""
    NVIDIA_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    EMBEDDING_TIMEOUT_SECONDS: float = 20.0
    EMBEDDING_MAX_RETRIES: int = 2

    # Policy PDF Storage & RAG Chunking
    POLICY_STORAGE_DIR: str = str((ROOT_DIR / "backend" / "storage" / "policies").as_posix())
    POLICY_MAX_FILE_MB: int = 15
    POLICY_CHUNK_SIZE: int = 900
    POLICY_CHUNK_OVERLAP: int = 150
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_POLICY_BUCKET: str = "airline-policies"

    @property
    def effective_mongodb_db(self) -> str:
        return (self.MONGODB_DATABASE or self.MONGODB_DB or "airsync_baggage").strip()

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
