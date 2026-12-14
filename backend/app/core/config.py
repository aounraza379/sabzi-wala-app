"""Application settings loaded from repo-root .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    """Runtime configuration validated at startup. Never log secrets or DSNs."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str
    DATABASE_URL: str
    SUPABASE_URL: str
    SUPABASE_JWKS_URL: str
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    ADMIN_WEB_URL: str
    TRUST_PROXY_HEADERS: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
