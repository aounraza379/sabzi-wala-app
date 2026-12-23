"""Milestone 2 tests: Smart COD Trust & Strike System.

All tests are `-n 4`-safe (fresh UUIDs per test, rollback-only DB sessions,
zero committed `platform_settings` mutations, zero real-time sleeps).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin_governance import get_utc_now as get_admin_gov_utc_now
from app.api.v1.admin_ops import get_download_url_signer, get_utc_now as get_admin_ops_utc_now
from app.api.v1.auth import get_utc_now as get_auth_utc_now
from app.api.v1.orders import get_utc_now as get_orders_utc_now
from app.api.v1.seller_orders import get_utc_now as get_seller_orders_utc_now
from app.core.db import get_db
from app.main import create_app
from app.services.cod_trust import (
    CodTrustSettings,
    evaluate_cod_trust_tier,
)
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

# Wednesday 2026-12-09 07:00:00Z = 12:00:00 PKT (Asia/Karachi, weekday=2)
FIXED_NOW = datetime(2026, 12, 9, 7, 0, 0, tzinfo=timezone.utc)


def _build_app(
    session: AsyncSession,
    keys: LocalES256Keys,
    *,
    fixed_now: datetime = FIXED_NOW,
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    async def _mock_signer(bucket: str, path: str) -> str:
        return f"https://signed.example.local/{bucket}/{path}?token=test"

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_auth_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_orders_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_seller_orders_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_admin_ops_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_admin_gov_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_download_url_signer] = lambda: _mock_signer
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Test User",
    contact_phone: str = "+923001234567",
    is_restricted: bool = False,
    restriction_until: datetime | None = None,
) -> uuid.UUID:
    uid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (
                id, full_name, email, contact_phone, preferred_language,
                is_banned, is_restricted, restriction_until
            )
            VALUES (
                :uid, :full_name, :email, :phone, 'en',
                FALSE, :is_restricted, :restriction_until
            )
            """
        ),
        {
            "uid": uid,
            "full_name": full_name,
            "email": f"{uid}@test.local",
            "phone": contact_phone,
            "is_restricted": is_restricted,
            "restriction_until": restriction_until,
        },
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
                WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
                ORDER BY a.name_en ASC
                LIMIT 1
                """
            )
        )
    ).mappings().one()
    return row["city_id"], row["area_id"]


async def _seed_seller_and_listing(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    price_pkr: Decimal = Decimal("500.00"),
    delivery_fee_pkr: Decimal = Decimal("50.00"),
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Return `(seller_user_id, seller_id, listing_id)`."""
    seller_uid = await _seed_user(session, roles=("customer", "seller"), full_name="Shop Owner")
    seller_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_profiles (
                    user_id, city_id, area_id,
                    shop_name_en, shop_name_ur,
                    owner_full_name, contact_phone, shop_address,
                    lat, lng, verification_status, is_manually_open,
                    delivery_enabled, pickup_enabled,
                    default_delivery_fee_pkr, min_order_amount_pkr, max_delivery_radius_km
                )
                VALUES (
                    :uid, :city_id, :area_id,
                    'Fresh Sabzi Mart', 'تازہ سبزی مارٹ',
                    'Shop Owner', '+923009998877', 'Main Bazaar',
                    31.4102, 73.1086, 'VERIFIED_ACTIVE', TRUE,
                    TRUE, TRUE,
                    :delivery_fee, 100.00, 10.00
                )
                RETURNING id
                """
            ),
            {
                "uid": seller_uid,
                "city_id": city_id,
                "area_id": area_id,
                "delivery_fee": delivery_fee_pkr,
            },
        )
    ).scalar_one()

    await session.execute(
        text(
            """
            INSERT INTO public.seller_service_areas (seller_id, area_id)
            VALUES (:sid, :area_id)
            """
        ),
        {"sid": seller_id, "area_id": area_id},
    )
    for dow in range(7):
        await session.execute(
            text(
                """
                INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time)
                VALUES (:sid, :dow, TIME '08:00:00', TIME '22:00:00')
                """
            ),
            {"sid": seller_id, "dow": dow},
        )
    cat_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_categories (seller_id, name_en, name_ur)
                VALUES (:sid, 'Vegetables', 'سبزیاں')
                RETURNING id
                """
            ),
            {"sid": seller_id},
        )
    ).scalar_one()
    listing_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id, title_en, title_ur,
                    price_pkr, unit_type, stock_mode, stock_qty,
                    seller_is_available, moderation_status
                )
                VALUES (
                    :sid, :cat_id, 'Fresh Potatoes', 'تازہ آلو',
                    :price_pkr, 'kg', 'NUMERICAL', 100.000,
                    TRUE, 'ACTIVE'
                )
                RETURNING id
                """
            ),
            {"sid": seller_id, "cat_id": cat_id, "price_pkr": price_pkr},
        )
    ).scalar_one()
    return seller_uid, seller_id, listing_id


async def _seed_address(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.user_addresses (
                    user_id, city_id, area_id, label, street_address, lat, lng
                )
                VALUES (
                    :uid, :city_id, :area_id, 'Home', 'House 12, Street 4', 31.4105, 73.1090
                )
                RETURNING id
                """
            ),
            {"uid": user_id, "city_id": city_id, "area_id": area_id},
        )
    ).scalar_one()


