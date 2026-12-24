"""Application settings loaded from repo-root .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_PARENTS = Path(__file__).resolve().parents
REPO_ROOT = _PARENTS[3] if len(_PARENTS) > 3 else _PARENTS[-1]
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
    CORS_ORIGINS: str | None = None
    TRUST_PROXY_HEADERS: bool = False
    ENABLE_IN_PROCESS_WORKER: bool = False
    WORKER_TIMER_POLL_SECONDS: float = 5.0
    WORKER_TIMER_BATCH_SIZE: int = 50
    WORKER_OUTBOX_POLL_SECONDS: float = 2.0
    WORKER_OUTBOX_BATCH_SIZE: int = 50
    WORKER_MONITOR_POLL_SECONDS: float = 60.0
    WORKER_RECONCILE_POLL_SECONDS: float = 60.0
    WORKER_RECONCILE_BATCH_SIZE: int = 50
    WORKER_LOCKFILE_PATH: str | None = None
    FCM_PROJECT_ID: str | None = None
    GOOGLE_APPLICATION_CREDENTIALS: str | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
