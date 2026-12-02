"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for Agentic_os_2.0 backend."""

    model_config = SettingsConfigDict(
        env_prefix="AWF_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["dev", "local-prod", "prod"] = "dev"
    app_name: str = "personal-ai-workforce"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://awf:CHANGE_ME@localhost:5432/awf"
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    n8n_base_url: str = "http://localhost:5678"

    llm_provider: Literal["ollama", "anthropic", "openai", "gemini"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "nomic-embed-text"
    max_concurrent_local_llm_calls: int = 1


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
