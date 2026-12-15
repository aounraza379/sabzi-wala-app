"""Integration & real-DB concurrency tests for Milestone M4: Checkout and Order Views (`06` §7, §7.1)."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.account as account_api
import app.api.v1.orders as orders_api
from app.api.v1.account import get_external_cleanup_runner
from app.api.v1.orders import get_utc_now as get_orders_utc_now
from app.api.v1.seller_orders import get_utc_now as get_seller_orders_utc_now
from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.core.rate_limit import limiter
from app.main import create_app
from app.services.anonymization import AnonymizationTxResult
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

# Wednesday 2026-12-09 07:00:00Z = 12:00:00 PKT (Asia/Karachi, weekday=2)
FIXED_OPEN_NOW = datetime(2026, 12, 9, 7, 0, 0, tzinfo=timezone.utc)
# Wednesday 2026-12-09 20:00:00Z = 2026-12-10 01:00:00 PKT (outside 08:00-22:00)
FIXED_CLOSED_NOW = datetime(2026, 12, 9, 20, 0, 0, tzinfo=timezone.utc)


def _build_app(
    session: AsyncSession,
    keys: LocalES256Keys,
    *,
    fixed_now: datetime = FIXED_OPEN_NOW,
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_orders_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_seller_orders_utc_now] = lambda: fixed_now
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Test Customer",
    contact_phone: str = "+923001234567",
    is_banned: bool = False,
    is_restricted: bool = False,
    restriction_until: datetime | None = None,
    anonymized_at: datetime | None = None,
) -> uuid.UUID:
    uid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (
                id, full_name, email, contact_phone, preferred_language,
                is_banned, is_restricted, restriction_until, anonymized_at
            )
            VALUES (
                :uid, :full_name, :email, :phone, 'en',
                :is_banned, :is_restricted, :restriction_until, :anonymized_at
            )
            """
        ),
        {
            "uid": uid,
            "full_name": full_name,
            "email": None if anonymized_at else f"{uid}@test.local",
            "phone": None if anonymized_at else contact_phone,
            "is_banned": is_banned,
            "is_restricted": is_restricted,
            "restriction_until": restriction_until,
            "anonymized_at": anonymized_at,
        },
    )
    for role in roles:
        await session.execute(
            text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, :role)"),
            {"uid": uid, "role": role},
        )
    return uid


async def _get_fsd_city_and_areas(session: AsyncSession) -> tuple[uuid.UUID, list[uuid.UUID]]:
    rows = (
        await session.execute(
            text(
                """
                SELECT c.id AS city_id, a.id AS area_id
                FROM public.cities c
                JOIN public.faisalabad_areas a ON a.city_id = c.id
                WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
                ORDER BY a.name_en ASC
                LIMIT 2
                """
            )
        )
    ).mappings().all()
    assert len(rows) >= 2
    return rows[0]["city_id"], [r["area_id"] for r in rows]


async def _seed_seller(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    shop_name_en: str = "Fresh Sabzi Mart",
    shop_name_ur: str = "تازہ سبزی مارٹ",
    contact_phone: str = "+923009998877",
    verification_status: str = "VERIFIED_ACTIVE",
    delivery_enabled: bool = True,
    pickup_enabled: bool = True,
    is_manually_open: bool = True,
    default_delivery_fee_pkr: Decimal = Decimal("50.00"),
    min_order_amount_pkr: Decimal | None = Decimal("150.00"),
    max_delivery_radius_km: Decimal | None = Decimal("5.00"),
    lat: float = 31.4102,
    lng: float = 73.1086,
    fee_override_pkr: Decimal | None = None,
    add_service_area: bool = True,
    add_opening_hours: bool = True,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Return `(seller_user_id, seller_id, category_id)`."""
    seller_uid = await _seed_user(session, roles=("customer", "seller"), full_name="Shop Owner")
    sid = (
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
                    :shop_name_en, :shop_name_ur,
                    'Shop Owner', :phone, 'Main Bazaar',
                    :lat, :lng, :status, :is_manually_open,
                    :delivery_enabled, :pickup_enabled,
                    :delivery_fee, :min_order, :max_radius
                )
                RETURNING id
                """
            ),
            {
                "uid": seller_uid,
                "city_id": city_id,
                "area_id": area_id,
                "shop_name_en": shop_name_en,
                "shop_name_ur": shop_name_ur,
                "phone": contact_phone,
                "lat": lat,
                "lng": lng,
                "status": verification_status,
                "is_manually_open": is_manually_open,
                "delivery_enabled": delivery_enabled,
                "pickup_enabled": pickup_enabled,
                "delivery_fee": default_delivery_fee_pkr,
                "min_order": min_order_amount_pkr,
                "max_radius": max_delivery_radius_km,
            },
        )
    ).scalar_one()

    if add_service_area:
        await session.execute(
            text(
                """
                INSERT INTO public.seller_service_areas (seller_id, area_id, delivery_fee_override_pkr)
                VALUES (:sid, :area_id, :override)
                """
            ),
            {"sid": sid, "area_id": area_id, "override": fee_override_pkr},
        )

    if add_opening_hours:
        for dow in range(7):
            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time)
                    VALUES (:sid, :dow, TIME '08:00:00', TIME '22:00:00')
                    """
                ),
                {"sid": sid, "dow": dow},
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
            {"sid": sid},
        )
    ).scalar_one()
    return seller_uid, sid, cat_id


async def _add_listing(
    session: AsyncSession,
    *,
    seller_id: uuid.UUID,
    category_id: uuid.UUID,
    title_en: str = "Fresh Tomato",
    title_ur: str = "تازہ ٹماٹر",
    price_pkr: Decimal = Decimal("100.00"),
    unit_type: str = "kg",
    custom_unit_label: str | None = None,
    stock_mode: str = "NUMERICAL",
    stock_qty: Decimal | None = Decimal("10.000"),
    seller_is_available: bool = True,
    moderation_status: str = "ACTIVE",
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id, title_en, title_ur,
                    price_pkr, unit_type, custom_unit_label,
                    stock_mode, stock_qty, seller_is_available, moderation_status
                )
                VALUES (
                    :sid, :cat_id, :title_en, :title_ur,
                    :price, :unit_type, :custom_unit,
                    :stock_mode, :stock_qty, :avail, :mod_status
                )
                RETURNING id
                """
            ),
            {
                "sid": seller_id,
                "cat_id": category_id,
                "title_en": title_en,
                "title_ur": title_ur,
                "price": price_pkr,
                "unit_type": unit_type,
                "custom_unit": custom_unit_label,
                "stock_mode": stock_mode,
                "stock_qty": stock_qty if stock_mode == "NUMERICAL" else None,
                "avail": seller_is_available,
                "mod_status": moderation_status,
            },
        )
    ).scalar_one()