async def _seed_historical_order(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    seller_id: uuid.UUID,
    city_id: uuid.UUID,
    order_status: str,
    failed_handover_admin_status: str | None = None,
    failed_handover_at: datetime | None = None,
    failed_handover_reason: str | None = None,
    total_cod_due_pkr: Decimal = Decimal("500.00"),
) -> uuid.UUID:
    oid = uuid.uuid4()
    payment_status = "COD_COLLECTED" if order_status == "COMPLETED" else "NOT_APPLICABLE_CANCELLED"
    delivery_status = "HANDED_OVER" if order_status == "COMPLETED" else "FAILED_ATTEMPT"
    await session.execute(
        text(
            """
            INSERT INTO public.orders (
                id, order_number, customer_id, seller_id, city_id,
                idempotency_key, order_status, payment_status, delivery_status,
                fulfilment_type, schedule_type, unavailable_pref,
                customer_contact_phone,
                items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr,
                commission_rate_bps, commission_amount_pkr, total_cod_due_pkr,
                failed_handover_at, failed_handover_reason, failed_handover_admin_status,
                created_at, updated_at
            )
            VALUES (
                :id, :order_number, :customer_id, :seller_id, :city_id,
                :idem_key, :order_status, :payment_status, :delivery_status,
                'DELIVERY', 'IMMEDIATE', 'ASK_ME_FIRST',
                '+923001234567',
                :total, 0.00, 0.00,
                0, 0.00, :total,
                :fh_at, :fh_reason, :fh_admin_status,
                :created_at, :created_at
            )
            """
        ),
        {
            "id": oid,
            "order_number": f"SW-M2-{oid.hex[:8].upper()}",
            "customer_id": customer_id,
            "seller_id": seller_id,
            "city_id": city_id,
            "idem_key": f"seed-{oid.hex}",
            "order_status": order_status,
            "payment_status": payment_status,
            "delivery_status": delivery_status,
            "total": total_cod_due_pkr,
            "fh_at": failed_handover_at,
            "fh_reason": failed_handover_reason,
            "fh_admin_status": failed_handover_admin_status,
            "created_at": failed_handover_at or FIXED_NOW,
        },
    )
    return oid


# ---------------------------------------------------------------------------
# 1. Pure Tier Computation Tests
# ---------------------------------------------------------------------------


