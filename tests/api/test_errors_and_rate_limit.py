"""Tests for error envelope, /health endpoints, and slowapi rate limiting."""

from __future__ import annotations

import uuid

import httpx
from fastapi import Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import create_db_engine, create_session_factory, get_db
from app.main import create_app
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


async def test_health_and_health_db_endpoints() -> None:
    app = create_app()
    from app.core.config import get_settings

    engine = create_db_engine(get_settings())
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_health = await client.get("/health")
            assert r_health.status_code == 200
            assert r_health.json() == {"status": "ok"}
            assert r_health.headers["X-Request-ID"].startswith("req_")

            r_db = await client.get("/health/db")
            assert r_db.status_code == 200
            assert r_db.json() == {"status": "ok", "db_role": "sabziwala_api_role"}
    finally:
        await engine.dispose()


async def test_error_envelope_401_422_500_with_request_id(local_es256_keys: LocalES256Keys) -> None:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)

    @app.get("/_test/validation")
    async def _validation(limit: int = Query(..., ge=1)) -> dict:
        return {"limit": limit}

    @app.get("/_test/boom")
    async def _boom() -> dict:
        raise RuntimeError("secret internal stack details")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 401 UNAUTHENTICATED
        r_401 = await client.get("/api/v1/auth/me")
        assert r_401.status_code == 401
        err_401 = r_401.json()["error"]
        assert err_401["code"] == "UNAUTHENTICATED"
        assert err_401["request_id"].startswith("req_")
        assert r_401.headers["X-Request-ID"] == err_401["request_id"]

        # 422 VALIDATION_ERROR
        r_422 = await client.get("/_test/validation?limit=0")
        assert r_422.status_code == 422
        err_422 = r_422.json()["error"]
        assert err_422["code"] == "VALIDATION_ERROR"
        assert err_422["request_id"].startswith("req_")

        # 500 INTERNAL_ERROR (no stack trace leaked)
        r_500 = await client.get("/_test/boom")
        assert r_500.status_code == 500
        err_500 = r_500.json()["error"]
        assert err_500["code"] == "INTERNAL_ERROR"
        assert err_500["request_id"].startswith("req_")
        assert "secret internal stack details" not in r_500.text


async def test_rate_limit_auth_me_21st_call_returns_429(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)

    async def _override_get_db():
        yield db_rollback_session

    app.dependency_overrides[get_db] = _override_get_db

    uid = uuid.uuid4()
    token = local_es256_keys.mint_token(sub=str(uid))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        for i in range(20):
            resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert resp.status_code == 200, f"Call {i + 1} failed unexpectedly"

        r_21 = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r_21.status_code == 429
        assert "Retry-After" in r_21.headers
        err_429 = r_21.json()["error"]
        assert err_429["code"] == "RATE_LIMIT_EXCEEDED"
        assert err_429["request_id"].startswith("req_")
