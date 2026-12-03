"""Application configuration loaded from environment variables (AWF_ prefix)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for Agentic_os_2.0 backend."""

    model_config = SettingsConfigDict(
        env_prefix="AWF_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["dev", "local-prod", "prod"] = "dev"
    app_name: str = "personal-ai-workforce"
    log_level: str = "INFO"
    backend_port: int = 18000

    # Storage
    database_url: str = "postgresql+psycopg://awf:CHANGE_ME@localhost:5432/awf"
    database_ro_url: str = "postgresql+psycopg://awf_ro:CHANGE_ME@localhost:5432/awf"
    redis_url: str = "redis://localhost:16379/0"
    qdrant_url: str = "http://localhost:16333"

    # n8n
    n8n_base_url: str = "http://localhost:15678"
    n8n_webhook_secret: str = "dev-webhook-secret-change-me"
    n8n_internal_token: str = "dev-internal-token-change-me"

    # LLM / Ollama
    llm_provider: Literal["ollama", "anthropic", "openai", "gemini"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_keep_alive: str = "2m"
    max_concurrent_local_llm_calls: int = 1
    llm_fallback_provider: Literal["none", "anthropic", "openai", "gemini"] = "none"
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    gemini_api_key: str = ""

    # Security & Auth
    jwt_secret: str = "dev-jwt-secret-change-me-32-bytes-minimum"
    jwt_access_ttl_min: int = 30
    jwt_refresh_ttl_days: int = 7
    encryption_key: str = ""

    # Integrations
    search_api_key: str = ""
    keyword_provider: str = "none"
    keyword_api_key: str = ""
    github_token_readonly: str = ""
    email_address: str = ""
    email_app_password: str = ""
    email_imap_host: str = "imap.gmail.com"
    email_imap_port: int = 993
    email_smtp_host: str = "smtp.gmail.com"
    email_smtp_port: int = 465
    linkedin_client_id: str = ""
    linkedin_client_secret: str = ""
    linkedin_access_token: str = ""
    linkedin_author_urn: str = ""
    linkedin_api_version: str = "202601"

    # Voice
    stt_model: str = "small"
    stt_compute_type: str = "int8"
    stt_idle_unload_s: int = 120
    tts_voice: str = "hi_IN-rohan-medium"

    # Paths & Budgets
    workspace_dir: str = "../workspace"
    skills_dir: str = "../skills"
    max_manager_iterations: int = 12
    max_manager_replans: int = 3
    max_handoff_depth: int = 3


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