def test_evaluate_cod_trust_tier_pure() -> None:
    cfg = CodTrustSettings(
        cod_new_user_cap_pkr=Decimal("2000.00"),
        cod_trusted_cap_pkr=Decimal("10000.00"),
        cod_watchlist_cap_pkr=Decimal("1500.00"),
        cod_trusted_min_orders=2,
        cod_pickup_only_strikes=2,
        cod_auto_restrict_strikes=3,
        cod_auto_restrict_days=7,
    )

    new_res = evaluate_cod_trust_tier(0, 0, cfg)
    assert new_res.tier == "NEW"
    assert new_res.max_cod_pkr == Decimal("2000.00")

    still_new = evaluate_cod_trust_tier(1, 0, cfg)
    assert still_new.tier == "NEW"
    assert still_new.max_cod_pkr == Decimal("2000.00")

    trusted = evaluate_cod_trust_tier(2, 0, cfg)
    assert trusted.tier == "TRUSTED"
    assert trusted.max_cod_pkr == Decimal("10000.00")

    watchlist = evaluate_cod_trust_tier(5, 1, cfg)
    assert watchlist.tier == "WATCHLIST"
    assert watchlist.max_cod_pkr == Decimal("1500.00")

    pickup_only = evaluate_cod_trust_tier(10, 2, cfg)
    assert pickup_only.tier == "PICKUP_ONLY"
    assert pickup_only.max_cod_pkr == Decimal("1500.00")


# ---------------------------------------------------------------------------
# 2. Checkout Enforcement & Idempotency Replay Tests
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_checkout_pickup_only_blocks_delivery_and_allows_pickup(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session, full_name="Strike Customer")
    _, seller_id, listing_id = await _seed_seller_and_listing(
        db_rollback_session, city_id=city_id, area_id=area_id, price_pkr=Decimal("500.00")
    )
    addr_id = await _seed_address(
        db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id
    )

    # 2 verified refusals within 30 days -> PICKUP_ONLY (max cap 1500)
    for days_ago in (5, 10):
        await _seed_historical_order(
            db_rollback_session,
            customer_id=customer_id,
            seller_id=seller_id,
            city_id=city_id,
            order_status="FAILED_HANDOVER",
            failed_handover_admin_status="VERIFIED_CUSTOMER_CAUSED",
            failed_handover_at=FIXED_NOW - timedelta(days=days_ago),
            failed_handover_reason="CUS_REFUSED_COD",
        )

    app = _build_app(db_rollback_session, local_es256_keys)
    token = local_es256_keys.mint_token(sub=str(customer_id))
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": f"k-{uuid.uuid4().hex}"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # DELIVERY blocked with 422 COD_DELIVERY_RESTRICTED_PICKUP_ONLY
        resp_del = await client.post(
            "/api/v1/orders",
            headers=headers,
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "DELIVERY",
                "delivery_address_id": str(addr_id),
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(listing_id), "quantity": "1.000"}],
            },
        )
        assert resp_del.status_code == 422
        body = resp_del.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["details"]["reason"] == "COD_DELIVERY_RESTRICTED_PICKUP_ONLY"
        assert body["error"]["details"]["tier"] == "PICKUP_ONLY"

        # PICKUP within 1500 cap succeeds (201)
        resp_pick = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": f"k-{uuid.uuid4().hex}"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(listing_id), "quantity": "2.000"}],
            },
        )
        assert resp_pick.status_code == 201
        assert Decimal(resp_pick.json()["total_cod_due_pkr"]) == Decimal("1000.00")

        # PICKUP exceeding 1500 cap blocked (422 COD_ORDER_CAP_EXCEEDED)
        resp_cap = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": f"k-{uuid.uuid4().hex}"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(listing_id), "quantity": "4.000"}],
            },
        )
        assert resp_cap.status_code == 422
        assert resp_cap.json()["error"]["details"]["reason"] == "COD_ORDER_CAP_EXCEEDED"


