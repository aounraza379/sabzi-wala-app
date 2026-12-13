"""Integration tests for GET /api/v1/auth/me, DB status checks, and RBAC dependencies."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    assert_owner,
    require_admin,
    require_roles,
    require_seller,
    require_super_admin,
)
from app.core.db import get_db
from app.main import create_app
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


def _build_test_app(session: AsyncSession, keys: LocalES256Keys) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db

    # Test-only routes to verify RBAC dependencies without polluting production router
    @app.get("/_test/customer-only")
    async def _customer_only(user: CurrentUser = Depends(require_roles("customer"))) -> dict:
        return {"user_id": str(user.id)}

    @app.get("/_test/seller-only")
    async def _seller_only(user: CurrentUser = Depends(require_seller)) -> dict:
        return {"seller_id": str(user.seller_id)}

    @app.get("/_test/admin-only")
    async def _admin_only(user: CurrentUser = Depends(require_admin)) -> dict:
        return {"roles": sorted(user.roles)}

    @app.get("/_test/super-admin-only")
    async def _super_admin_only(user: CurrentUser = Depends(require_super_admin)) -> dict:
        return {"roles": sorted(user.roles)}

    return app


async def test_first_login_creates_customer_only_and_second_login_is_idempotent(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_test_app(db_rollback_session, local_es256_keys)
    uid = uuid.uuid4()
    token = local_es256_keys.mint_token(
        sub=str(uid),
        email="FirstLogin@Example.com",
        extra_claims={"user_metadata": {"role": "super_admin"}, "app_metadata": {"role": "operational_admin"}},
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp1 = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp1.status_code == 200
        body1 = resp1.json()
        assert body1["user_id"] == str(uid)
        assert body1["email"] == "firstlogin@example.com"
        assert body1["roles"] == ["customer"]
        assert body1["seller_status"] == "NONE"
        assert body1["seller_id"] is None

        # Second call with session_login=true creates no duplicate profile/role, logs LOGIN_SUCCESS
        resp2 = await client.get(
            "/api/v1/auth/me?session_login=true",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp2.status_code == 200
        assert resp2.json()["roles"] == ["customer"]

    role_count = (
        await db_rollback_session.execute(
            text("SELECT COUNT(*) FROM public.user_roles WHERE user_id = :uid"),
            {"uid": uid},
        )
    ).scalar_one()
    assert role_count == 1

    event_count = (
        await db_rollback_session.execute(
            text(
                "SELECT COUNT(*) FROM public.user_security_events "
                "WHERE user_id = :uid AND event_type = 'LOGIN_SUCCESS'"
            ),
            {"uid": uid},
        )
    ).scalar_one()
    assert event_count == 1


async def test_status_checks_order_anonymized_banned_restricted(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_test_app(db_rollback_session, local_es256_keys)
    transport = httpx.ASGITransport(app=app)

    # 1. Anonymized takes precedence over banned
    uid_anon = uuid.uuid4()
    await db_rollback_session.execute(
        text(
            "INSERT INTO public.user_profiles (id, email, is_banned, anonymized_at) "
            "VALUES (:uid, :email, TRUE, NOW())"
        ),
        {"uid": uid_anon, "email": f"{uid_anon}@example.com"},
    )
    tok_anon = local_es256_keys.mint_token(sub=str(uid_anon))

    # 2. Banned
    uid_banned = uuid.uuid4()
    await db_rollback_session.execute(
        text("INSERT INTO public.user_profiles (id, email, is_banned) VALUES (:uid, :email, TRUE)"),
        {"uid": uid_banned, "email": f"{uid_banned}@example.com"},
    )
    tok_banned = local_es256_keys.mint_token(sub=str(uid_banned))

    # 3. Active restriction (future restriction_until)
    uid_restr = uuid.uuid4()
    future_ts = datetime.now(timezone.utc) + timedelta(hours=2)
    await db_rollback_session.execute(
        text(
            "INSERT INTO public.user_profiles (id, email, is_restricted, restriction_until) "
            "VALUES (:uid, :email, TRUE, :until_ts)"
        ),
        {"uid": uid_restr, "email": f"{uid_restr}@example.com", "until_ts": future_ts},
    )
    tok_restr = local_es256_keys.mint_token(sub=str(uid_restr))

    # 4. Expired restriction (past restriction_until) -> allowed
    uid_exp_restr = uuid.uuid4()
    past_ts = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_rollback_session.execute(
        text(
            "INSERT INTO public.user_profiles (id, email, is_restricted, restriction_until) "
            "VALUES (:uid, :email, TRUE, :until_ts)"
        ),
        {"uid": uid_exp_restr, "email": f"{uid_exp_restr}@example.com", "until_ts": past_ts},
    )
    await db_rollback_session.execute(
        text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, 'customer')"),
        {"uid": uid_exp_restr},
    )
    tok_exp_restr = local_es256_keys.mint_token(sub=str(uid_exp_restr))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_anon = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_anon}"})
        assert r_anon.status_code == 403
        assert r_anon.json()["error"]["code"] == "ACCOUNT_ANONYMIZED"

        r_banned = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_banned}"})
        assert r_banned.status_code == 403
        assert r_banned.json()["error"]["code"] == "ACCOUNT_BANNED"

        r_restr = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_restr}"})
        assert r_restr.status_code == 403
        assert r_restr.json()["error"]["code"] == "ACCOUNT_RESTRICTED"

        r_exp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_exp_restr}"})
        assert r_exp.status_code == 200


async def test_revoked_role_ignored_and_rbac_dependencies_enforced(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_test_app(db_rollback_session, local_es256_keys)
    uid = uuid.uuid4()
    await db_rollback_session.execute(
        text("INSERT INTO public.user_profiles (id, email) VALUES (:uid, :email)"),
        {"uid": uid, "email": f"{uid}@example.com"},
    )
    await db_rollback_session.execute(
        text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, 'customer')"),
        {"uid": uid},
    )
    # Revoked operational_admin role must NOT grant access
    await db_rollback_session.execute(
        text(
            "INSERT INTO public.user_roles (user_id, role, revoked_at) "
            "VALUES (:uid, 'operational_admin', NOW())"
        ),
        {"uid": uid},
    )
    # Active seller role WITHOUT seller_profiles row -> require_seller must fail 403
    await db_rollback_session.execute(
        text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, 'seller')"),
        {"uid": uid},
    )

    token = local_es256_keys.mint_token(sub=str(uid))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["roles"] == ["customer", "seller"]
        assert "operational_admin" not in me.json()["roles"]

        assert (await client.get("/_test/customer-only", headers={"Authorization": f"Bearer {token}"})).status_code == 200

        r_seller = await client.get("/_test/seller-only", headers={"Authorization": f"Bearer {token}"})
        assert r_seller.status_code == 403
        assert r_seller.json()["error"]["code"] == "FORBIDDEN_ROLE"

        r_admin = await client.get("/_test/admin-only", headers={"Authorization": f"Bearer {token}"})
        assert r_admin.status_code == 403
        assert r_admin.json()["error"]["code"] == "FORBIDDEN_ROLE"

        r_super = await client.get("/_test/super-admin-only", headers={"Authorization": f"Bearer {token}"})
        assert r_super.status_code == 403
        assert r_super.json()["error"]["code"] == "FORBIDDEN_ROLE"


def test_assert_owner_helper() -> None:
    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    assert_owner(owner_id, owner_id)
    with pytest.raises(Exception) as exc_info:
        assert_owner(owner_id, other_id)
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "RESOURCE_OWNERSHIP_DENIED"
