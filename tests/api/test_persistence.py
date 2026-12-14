"""Persistence & single-transaction tests using the REAL get_db (not overridden).

Proves via an independent second PostgreSQL connection (as sabziwala_api_role) that:
1. First-login GET /api/v1/auth/me?session_login=true commits profile, role, and login event.
2. PATCH /api/v1/account/profile commits updates.
3. Errors roll back uncommitted writes in the request transaction.
4. POST /api/v1/account/deletion-request commits Tx 1 BEFORE external cleanup runs.

Uses one fixed test-user UUID and cleans up via MIGRATION_DATABASE_URL before & after.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.account import get_external_cleanup_runner
from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.core.errors import AppError
from app.main import create_app
from app.services.anonymization import AnonymizationTxResult
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

# Single fixed UUID reserved for real-commit persistence tests.
PERSISTENCE_TEST_USER_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")


def _load_migration_dsn() -> str:
    dsn = os.environ.get("MIGRATION_DATABASE_URL", "").strip()
    if not dsn and ENV_PATH.exists():
        for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "MIGRATION_DATABASE_URL":
                dsn = value.strip().strip('"').strip("'")
                break
    if not dsn:
        pytest.fail("MIGRATION_DATABASE_URL is required for test_persistence.py cleanup.")
    return dsn


def _purge_persistence_test_user(user_id: uuid.UUID) -> None:
    """Remove rows for the fixed persistence test user via owner connection."""
    dsn = _load_migration_dsn()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DELETE FROM public.user_security_events WHERE user_id = %s", (user_id,))
        conn.execute("DELETE FROM public.user_device_tokens WHERE user_id = %s", (user_id,))
        conn.execute("DELETE FROM public.user_addresses WHERE user_id = %s", (user_id,))
        conn.execute("DELETE FROM public.user_roles WHERE user_id = %s", (user_id,))
        conn.execute("DELETE FROM public.user_profiles WHERE id = %s", (user_id,))


async def test_real_get_db_commits_auth_me_profile_rolls_back_errors_and_commits_deletion_before_cleanup(
    local_es256_keys: LocalES256Keys,
) -> None:
    """End-to-end persistence proof with real get_db and a second DB connection."""
    settings = get_settings()
    uid = PERSISTENCE_TEST_USER_ID
    email = "persistence-m1@test.local"
    token = local_es256_keys.mint_token(sub=str(uid), email=email)

    _purge_persistence_test_user(uid)

    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)

    app = create_app()
    app.state.engine = app_engine
    app.state.session_factory = create_session_factory(app_engine)
    app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)

    # Guard: NEVER override get_db in this test.
    assert get_db not in app.dependency_overrides

    # Register a test-only route on this app instance to verify rollback on error.
    @app.post("/_test/rollback-check")
    async def _rollback_check(session: AsyncSession = Depends(get_db)) -> dict[str, str]:
        await session.execute(
            text("UPDATE public.user_profiles SET full_name = 'SHOULD_ROLLBACK' WHERE id = :uid"),
            {"uid": uid},
        )
        raise AppError(400, "BAD_REQUEST", "Intentional failure to verify rollback.")

    # Spy external cleanup runner: inspects DB on a SECOND connection BEFORE returning.
    cleanup_observations: dict[str, Any] = {}

    async def _spy_cleanup(result: AnonymizationTxResult, _settings: Settings) -> str:
        async with verify_engine.connect() as conn:
            prof = (
                await conn.execute(
                    text(
                        """
                        SELECT full_name, email, contact_phone, anonymized_at
                        FROM public.user_profiles
                        WHERE id = :uid
                        """
                    ),
                    {"uid": result.user_id},
                )
            ).mappings().first()
            active_roles = (
                await conn.execute(
                    text(
                        """
                        SELECT COUNT(*)
                        FROM public.user_roles
                        WHERE user_id = :uid AND revoked_at IS NULL
                        """
                    ),
                    {"uid": result.user_id},
                )
            ).scalar_one()
        cleanup_observations["called"] = True
        cleanup_observations["profile"] = dict(prof) if prof is not None else None
        cleanup_observations["active_roles"] = int(active_roles)
        return "PENDING_ASYNC_RETRY"

    app.dependency_overrides[get_external_cleanup_runner] = lambda: _spy_cleanup

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            # 1. First-login GET /api/v1/auth/me?session_login=true must commit profile, role, and login event.
            r_me = await client.get(
                "/api/v1/auth/me?session_login=true",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_me.status_code == 200
            assert r_me.json()["user_id"] == str(uid)
            assert r_me.json()["roles"] == ["customer"]

            async with verify_engine.connect() as conn:
                prof_row = (
                    await conn.execute(
                        text("SELECT id, email, preferred_language FROM public.user_profiles WHERE id = :uid"),
                        {"uid": uid},
                    )
                ).mappings().first()
                assert prof_row is not None
                assert prof_row["email"] == email

                role_rows = (
                    await conn.execute(
                        text("SELECT role FROM public.user_roles WHERE user_id = :uid AND revoked_at IS NULL"),
                        {"uid": uid},
                    )
                ).scalars().all()
                assert list(role_rows) == ["customer"]

                login_events = (
                    await conn.execute(
                        text(
                            """
                            SELECT COUNT(*)
                            FROM public.user_security_events
                            WHERE user_id = :uid AND event_type = 'LOGIN_SUCCESS'
                            """
                        ),
                        {"uid": uid},
                    )
                ).scalar_one()
                assert int(login_events) == 1

            # 2. PATCH /api/v1/account/profile must commit updates visible on a second connection.
            r_patch = await client.patch(
                "/api/v1/account/profile",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "full_name": "Persisted Customer",
                    "contact_phone": "+923001112233",
                    "preferred_language": "ur",
                },
            )
            assert r_patch.status_code == 200

            async with verify_engine.connect() as conn:
                updated_prof = (
                    await conn.execute(
                        text(
                            """
                            SELECT full_name, contact_phone, preferred_language
                            FROM public.user_profiles
                            WHERE id = :uid
                            """
                        ),
                        {"uid": uid},
                    )
                ).mappings().one()
                assert updated_prof["full_name"] == "Persisted Customer"
                assert updated_prof["contact_phone"] == "+923001112233"
                assert updated_prof["preferred_language"] == "ur"

            # 3. Error inside a request using real get_db must roll back uncommitted writes.
            r_err = await client.post("/_test/rollback-check")
            assert r_err.status_code == 400

            async with verify_engine.connect() as conn:
                after_err_name = (
                    await conn.execute(
                        text("SELECT full_name FROM public.user_profiles WHERE id = :uid"),
                        {"uid": uid},
                    )
                ).scalar_one()
                assert after_err_name == "Persisted Customer"

            # 4. POST /api/v1/account/deletion-request must commit Tx 1 BEFORE external cleanup runs.
            r_del = await client.post(
                "/api/v1/account/deletion-request",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_del.status_code == 200
            del_body = r_del.json()
            assert del_body["status"] == "ANONYMIZED"
            assert del_body["cleanup_status"] == "PENDING_ASYNC_RETRY"

            # Verify what the spy observed on the second connection WHILE cleanup was running.
            assert cleanup_observations.get("called") is True
            obs_prof = cleanup_observations["profile"]
            assert obs_prof is not None
            assert obs_prof["full_name"] == "Deleted User"
            assert obs_prof["email"] is None
            assert obs_prof["contact_phone"] is None
            assert obs_prof["anonymized_at"] is not None
            assert cleanup_observations["active_roles"] == 0
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_persistence_test_user(uid)