@pytest.mark.anyio
async def test_checkout_cod_caps_for_new_watchlist_trusted_and_idempotent_replay(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    _, seller_id, listing_id = await _seed_seller_and_listing(
        db_rollback_session, city_id=city_id, area_id=area_id, price_pkr=Decimal("1000.00")
    )

    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # 1) NEW user (cap 2000): 3000 blocked, 1000 allowed
        new_uid = await _seed_user(db_rollback_session, full_name="New Buyer")
        new_token = local_es256_keys.mint_token(sub=str(new_uid))
        r_new_over = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {new_token}", "Idempotency-Key": f"new-{uuid.uuid4().hex}"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(listing_id), "quantity": "3.000"}],
            },
        )
        assert r_new_over.status_code == 422
        assert r_new_over.json()["error"]["details"]["reason"] == "COD_ORDER_CAP_EXCEEDED"
        assert r_new_over.json()["error"]["details"]["tier"] == "NEW"

        # 2) WATCHLIST user (1 refusal, cap 1500): 2000 blocked
        watch_uid = await _seed_user(db_rollback_session, full_name="Watchlist Buyer")
        await _seed_historical_order(
            db_rollback_session,
            customer_id=watch_uid,
            seller_id=seller_id,
            city_id=city_id,
            order_status="FAILED_HANDOVER",
            failed_handover_admin_status="VERIFIED_CUSTOMER_CAUSED",
            failed_handover_at=FIXED_NOW - timedelta(days=3),
            failed_handover_reason="CUS_REFUSED_COD",
        )
        watch_token = local_es256_keys.mint_token(sub=str(watch_uid))
        r_watch_over = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {watch_token}", "Idempotency-Key": f"w-{uuid.uuid4().hex}"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(listing_id), "quantity": "2.000"}],
            },
        )
        assert r_watch_over.status_code == 422
        assert r_watch_over.json()["error"]["details"]["reason"] == "COD_ORDER_CAP_EXCEEDED"
        assert r_watch_over.json()["error"]["details"]["tier"] == "WATCHLIST"

        # 3) TRUSTED user (2 completed orders, cap 10000): 5000 DELIVERY allowed, 11000 blocked
        trusted_uid = await _seed_user(db_rollback_session, full_name="Trusted Buyer")
        trusted_addr = await _seed_address(
            db_rollback_session, user_id=trusted_uid, city_id=city_id, area_id=area_id
        )
        for _ in range(2):
            await _seed_historical_order(
                db_rollback_session,
                customer_id=trusted_uid,
                seller_id=seller_id,
                city_id=city_id,
                order_status="COMPLETED",
            )
        trusted_token = local_es256_keys.mint_token(sub=str(trusted_uid))
        replay_key = f"trusted-{uuid.uuid4().hex}"
        delivery_payload = {
            "seller_id": str(seller_id),
            "fulfilment_type": "DELIVERY",
            "delivery_address_id": str(trusted_addr),
            "contact_phone": "+923001234567",
            "items": [{"listing_id": str(listing_id), "quantity": "5.000"}],
        }
        r_trusted_ok = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {trusted_token}", "Idempotency-Key": replay_key},
            json=delivery_payload,
        )
        assert r_trusted_ok.status_code == 201
        created_order_id = r_trusted_ok.json()["id"]

        r_trusted_over = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {trusted_token}", "Idempotency-Key": f"t2-{uuid.uuid4().hex}"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(listing_id), "quantity": "11.000"}],
            },
        )
        assert r_trusted_over.status_code == 422
        assert r_trusted_over.json()["error"]["details"]["reason"] == "COD_ORDER_CAP_EXCEEDED"
        assert r_trusted_over.json()["error"]["details"]["tier"] == "TRUSTED"

        # 4) Idempotency replay returns 200 even after customer becomes PICKUP_ONLY (cap 1500)
        for days_ago in (1, 2):
            await _seed_historical_order(
                db_rollback_session,
                customer_id=trusted_uid,
                seller_id=seller_id,
                city_id=city_id,
                order_status="FAILED_HANDOVER",
                failed_handover_admin_status="VERIFIED_CUSTOMER_CAUSED",
                failed_handover_at=FIXED_NOW - timedelta(days=days_ago),
                failed_handover_reason="CUS_REFUSED_COD",
            )
        r_replay = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {trusted_token}", "Idempotency-Key": replay_key},
            json=delivery_payload,
        )
        assert r_replay.status_code == 200
        assert r_replay.json()["id"] == created_order_id


