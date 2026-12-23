"""Integration tests for Milestone 1: Perceived Speed & Polish (GZip, Cache-Control, 60s TTL cache).

All tests are `-n 4`-safe:
- Fresh `uuid.uuid4()` for every user/city/slug
- Rollback-only `db_rollback_session` (singleton `platform_settings` is never permanently mutated)
- Mocked monotonic clock (zero real sleeps)
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import discovery as discovery_module
from app.api.v1.discovery import (
    _load_active_city_timezone,
    _load_pickup_radii,
    invalidate_city_timezone_cache,
    invalidate_pickup_radii_cache,
)
from app.core.db import get_db
from app.core.errors import AppError
from app.main import create_app
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


@pytest.fixture(autouse=True)
def _clear_discovery_caches() -> Any:
    """Ensure module-level discovery TTL caches are clean before and after every test."""
    invalidate_pickup_radii_cache()
    invalidate_city_timezone_cache()
    yield
    invalidate_pickup_radii_cache()
    invalidate_city_timezone_cache()


def _build_app(session: AsyncSession, keys: LocalES256Keys) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    return app


async def _seed_user_with_role(
    session: AsyncSession,
    *,
    role: str,
) -> tuple[uuid.UUID, str]:
    uid = uuid.uuid4()
    email = f"m1-{role}-{uid.hex[:10]}@example.com"
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, preferred_language)
            VALUES (:uid, :name, :email, 'en')
            """
        ),
        {"uid": uid, "name": f"M1 {role}", "email": email},
    )
    await session.execute(
        text(
            """
            INSERT INTO public.user_roles (user_id, role)
            VALUES (:uid, :role)
            """
        ),
        {"uid": uid, "role": role},
    )
    return uid, email


async def _get_active_city_id(session: AsyncSession) -> uuid.UUID:
    row = (
        await session.execute(
            text(
                """
                SELECT c.id
                FROM public.cities c
                WHERE c.is_active = TRUE
                ORDER BY c.name_en ASC, c.id ASC
                LIMIT 1
                """
            )
        )
    ).scalar_one()
    return row


