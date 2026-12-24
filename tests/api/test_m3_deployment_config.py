"""Milestone 3 tests: Free-tier production deployment config, CORS, Dockerfile, and Android HTTPS."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.main import build_cors_origin_regex, build_cors_origins, create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "APP_ENV": "development",
        "DATABASE_URL": "postgresql+psycopg://sabziwala_api_role:x@localhost:6543/postgres",
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_JWKS_URL": "https://example.supabase.co/auth/v1/.well-known/jwks.json",
        "ADMIN_WEB_URL": "https://admin.sabziwala.vercel.app/",
        "CORS_ORIGINS": None,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


def test_production_cors_origins_and_regex() -> None:
    prod = _make_settings(
        APP_ENV="production",
        ADMIN_WEB_URL="https://sabzi-wala-admin.vercel.app/",
        CORS_ORIGINS=" https://sabzi-wala-admin.vercel.app , https://admin-preview.vercel.app/ , ",
    )
    assert build_cors_origins(prod) == [
        "https://sabzi-wala-admin.vercel.app",
        "https://admin-preview.vercel.app",
    ]
    assert build_cors_origin_regex(prod) is None

    dev = _make_settings(APP_ENV="development")
    regex = build_cors_origin_regex(dev)
    assert regex is not None
    assert "localhost" in regex


def test_dockerfile_and_start_script_for_hf_spaces() -> None:
    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "EXPOSE 7860" in dockerfile
    assert "USER user" in dockerfile
    assert "PORT=7860" in dockerfile
    assert 'CMD ["/app/start.sh"]' in dockerfile

    raw_start = (REPO_ROOT / "backend" / "start.sh").read_bytes()
    assert b"\r\n" not in raw_start, "backend/start.sh must use LF line endings for Linux containers"
    start_text = raw_start.decode("utf-8")
    assert "python -m app.worker" in start_text
    assert "--workers 1" in start_text
    assert 'PORT="${PORT:-7860}"' in start_text


def test_android_manifest_enforces_https_only() -> None:
    manifest = (
        REPO_ROOT / "mobile" / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    ).read_text(encoding="utf-8")
    assert "android.permission.INTERNET" in manifest
    assert 'usesCleartextTraffic="true"' not in manifest


@pytest.mark.asyncio
async def test_health_and_health_db_endpoints(db_rollback_session: AsyncSession) -> None:
    app = create_app()

    async def _override_get_db():
        yield db_rollback_session

    app.dependency_overrides[get_db] = _override_get_db
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok"}

        r_db = await client.get("/health/db")
        assert r_db.status_code == 200
        assert r_db.json() == {"status": "ok", "db_role": "sabziwala_api_role"}
