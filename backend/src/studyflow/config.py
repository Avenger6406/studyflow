"""Runtime configuration, read from environment variables prefixed with ``STUDYFLOW_``."""

from __future__ import annotations

import secrets
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AIProviderName = Literal["gemini", "openai", "replay", "disabled"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STUDYFLOW_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "sqlite:///./data/studyflow.db"
    secret_key: SecretStr = Field(default_factory=lambda: SecretStr(secrets.token_urlsafe(48)))
    """Signs nothing on the wire; derives the key that encrypts users' own AI keys at rest."""

    cookie_secure: bool = False
    session_days: int = 14
    cors_origins: list[str] = Field(default_factory=list)
    static_dir: str | None = None
    """Serve the built web app from this folder (single-container deployment)."""
    trusted_proxies: int = 0
    """Number of reverse proxies in front of the app (for the client IP used by rate limits)."""

    # --- AI import -------------------------------------------------------------------------
    ai_provider: AIProviderName = "replay"
    """Operator-paid provider. ``replay`` serves recorded answers only (demo and CI, costs nothing)."""
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-flash-latest"
    gemini_thinking_level: Literal["", "low", "medium", "high"] = "low"
    """Gemini 3 thinking level; empty uses the model's default. Thinking tokens are billed as output."""
    openai_base_url: str = "http://localhost:11434/v1"
    """Any OpenAI-compatible server. The default is a local Ollama: zero cost per call, data stays local."""
    openai_api_key: SecretStr | None = None
    openai_model: str = "qwen2.5vl:7b"
    ai_timeout_seconds: float = 60.0
    import_monthly_quota: int = 15
    """Operator-paid imports per user per calendar month. Users with their own key are not counted."""
    import_rate_per_hour: int = 20
    max_upload_bytes: int = 5_000_000
    max_images: int = 4
    max_text_chars: int = 60_000

    # --- demo ------------------------------------------------------------------------------
    demo_enabled: bool = True
    demo_ttl_hours: int = 24
    demo_seed: int | None = None
    """Fix the demo student's simulated history (screenshots, end-to-end tests). Random by default."""

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.env == "prod":
            # The default is random per process: fine for development, but in production a restart
            # would make every stored AI key unreadable. Production must set it explicitly.
            if "secret_key" not in self.model_fields_set or len(self.secret_key.get_secret_value()) < 32:
                raise ValueError("STUDYFLOW_SECRET_KEY must be set to at least 32 characters in production")
            if not self.cookie_secure:
                raise ValueError("STUDYFLOW_COOKIE_SECURE must be true in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