@pytest.mark.asyncio
async def test_gzip_middleware_compresses_large_json_responses(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Responses >= 500 bytes are gzip-compressed when client sends Accept-Encoding: gzip."""
    city_id = await _get_active_city_id(db_rollback_session)
    app = _build_app(db_rollback_session, local_es256_keys)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            f"/api/v1/cities/{city_id}/areas",
            headers={"Accept-Encoding": "gzip"},
        )

    assert resp.status_code == 200
    assert len(resp.text.encode("utf-8")) >= 500
    assert resp.headers.get("content-encoding") == "gzip"
    payload = resp.json()
    assert payload["city_id"] == str(city_id)
    assert len(payload["items"]) >= 1


@pytest.mark.asyncio
async def test_geography_endpoints_return_cache_control_headers_and_404_uncached(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """GET /cities and /cities/{id}/areas return Cache-Control: public, max-age=300; 404 does not."""
    city_id = await _get_active_city_id(db_rollback_session)
    unknown_city_id = uuid.uuid4()
    app = _build_app(db_rollback_session, local_es256_keys)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        cities_resp = await client.get("/api/v1/cities")
        areas_resp = await client.get(f"/api/v1/cities/{city_id}/areas")
        missing_resp = await client.get(f"/api/v1/cities/{unknown_city_id}/areas")

    assert cities_resp.status_code == 200
    assert cities_resp.headers.get("cache-control") == "public, max-age=300"

    assert areas_resp.status_code == 200
    assert areas_resp.headers.get("cache-control") == "public, max-age=300"

    assert missing_resp.status_code == 404
    assert missing_resp.headers.get("cache-control") != "public, max-age=300"


@pytest.mark.asyncio
async def test_discovery_ttl_cache_hits_and_expires_with_mocked_clock(
    db_rollback_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """60s TTL cache avoids repeat DB queries within 60s and refreshes after 60s; 404 is never cached."""
    city_id = await _get_active_city_id(db_rollback_session)
    unknown_city_id = uuid.uuid4()

    now = [1000.0]
    monkeypatch.setattr(discovery_module, "_monotonic", lambda: now[0])

    query_count = 0
    original_execute = db_rollback_session.execute

    async def _counting_execute(*args: Any, **kwargs: Any) -> Any:
        nonlocal query_count
        query_count += 1
        return await original_execute(*args, **kwargs)

    monkeypatch.setattr(db_rollback_session, "execute", _counting_execute)

    # 1. Pickup radii cache hit & expiry
    radii_1 = await _load_pickup_radii(db_rollback_session)
    assert query_count == 1
    now[0] += 30.0
    radii_2 = await _load_pickup_radii(db_rollback_session)
    assert radii_2 == radii_1
    assert query_count == 1  # served from cache

    now[0] += 30.1  # past 60s TTL
    radii_3 = await _load_pickup_radii(db_rollback_session)
    assert radii_3 == radii_1
    assert query_count == 2  # refreshed from DB

    # 2. City timezone cache hit & expiry
    tz_1 = await _load_active_city_timezone(db_rollback_session, city_id)
    assert query_count == 3
    now[0] += 25.0
    tz_2 = await _load_active_city_timezone(db_rollback_session, city_id)
    assert tz_2 == tz_1
    assert query_count == 3  # served from cache

    now[0] += 36.0  # past 60s TTL
    tz_3 = await _load_active_city_timezone(db_rollback_session, city_id)
    assert tz_3 == tz_1
    assert query_count == 4  # refreshed from DB

    # 3. Unknown city 404 is never cached
    with pytest.raises(AppError) as exc1:
        await _load_active_city_timezone(db_rollback_session, unknown_city_id)
    assert exc1.value.status_code == 404
    assert query_count == 5

    with pytest.raises(AppError) as exc2:
        await _load_active_city_timezone(db_rollback_session, unknown_city_id)
    assert exc2.value.status_code == 404
    assert query_count == 6


@pytest.mark.asyncio
async def test_admin_mutations_invalidate_caches_and_non_admin_denied(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Admin PATCH platform-settings & PATCH cities invalidate caches immediately; non-admin gets 403."""
    now = [2000.0]
    monkeypatch.setattr(discovery_module, "_monotonic", lambda: now[0])

    super_admin_id, super_admin_email = await _seed_user_with_role(
        db_rollback_session,
        role="super_admin",
    )
    customer_id, customer_email = await _seed_user_with_role(
        db_rollback_session,
        role="customer",
    )
    super_admin_token = local_es256_keys.mint_token(
        sub=str(super_admin_id),
        email=super_admin_email,
    )
    customer_token = local_es256_keys.mint_token(
        sub=str(customer_id),
        email=customer_email,
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Warm pickup radii cache
        orig_default_km, orig_cap_km = await _load_pickup_radii(db_rollback_session)
        new_default_km = 12.5 if orig_default_km != 12.5 else 11.5

        # Non-admin denied (403)
        denied_settings = await client.patch(
            "/api/v1/admin/platform-settings",
            headers={"Authorization": f"Bearer {customer_token}"},
            json={"pickup_default_radius_km": new_default_km},
        )
        assert denied_settings.status_code == 403

        # Super-admin updates platform_settings (inside rolled-back session)
        ok_settings = await client.patch(
            "/api/v1/admin/platform-settings",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={"pickup_default_radius_km": new_default_km},
        )
        assert ok_settings.status_code == 200

        # Without advancing clock, cache must have been invalidated and reflect new value
        refreshed_default_km, refreshed_cap_km = await _load_pickup_radii(db_rollback_session)
        assert refreshed_default_km == new_default_km
        assert refreshed_cap_km == orig_cap_km

        # Create a fresh city via super_admin, warm its timezone cache, then PATCH it
        slug = f"m1-city-{uuid.uuid4().hex[:8]}"
        created_city_resp = await client.post(
            "/api/v1/admin/cities",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={
                "slug": slug,
                "name_en": f"M1 City {slug}",
                "name_ur": "شہر",
                "timezone": "Asia/Karachi",
                "center_lat": 31.45,
                "center_lng": 73.13,
                "is_active": True,
            },
        )
        assert created_city_resp.status_code == 201
        created_city_id = uuid.UUID(created_city_resp.json()["id"])

        tz_before = await _load_active_city_timezone(db_rollback_session, created_city_id)
        assert tz_before == "Asia/Karachi"

        # Non-admin denied (403)
        denied_city = await client.patch(
            f"/api/v1/admin/cities/{created_city_id}",
            headers={"Authorization": f"Bearer {customer_token}"},
            json={"timezone": "UTC"},
        )
        assert denied_city.status_code == 403

        # Super-admin updates city timezone
        patched_city = await client.patch(
            f"/api/v1/admin/cities/{created_city_id}",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={"timezone": "UTC"},
        )
        assert patched_city.status_code == 200

        # Without advancing clock, cache must have been invalidated and return UTC
        tz_after = await _load_active_city_timezone(db_rollback_session, created_city_id)
        assert tz_after == "UTC"
