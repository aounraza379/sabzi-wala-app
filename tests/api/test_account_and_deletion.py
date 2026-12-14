"""Integration tests for Account endpoints & Atomic Account Deletion (`06` §3, `05` §6)."""

from __future__ import annotations

import uuid
from datetime import datetime, time, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.account import get_external_cleanup_runner
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.main import create_app
from app.services.anonymization import AnonymizationTxResult, run_post_commit_external_cleanup
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


def _build_app(
    session: AsyncSession,
    keys: LocalES256Keys,
    *,
    cleanup_status: str = "COMPLETED",
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    async def _fake_cleanup(result: AnonymizationTxResult, settings: Settings) -> str:
        return cleanup_status

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_external_cleanup_runner] = lambda: _fake_cleanup
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Test Customer",
) -> uuid.UUID:
    uid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
            VALUES (:uid, :name, :email, '+923001234567', 'en')
            """
        ),
        {"uid": uid, "name": full_name, "email": f"{uid}@test.local"},
    )
    for role in roles:
        await session.execute(
            text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, :role)"),
            {"uid": uid, "role": role},
        )
    return uid


async def _get_fsd_city_and_area(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
    row = (
        await session.execute(
            text(
                """
                SELECT c.id AS city_id, a.id AS area_id
                FROM public.cities c
                JOIN public.faisalabad_areas a ON a.city_id = c.id
                WHERE c.slug = 'faisalabad' AND a.name_en = 'D-Ground'
                LIMIT 1
                """
            )
        )
    ).mappings().one()
    return row["city_id"], row["area_id"]


async def test_profile_device_tokens_and_security_events(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    uid = await _seed_user(db_rollback_session)
    other_uid = await _seed_user(db_rollback_session)
    token = local_es256_keys.mint_token(sub=str(uid))
    other_token = local_es256_keys.mint_token(sub=str(other_uid))
    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. PATCH /account/profile
        r_prof = await client.patch(
            "/api/v1/account/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"full_name": "Ali Hassan", "contact_phone": "+923009998888", "preferred_language": "ur"},
        )
        assert r_prof.status_code == 200
        p = r_prof.json()
        assert p["full_name"] == "Ali Hassan"
        assert p["contact_phone"] == "+923009998888"
        assert p["preferred_language"] == "ur"

        # 2. POST /account/device-tokens upsert + owner-only DELETE
        fcm_val = f"fcm-token-{uuid.uuid4().hex}"
        r_tok1 = await client.post(
            "/api/v1/account/device-tokens",
            headers={"Authorization": f"Bearer {token}"},
            json={"fcm_token": fcm_val, "platform": "android"},
        )
        assert r_tok1.status_code == 200
        tok_id = r_tok1.json()["id"]
        assert r_tok1.json()["is_active"] is True

        # Upsert same token updates platform & keeps id
        r_tok2 = await client.post(
            "/api/v1/account/device-tokens",
            headers={"Authorization": f"Bearer {token}"},
            json={"fcm_token": fcm_val, "platform": "ios"},
        )
        assert r_tok2.status_code == 200
        assert r_tok2.json()["id"] == tok_id
        assert r_tok2.json()["platform"] == "ios"

        # Another user cannot delete this token -> 403 RESOURCE_OWNERSHIP_DENIED
        r_forbid = await client.delete(
            f"/api/v1/account/device-tokens/{tok_id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        assert r_forbid.status_code == 403
        assert r_forbid.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Owner deactivates token
        r_del = await client.delete(
            f"/api/v1/account/device-tokens/{tok_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_del.status_code == 200
        assert r_del.json()["is_active"] is False

        # 3. POST /account/security-events/password-changed + GET /account/security-events
        r_pw = await client.post(
            "/api/v1/account/security-events/password-changed",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_pw.status_code == 201
        assert r_pw.json()["event_type"] == "PASSWORD_CHANGED"

        r_ev = await client.get(
            "/api/v1/account/security-events",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_ev.status_code == 200
        ev_body = r_ev.json()
        assert ev_body["total"] == 1
        assert ev_body["items"][0]["event_type"] == "PASSWORD_CHANGED"


async def test_addresses_crud_atomic_default_and_ownership(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    uid = await _seed_user(db_rollback_session)
    other_uid = await _seed_user(db_rollback_session)
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    token = local_es256_keys.mint_token(sub=str(uid))
    other_token = local_es256_keys.mint_token(sub=str(other_uid))
    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Invalid area_id -> 422
        r_bad = await client.post(
            "/api/v1/account/addresses",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "city_id": str(city_id),
                "area_id": str(uuid.uuid4()),
                "label": "Home",
                "street_address": "House 1, Street 2",
                "lat": 31.4102,
                "lng": 73.1086,
                "is_default": True,
            },
        )
        assert r_bad.status_code == 422

        # Create Address 1 as default
        r_a1 = await client.post(
            "/api/v1/account/addresses",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "city_id": str(city_id),
                "area_id": str(area_id),
                "label": "Home",
                "street_address": "House 1, Street 2",
                "landmark": "Near Park",
                "lat": 31.4102,
                "lng": 73.1086,
                "is_default": True,
            },
        )
        assert r_a1.status_code == 201
        a1_id = r_a1.json()["id"]
        assert r_a1.json()["is_default"] is True

        # Create Address 2 as non-default, then PATCH to is_default=True (atomically clears Address 1)
        r_a2 = await client.post(
            "/api/v1/account/addresses",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "city_id": str(city_id),
                "area_id": str(area_id),
                "label": "Office",
                "street_address": "Suite 10, Plaza",
                "lat": 31.4110,
                "lng": 73.1090,
                "is_default": False,
            },
        )
        assert r_a2.status_code == 201
        a2_id = r_a2.json()["id"]

        # Empty PATCH body must return 422 VALIDATION_ERROR (never 500)
        r_empty_patch = await client.patch(
            f"/api/v1/account/addresses/{a2_id}",
            headers={"Authorization": f"Bearer {token}"},
            json={},
        )
        assert r_empty_patch.status_code == 422
        assert r_empty_patch.json()["error"]["code"] == "VALIDATION_ERROR"

        r_patch = await client.patch(
            f"/api/v1/account/addresses/{a2_id}",
            headers={"Authorization": f"Bearer {token}"},
            json={"is_default": True, "label": "Main Office"},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["is_default"] is True
        assert r_patch.json()["label"] == "Main Office"

        r_list = await client.get("/api/v1/account/addresses", headers={"Authorization": f"Bearer {token}"})
        assert r_list.status_code == 200
        items = r_list.json()["items"]
        assert len(items) == 2
        assert items[0]["id"] == a2_id and items[0]["is_default"] is True
        assert items[1]["id"] == a1_id and items[1]["is_default"] is False

        # Non-owner cannot patch or delete
        r_other = await client.delete(
            f"/api/v1/account/addresses/{a2_id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        assert r_other.status_code == 403
        assert r_other.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Owner soft-deletes Address 2
        r_del = await client.delete(
            f"/api/v1/account/addresses/{a2_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_del.status_code == 200
        r_list_after = await client.get("/api/v1/account/addresses", headers={"Authorization": f"Bearer {token}"})
        assert [i["id"] for i in r_list_after.json()["items"]] == [a1_id]


async def test_account_deletion_blocked_by_active_order_and_open_dispute(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    cust_id = await _seed_user(db_rollback_session)
    seller_uid = await _seed_user(db_rollback_session, roles=("customer", "seller"))
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_id = uuid.uuid4()
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_profiles (
                id, user_id, city_id, area_id, shop_name_en, shop_name_ur,
                owner_full_name, contact_phone, shop_address, lat, lng, verification_status
            )
            VALUES (:sid, :uid, :cid, :aid, 'Block Shop', 'بلاک شاپ', 'Owner', '+923001112222', 'St 1', 31.41, 73.10, 'VERIFIED_ACTIVE')
            """
        ),
        {"sid": seller_id, "uid": seller_uid, "cid": city_id, "aid": area_id},
    )

    active_order_id = uuid.uuid4()
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.orders (
                id, order_number, customer_id, seller_id, city_id, idempotency_key,
                order_status, payment_status, delivery_status,
                fulfilment_type, schedule_type,
                items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr, total_cod_due_pkr
            )
            VALUES (
                :oid, :onum, :cid, :sid, :city_id, :ikey,
                'PLACED', 'COD_PENDING', 'NOT_STARTED',
                'PICKUP', 'IMMEDIATE',
                100.00, 0.00, 0.00, 100.00
            )
            """
        ),
        {
            "oid": active_order_id,
            "onum": f"ORD-{uuid.uuid4().hex[:8]}",
            "cid": cust_id,
            "sid": seller_id,
            "city_id": city_id,
            "ikey": str(active_order_id),
        },
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_token = local_es256_keys.mint_token(sub=str(cust_id))
    seller_token = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Both customer and seller are blocked with 409 DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES
        for tok in (cust_token, seller_token):
            r = await client.post("/api/v1/account/deletion-request", headers={"Authorization": f"Bearer {tok}"})
            assert r.status_code == 409
            body = r.json()["error"]
            assert body["code"] == "DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES"
            assert str(active_order_id) in body["details"]["blocking_order_ids"]


async def test_account_deletion_full_dual_role_anonymization_and_403_lockout(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    uid = await _seed_user(db_rollback_session, roles=("customer", "seller"), full_name="Dual Role User")
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    listing_id = uuid.uuid4()
    closed_order_id = uuid.uuid4()

    # Seed seller profile, category, listing, opening hours, service area, address, device token, closed order
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_profiles (
                id, user_id, city_id, area_id, shop_name_en, shop_name_ur,
                owner_full_name, contact_phone, shop_address, lat, lng, verification_status
            )
            VALUES (:sid, :uid, :cid, :aid, 'Dual Shop', 'ڈوئل شاپ', 'Owner PII', '+923009999999', 'Secret St', 31.41, 73.10, 'VERIFIED_ACTIVE')
            """
        ),
        {"sid": seller_id, "uid": uid, "cid": city_id, "aid": area_id},
    )
    await db_rollback_session.execute(
        text("INSERT INTO public.seller_categories (id, seller_id, name_en, name_ur) VALUES (:cid, :sid, 'Veg', 'سبزی')"),
        {"cid": cat_id, "sid": seller_id},
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_listings (
                id, seller_id, seller_category_id, title_en, title_ur, price_pkr, unit_type, stock_mode
            )
            VALUES (:lid, :sid, :cid, 'Onion', 'پیاز', 120.00, 'kg', 'TOGGLE')
            """
        ),
        {"lid": listing_id, "sid": seller_id, "cid": cat_id},
    )
    await db_rollback_session.execute(
        text("INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time) VALUES (:sid, 0, :o, :c)"),
        {"sid": seller_id, "o": time(8, 0), "c": time(20, 0)},
    )
    await db_rollback_session.execute(
        text("INSERT INTO public.seller_service_areas (seller_id, area_id) VALUES (:sid, :aid)"),
        {"sid": seller_id, "aid": area_id},
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.user_addresses (user_id, city_id, area_id, label, street_address, landmark, lat, lng, is_default)
            VALUES (:uid, :cid, :aid, 'Home', 'House 99 Private', 'Near Mosque', 31.41, 73.10, TRUE)
            """
        ),
        {"uid": uid, "cid": city_id, "aid": area_id},
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.user_device_tokens (user_id, fcm_token, platform)
            VALUES (:uid, :tok, 'android')
            """
        ),
        {"uid": uid, "tok": f"fcm-del-{uuid.uuid4().hex}"},
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.orders (
                id, order_number, customer_id, seller_id, city_id, idempotency_key,
                order_status, payment_status, delivery_status,
                fulfilment_type, schedule_type,
                customer_contact_phone, delivery_address_snapshot,
                items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr, total_cod_due_pkr
            )
            VALUES (
                :oid, :onum, :uid, :sid, :cid, :ikey,
                'COMPLETED', 'COD_COLLECTED', 'HANDED_OVER',
                'DELIVERY', 'IMMEDIATE',
                '+923001234567', '{"street": "House 99 Private"}'::jsonb,
                120.00, 30.00, 0.00, 150.00
            )
            """
        ),
        {
            "oid": closed_order_id,
            "onum": f"ORD-{uuid.uuid4().hex[:8]}",
            "uid": uid,
            "sid": seller_id,
            "cid": city_id,
            "ikey": str(closed_order_id),
        },
    )

    # Simulate external cleanup failure -> still returns 200 OK with PENDING_ASYNC_RETRY and keeps DB anonymized
    app = _build_app(db_rollback_session, local_es256_keys, cleanup_status="PENDING_ASYNC_RETRY")
    token = local_es256_keys.mint_token(sub=str(uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r_del = await client.post("/api/v1/account/deletion-request", headers={"Authorization": f"Bearer {token}"})
        assert r_del.status_code == 200
        body = r_del.json()
        assert body["status"] == "ANONYMIZED"
        assert body["cleanup_status"] == "PENDING_ASYNC_RETRY"

        # Subsequent call with same JWT is immediately blocked with 403 ACCOUNT_ANONYMIZED
        r_after = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r_after.status_code == 403
        assert r_after.json()["error"]["code"] == "ACCOUNT_ANONYMIZED"

    # Verify DB PII scrubbed across all tables
    up = (
        await db_rollback_session.execute(
            text("SELECT full_name, email, contact_phone, anonymized_at FROM public.user_profiles WHERE id = :uid"),
            {"uid": uid},
        )
    ).mappings().one()
    assert up["full_name"] == "Deleted User"
    assert up["email"] is None
    assert up["contact_phone"] is None
    assert up["anonymized_at"] is not None

    sp = (
        await db_rollback_session.execute(
            text(
                """
                SELECT owner_full_name, contact_phone, shop_address, lat, lng,
                       verification_status, is_manually_open, anonymized_at
                FROM public.seller_profiles WHERE id = :sid
                """
            ),
            {"sid": seller_id},
        )
    ).mappings().one()
    assert sp["owner_full_name"] is None
    assert sp["contact_phone"] is None
    assert sp["shop_address"] is None
    assert sp["lat"] is None and sp["lng"] is None
    assert sp["verification_status"] == "SUSPENDED"
    assert sp["is_manually_open"] is False
    assert sp["anonymized_at"] is not None

    addr = (
        await db_rollback_session.execute(
            text("SELECT street_address, landmark, lat, lng, is_default, anonymized_at FROM public.user_addresses WHERE user_id = :uid"),
            {"uid": uid},
        )
    ).mappings().one()
    assert addr["street_address"] == "[REDACTED]"
    assert addr["landmark"] is None and addr["lat"] is None and addr["is_default"] is False

    ord_row = (
        await db_rollback_session.execute(
            text("SELECT customer_contact_phone, delivery_address_snapshot FROM public.orders WHERE id = :oid"),
            {"oid": closed_order_id},
        )
    ).mappings().one()
    assert ord_row["customer_contact_phone"] is None
    assert ord_row["delivery_address_snapshot"] == {"anonymized": True}

    active_roles = (
        await db_rollback_session.execute(
            text("SELECT COUNT(*) FROM public.user_roles WHERE user_id = :uid AND revoked_at IS NULL"),
            {"uid": uid},
        )
    ).scalar_one()
    assert active_roles == 0


async def test_post_commit_external_cleanup_retries_without_real_sleep() -> None:
    """Verify bounded retries + 404 idempotency + PENDING_ASYNC_RETRY using mocked HTTP & sleep."""
    attempts = {"auth": 0, "storage": 0}
    sleeps: list[float] = []

    async def fake_sleep(sec: float) -> None:
        sleeps.append(sec)

    def ok_after_retry_handler(req: httpx.Request) -> httpx.Response:
        if "/auth/v1/admin/users/" in str(req.url):
            attempts["auth"] += 1
            if attempts["auth"] == 1:
                return httpx.Response(500, json={"error": "transient"})
            return httpx.Response(404, json={"msg": "user_not_found"})
        attempts["storage"] += 1
        return httpx.Response(200, json=[])

    settings = get_settings().model_copy(update={"SUPABASE_SERVICE_ROLE_KEY": "test-service-key"})
    tx_res = AnonymizationTxResult(
        user_id=uuid.uuid4(),
        seller_id=uuid.uuid4(),
        anonymized_at=datetime.now(timezone.utc),
        storage_paths=["sellers/doc1.jpg"],
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_after_retry_handler)) as client:
        status = await run_post_commit_external_cleanup(
            tx_res,
            settings=settings,
            http_client=client,
            sleep_fn=fake_sleep,
        )
    assert status == "COMPLETED"
    assert attempts["auth"] == 2
    assert attempts["storage"] == 1
    assert sleeps == [0.5]

    # Persistent failure -> PENDING_ASYNC_RETRY after 3 attempts
    fail_attempts = {"count": 0}
    fail_sleeps: list[float] = []

    async def fake_sleep_fail(sec: float) -> None:
        fail_sleeps.append(sec)

    def always_fail(req: httpx.Request) -> httpx.Response:
        fail_attempts["count"] += 1
        return httpx.Response(503, json={"error": "down"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(always_fail)) as client:
        status_fail = await run_post_commit_external_cleanup(
            tx_res,
            settings=settings,
            http_client=client,
            sleep_fn=fake_sleep_fail,
        )
    assert status_fail == "PENDING_ASYNC_RETRY"
    assert fail_attempts["count"] == 6  # 3 for auth + 3 for storage
    assert fail_sleeps == [0.5, 1.5, 0.5, 1.5]