# ---------------------------------------------------------------------------
# 3. Verify Failed Handover Auto-Restriction & Indefinite Suspension Preservation
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_verify_failed_handover_auto_restricts_at_threshold(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    admin_uid = await _seed_user(db_rollback_session, roles=("operational_admin",), full_name="Op Admin")
    customer_id = await _seed_user(db_rollback_session, full_name="Repeat Refuser")
    _, seller_id, _ = await _seed_seller_and_listing(
        db_rollback_session, city_id=city_id, area_id=area_id
    )

    # 2 already verified refusals within 30d + 1 pending review
    for days_ago in (4, 8):
        await _seed_historical_order(
            db_rollback_session,
            customer_id=customer_id,
            seller_id=seller_id,
            city_id=city_id,
            order_status="FAILED_HANDOVER",
            failed_handover_admin_status="VERIFIED_CUSTOMER_CAUSED",
            failed_handover_at=FIXED_NOW - timedelta(days=days_ago),
            failed_handover_reason="CUS_REFUSED_COD",
        )
    pending_oid = await _seed_historical_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="FAILED_HANDOVER",
        failed_handover_admin_status="PENDING_REVIEW",
        failed_handover_at=FIXED_NOW - timedelta(hours=2),
        failed_handover_reason="CUS_REFUSED_COD",
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    admin_token = local_es256_keys.mint_token(sub=str(admin_uid))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        resp = await client.post(
            f"/api/v1/admin/failed-handovers/{pending_oid}/verify",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"verdict": "VERIFIED_CUSTOMER_CAUSED", "notes": "Confirmed refusal"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["rolling_30d_verified_count"] == 3
        assert data["failed_handover_review_needed"] is True
        assert data["auto_restricted"] is True
        assert data["moderation_action_id"] is not None
        expected_until = FIXED_NOW + timedelta(days=7)
        assert datetime.fromisoformat(data["restriction_until"]) == expected_until

    # Verify DB state on user_profiles and moderation_actions
    up = (
        await db_rollback_session.execute(
            text("SELECT is_restricted, restriction_until, failed_handover_review_needed FROM public.user_profiles WHERE id = :uid"),
            {"uid": customer_id},
        )
    ).mappings().one()
    assert up["is_restricted"] is True
    assert up["restriction_until"] == expected_until
    assert up["failed_handover_review_needed"] is True

    mod = (
        await db_rollback_session.execute(
            text("SELECT trigger_source, action_type, duration_days, expires_at FROM public.moderation_actions WHERE id = :mid"),
            {"mid": uuid.UUID(data["moderation_action_id"])},
        )
    ).mappings().one()
    assert mod["trigger_source"] == "OP09_3_FAILED_HANDOVERS"
    assert mod["action_type"] == "TEMP_CUSTOMER_RESTRICTION"
    assert mod["duration_days"] == 7
    assert mod["expires_at"] == expected_until


@pytest.mark.anyio
async def test_verify_failed_handover_preserves_indefinite_suspension(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    admin_uid = await _seed_user(db_rollback_session, roles=("operational_admin",), full_name="Op Admin")
    # Already indefinitely suspended (is_restricted=TRUE, restriction_until=NULL)
    customer_id = await _seed_user(
        db_rollback_session,
        full_name="Indefinitely Suspended",
        is_restricted=True,
        restriction_until=None,
    )
    _, seller_id, _ = await _seed_seller_and_listing(
        db_rollback_session, city_id=city_id, area_id=area_id
    )

    for days_ago in (2, 5):
        await _seed_historical_order(
            db_rollback_session,
            customer_id=customer_id,
            seller_id=seller_id,
            city_id=city_id,
            order_status="FAILED_HANDOVER",
            failed_handover_admin_status="VERIFIED_CUSTOMER_CAUSED",
            failed_handover_at=FIXED_NOW - timedelta(days=days_ago),
            failed_handover_reason="CUS_REFUSED_COD",
        )
    pending_oid = await _seed_historical_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="FAILED_HANDOVER",
        failed_handover_admin_status="PENDING_REVIEW",
        failed_handover_at=FIXED_NOW - timedelta(hours=1),
        failed_handover_reason="CUS_REFUSED_COD",
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    admin_token = local_es256_keys.mint_token(sub=str(admin_uid))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        resp = await client.post(
            f"/api/v1/admin/failed-handovers/{pending_oid}/verify",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"verdict": "VERIFIED_CUSTOMER_CAUSED"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["auto_restricted"] is True
        assert data["restriction_until"] is None
        assert data["moderation_action_id"] is not None

    up = (
        await db_rollback_session.execute(
            text("SELECT is_restricted, restriction_until FROM public.user_profiles WHERE id = :uid"),
            {"uid": customer_id},
        )
    ).mappings().one()
    assert up["is_restricted"] is True
    assert up["restriction_until"] is None


# ---------------------------------------------------------------------------
# 4. Exposure: /auth/me, /seller/orders/{id} (+403), /admin/failed-handovers/pending
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_trust_exposure_auth_me_seller_order_detail_and_admin_pending(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session, full_name="Exposure Customer")
    seller_uid, seller_id, _ = await _seed_seller_and_listing(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    other_seller_uid, _, _ = await _seed_seller_and_listing(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    admin_uid = await _seed_user(db_rollback_session, roles=("operational_admin",), full_name="Op Admin")

    # 2 completed orders + 1 verified refusal => WATCHLIST
    for _ in range(2):
        await _seed_historical_order(
            db_rollback_session,
            customer_id=customer_id,
            seller_id=seller_id,
            city_id=city_id,
            order_status="COMPLETED",
        )
    await _seed_historical_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="FAILED_HANDOVER",
        failed_handover_admin_status="VERIFIED_CUSTOMER_CAUSED",
        failed_handover_at=FIXED_NOW - timedelta(days=2),
        failed_handover_reason="CUS_REFUSED_COD",
    )
    pending_oid = await _seed_historical_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="FAILED_HANDOVER",
        failed_handover_admin_status="PENDING_REVIEW",
        failed_handover_at=FIXED_NOW - timedelta(hours=1),
        failed_handover_reason="CUS_UNREACHABLE",
    )

    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # 1) GET /api/v1/auth/me
        r_me = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(customer_id))}"},
        )
        assert r_me.status_code == 200
        me_trust = r_me.json()["cod_trust"]
        assert me_trust["tier"] == "WATCHLIST"
        assert me_trust["completed_orders"] == 2
        assert me_trust["verified_refusals_30d"] == 1
        assert Decimal(me_trust["max_cod_pkr"]) == Decimal("1500.00")

        # 2) GET /api/v1/seller/orders/{id} (owner succeeds, non-owner gets 403)
        r_seller = await client.get(
            f"/api/v1/seller/orders/{pending_oid}",
            headers={"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(seller_uid))}"},
        )
        assert r_seller.status_code == 200
        assert r_seller.json()["buyer_trust"]["tier"] == "WATCHLIST"
        assert r_seller.json()["buyer_trust"]["completed_orders"] == 2

        r_other = await client.get(
            f"/api/v1/seller/orders/{pending_oid}",
            headers={"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(other_seller_uid))}"},
        )
        assert r_other.status_code == 403

        # 3) GET /api/v1/admin/failed-handovers/pending
        r_pending = await client.get(
            "/api/v1/admin/failed-handovers/pending",
            headers={"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(admin_uid))}"},
        )
        assert r_pending.status_code == 200
        matched = [i for i in r_pending.json()["items"] if i["order_id"] == str(pending_oid)]
        assert len(matched) == 1
        assert matched[0]["customer_trust"]["tier"] == "WATCHLIST"
        assert matched[0]["customer_trust"]["verified_refusals_30d"] == 1


# ---------------------------------------------------------------------------
# 5. Admin Platform Settings (GET/PATCH + Validation + RBAC, rollback-only)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_admin_platform_settings_cod_trust_fields_and_validation(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    super_uid = await _seed_user(db_rollback_session, roles=("super_admin",), full_name="Super Admin")
    op_uid = await _seed_user(db_rollback_session, roles=("operational_admin",), full_name="Op Admin")

    app = _build_app(db_rollback_session, local_es256_keys)
    super_headers = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(super_uid))}"}
    op_headers = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(op_uid))}"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # Operational admin rejected with 403
        r_forbidden = await client.patch(
            "/api/v1/admin/platform-settings",
            headers=op_headers,
            json={"cod_new_user_cap_pkr": "2500.00"},
        )
        assert r_forbidden.status_code == 403

        # GET returns all 7 COD fields
        r_get = await client.get("/api/v1/admin/platform-settings", headers=super_headers)
        assert r_get.status_code == 200
        get_data = r_get.json()
        assert Decimal(get_data["cod_new_user_cap_pkr"]) == Decimal("2000.00")
        assert Decimal(get_data["cod_trusted_cap_pkr"]) == Decimal("10000.00")
        assert Decimal(get_data["cod_watchlist_cap_pkr"]) == Decimal("1500.00")
        assert get_data["cod_trusted_min_orders"] == 2
        assert get_data["cod_pickup_only_strikes"] == 2
        assert get_data["cod_auto_restrict_strikes"] == 3
        assert get_data["cod_auto_restrict_days"] == 7

        # Validation: cod_auto_restrict_days > 14 -> 422
        r_bad_days = await client.patch(
            "/api/v1/admin/platform-settings",
            headers=super_headers,
            json={"cod_auto_restrict_days": 15},
        )
        assert r_bad_days.status_code == 422

        # Validation: cod_auto_restrict_strikes < cod_pickup_only_strikes -> 422
        r_bad_strikes = await client.patch(
            "/api/v1/admin/platform-settings",
            headers=super_headers,
            json={"cod_pickup_only_strikes": 4, "cod_auto_restrict_strikes": 3},
        )
        assert r_bad_strikes.status_code == 422

        # Cross-field validation against existing DB value (existing auto_restrict=3, sending pickup_only=4) -> 422
        r_bad_cross = await client.patch(
            "/api/v1/admin/platform-settings",
            headers=super_headers,
            json={"cod_pickup_only_strikes": 4},
        )
        assert r_bad_cross.status_code == 422

        # Valid PATCH updates all 7 fields (rolled back at fixture teardown)
        r_patch = await client.patch(
            "/api/v1/admin/platform-settings",
            headers=super_headers,
            json={
                "cod_new_user_cap_pkr": "2500.00",
                "cod_trusted_cap_pkr": "12000.00",
                "cod_watchlist_cap_pkr": "1200.00",
                "cod_trusted_min_orders": 3,
                "cod_pickup_only_strikes": 2,
                "cod_auto_restrict_strikes": 4,
                "cod_auto_restrict_days": 10,
                "reason": "Adjust M2 COD trust rules",
            },
        )
        assert r_patch.status_code == 200
        patched = r_patch.json()
        assert Decimal(patched["cod_new_user_cap_pkr"]) == Decimal("2500.00")
        assert Decimal(patched["cod_trusted_cap_pkr"]) == Decimal("12000.00")
        assert Decimal(patched["cod_watchlist_cap_pkr"]) == Decimal("1200.00")
        assert patched["cod_trusted_min_orders"] == 3
        assert patched["cod_pickup_only_strikes"] == 2
        assert patched["cod_auto_restrict_strikes"] == 4
        assert patched["cod_auto_restrict_days"] == 10