async def _seed_address(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    label: str = "Home",
    street_address: str = "House 12, Street 4",
    landmark: str | None = "Near Mosque",
    lat: float = 31.4120,
    lng: float = 73.1100,
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.user_addresses (
                    user_id, city_id, area_id, label, street_address, landmark, lat, lng
                )
                VALUES (:uid, :cid, :aid, :label, :street, :landmark, :lat, :lng)
                RETURNING id
                """
            ),
            {
                "uid": user_id,
                "cid": city_id,
                "aid": area_id,
                "label": label,
                "street": street_address,
                "landmark": landmark,
                "lat": lat,
                "lng": lng,
            },
        )
    ).scalar_one()


# ---------------------------------------------------------------------------
# 1. Happy Path DELIVERY + PICKUP, aggregation, custom unit, events, cart clear, zero stock change
# ---------------------------------------------------------------------------


async def test_checkout_delivery_happy_path_events_cart_clear_and_zero_stock_mutation(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        default_delivery_fee_pkr=Decimal("60.00"),
        fee_override_pkr=Decimal("35.00"),
        min_order_amount_pkr=Decimal("100.00"),
    )
    lid_num = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Red Onion",
        title_ur="لال پیاز",
        price_pkr=Decimal("120.50"),
        unit_type="kg",
        stock_mode="NUMERICAL",
        stock_qty=Decimal("5.000"),
    )
    lid_custom = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Desi Ghee Jar",
        title_ur="دیسی گھی",
        price_pkr=Decimal("300.00"),
        unit_type="custom",
        custom_unit_label="500ml jar",
        stock_mode="TOGGLE",
        stock_qty=None,
    )
    addr_id = await _seed_address(
        db_rollback_session,
        user_id=customer_id,
        city_id=city_id,
        area_id=areas[0],
    )

    # Seed an active cart for this customer to prove checkout clears it
    cart_id = (
        await db_rollback_session.execute(
            text("INSERT INTO public.carts (customer_id, seller_id, fulfilment_type) VALUES (:uid, :sid, 'DELIVERY') RETURNING id"),
            {"uid": customer_id, "sid": seller_id},
        )
    ).scalar_one()
    await db_rollback_session.execute(
        text("INSERT INTO public.cart_items (cart_id, seller_id, listing_id, quantity) VALUES (:cid, :sid, :lid, 1.000)"),
        {"cid": cart_id, "sid": seller_id, "lid": lid_num},
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    token = local_es256_keys.mint_token(sub=str(customer_id))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/orders",
            headers={
                "Authorization": f"Bearer {token}",
                "Idempotency-Key": "checkout-happy-delivery-1",
            },
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "DELIVERY",
                "schedule_type": "IMMEDIATE",
                "delivery_address_id": str(addr_id),
                "contact_phone": "0300-1234567",
                "unavailable_pref": "ASK_ME_FIRST",
                "items": [
                    {"listing_id": str(lid_num), "quantity": "1.250"},
                    {"listing_id": str(lid_num), "quantity": "0.750"},  # duplicate -> sums to 2.000
                    {"listing_id": str(lid_custom), "quantity": "1.000"},
                ],
            },
        )

    assert resp.status_code == 201, resp.text
    assert "X-Idempotency-Replay" not in resp.headers
    body = resp.json()
    order_id = uuid.UUID(body["id"])

    assert body["order_number"].startswith("SW-20261209-")
    assert body["order_status"] == "PLACED"
    assert body["payment_status"] == "COD_PENDING"
    assert body["delivery_status"] == "NOT_STARTED"
    assert body["customer_contact_phone"] == "+923001234567"
    assert body["contact_phone"] == "+923009998877"
    assert body["phone_masked"] is False

    # Financials: 2.000 * 120.50 = 241.00 + 1.000 * 300.00 = 300.00 -> subtotal 541.00; override fee 35.00
    assert Decimal(body["items_subtotal_pkr"]) == Decimal("541.00")
    assert Decimal(body["delivery_fee_pkr"]) == Decimal("35.00")
    assert Decimal(body["total_cod_due_pkr"]) == Decimal("576.00")

    # 7-key delivery_address_snapshot
    snap = body["delivery_address_snapshot"]
    assert set(snap.keys()) == {"address_id", "area_id", "label", "street_address", "landmark", "lat", "lng"}
    assert snap["address_id"] == str(addr_id)
    assert snap["area_id"] == str(areas[0])

    # Aggregated snapshots & custom unit
    items_by_lid = {it["listing_id"]: it for it in body["items"]}
    assert len(items_by_lid) == 2
    assert Decimal(items_by_lid[str(lid_num)]["original_quantity"]) == Decimal("2.000")
    assert Decimal(items_by_lid[str(lid_num)]["original_line_total_pkr"]) == Decimal("241.00")
    assert items_by_lid[str(lid_custom)]["snapshot_custom_unit"] == "500ml jar"

    # Status history
    assert len(body["status_history"]) == 1
    assert body["status_history"][0]["from_order_status"] is None
    assert body["status_history"][0]["to_order_status"] == "PLACED"
    assert body["status_history"][0]["actor_role"] == "customer"

    # OP01 scheduled_jobs row at now_utc + 15m
    job_rows = (
        await db_rollback_session.execute(
            text("SELECT job_type, status, run_at, next_retry_at FROM public.scheduled_jobs WHERE order_id = :oid"),
            {"oid": order_id},
        )
    ).mappings().all()
    assert len(job_rows) == 1
    assert job_rows[0]["job_type"] == "OP01_SELLER_RESPONSE"
    assert job_rows[0]["status"] == "PENDING"
    assert job_rows[0]["run_at"] == FIXED_OPEN_NOW + timedelta(minutes=15)
    assert job_rows[0]["next_retry_at"] == FIXED_OPEN_NOW + timedelta(minutes=15)

    # 2 notifications + 2 notification_outbox rows (customer + seller)
    notif_rows = (
        await db_rollback_session.execute(
            text("SELECT user_id, target_role, idempotency_key FROM public.notifications WHERE order_id = :oid"),
            {"oid": order_id},
        )
    ).mappings().all()
    assert len(notif_rows) == 2
    assert {(r["user_id"], r["target_role"]) for r in notif_rows} == {
        (customer_id, "customer"),
        (seller_uid, "seller"),
    }
    outbox_count = int(
        (
            await db_rollback_session.execute(
                text(
                    """
                    SELECT COUNT(*) FROM public.notification_outbox o
                    JOIN public.notifications n ON n.id = o.notification_id
                    WHERE n.order_id = :oid AND o.status = 'PENDING'
                    """
                ),
                {"oid": order_id},
            )
        ).scalar_one()
    )
    assert outbox_count == 2

    # Cart cleared
    cart_count = int(
        (
            await db_rollback_session.execute(
                text("SELECT COUNT(*) FROM public.carts WHERE customer_id = :uid"),
                {"uid": customer_id},
            )
        ).scalar_one()
    )
    assert cart_count == 0

    # ZERO stock_qty mutation and ZERO stock_movements rows
    stock_after = (
        await db_rollback_session.execute(
            text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
            {"lid": lid_num},
        )
    ).scalar_one()
    assert Decimal(stock_after) == Decimal("5.000")
    mv_count = int(
        (
            await db_rollback_session.execute(
                text("SELECT COUNT(*) FROM public.stock_movements WHERE order_id = :oid"),
                {"oid": order_id},
            )
        ).scalar_one()
    )
    assert mv_count == 0


async def test_checkout_pickup_and_default_delivery_fee(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    _, seller_id, cat_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        default_delivery_fee_pkr=Decimal("75.00"),
        fee_override_pkr=None,
        min_order_amount_pkr=None,
    )
    lid = await _add_listing(db_rollback_session, seller_id=seller_id, category_id=cat_id, price_pkr=Decimal("80.00"))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=areas[0])

    app = _build_app(db_rollback_session, local_es256_keys)
    token = local_es256_keys.mint_token(sub=str(customer_id))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # PICKUP -> delivery_fee 0.00, no address snapshot
        r_pickup = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "pickup-1"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "00923001234567",
                "items": [{"listing_id": str(lid), "quantity": "1.000"}],
            },
        )
        assert r_pickup.status_code == 201, r_pickup.text
        p_body = r_pickup.json()
        assert Decimal(p_body["delivery_fee_pkr"]) == Decimal("0.00")
        assert Decimal(p_body["total_cod_due_pkr"]) == Decimal("80.00")
        assert p_body["delivery_area_id"] is None
        assert p_body["delivery_address_snapshot"] is None
        assert p_body["customer_contact_phone"] == "+923001234567"

        # DELIVERY without override -> uses default_delivery_fee_pkr (75.00)
        r_deliv = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "deliv-default-fee"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "DELIVERY",
                "delivery_address_id": str(addr_id),
                "contact_phone": "923001234567",
                "items": [{"listing_id": str(lid), "quantity": "1.000"}],
            },
        )
        assert r_deliv.status_code == 201, r_deliv.text
        d_body = r_deliv.json()
        assert Decimal(d_body["delivery_fee_pkr"]) == Decimal("75.00")
        assert Decimal(d_body["total_cod_due_pkr"]) == Decimal("155.00")


# ---------------------------------------------------------------------------
# 2. Idempotency replay (even after address edit/soft-delete), 400 invalid key, 409 conflicts
# ---------------------------------------------------------------------------


async def test_checkout_idempotency_replay_and_conflicts(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    _, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=areas[0], min_order_amount_pkr=None
    )
    _, seller2_id, _ = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=areas[0], shop_name_en="Other Shop", min_order_amount_pkr=None
    )
    lid1 = await _add_listing(db_rollback_session, seller_id=seller_id, category_id=cat_id, price_pkr=Decimal("100.00"))
    lid2 = await _add_listing(db_rollback_session, seller_id=seller_id, category_id=cat_id, title_en="Potato", price_pkr=Decimal("50.00"))
    addr1 = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=areas[0], label="Home")
    addr2 = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=areas[0], label="Office")

    app = _build_app(db_rollback_session, local_es256_keys)
    token = local_es256_keys.mint_token(sub=str(customer_id))
    base_payload = {
        "seller_id": str(seller_id),
        "fulfilment_type": "DELIVERY",
        "schedule_type": "IMMEDIATE",
        "delivery_address_id": str(addr1),
        "contact_phone": "+923001234567",
        "unavailable_pref": "ASK_ME_FIRST",
        "items": [{"listing_id": str(lid1), "quantity": "2.000"}],
    }

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 400 invalid idempotency keys
        for bad_headers in [
            {"Authorization": f"Bearer {token}"},
            {"Authorization": f"Bearer {token}", "Idempotency-Key": "   "},
            {"Authorization": f"Bearer {token}", "Idempotency-Key": "x" * 129},
        ]:
            r_bad = await client.post("/api/v1/orders", headers=bad_headers, json=base_payload)
            assert r_bad.status_code == 400
            assert r_bad.json()["error"]["code"] == "INVALID_IDEMPOTENCY_KEY"

        # Original 201
        r1 = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "idem-key-1"},
            json=base_payload,
        )
        assert r1.status_code == 201
        orig_id = r1.json()["id"]

        # Edit AND soft-delete the saved address -> replay MUST STILL return 200 with X-Idempotency-Replay: true
        await db_rollback_session.execute(
            text("UPDATE public.user_addresses SET street_address = 'Changed', deleted_at = NOW() WHERE id = :aid"),
            {"aid": addr1},
        )
        replay_payload = dict(base_payload, contact_phone="0300 123-4567")  # equivalent phone format
        r2 = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "idem-key-1"},
            json=replay_payload,
        )
        assert r2.status_code == 200, r2.text
        assert r2.headers.get("X-Idempotency-Replay") == "true"
        assert r2.json()["id"] == orig_id

        # 409 IDEMPOTENCY_CONFLICT on every single parameter difference
        conflict_variants = [
            {**base_payload, "seller_id": str(seller2_id)},
            {**base_payload, "fulfilment_type": "PICKUP", "delivery_address_id": None},
            {**base_payload, "schedule_type": "SCHEDULED"},
            {**base_payload, "contact_phone": "+923009999999"},
            {**base_payload, "unavailable_pref": "CANCEL_ENTIRE_ORDER"},
            {**base_payload, "delivery_address_id": str(addr2)},  # different address in SAME area!
            {**base_payload, "items": [{"listing_id": str(lid1), "quantity": "3.000"}]},
            {**base_payload, "items": [{"listing_id": str(lid2), "quantity": "2.000"}]},
        ]
        for variant in conflict_variants:
            limiter.reset()
            rc = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "idem-key-1"},
                json=variant,
            )
            assert rc.status_code == 409, f"Expected 409 for {variant}, got {rc.status_code}: {rc.text}"
            assert rc.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


# ---------------------------------------------------------------------------
# 3. Max-3 PLACED cap, 403/404/409/422 failure paths
# ---------------------------------------------------------------------------


async def test_checkout_max_three_placed_orders_cap(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    _, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=areas[0], min_order_amount_pkr=None
    )
    lid = await _add_listing(db_rollback_session, seller_id=seller_id, category_id=cat_id, price_pkr=Decimal("100.00"))

    app = _build_app(db_rollback_session, local_es256_keys)
    token = local_es256_keys.mint_token(sub=str(customer_id))
    payload = {
        "seller_id": str(seller_id),
        "fulfilment_type": "PICKUP",
        "contact_phone": "+923001234567",
        "items": [{"listing_id": str(lid), "quantity": "1.000"}],
    }

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for i in range(3):
            r = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {token}", "Idempotency-Key": f"cap-{i}"},
                json=payload,
            )
            assert r.status_code == 201

        # 4th PLACED order rejected
        r4 = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "cap-3"},
            json=payload,
        )
        assert r4.status_code == 409
        err = r4.json()["error"]
        assert err["code"] == "MAX_OPEN_ORDERS_REACHED"
        assert err["details"] == {"active_placed_count": 3, "max_allowed": 3}


async def test_checkout_failure_paths_403_404_409_422(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    other_customer_id = await _seed_user(db_rollback_session)
    seller_only_uid = await _seed_user(db_rollback_session, roles=("seller",))
    banned_uid = await _seed_user(db_rollback_session, is_banned=True)
    restricted_uid = await _seed_user(
        db_rollback_session, is_restricted=True, restriction_until=None
    )
    expired_restricted_uid = await _seed_user(
        db_rollback_session,
        is_restricted=True,
        restriction_until=min(FIXED_OPEN_NOW, datetime.now(timezone.utc)) - timedelta(days=1),
    )
    anon_uid = await _seed_user(db_rollback_session, anonymized_at=FIXED_OPEN_NOW)

    _, seller_id, cat_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        min_order_amount_pkr=Decimal("200.00"),
        max_delivery_radius_km=Decimal("2.00"),
    )
    _, unverified_sid, unverified_cat = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        shop_name_en="Pending Shop",
        verification_status="PENDING_VERIFICATION",
    )
    _, pickup_off_sid, pickup_off_cat = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        shop_name_en="Delivery Only",
        pickup_enabled=False,
        delivery_enabled=True,
        min_order_amount_pkr=None,
    )
    _, deliv_off_sid, deliv_off_cat = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        shop_name_en="Pickup Only",
        pickup_enabled=True,
        delivery_enabled=False,
        min_order_amount_pkr=None,
    )

    lid_ok = await _add_listing(
        db_rollback_session, seller_id=seller_id, category_id=cat_id, price_pkr=Decimal("100.00"), stock_qty=Decimal("2.000")
    )
    lid_zero = await _add_listing(
        db_rollback_session, seller_id=seller_id, category_id=cat_id, title_en="Zero", price_pkr=Decimal("100.00"), stock_qty=Decimal("0.000")
    )
    lid_unavail = await _add_listing(
        db_rollback_session, seller_id=seller_id, category_id=cat_id, title_en="Paused", price_pkr=Decimal("100.00"), seller_is_available=False
    )
    lid_unver = await _add_listing(db_rollback_session, seller_id=unverified_sid, category_id=unverified_cat)
    lid_poff = await _add_listing(db_rollback_session, seller_id=pickup_off_sid, category_id=pickup_off_cat)
    lid_doff = await _add_listing(db_rollback_session, seller_id=deliv_off_sid, category_id=deliv_off_cat)

    addr_ok = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=areas[0])
    addr_unserved = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=areas[1])
    addr_far = await _seed_address(
        db_rollback_session, user_id=customer_id, city_id=city_id, area_id=areas[0], lat=31.6000, lng=73.3000
    )
    addr_other = await _seed_address(db_rollback_session, user_id=other_customer_id, city_id=city_id, area_id=areas[0])

    app = _build_app(db_rollback_session, local_es256_keys)
    tok = local_es256_keys.mint_token(sub=str(customer_id))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 403 account status & role checks
        for uid, expected_code in [
            (seller_only_uid, "FORBIDDEN_ROLE"),
            (banned_uid, "ACCOUNT_BANNED"),
            (restricted_uid, "ACCOUNT_RESTRICTED"),
            (anon_uid, "ACCOUNT_ANONYMIZED"),
        ]:
            r = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(uid))}", "Idempotency-Key": f"k-{uid}"},
                json={
                    "seller_id": str(seller_id),
                    "fulfilment_type": "PICKUP",
                    "contact_phone": "+923001234567",
                    "items": [{"listing_id": str(lid_ok), "quantity": "2.000"}],
                },
            )
            assert r.status_code == 403
            assert r.json()["error"]["code"] == expected_code

        # Expired restriction MUST be allowed through (not blocked as 403)
        r_exp_res = await client.post(
            "/api/v1/orders",
            headers={
                "Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(expired_restricted_uid))}",
                "Idempotency-Key": "f-exp-restricted",
            },
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_ok), "quantity": "2.000"}],
            },
        )
        assert r_exp_res.status_code == 201, r_exp_res.text

        # 403 unverified seller
        r_unv = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-unv"},
            json={
                "seller_id": str(unverified_sid),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_unver), "quantity": "2.000"}],
            },
        )
        assert r_unv.status_code == 403
        assert r_unv.json()["error"]["code"] == "SELLER_NOT_VERIFIED_ACTIVE"

        # 403 address ownership denied
        r_addr_own = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-own"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "DELIVERY",
                "delivery_address_id": str(addr_other),
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_ok), "quantity": "2.000"}],
            },
        )
        assert r_addr_own.status_code == 403
        assert r_addr_own.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # 422 SCHEDULED_NOT_SUPPORTED
        r_sched = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-sched"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "schedule_type": "SCHEDULED",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_ok), "quantity": "2.000"}],
            },
        )
        assert r_sched.status_code == 422
        assert r_sched.json()["error"]["code"] == "VALIDATION_ERROR"
        assert r_sched.json()["error"]["details"]["reason"] == "SCHEDULED_NOT_SUPPORTED"

        # 422 malformed phone
        r_phone = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-phone"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "12345",
                "items": [{"listing_id": str(lid_ok), "quantity": "2.000"}],
            },
        )
        assert r_phone.status_code == 422
        assert r_phone.json()["error"]["code"] == "VALIDATION_ERROR"

        # 422 PICKUP_DISABLED & DELIVERY_DISABLED
        r_poff = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-poff"},
            json={
                "seller_id": str(pickup_off_sid),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_poff), "quantity": "1.000"}],
            },
        )
        assert r_poff.status_code == 422
        assert r_poff.json()["error"]["details"]["reason"] == "PICKUP_DISABLED"

        r_doff = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-doff"},
            json={
                "seller_id": str(deliv_off_sid),
                "fulfilment_type": "DELIVERY",
                "delivery_address_id": str(addr_ok),
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_doff), "quantity": "1.000"}],
            },
        )
        assert r_doff.status_code == 422
        assert r_doff.json()["error"]["details"]["reason"] == "DELIVERY_DISABLED"

        # 422 OUTSIDE_DELIVERY_AREA (unserved area + outside radius)
        for idx, bad_addr in enumerate((addr_unserved, addr_far)):
            r_area = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": f"f-area-{idx}"},
                json={
                    "seller_id": str(seller_id),
                    "fulfilment_type": "DELIVERY",
                    "delivery_address_id": str(bad_addr),
                    "contact_phone": "+923001234567",
                    "items": [{"listing_id": str(lid_ok), "quantity": "2.000"}],
                },
            )
            assert r_area.status_code == 422
            assert r_area.json()["error"]["code"] == "VALIDATION_ERROR"
            assert r_area.json()["error"]["details"]["reason"] == "OUTSIDE_DELIVERY_AREA"

        # 422 BELOW_MINIMUM_ORDER_AMOUNT (100 < 200)
        limiter.reset()
        r_min = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-min"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_ok), "quantity": "1.000"}],
            },
        )
        assert r_min.status_code == 422
        assert r_min.json()["error"]["details"]["reason"] == "BELOW_MINIMUM_ORDER_AMOUNT"

        # 409 ITEM_UNAVAILABLE (paused & stock_qty == 0) + INSUFFICIENT_STOCK (3 > 2)
        for idx, (lid, qty, expected) in enumerate(
            [(lid_unavail, "2.000", "ITEM_UNAVAILABLE"), (lid_zero, "2.000", "ITEM_UNAVAILABLE"), (lid_ok, "3.000", "INSUFFICIENT_STOCK")]
        ):
            r_st = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": f"f-st-{idx}"},
                json={
                    "seller_id": str(seller_id),
                    "fulfilment_type": "PICKUP",
                    "contact_phone": "+923001234567",
                    "items": [{"listing_id": str(lid), "quantity": qty}],
                },
            )
            assert r_st.status_code == 409
            assert r_st.json()["error"]["code"] == expected

        # 404 missing listing / wrong-seller listing
        r_miss = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-miss"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_poff), "quantity": "2.000"}],
            },
        )
        assert r_miss.status_code == 404
        assert r_miss.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    # 422 SHOP_CLOSED (mocked clock at 01:00 PKT outside opening hours)
    closed_app = _build_app(db_rollback_session, local_es256_keys, fixed_now=FIXED_CLOSED_NOW)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=closed_app), base_url="http://test") as client:
        r_closed = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "f-closed"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_ok), "quantity": "2.000"}],
            },
        )
        assert r_closed.status_code == 422
        assert r_closed.json()["error"]["code"] == "VALIDATION_ERROR"
        assert r_closed.json()["error"]["details"]["reason"] == "SHOP_CLOSED"


# ---------------------------------------------------------------------------
# 4. Customer & Seller Order Views, 16-state tabs, pagination, ownership, phone masking
# ---------------------------------------------------------------------------


async def _insert_raw_order(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    seller_id: uuid.UUID,
    city_id: uuid.UUID,
    order_status: str,
    payment_status: str,
    delivery_status: str,
    fulfilment_type: str = "PICKUP",
    complaint_open: bool = False,
    issue_window_ends_at: datetime | None = None,
    created_at: datetime = FIXED_OPEN_NOW,
) -> uuid.UUID:
    oid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.orders (
                id, order_number, customer_id, seller_id, city_id, idempotency_key,
                order_status, payment_status, delivery_status,
                fulfilment_type, schedule_type, customer_contact_phone,
                items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr, total_cod_due_pkr,
                complaint_open, issue_window_ends_at, created_at, updated_at
            )
            VALUES (
                :id, :num, :cid, :sid, :city_id, :ikey,
                :os, :ps, :ds,
                :ft, 'IMMEDIATE', '+923001111111',
                100.00, 0.00, 0.00, 100.00,
                :complaint_open, :issue_end, :ts, :ts
            )
            """
        ),
        {
            "id": oid,
            "num": f"SW-20261209-{oid.hex[:8].upper()}",
            "cid": customer_id,
            "sid": seller_id,
            "city_id": city_id,
            "ikey": f"raw-{oid}",
            "os": order_status,
            "ps": payment_status,
            "ds": delivery_status,
            "ft": fulfilment_type,
            "complaint_open": complaint_open,
            "issue_end": issue_window_ends_at,
            "ts": created_at,
        },
    )
    return oid


async def test_order_views_tabs_pagination_ownership_and_phone_masking(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    cust_id = await _seed_user(db_rollback_session, full_name="Ali Customer")
    other_cust_id = await _seed_user(db_rollback_session, full_name="Other Customer")
    seller_uid, seller_id, _ = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=areas[0], contact_phone="+923008887766"
    )
    other_seller_uid, _, _ = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=areas[0], shop_name_en="Second Shop"
    )

    # Seed orders across all 5 seller tabs & phone masking states
    oid_new = await _insert_raw_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="PLACED",
        payment_status="COD_PENDING",
        delivery_status="NOT_STARTED",
        created_at=FIXED_OPEN_NOW - timedelta(minutes=5),
    )
    oid_prep = await _insert_raw_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="PREPARING",
        payment_status="COD_PENDING",
        delivery_status="NOT_STARTED",
        created_at=FIXED_OPEN_NOW - timedelta(minutes=4),
    )
    oid_dispatch = await _insert_raw_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="READY_FOR_PICKUP",
        payment_status="COD_PENDING",
        delivery_status="AWAITING_PICKUP",
        fulfilment_type="PICKUP",
        created_at=FIXED_OPEN_NOW - timedelta(minutes=3),
    )
    # COMPLETED with active issue_window (now < ends_at) -> phone EXPOSED, can_review = True
    oid_comp_open_win = await _insert_raw_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="COMPLETED",
        payment_status="COD_COLLECTED",
        delivery_status="HANDED_OVER",
        issue_window_ends_at=FIXED_OPEN_NOW + timedelta(hours=1),
        created_at=FIXED_OPEN_NOW - timedelta(minutes=2),
    )
    # COMPLETED with expired issue_window & complaint_open=False -> phone MASKED
    oid_comp_expired = await _insert_raw_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="COMPLETED",
        payment_status="COD_COLLECTED",
        delivery_status="HANDED_OVER",
        issue_window_ends_at=FIXED_OPEN_NOW - timedelta(minutes=1),
        created_at=FIXED_OPEN_NOW - timedelta(minutes=1),
    )
    # COMPLETED with expired issue_window BUT complaint_open=True -> phone EXPOSED, can_review = False
    oid_comp_complaint = await _insert_raw_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="COMPLETED",
        payment_status="COD_COLLECTED",
        delivery_status="HANDED_OVER",
        complaint_open=True,
        issue_window_ends_at=FIXED_OPEN_NOW - timedelta(hours=1),
        created_at=FIXED_OPEN_NOW,
    )
    # CANCELLED -> phone MASKED
    oid_cancelled = await _insert_raw_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="CANCELLED",
        payment_status="NOT_APPLICABLE_CANCELLED",
        delivery_status="NOT_FULFILLED_CANCELLED",
        created_at=FIXED_OPEN_NOW - timedelta(minutes=6),
    )

    app = _build_app(db_rollback_session, local_es256_keys, fixed_now=FIXED_OPEN_NOW)
    cust_tok = local_es256_keys.mint_token(sub=str(cust_id))
    other_cust_tok = local_es256_keys.mint_token(sub=str(other_cust_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))
    other_seller_tok = local_es256_keys.mint_token(sub=str(other_seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Customer list: active (3) vs history (4) + pagination
        r_act = await client.get("/api/v1/orders?status_group=active&limit=2&offset=0", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_act.status_code == 200
        assert r_act.json()["total"] == 3
        assert len(r_act.json()["items"]) == 2
        assert r_act.json()["has_more"] is True

        r_hist = await client.get("/api/v1/orders?status_group=history", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_hist.status_code == 200
        assert r_hist.json()["total"] == 4

        # limit > 30 rejected
        r_lim = await client.get("/api/v1/orders?limit=31", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_lim.status_code == 422

        # Seller tabs partition
        expected_tabs = {
            "new": {str(oid_new)},
            "preparing": {str(oid_prep)},
            "dispatch_ready": {str(oid_dispatch)},
            "completed": {str(oid_comp_open_win), str(oid_comp_expired), str(oid_comp_complaint)},
            "cancelled": {str(oid_cancelled)},
        }
        for tab, expected_ids in expected_tabs.items():
            rt = await client.get(f"/api/v1/seller/orders?tab={tab}", headers={"Authorization": f"Bearer {seller_tok}"})
            assert rt.status_code == 200
            got_ids = {it["id"] for it in rt.json()["items"]}
            assert got_ids == expected_ids

        # Phone masking & can_review on Customer detail
        r_d1 = await client.get(f"/api/v1/orders/{oid_comp_open_win}", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_d1.status_code == 200
        assert r_d1.json()["contact_phone"] == "+923008887766"
        assert r_d1.json()["phone_masked"] is False
        assert r_d1.json()["can_review"] is True

        r_d2 = await client.get(f"/api/v1/orders/{oid_comp_expired}", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_d2.status_code == 200
        assert r_d2.json()["contact_phone"] is None
        assert r_d2.json()["phone_masked"] is True
        assert r_d2.json()["can_review"] is True

        r_d3 = await client.get(f"/api/v1/orders/{oid_comp_complaint}", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_d3.status_code == 200
        assert r_d3.json()["contact_phone"] == "+923008887766"
        assert r_d3.json()["phone_masked"] is False
        assert r_d3.json()["can_review"] is False

        r_d4 = await client.get(f"/api/v1/orders/{oid_cancelled}", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_d4.status_code == 200
        assert r_d4.json()["contact_phone"] is None
        assert r_d4.json()["phone_masked"] is True

        # Phone masking & stock_movements on Seller detail
        r_sd_open = await client.get(f"/api/v1/seller/orders/{oid_new}", headers={"Authorization": f"Bearer {seller_tok}"})
        assert r_sd_open.status_code == 200
        assert r_sd_open.json()["contact_phone"] == "+923001111111"
        assert r_sd_open.json()["phone_masked"] is False
        assert r_sd_open.json()["stock_movements"] == []

        r_sd_masked = await client.get(f"/api/v1/seller/orders/{oid_comp_expired}", headers={"Authorization": f"Bearer {seller_tok}"})
        assert r_sd_masked.status_code == 200
        assert r_sd_masked.json()["contact_phone"] is None
        assert r_sd_masked.json()["phone_masked"] is True

        # Ownership denials (403) & non-seller role (403) & 404
        assert (await client.get(f"/api/v1/orders/{oid_new}", headers={"Authorization": f"Bearer {other_cust_tok}"})).status_code == 403
        assert (await client.get(f"/api/v1/seller/orders/{oid_new}", headers={"Authorization": f"Bearer {other_seller_tok}"})).status_code == 403
        assert (await client.get("/api/v1/seller/orders", headers={"Authorization": f"Bearer {cust_tok}"})).status_code == 403
        assert (await client.get(f"/api/v1/orders/{uuid.uuid4()}", headers={"Authorization": f"Bearer {cust_tok}"})).status_code == 404
        assert (await client.get(f"/api/v1/seller/orders/{uuid.uuid4()}", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 404


# ---------------------------------------------------------------------------
# 5. Rate limit: 11th POST /api/v1/orders -> 429 RATE_LIMIT_EXCEEDED
# ---------------------------------------------------------------------------


async def test_checkout_rate_limit_11th_request_returns_429(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    _, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=areas[0], min_order_amount_pkr=None
    )
    lid = await _add_listing(db_rollback_session, seller_id=seller_id, category_id=cat_id, price_pkr=Decimal("50.00"))

    app = _build_app(db_rollback_session, local_es256_keys)
    tok = local_es256_keys.mint_token(sub=str(customer_id))
    payload = {
        "seller_id": str(seller_id),
        "fulfilment_type": "PICKUP",
        "contact_phone": "+923001234567",
        "items": [{"listing_id": str(lid), "quantity": "1.000"}],
    }

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 10 requests succeed (1st creates 201, next 9 replay 200 on same Idempotency-Key)
        for i in range(10):
            r = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "rl-same-key"},
                json=payload,
            )
            assert r.status_code in (200, 201), f"Request {i+1} failed: {r.status_code}"

        # 11th request hits 10/minute limit
        r11 = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "rl-same-key"},
            json=payload,
        )
        assert r11.status_code == 429
        assert r11.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in r11.headers


# ---------------------------------------------------------------------------
# 6. Real-DB Concurrency Tests (real get_db, independent connections, zero sleeps)
# ---------------------------------------------------------------------------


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
        pytest.fail("MIGRATION_DATABASE_URL is required for real-DB concurrency test cleanup.")
    return dsn


def _seed_real_db_fixture() -> dict[str, uuid.UUID]:
    """Seed committed customer + verified open seller + listing via owner DSN."""
    dsn = _load_migration_dsn()
    customer_id = uuid.uuid4()
    seller_uid = uuid.uuid4()
    seller_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    listing_id = uuid.uuid4()

    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute(
            """
            SELECT c.id, a.id
            FROM public.cities c
            JOIN public.faisalabad_areas a ON a.city_id = c.id
            WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
            ORDER BY a.name_en ASC
            LIMIT 1
            """
        ).fetchone()
        assert row is not None
        city_id, area_id = row[0], row[1]

        for uid, email, roles in [
            (customer_id, f"{customer_id}@conc.local", ("customer",)),
            (seller_uid, f"{seller_uid}@conc.local", ("customer", "seller")),
        ]:
            conn.execute(
                """
                INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
                VALUES (%s, 'Concurrency User', %s, '+923001234567', 'en')
                """,
                (uid, email),
            )
            for r in roles:
                conn.execute(
                    "INSERT INTO public.user_roles (user_id, role) VALUES (%s, %s)",
                    (uid, r),
                )

        conn.execute(
            """
            INSERT INTO public.seller_profiles (
                id, user_id, city_id, area_id,
                shop_name_en, shop_name_ur, owner_full_name, contact_phone, shop_address,
                lat, lng, verification_status, is_manually_open,
                delivery_enabled, pickup_enabled, default_delivery_fee_pkr
            )
            VALUES (
                %s, %s, %s, %s,
                'Conc Shop', 'دکان', 'Owner', '+923009990000', 'Road 1',
                31.4102, 73.1086, 'VERIFIED_ACTIVE', TRUE,
                TRUE, TRUE, 50.00
            )
            """,
            (seller_id, seller_uid, city_id, area_id),
        )
        conn.execute(
            "INSERT INTO public.seller_service_areas (seller_id, area_id) VALUES (%s, %s)",
            (seller_id, area_id),
        )
        for dow in range(7):
            conn.execute(
                "INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time) VALUES (%s, %s, TIME '08:00:00', TIME '22:00:00')",
                (seller_id, dow),
            )
        conn.execute(
            "INSERT INTO public.seller_categories (id, seller_id, name_en, name_ur) VALUES (%s, %s, 'Veg', 'سبزی')",
            (cat_id, seller_id),
        )
        conn.execute(
            """
            INSERT INTO public.seller_listings (
                id, seller_id, seller_category_id, title_en, title_ur,
                price_pkr, unit_type, stock_mode, stock_qty, seller_is_available
            )
            VALUES (%s, %s, %s, 'Tomato', 'ٹماٹر', 100.00, 'kg', 'NUMERICAL', 10.000, TRUE)
            """,
            (listing_id, seller_id, cat_id),
        )

    return {
        "customer_id": customer_id,
        "seller_uid": seller_uid,
        "seller_id": seller_id,
        "cat_id": cat_id,
        "listing_id": listing_id,
    }


def _purge_real_db_fixture(ids: dict[str, uuid.UUID]) -> None:
    """Remove all rows created by a real-DB concurrency test via owner DSN."""
    dsn = _load_migration_dsn()
    cid = ids["customer_id"]
    suid = ids["seller_uid"]
    sid = ids["seller_id"]

    with psycopg.connect(dsn, autocommit=True) as conn:
        order_ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM public.orders WHERE customer_id = %s OR seller_id = %s",
                (cid, sid),
            ).fetchall()
        ]
        if order_ids:
            conn.execute("DELETE FROM public.notification_outbox WHERE target_user_id = ANY(%s)", ([cid, suid],))
            conn.execute("DELETE FROM public.notifications WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.scheduled_jobs WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_status_history WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_item_snapshots WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (order_ids,))

        conn.execute("DELETE FROM public.carts WHERE customer_id = %s OR seller_id = %s", (cid, sid))
        conn.execute("DELETE FROM public.seller_listings WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_categories WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_opening_hours WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_service_areas WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_profiles WHERE id = %s", (sid,))
        conn.execute("DELETE FROM public.user_security_events WHERE user_id = ANY(%s)", ([cid, suid],))
        conn.execute("DELETE FROM public.user_device_tokens WHERE user_id = ANY(%s)", ([cid, suid],))
        conn.execute("DELETE FROM public.user_addresses WHERE user_id = ANY(%s)", ([cid, suid],))
        conn.execute("DELETE FROM public.user_roles WHERE user_id = ANY(%s)", ([cid, suid],))
        conn.execute("DELETE FROM public.user_profiles WHERE id = ANY(%s)", ([cid, suid],))


async def test_real_db_concurrent_duplicate_idempotency_checkout(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Two simultaneous POST /api/v1/orders with identical Idempotency-Key -> 1x 201 + 1x 200 replay, 1 order row."""
    settings = get_settings()
    ids = _seed_real_db_fixture()
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)

    app = create_app()
    app.state.engine = app_engine
    app.state.session_factory = create_session_factory(app_engine)
    app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    app.dependency_overrides[get_orders_utc_now] = lambda: FIXED_OPEN_NOW
    assert get_db not in app.dependency_overrides

    tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    payload = {
        "seller_id": str(ids["seller_id"]),
        "fulfilment_type": "PICKUP",
        "contact_phone": "+923001234567",
        "items": [{"listing_id": str(ids["listing_id"]), "quantity": "2.000"}],
    }
    headers = {"Authorization": f"Bearer {tok}", "Idempotency-Key": "conc-idem-burst-1"}

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            r1, r2 = await asyncio.gather(
                client.post("/api/v1/orders", headers=headers, json=payload),
                client.post("/api/v1/orders", headers=headers, json=payload),
            )

        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses == [200, 201], f"Got {r1.status_code}/{r2.status_code}: {r1.text} | {r2.text}"
        replay_resp = r1 if r1.status_code == 200 else r2
        created_resp = r1 if r1.status_code == 201 else r2
        assert replay_resp.headers.get("X-Idempotency-Replay") == "true"
        assert replay_resp.json()["id"] == created_resp.json()["id"]

        # Verify on independent second DB connection: exactly 1 order + 1 OP01 job
        async with verify_engine.connect() as conn:
            order_count = int(
                (
                    await conn.execute(
                        text("SELECT COUNT(*) FROM public.orders WHERE customer_id = :cid"),
                        {"cid": ids["customer_id"]},
                    )
                ).scalar_one()
            )
            job_count = int(
                (
                    await conn.execute(
                        text(
                            """
                            SELECT COUNT(*) FROM public.scheduled_jobs sj
                            JOIN public.orders o ON o.id = sj.order_id
                            WHERE o.customer_id = :cid AND sj.job_type = 'OP01_SELLER_RESPONSE'
                            """
                        ),
                        {"cid": ids["customer_id"]},
                    )
                ).scalar_one()
            )
            assert order_count == 1
            assert job_count == 1
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_fixture(ids)


async def test_real_db_concurrent_deletion_vs_checkout_both_orderings(
    local_es256_keys: LocalES256Keys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deterministic real-DB serialization of account deletion vs checkout in both lock orderings."""
    settings = get_settings()

    async def _noop_cleanup(_result: AnonymizationTxResult, _settings: Settings) -> str:
        return "COMPLETED"

    # --- Ordering A: Deletion acquires Rank 1 lock and commits first -> Checkout sees 403 ACCOUNT_ANONYMIZED ---
    ids_a = _seed_real_db_fixture()
    app_engine_a = create_db_engine(settings)
    verify_engine_a = create_db_engine(settings)
    try:
        app_a = create_app()
        app_a.state.engine = app_engine_a
        app_a.state.session_factory = create_session_factory(app_engine_a)
        app_a.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
        app_a.dependency_overrides[get_orders_utc_now] = lambda: FIXED_OPEN_NOW
        app_a.dependency_overrides[get_external_cleanup_runner] = lambda: _noop_cleanup
        assert get_db not in app_a.dependency_overrides

        del_locked = asyncio.Event()
        checkout_entered = asyncio.Event()
        real_exec_anon = account_api.execute_anonymization_tx
        real_place_order = orders_api.place_order

        async def _sync_anon(*args: Any, **kwargs: Any) -> AnonymizationTxResult:
            res = await real_exec_anon(*args, **kwargs)
            del_locked.set()
            await checkout_entered.wait()
            return res

        async def _sync_place(*args: Any, **kwargs: Any) -> Any:
            checkout_entered.set()
            return await real_place_order(*args, **kwargs)

        monkeypatch.setattr(account_api, "execute_anonymization_tx", _sync_anon)
        monkeypatch.setattr(orders_api, "place_order", _sync_place)

        tok_a = local_es256_keys.mint_token(sub=str(ids_a["customer_id"]))
        payload_a = {
            "seller_id": str(ids_a["seller_id"]),
            "fulfilment_type": "PICKUP",
            "contact_phone": "+923001234567",
            "items": [{"listing_id": str(ids_a["listing_id"]), "quantity": "1.000"}],
        }

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_a), base_url="http://test") as client:
            async def _run_checkout_a() -> httpx.Response:
                await del_locked.wait()
                return await client.post(
                    "/api/v1/orders",
                    headers={"Authorization": f"Bearer {tok_a}", "Idempotency-Key": "race-a-1"},
                    json=payload_a,
                )

            r_del_a, r_ord_a = await asyncio.gather(
                client.post("/api/v1/account/deletion-request", headers={"Authorization": f"Bearer {tok_a}"}),
                _run_checkout_a(),
            )

        assert r_del_a.status_code == 200, r_del_a.text
        assert r_ord_a.status_code == 403, r_ord_a.text
        assert r_ord_a.json()["error"]["code"] == "ACCOUNT_ANONYMIZED"

        async with verify_engine_a.connect() as conn:
            cnt = int(
                (
                    await conn.execute(
                        text("SELECT COUNT(*) FROM public.orders WHERE customer_id = :cid"),
                        {"cid": ids_a["customer_id"]},
                    )
                ).scalar_one()
            )
            assert cnt == 0
    finally:
        monkeypatch.undo()
        await app_engine_a.dispose()
        await verify_engine_a.dispose()
        _purge_real_db_fixture(ids_a)

    # --- Ordering B: Checkout acquires Rank 1 lock and commits first -> Deletion sees 409 DELETION_BLOCKED ---
    ids_b = _seed_real_db_fixture()
    app_engine_b = create_db_engine(settings)
    verify_engine_b = create_db_engine(settings)
    try:
        app_b = create_app()
        app_b.state.engine = app_engine_b
        app_b.state.session_factory = create_session_factory(app_engine_b)
        app_b.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
        app_b.dependency_overrides[get_orders_utc_now] = lambda: FIXED_OPEN_NOW
        app_b.dependency_overrides[get_external_cleanup_runner] = lambda: _noop_cleanup
        assert get_db not in app_b.dependency_overrides

        checkout_locked = asyncio.Event()
        del_entered = asyncio.Event()
        real_exec_anon_b = account_api.execute_anonymization_tx
        real_place_order_b = orders_api.place_order

        async def _sync_place_b(*args: Any, **kwargs: Any) -> Any:
            res = await real_place_order_b(*args, **kwargs)
            checkout_locked.set()
            await del_entered.wait()
            return res

        async def _sync_anon_b(*args: Any, **kwargs: Any) -> AnonymizationTxResult:
            del_entered.set()
            return await real_exec_anon_b(*args, **kwargs)

        monkeypatch.setattr(orders_api, "place_order", _sync_place_b)
        monkeypatch.setattr(account_api, "execute_anonymization_tx", _sync_anon_b)

        tok_b = local_es256_keys.mint_token(sub=str(ids_b["customer_id"]))
        payload_b = {
            "seller_id": str(ids_b["seller_id"]),
            "fulfilment_type": "PICKUP",
            "contact_phone": "+923001234567",
            "items": [{"listing_id": str(ids_b["listing_id"]), "quantity": "1.000"}],
        }

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_b), base_url="http://test") as client:
            async def _run_del_b() -> httpx.Response:
                await checkout_locked.wait()
                return await client.post(
                    "/api/v1/account/deletion-request",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )

            r_ord_b, r_del_b = await asyncio.gather(
                client.post(
                    "/api/v1/orders",
                    headers={"Authorization": f"Bearer {tok_b}", "Idempotency-Key": "race-b-1"},
                    json=payload_b,
                ),
                _run_del_b(),
            )

        assert r_ord_b.status_code == 201, r_ord_b.text
        created_oid = r_ord_b.json()["id"]
        assert r_del_b.status_code == 409, r_del_b.text
        err_b = r_del_b.json()["error"]
        assert err_b["code"] == "DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES"
        assert created_oid in err_b["details"]["blocking_order_ids"]

        async with verify_engine_b.connect() as conn:
            anon_at = (
                await conn.execute(
                    text("SELECT anonymized_at FROM public.user_profiles WHERE id = :cid"),
                    {"cid": ids_b["customer_id"]},
                )
            ).scalar_one()
            assert anon_at is None
    finally:
        monkeypatch.undo()
        await app_engine_b.dispose()
        await verify_engine_b.dispose()
        _purge_real_db_fixture(ids_b)


# ---------------------------------------------------------------------------
# 7. Auditor Hardening: Unicode phone, NaN/Inf/sub-precision, overflow, slots/pickup,
#    idempotency parity on slots/pickup, and non-zero platform_settings
# ---------------------------------------------------------------------------


async def test_checkout_numeric_unicode_overflow_slot_pickup_idempotency_and_platform_settings(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    _, seller_id, cat_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        default_delivery_fee_pkr=Decimal("50.00"),
        min_order_amount_pkr=None,
    )
    lid_small = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Mint",
        price_pkr=Decimal("10.00"),
        stock_mode="TOGGLE",
        stock_qty=None,
    )
    lid_hi1 = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Bulk Saffron A",
        price_pkr=Decimal("60000.00"),
        stock_mode="TOGGLE",
        stock_qty=None,
    )
    lid_hi2 = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Bulk Saffron B",
        price_pkr=Decimal("60000.00"),
        stock_mode="TOGGLE",
        stock_qty=None,
    )
    lid_near_cap = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Near Cap Bulk",
        price_pkr=Decimal("99999.99"),
        stock_mode="TOGGLE",
        stock_qty=None,
    )
    addr_id = await _seed_address(
        db_rollback_session, user_id=customer_id, city_id=city_id, area_id=areas[0]
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    tok = local_es256_keys.mint_token(sub=str(customer_id))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. Unicode digits in phone -> 422 VALIDATION_ERROR
        for idx, bad_phone in enumerate(("+923۰۰۰۰۰۰۰۰۰", "03۰۰1234567")):
            limiter.reset()
            r_uni = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": f"uni-{idx}"},
                json={
                    "seller_id": str(seller_id),
                    "fulfilment_type": "PICKUP",
                    "contact_phone": bad_phone,
                    "items": [{"listing_id": str(lid_small), "quantity": "1.000"}],
                },
            )
            assert r_uni.status_code == 422, f"Expected 422 for {bad_phone}, got {r_uni.status_code}"
            assert r_uni.json()["error"]["code"] == "VALIDATION_ERROR"

        # 2. NaN, Infinity, -Infinity, and sub-precision 0.0004 -> 422 VALIDATION_ERROR
        for bad_qty in ("NaN", "Infinity", "-Infinity", "0.0004"):
            limiter.reset()
            r_qty = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": f"qty-{bad_qty}"},
                json={
                    "seller_id": str(seller_id),
                    "fulfilment_type": "PICKUP",
                    "contact_phone": "+923001234567",
                    "items": [{"listing_id": str(lid_small), "quantity": bad_qty}],
                },
            )
            assert r_qty.status_code == 422, f"Expected 422 for qty={bad_qty}, got {r_qty.status_code}"
            assert r_qty.json()["error"]["code"] == "VALIDATION_ERROR"

        # 3. Aggregated duplicate listing_id quantity > 9999999.999 -> 422 VALIDATION_ERROR
        limiter.reset()
        r_agg_over = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "agg-over"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [
                    {"listing_id": str(lid_small), "quantity": "6000000.000"},
                    {"listing_id": str(lid_small), "quantity": "5000000.000"},
                ],
            },
        )
        assert r_agg_over.status_code == 422
        assert r_agg_over.json()["error"]["code"] == "VALIDATION_ERROR"
        assert r_agg_over.json()["error"]["details"]["reason"] == "INVALID_ITEM_QUANTITY"

        # 4. AMOUNT_OVERFLOW: line_total > 99999999.99
        limiter.reset()
        r_line_over = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "line-over"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_hi1), "quantity": "2000.000"}],  # 120,000,000.00
            },
        )
        assert r_line_over.status_code == 422
        assert r_line_over.json()["error"]["details"]["reason"] == "AMOUNT_OVERFLOW"

        # 5. AMOUNT_OVERFLOW: items_subtotal_pkr > 99999999.99 (each line <= cap, sum > cap)
        limiter.reset()
        r_sub_over = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "sub-over"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "contact_phone": "+923001234567",
                "items": [
                    {"listing_id": str(lid_hi1), "quantity": "1000.000"},  # 60,000,000.00
                    {"listing_id": str(lid_hi2), "quantity": "1000.000"},  # 60,000,000.00
                ],
            },
        )
        assert r_sub_over.status_code == 422
        assert r_sub_over.json()["error"]["details"]["reason"] == "AMOUNT_OVERFLOW"

        # 6. AMOUNT_OVERFLOW: total_cod_due_pkr > 99999999.99 (subtotal 99,999,990.00 + delivery 50.00)
        limiter.reset()
        r_tot_over = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "tot-over"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "DELIVERY",
                "delivery_address_id": str(addr_id),
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_near_cap), "quantity": "1000.000"}],
            },
        )
        assert r_tot_over.status_code == 422
        assert r_tot_over.json()["error"]["details"]["reason"] == "AMOUNT_OVERFLOW"

        # 7. IMMEDIATE with scheduled_slot_start/end -> 422
        limiter.reset()
        r_imm_slot = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "imm-slot"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "schedule_type": "IMMEDIATE",
                "scheduled_slot_start": "2026-12-09T09:00:00Z",
                "scheduled_slot_end": "2026-12-09T10:00:00Z",
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_small), "quantity": "1.000"}],
            },
        )
        assert r_imm_slot.status_code == 422
        assert r_imm_slot.json()["error"]["details"]["reason"] == "IMMEDIATE_ORDER_CANNOT_HAVE_SLOTS"

        # 8. PICKUP with delivery_address_id -> 422
        limiter.reset()
        r_pick_addr = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "pick-addr"},
            json={
                "seller_id": str(seller_id),
                "fulfilment_type": "PICKUP",
                "delivery_address_id": str(addr_id),
                "contact_phone": "+923001234567",
                "items": [{"listing_id": str(lid_small), "quantity": "1.000"}],
            },
        )
        assert r_pick_addr.status_code == 422
        assert r_pick_addr.json()["error"]["details"]["reason"] == "PICKUP_ADDRESS_NOT_ALLOWED"

        # 9. Non-zero platform_settings (fee + commission bps with ROUND_HALF_UP .005 boundary)
        #    subtotal = 10.00, commission_rate_bps = 255 -> 10.00 * 255 / 10000 = 0.255 -> 0.26 (ROUND_HALF_UP)
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.platform_settings
                SET default_platform_fee_pkr = 12.50,
                    default_commission_rate_bps = 255
                WHERE singleton_key = 'default'
                """
            )
        )
        limiter.reset()
        pickup_base = {
            "seller_id": str(seller_id),
            "fulfilment_type": "PICKUP",
            "contact_phone": "+923001234567",
            "items": [{"listing_id": str(lid_small), "quantity": "1.000"}],
        }
        r_ps = await client.post(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "ps-pickup-1"},
            json=pickup_base,
        )
        assert r_ps.status_code == 201, r_ps.text
        ps_body = r_ps.json()
        assert Decimal(ps_body["items_subtotal_pkr"]) == Decimal("10.00")
        assert Decimal(ps_body["platform_fee_pkr"]) == Decimal("12.50")
        assert ps_body["commission_rate_bps"] == 255
        assert Decimal(ps_body["commission_amount_pkr"]) == Decimal("0.26")
        assert Decimal(ps_body["total_cod_due_pkr"]) == Decimal("22.50")

        # 10. 409 IDEMPOTENCY_CONFLICT when retrying valid PICKUP key with injected slots or delivery_address_id
        for conflict_payload in (
            {**pickup_base, "scheduled_slot_start": "2026-12-09T09:00:00Z"},
            {**pickup_base, "scheduled_slot_end": "2026-12-09T10:00:00Z"},
            {**pickup_base, "delivery_address_id": str(addr_id)},
        ):
            limiter.reset()
            rc = await client.post(
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "ps-pickup-1"},
                json=conflict_payload,
            )
            assert rc.status_code == 409, f"Expected 409 for {conflict_payload}, got {rc.status_code}: {rc.text}"
            assert rc.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


# ---------------------------------------------------------------------------
# 8. Real-DB Concurrency Test: Simultaneous 3-PLACED Cap Enforcement
# ---------------------------------------------------------------------------


async def test_real_db_concurrent_max_three_placed_orders_cap(
    local_es256_keys: LocalES256Keys,
) -> None:
    """With 2 committed PLACED orders, 2 simultaneous checkouts -> 1x 201 + 1x 409 MAX_OPEN_ORDERS_REACHED, 3 total."""
    settings = get_settings()
    ids = _seed_real_db_fixture()
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)

    app = create_app()
    app.state.engine = app_engine
    app.state.session_factory = create_session_factory(app_engine)
    app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    app.dependency_overrides[get_orders_utc_now] = lambda: FIXED_OPEN_NOW
    assert get_db not in app.dependency_overrides

    tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    payload = {
        "seller_id": str(ids["seller_id"]),
        "fulfilment_type": "PICKUP",
        "contact_phone": "+923001234567",
        "items": [{"listing_id": str(ids["listing_id"]), "quantity": "1.000"}],
    }

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Seed 2 committed PLACED orders via the real endpoint
            for i in range(2):
                r_seed = await client.post(
                    "/api/v1/orders",
                    headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": f"conc-cap-seed-{i}"},
                    json=payload,
                )
                assert r_seed.status_code == 201, r_seed.text

            # Fire 2 simultaneous checkouts with distinct Idempotency-Keys
            r1, r2 = await asyncio.gather(
                client.post(
                    "/api/v1/orders",
                    headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "conc-cap-race-a"},
                    json=payload,
                ),
                client.post(
                    "/api/v1/orders",
                    headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "conc-cap-race-b"},
                    json=payload,
                ),
            )

        assert sorted([r1.status_code, r2.status_code]) == [201, 409], (
            f"Expected [201, 409], got {r1.status_code}/{r2.status_code}: {r1.text} | {r2.text}"
        )
        conflict_resp = r1 if r1.status_code == 409 else r2
        assert conflict_resp.json()["error"]["code"] == "MAX_OPEN_ORDERS_REACHED"
        assert conflict_resp.json()["error"]["details"] == {"active_placed_count": 3, "max_allowed": 3}

        async with verify_engine.connect() as conn:
            placed_count = int(
                (
                    await conn.execute(
                        text(
                            "SELECT COUNT(*) FROM public.orders "
                            "WHERE customer_id = :cid AND order_status = 'PLACED'"
                        ),
                        {"cid": ids["customer_id"]},
                    )
                ).scalar_one()
            )
            assert placed_count == 3
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_fixture(ids)


# ---------------------------------------------------------------------------
# 9. Real-DB Concurrency Test: Seller Deletion vs Checkout (Both Orderings)
# ---------------------------------------------------------------------------


async def test_real_db_concurrent_seller_deletion_vs_checkout_both_orderings(
    local_es256_keys: LocalES256Keys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deterministic real-DB serialization of seller deletion (Rank 2 FOR UPDATE) vs checkout (Rank 2 FOR SHARE)."""
    settings = get_settings()

    async def _noop_cleanup(_result: AnonymizationTxResult, _settings: Settings) -> str:
        return "COMPLETED"

    # --- Ordering A: Seller deletion commits first -> Checkout sees deleted_at IS NOT NULL -> 404 RESOURCE_NOT_FOUND ---
    ids_a = _seed_real_db_fixture()
    app_engine_a = create_db_engine(settings)
    verify_engine_a = create_db_engine(settings)
    try:
        app_a = create_app()
        app_a.state.engine = app_engine_a
        app_a.state.session_factory = create_session_factory(app_engine_a)
        app_a.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
        app_a.dependency_overrides[get_orders_utc_now] = lambda: FIXED_OPEN_NOW
        app_a.dependency_overrides[get_external_cleanup_runner] = lambda: _noop_cleanup
        assert get_db not in app_a.dependency_overrides

        seller_del_locked = asyncio.Event()
        checkout_entered = asyncio.Event()
        real_exec_anon_a = account_api.execute_anonymization_tx
        real_place_order_a = orders_api.place_order

        async def _sync_seller_anon_a(*args: Any, **kwargs: Any) -> AnonymizationTxResult:
            res = await real_exec_anon_a(*args, **kwargs)
            seller_del_locked.set()
            await checkout_entered.wait()
            return res

        async def _sync_checkout_a(*args: Any, **kwargs: Any) -> Any:
            checkout_entered.set()
            return await real_place_order_a(*args, **kwargs)

        monkeypatch.setattr(account_api, "execute_anonymization_tx", _sync_seller_anon_a)
        monkeypatch.setattr(orders_api, "place_order", _sync_checkout_a)

        seller_tok_a = local_es256_keys.mint_token(sub=str(ids_a["seller_uid"]))
        cust_tok_a = local_es256_keys.mint_token(sub=str(ids_a["customer_id"]))
        payload_a = {
            "seller_id": str(ids_a["seller_id"]),
            "fulfilment_type": "PICKUP",
            "contact_phone": "+923001234567",
            "items": [{"listing_id": str(ids_a["listing_id"]), "quantity": "1.000"}],
        }

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_a), base_url="http://test") as client:
            async def _run_checkout_a() -> httpx.Response:
                await seller_del_locked.wait()
                return await client.post(
                    "/api/v1/orders",
                    headers={"Authorization": f"Bearer {cust_tok_a}", "Idempotency-Key": "sel-race-a"},
                    json=payload_a,
                )

            r_del_a, r_ord_a = await asyncio.gather(
                client.post("/api/v1/account/deletion-request", headers={"Authorization": f"Bearer {seller_tok_a}"}),
                _run_checkout_a(),
            )

        assert r_del_a.status_code == 200, r_del_a.text
        assert r_ord_a.status_code == 404, r_ord_a.text
        assert r_ord_a.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

        async with verify_engine_a.connect() as conn:
            cnt = int(
                (
                    await conn.execute(
                        text("SELECT COUNT(*) FROM public.orders WHERE seller_id = :sid"),
                        {"sid": ids_a["seller_id"]},
                    )
                ).scalar_one()
            )
            assert cnt == 0
    finally:
        monkeypatch.undo()
        await app_engine_a.dispose()
        await verify_engine_a.dispose()
        _purge_real_db_fixture(ids_a)

    # --- Ordering B: Checkout commits PLACED order first -> Seller deletion sees 409 DELETION_BLOCKED ---
    ids_b = _seed_real_db_fixture()
    app_engine_b = create_db_engine(settings)
    verify_engine_b = create_db_engine(settings)
    try:
        app_b = create_app()
        app_b.state.engine = app_engine_b
        app_b.state.session_factory = create_session_factory(app_engine_b)
        app_b.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
        app_b.dependency_overrides[get_orders_utc_now] = lambda: FIXED_OPEN_NOW
        app_b.dependency_overrides[get_external_cleanup_runner] = lambda: _noop_cleanup
        assert get_db not in app_b.dependency_overrides

        checkout_locked = asyncio.Event()
        seller_del_entered = asyncio.Event()
        real_exec_anon_b = account_api.execute_anonymization_tx
        real_place_order_b = orders_api.place_order

        async def _sync_checkout_b(*args: Any, **kwargs: Any) -> Any:
            res = await real_place_order_b(*args, **kwargs)
            checkout_locked.set()
            await seller_del_entered.wait()
            return res

        async def _sync_seller_anon_b(*args: Any, **kwargs: Any) -> AnonymizationTxResult:
            seller_del_entered.set()
            return await real_exec_anon_b(*args, **kwargs)

        monkeypatch.setattr(orders_api, "place_order", _sync_checkout_b)
        monkeypatch.setattr(account_api, "execute_anonymization_tx", _sync_seller_anon_b)

        seller_tok_b = local_es256_keys.mint_token(sub=str(ids_b["seller_uid"]))
        cust_tok_b = local_es256_keys.mint_token(sub=str(ids_b["customer_id"]))
        payload_b = {
            "seller_id": str(ids_b["seller_id"]),
            "fulfilment_type": "PICKUP",
            "contact_phone": "+923001234567",
            "items": [{"listing_id": str(ids_b["listing_id"]), "quantity": "1.000"}],
        }

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_b), base_url="http://test") as client:
            async def _run_seller_del_b() -> httpx.Response:
                await checkout_locked.wait()
                return await client.post(
                    "/api/v1/account/deletion-request",
                    headers={"Authorization": f"Bearer {seller_tok_b}"},
                )

            r_ord_b, r_del_b = await asyncio.gather(
                client.post(
                    "/api/v1/orders",
                    headers={"Authorization": f"Bearer {cust_tok_b}", "Idempotency-Key": "sel-race-b"},
                    json=payload_b,
                ),
                _run_seller_del_b(),
            )

        assert r_ord_b.status_code == 201, r_ord_b.text
        created_oid = r_ord_b.json()["id"]
        assert r_del_b.status_code == 409, r_del_b.text
        err_b = r_del_b.json()["error"]
        assert err_b["code"] == "DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES"
        assert created_oid in err_b["details"]["blocking_order_ids"]

        async with verify_engine_b.connect() as conn:
            seller_anon = (
                await conn.execute(
                    text("SELECT anonymized_at FROM public.seller_profiles WHERE id = :sid"),
                    {"sid": ids_b["seller_id"]},
                )
            ).scalar_one()
            assert seller_anon is None
    finally:
        monkeypatch.undo()
        await app_engine_b.dispose()
        await verify_engine_b.dispose()
        _purge_real_db_fixture(ids_b)
