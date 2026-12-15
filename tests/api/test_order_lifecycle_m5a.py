"""Integration & real-DB concurrency tests for Milestone 5a:
Seller accept/reject/start-preparing/ready-for-pickup/dispatch + Customer free cancel (`06` §8.1, §8.3).
"""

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

from app.api.v1.orders import get_utc_now as get_orders_utc_now
from app.api.v1.seller_orders import get_utc_now as get_seller_orders_utc_now
from app.core.config import get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.core.rate_limit import limiter
from app.main import create_app
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

# Wednesday 2026-12-09 07:00:00Z = 12:00:00 PKT (shop open 08:00-22:00)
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
        async with session.begin_nested():
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_orders_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_seller_orders_utc_now] = lambda: fixed_now
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Test User",
    contact_phone: str = "+923001234567",
) -> uuid.UUID:
    uid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
            VALUES (:uid, :full_name, :email, :phone, 'en')
            """
        ),
        {
            "uid": uid,
            "full_name": full_name,
            "email": f"{uid}@m5a.local",
            "phone": contact_phone,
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
    ).mappings().first()
    assert row is not None
    return row["city_id"], row["area_id"]


async def _seed_seller(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    verification_status: str = "VERIFIED_ACTIVE",
    shop_name_en: str = "M5a Fresh Mart",
    shop_name_ur: str = "تازہ مارٹ",
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    seller_uid = await _seed_user(session, roles=("customer", "seller"), full_name="Seller Owner")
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
                    'Seller Owner', '+923009998877', 'Main Bazaar',
                    31.4102, 73.1086, :status, TRUE,
                    TRUE, TRUE,
                    50.00, NULL, 10.00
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
                "status": verification_status,
            },
        )
    ).scalar_one()

    await session.execute(
        text("INSERT INTO public.seller_service_areas (seller_id, area_id) VALUES (:sid, :area_id)"),
        {"sid": sid, "area_id": area_id},
    )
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
                    price_pkr, unit_type, stock_mode, stock_qty,
                    seller_is_available, moderation_status
                )
                VALUES (
                    :sid, :cat_id, :title_en, :title_ur,
                    :price_pkr, 'kg', :stock_mode, :stock_qty,
                    :avail, :mod_status
                )
                RETURNING id
                """
            ),
            {
                "sid": seller_id,
                "cat_id": category_id,
                "title_en": title_en,
                "title_ur": title_ur,
                "price_pkr": price_pkr,
                "stock_mode": stock_mode,
                "stock_qty": stock_qty,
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
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.user_addresses (
                    user_id, city_id, area_id, label, street_address, landmark, lat, lng, is_default
                )
                VALUES (
                    :uid, :city_id, :area_id, 'Home', 'House 12, Street 4', 'Near Park',
                    31.4120, 73.1100, TRUE
                )
                RETURNING id
                """
            ),
            {"uid": user_id, "city_id": city_id, "area_id": area_id},
        )
    ).scalar_one()


async def _place_order_via_api(
    client: httpx.AsyncClient,
    *,
    cust_tok: str,
    seller_id: uuid.UUID,
    fulfilment_type: str,
    items: list[dict[str, str]],
    delivery_address_id: uuid.UUID | None = None,
    idem_key: str | None = None,
) -> dict[str, Any]:
    limiter.reset()
    body: dict[str, Any] = {
        "seller_id": str(seller_id),
        "fulfilment_type": fulfilment_type,
        "contact_phone": "+923001234567",
        "items": items,
    }
    if delivery_address_id is not None:
        body["delivery_address_id"] = str(delivery_address_id)
    r = await client.post(
        "/api/v1/orders",
        headers={
            "Authorization": f"Bearer {cust_tok}",
            "Idempotency-Key": idem_key or f"m5a-{uuid.uuid4()}",
        },
        json=body,
    )
    assert r.status_code == 201, f"Order placement failed: {r.status_code} {r.text}"
    return r.json()


# ---------------------------------------------------------------------------
# 1. Happy Paths: DELIVERY full lifecycle + TOGGLE + exact-zero NUMERICAL
# ---------------------------------------------------------------------------


async def test_delivery_full_lifecycle_accept_prepare_dispatch_and_stock_reserve(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session, full_name="Ali Customer")
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    addr_id = await _seed_address(
        db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id
    )
    lid_num = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Tomato",
        stock_mode="NUMERICAL",
        stock_qty=Decimal("5.000"),
    )
    lid_tog = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Coriander",
        stock_mode="TOGGLE",
        stock_qty=None,
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        order = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            delivery_address_id=addr_id,
            items=[
                {"listing_id": str(lid_num), "quantity": "5.000"},
                {"listing_id": str(lid_tog), "quantity": "2.000"},
            ],
        )
        oid = order["id"]

        # Accept with eta_minutes=45 (depletes NUMERICAL stock to exactly 0.000 without flipping seller_is_available)
        limiter.reset()
        r_acc = await client.post(
            f"/api/v1/seller/orders/{oid}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"eta_minutes": 45},
        )
        assert r_acc.status_code == 200, r_acc.text
        acc = r_acc.json()
        assert acc["order_status"] == "ACCEPTED"
        assert acc["payment_status"] == "COD_PENDING"
        assert acc["delivery_status"] == "NOT_STARTED"
        assert acc["accepted_at"] is not None
        assert acc["stock_reserved_at"] is not None
        assert datetime.fromisoformat(acc["promised_eta_at"]) == FIXED_NOW + timedelta(minutes=45)
        assert len(acc["stock_movements"]) == 1
        assert acc["stock_movements"][0]["movement_type"] == "RESERVE"
        assert acc["stock_movements"][0]["listing_id"] == str(lid_num)
        assert Decimal(acc["stock_movements"][0]["quantity_delta"]) == Decimal("-5.000")
        assert acc["stock_movements"][0]["operation_id"] is None
        assert acc["stock_movements"][0]["reversed_movement_id"] is None

        # Verify NUMERICAL stock_qty == 0.000 and seller_is_available is STILL TRUE
        num_row = (
            await db_rollback_session.execute(
                text("SELECT stock_qty, seller_is_available FROM public.seller_listings WHERE id = :id"),
                {"id": lid_num},
            )
        ).mappings().one()
        assert Decimal(num_row["stock_qty"]) == Decimal("0.000")
        assert num_row["seller_is_available"] is True

        # Verify TOGGLE listing untouched
        tog_row = (
            await db_rollback_session.execute(
                text("SELECT stock_qty, seller_is_available FROM public.seller_listings WHERE id = :id"),
                {"id": lid_tog},
            )
        ).mappings().one()
        assert tog_row["stock_qty"] is None
        assert tog_row["seller_is_available"] is True

        # Verify OP01 cancelled and OP07 scheduled at promised_eta_at + 15m
        jobs = (
            await db_rollback_session.execute(
                text("SELECT job_type, status, run_at FROM public.scheduled_jobs WHERE order_id = :oid ORDER BY created_at ASC"),
                {"oid": uuid.UUID(oid)},
            )
        ).mappings().all()
        by_type = {j["job_type"]: j for j in jobs}
        assert by_type["OP01_SELLER_RESPONSE"]["status"] == "CANCELLED"
        assert by_type["OP07_MISSED_SLOT_CHECK"]["status"] == "PENDING"
        assert by_type["OP07_MISSED_SLOT_CHECK"]["run_at"] == FIXED_NOW + timedelta(minutes=60)

        # Idempotent replay of accept -> 200, still 1 RESERVE row, stock stays 0.000
        limiter.reset()
        r_acc2 = await client.post(
            f"/api/v1/seller/orders/{oid}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"eta_minutes": 45},
        )
        assert r_acc2.status_code == 200
        assert len(r_acc2.json()["stock_movements"]) == 1
        assert len(r_acc2.json()["status_history"]) == 2  # PLACED + ACCEPTED

        # Start preparing
        limiter.reset()
        r_prep = await client.post(
            f"/api/v1/seller/orders/{oid}/start-preparing",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_prep.status_code == 200, r_prep.text
        assert r_prep.json()["order_status"] == "PREPARING"
        assert r_prep.json()["preparing_started_at"] is not None

        # Idempotent replay of start-preparing
        limiter.reset()
        r_prep2 = await client.post(
            f"/api/v1/seller/orders/{oid}/start-preparing",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_prep2.status_code == 200
        assert len(r_prep2.json()["status_history"]) == 3

        # Dispatch
        limiter.reset()
        r_disp = await client.post(
            f"/api/v1/seller/orders/{oid}/dispatch",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_disp.status_code == 200, r_disp.text
        disp = r_disp.json()
        assert disp["order_status"] == "OUT_FOR_DELIVERY"
        assert disp["delivery_status"] == "DISPATCHED_BY_SELLER"
        assert disp["dispatched_at"] is not None
        assert len(disp["status_history"]) == 4

        # Idempotent replay of dispatch
        limiter.reset()
        r_disp2 = await client.post(
            f"/api/v1/seller/orders/{oid}/dispatch",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_disp2.status_code == 200
        assert len(r_disp2.json()["status_history"]) == 4

        # Verify bilingual notifications + outbox for ORDER_ACCEPTED, ORDER_PREPARING, ORDER_OUT_FOR_DELIVERY
        notifs = (
            await db_rollback_session.execute(
                text(
                    """
                    SELECT n.idempotency_key, o.status AS outbox_status
                    FROM public.notifications n
                    JOIN public.notification_outbox o ON o.notification_id = n.id
                    WHERE n.order_id = :oid AND n.target_role = 'customer'
                    """
                ),
                {"oid": uuid.UUID(oid)},
            )
        ).mappings().all()
        keys = {r["idempotency_key"] for r in notifs}
        assert f"order:{oid}:ORDER_ACCEPTED:1:user:{customer_id}:customer" in keys
        assert f"order:{oid}:ORDER_PREPARING:1:user:{customer_id}:customer" in keys
        assert f"order:{oid}:ORDER_OUT_FOR_DELIVERY:1:user:{customer_id}:customer" in keys
        assert all(r["outbox_status"] == "PENDING" for r in notifs)


# ---------------------------------------------------------------------------
# 2. Happy Path: PICKUP lifecycle + Reject
# ---------------------------------------------------------------------------


async def test_pickup_lifecycle_and_reject_happy_paths(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    lid = await _add_listing(
        db_rollback_session, seller_id=seller_id, category_id=cat_id, stock_qty=Decimal("10.000")
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # PICKUP order -> accept (no eta_minutes required) -> start-preparing -> ready-for-pickup
        o1 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(lid), "quantity": "2.000"}],
        )
        oid1 = o1["id"]

        limiter.reset()
        r_acc = await client.post(
            f"/api/v1/seller/orders/{oid1}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_acc.status_code == 200, r_acc.text
        assert r_acc.json()["promised_eta_at"] is None

        # Zero OP07 scheduled for PICKUP
        op07_cnt = int(
            (
                await db_rollback_session.execute(
                    text(
                        "SELECT COUNT(*) FROM public.scheduled_jobs "
                        "WHERE order_id = :oid AND job_type = 'OP07_MISSED_SLOT_CHECK'"
                    ),
                    {"oid": uuid.UUID(oid1)},
                )
            ).scalar_one()
        )
        assert op07_cnt == 0

        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid1}/start-preparing",
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200

        limiter.reset()
        r_rfp = await client.post(
            f"/api/v1/seller/orders/{oid1}/ready-for-pickup",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_rfp.status_code == 200, r_rfp.text
        rfp = r_rfp.json()
        assert rfp["order_status"] == "READY_FOR_PICKUP"
        assert rfp["delivery_status"] == "AWAITING_PICKUP"
        assert rfp["ready_for_pickup_at"] is not None

        # Idempotent replay of ready-for-pickup
        limiter.reset()
        r_rfp2 = await client.post(
            f"/api/v1/seller/orders/{oid1}/ready-for-pickup",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_rfp2.status_code == 200
        assert len(r_rfp2.json()["status_history"]) == 4

        # Second order -> reject
        o2 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(lid), "quantity": "1.000"}],
        )
        oid2 = o2["id"]

        limiter.reset()
        r_rej = await client.post(
            f"/api/v1/seller/orders/{oid2}/reject",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"reason": "  Shop closing early today  "},
        )
        assert r_rej.status_code == 200, r_rej.text
        rej = r_rej.json()
        assert rej["order_status"] == "REJECTED"
        assert rej["payment_status"] == "NOT_APPLICABLE_CANCELLED"
        assert rej["delivery_status"] == "NOT_FULFILLED_CANCELLED"
        assert rej["cancellation_actor"] == "SELLER"
        assert rej["cancellation_reason_code"] is None
        assert rej["cancellation_note"] == "Shop closing early today"
        assert rej["stock_movements"] == []
        rej_history = [h for h in rej["status_history"] if h["to_order_status"] == "REJECTED"]
        assert len(rej_history) == 1
        assert rej_history[0]["note"] == "Shop closing early today"

        # Idempotent replay of reject
        limiter.reset()
        r_rej2 = await client.post(
            f"/api/v1/seller/orders/{oid2}/reject",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"reason": "Another text"},
        )
        assert r_rej2.status_code == 200
        assert len(r_rej2.json()["status_history"]) == 2


# ---------------------------------------------------------------------------
# 3. Dispatch with MISSED_SLOT_REVISED_ETA & revised_eta_minutes
# ---------------------------------------------------------------------------


async def test_dispatch_missed_slot_revised_eta_variants(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    addr_id = await _seed_address(
        db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id
    )
    lid = await _add_listing(db_rollback_session, seller_id=seller_id, category_id=cat_id)

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Order A: revised_eta_minutes rejected when NOT in MISSED_SLOT_REVISED_ETA
        oa = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            delivery_address_id=addr_id,
            items=[{"listing_id": str(lid), "quantity": "1.000"}],
        )
        oid_a = oa["id"]
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_a}/accept",
                headers={"Authorization": f"Bearer {seller_tok}"},
                json={"eta_minutes": 30},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_a}/start-preparing",
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200

        limiter.reset()
        r_bad_rev = await client.post(
            f"/api/v1/seller/orders/{oid_a}/dispatch",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"revised_eta_minutes": 20},
        )
        assert r_bad_rev.status_code == 422
        assert r_bad_rev.json()["error"]["code"] == "VALIDATION_ERROR"
        assert r_bad_rev.json()["error"]["details"]["reason"] == "REVISED_ETA_NOT_APPLICABLE"

        # Put Order A into MISSED_SLOT_REVISED_ETA with missed_slot_flag_count=2 -> 409 MISSED_SLOT_MAX_FLAGS_REACHED
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.orders
                SET delivery_status = 'MISSED_SLOT_REVISED_ETA',
                    missed_slot_flag_count = 2
                WHERE id = :oid
                """
            ),
            {"oid": uuid.UUID(oid_a)},
        )
        limiter.reset()
        r_max_flag = await client.post(
            f"/api/v1/seller/orders/{oid_a}/dispatch",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"revised_eta_minutes": 20},
        )
        assert r_max_flag.status_code == 409
        assert r_max_flag.json()["error"]["code"] == "MISSED_SLOT_MAX_FLAGS_REACHED"

        # Lower flag count to 1 -> dispatch with revised_eta_minutes=25 succeeds and reschedules OP07
        await db_rollback_session.execute(
            text("UPDATE public.orders SET missed_slot_flag_count = 1 WHERE id = :oid"),
            {"oid": uuid.UUID(oid_a)},
        )
        limiter.reset()
        r_ok_rev = await client.post(
            f"/api/v1/seller/orders/{oid_a}/dispatch",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"revised_eta_minutes": 25},
        )
        assert r_ok_rev.status_code == 200, r_ok_rev.text
        assert r_ok_rev.json()["delivery_status"] == "DISPATCHED_BY_SELLER"
        assert datetime.fromisoformat(r_ok_rev.json()["revised_eta_at"]) == FIXED_NOW + timedelta(minutes=25)

        op07_rows = (
            await db_rollback_session.execute(
                text(
                    "SELECT status, run_at FROM public.scheduled_jobs "
                    "WHERE order_id = :oid AND job_type = 'OP07_MISSED_SLOT_CHECK' ORDER BY created_at ASC"
                ),
                {"oid": uuid.UUID(oid_a)},
            )
        ).mappings().all()
        assert len(op07_rows) == 2
        assert op07_rows[0]["status"] == "CANCELLED"
        assert op07_rows[1]["status"] == "PENDING"
        assert op07_rows[1]["run_at"] == FIXED_NOW + timedelta(minutes=40)

        # Order B: MISSED_SLOT_REVISED_ETA, flag_count=1, no pending OP07, dispatch WITHOUT revised_eta_minutes
        ob = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            delivery_address_id=addr_id,
            items=[{"listing_id": str(lid), "quantity": "1.000"}],
        )
        oid_b = ob["id"]
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_b}/accept",
                headers={"Authorization": f"Bearer {seller_tok}"},
                json={"eta_minutes": 30},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_b}/start-preparing",
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.scheduled_jobs
                SET status = 'EXECUTED', executed_at = :ts
                WHERE order_id = :oid AND job_type = 'OP07_MISSED_SLOT_CHECK'
                """
            ),
            {"oid": uuid.UUID(oid_b), "ts": FIXED_NOW},
        )
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.orders
                SET delivery_status = 'MISSED_SLOT_REVISED_ETA',
                    missed_slot_flag_count = 1,
                    revised_eta_at = :rev
                WHERE id = :oid
                """
            ),
            {"oid": uuid.UUID(oid_b), "rev": FIXED_NOW + timedelta(minutes=20)},
        )
        limiter.reset()
        r_disp_b = await client.post(
            f"/api/v1/seller/orders/{oid_b}/dispatch",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_disp_b.status_code == 200, r_disp_b.text
        pending_b = (
            await db_rollback_session.execute(
                text(
                    "SELECT run_at FROM public.scheduled_jobs "
                    "WHERE order_id = :oid AND job_type = 'OP07_MISSED_SLOT_CHECK' AND status = 'PENDING'"
                ),
                {"oid": uuid.UUID(oid_b)},
            )
        ).scalar_one()
        assert pending_b == FIXED_NOW + timedelta(minutes=35)


# ---------------------------------------------------------------------------
# 4. Customer Free Cancel (Branch A), 1-to-1 Restoration (RESERVE + RESERVE_ADJUST,
#    soft-deleted / unavailable listing), Pending Proposal Cancel, & stock_mode lock
# ---------------------------------------------------------------------------


async def test_customer_free_cancel_stock_restoration_and_stock_mode_lock(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    addr_id = await _seed_address(
        db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id
    )
    lid_num = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Onion",
        stock_mode="NUMERICAL",
        stock_qty=Decimal("10.000"),
    )
    lid_softdel = await _add_listing(
        db_rollback_session,
        seller_id=seller_id,
        category_id=cat_id,
        title_en="Garlic",
        stock_mode="NUMERICAL",
        stock_qty=Decimal("5.000"),
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 4a. Cancel PLACED order -> zero stock_movements, stock_restored_at IS NULL, OP01 cancelled
        o_placed = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(lid_num), "quantity": "2.000"}],
        )
        oid_p = o_placed["id"]
        limiter.reset()
        r_cp = await client.post(
            f"/api/v1/orders/{oid_p}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"note": "Ordered by mistake"},
        )
        assert r_cp.status_code == 200, r_cp.text
        cp = r_cp.json()
        assert cp["order_status"] == "CANCELLED"
        assert cp["cancellation_actor"] == "CUSTOMER"
        assert cp["cancellation_reason_code"] == "CUS_CHANGED_MIND_PRE_PREP"
        assert cp["cancellation_note"] == "Ordered by mistake"
        assert cp["stock_restored_at"] is None

        # 4b. Accept order -> stock_mode PATCH blocked with 409 UNRESOLVED_RESERVATIONS_EXIST ->
        #     soft-delete + mark unavailable lid_softdel + add a RESERVE_ADJUST row + pending proposal ->
        #     customer cancel restores BOTH RESERVE and RESERVE_ADJUST 1-to-1, never flips seller_is_available,
        #     cancels pending proposal, and UNLOCKS stock_mode PATCH!
        o_acc = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            delivery_address_id=addr_id,
            items=[
                {"listing_id": str(lid_num), "quantity": "3.000"},
                {"listing_id": str(lid_softdel), "quantity": "2.000"},
            ],
        )
        oid_a = o_acc["id"]

        limiter.reset()
        r_acc = await client.post(
            f"/api/v1/seller/orders/{oid_a}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"eta_minutes": 45},
        )
        assert r_acc.status_code == 200, r_acc.text

        # Stock mode lock interaction: PATCH stock_mode NUMERICAL -> TOGGLE must fail 409 UNRESOLVED_RESERVATIONS_EXIST
        limiter.reset()
        r_lock = await client.patch(
            f"/api/v1/seller/listings/{lid_num}",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"stock_mode": "TOGGLE"},
        )
        assert r_lock.status_code == 409, r_lock.text
        assert r_lock.json()["error"]["code"] == "UNRESOLVED_RESERVATIONS_EXIST"

        # Soft-delete and mark seller_is_available=FALSE on lid_softdel after accept
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.seller_listings
                SET deleted_at = :ts, seller_is_available = FALSE
                WHERE id = :lid
                """
            ),
            {"ts": FIXED_NOW, "lid": lid_softdel},
        )

        # Simulate a RESERVE_ADJUST movement on lid_num (-1.000) + decrement stock_qty by 1.000
        snap_num_id = (
            await db_rollback_session.execute(
                text(
                    "SELECT id FROM public.order_item_snapshots WHERE order_id = :oid AND listing_id = :lid"
                ),
                {"oid": uuid.UUID(oid_a), "lid": lid_num},
            )
        ).scalar_one()
        op_id = uuid.uuid4()
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET stock_qty = stock_qty - 1.000 WHERE id = :lid"),
            {"lid": lid_num},
        )
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.stock_movements (
                    order_id, seller_id, listing_id, order_item_snapshot_id,
                    movement_type, operation_id, quantity_delta, reversed_movement_id, created_at
                )
                VALUES (
                    :oid, :sid, :lid, :snap_id,
                    'RESERVE_ADJUST', :op_id, -1.000, NULL, :ts
                )
                """
            ),
            {
                "oid": uuid.UUID(oid_a),
                "sid": seller_id,
                "lid": lid_num,
                "snap_id": snap_num_id,
                "op_id": op_id,
                "ts": FIXED_NOW,
            },
        )

        # Put order in MODIFICATION_REQUESTED with a PENDING proposal
        prop_id = (
            await db_rollback_session.execute(
                text(
                    """
                    INSERT INTO public.order_change_proposals (
                        order_id, seller_id, proposal_type, origin_state, initiated_by,
                        status, proposed_subtotal_pkr, expires_at
                    )
                    VALUES (
                        :oid, :sid, 'CUSTOMER_MODIFICATION', 'ACCEPTED', :cid,
                        'PENDING', 500.00, :exp
                    )
                    RETURNING id
                    """
                ),
                {
                    "oid": uuid.UUID(oid_a),
                    "sid": seller_id,
                    "cid": customer_id,
                    "exp": FIXED_NOW + timedelta(minutes=10),
                },
            )
        ).scalar_one()
        await db_rollback_session.execute(
            text("UPDATE public.orders SET order_status = 'MODIFICATION_REQUESTED' WHERE id = :oid"),
            {"oid": uuid.UUID(oid_a)},
        )

        # Customer cancels
        limiter.reset()
        r_ca = await client.post(
            f"/api/v1/orders/{oid_a}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_ca.status_code == 200, r_ca.text
        ca = r_ca.json()
        assert ca["order_status"] == "CANCELLED"
        assert ca["stock_restored_at"] is not None
        assert ca["cancellation_reason_code"] == "CUS_CHANGED_MIND_PRE_PREP"

        # Verify proposal cancelled
        prop_row = (
            await db_rollback_session.execute(
                text("SELECT status, responded_at FROM public.order_change_proposals WHERE id = :pid"),
                {"pid": prop_id},
            )
        ).mappings().one()
        assert prop_row["status"] == "CANCELLED"
        assert prop_row["responded_at"] is not None

        # Verify stock restored to original (10.000 for lid_num, 5.000 for lid_softdel) & seller_is_available untouched
        row_num = (
            await db_rollback_session.execute(
                text("SELECT stock_qty, seller_is_available FROM public.seller_listings WHERE id = :lid"),
                {"lid": lid_num},
            )
        ).mappings().one()
        assert Decimal(row_num["stock_qty"]) == Decimal("10.000")

        row_sd = (
            await db_rollback_session.execute(
                text("SELECT stock_qty, seller_is_available FROM public.seller_listings WHERE id = :lid"),
                {"lid": lid_softdel},
            )
        ).mappings().one()
        assert Decimal(row_sd["stock_qty"]) == Decimal("5.000")
        assert row_sd["seller_is_available"] is False  # NEVER flipped!

        # Verify 1-to-1 RESTORE & RESTORE_ADJUST movements
        movs = (
            await db_rollback_session.execute(
                text(
                    "SELECT id, movement_type, operation_id, quantity_delta, reversed_movement_id "
                    "FROM public.stock_movements WHERE order_id = :oid"
                ),
                {"oid": uuid.UUID(oid_a)},
            )
        ).mappings().all()
        reversals = [m for m in movs if m["movement_type"] in ("RESTORE", "RESTORE_ADJUST")]
        assert len(reversals) == 3  # 2 RESERVE + 1 RESERVE_ADJUST
        adj_rev = [m for m in reversals if m["movement_type"] == "RESTORE_ADJUST"]
        assert len(adj_rev) == 1
        assert adj_rev[0]["operation_id"] == op_id
        assert Decimal(adj_rev[0]["quantity_delta"]) == Decimal("1.000")

        # Idempotent replay of cancel -> 200, no duplicate reversals, stock still 10.000
        limiter.reset()
        r_ca2 = await client.post(
            f"/api/v1/orders/{oid_a}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_ca2.status_code == 200
        row_num2 = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": lid_num},
            )
        ).scalar_one()
        assert Decimal(row_num2) == Decimal("10.000")

        # Stock mode lock now UNLOCKED: PATCH stock_mode NUMERICAL -> TOGGLE succeeds!
        limiter.reset()
        r_unlock = await client.patch(
            f"/api/v1/seller/listings/{lid_num}",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"stock_mode": "TOGGLE"},
        )
        assert r_unlock.status_code == 200, r_unlock.text
        assert r_unlock.json()["stock_mode"] == "TOGGLE"

        # 4c. Missed-slot free cancel from PREPARING -> CUS_MISSED_DELIVERY_SLOT
        o_ms = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            delivery_address_id=addr_id,
            items=[{"listing_id": str(lid_num), "quantity": "1.000"}],
        )
        oid_ms = o_ms["id"]
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_ms}/accept",
                headers={"Authorization": f"Bearer {seller_tok}"},
                json={"eta_minutes": 30},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_ms}/start-preparing",
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        await db_rollback_session.execute(
            text("UPDATE public.orders SET delivery_status = 'MISSED_SLOT_REVISED_ETA' WHERE id = :oid"),
            {"oid": uuid.UUID(oid_ms)},
        )
        limiter.reset()
        r_cms = await client.post(
            f"/api/v1/orders/{oid_ms}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_cms.status_code == 200, r_cms.text
        assert r_cms.json()["cancellation_reason_code"] == "CUS_MISSED_DELIVERY_SLOT"


# ---------------------------------------------------------------------------
# 5. Auth / 403 / 404 & Failure Paths / State & Sub-Workflow Guards
# ---------------------------------------------------------------------------


async def test_auth_ownership_404_and_state_matrix_guards(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    other_customer_id = await _seed_user(db_rollback_session)
    non_customer_id = await _seed_user(
        db_rollback_session, roles=("operational_admin",), full_name="Op Admin Only"
    )
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    other_seller_uid, _, _ = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, shop_name_en="Other Shop"
    )
    susp_seller_uid, _, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="SUSPENDED",
        shop_name_en="Suspended Shop",
    )
    addr_id = await _seed_address(
        db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id
    )
    lid = await _add_listing(
        db_rollback_session, seller_id=seller_id, category_id=cat_id, stock_qty=Decimal("5.000")
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    other_cust_tok = local_es256_keys.mint_token(sub=str(other_customer_id))
    non_cust_tok = local_es256_keys.mint_token(sub=str(non_customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))
    other_seller_tok = local_es256_keys.mint_token(sub=str(other_seller_uid))
    susp_seller_tok = local_es256_keys.mint_token(sub=str(susp_seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o_del = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            delivery_address_id=addr_id,
            items=[{"listing_id": str(lid), "quantity": "2.000"}],
        )
        oid = o_del["id"]

        # 403 ownership denial on all 5 seller endpoints & customer cancel
        for path, body in (
            (f"/api/v1/seller/orders/{oid}/accept", {"eta_minutes": 30}),
            (f"/api/v1/seller/orders/{oid}/reject", {"reason": "no"}),
            (f"/api/v1/seller/orders/{oid}/start-preparing", None),
            (f"/api/v1/seller/orders/{oid}/ready-for-pickup", None),
            (f"/api/v1/seller/orders/{oid}/dispatch", None),
        ):
            limiter.reset()
            r = await client.post(path, headers={"Authorization": f"Bearer {other_seller_tok}"}, json=body)
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

            # Non-seller role -> 403 FORBIDDEN_ROLE
            limiter.reset()
            r_role = await client.post(path, headers={"Authorization": f"Bearer {cust_tok}"}, json=body)
            assert r_role.status_code == 403
            assert r_role.json()["error"]["code"] == "FORBIDDEN_ROLE"

            # Non-VERIFIED_ACTIVE seller -> 403 SELLER_NOT_VERIFIED_ACTIVE
            limiter.reset()
            r_susp = await client.post(path, headers={"Authorization": f"Bearer {susp_seller_tok}"}, json=body)
            assert r_susp.status_code == 403
            assert r_susp.json()["error"]["code"] == "SELLER_NOT_VERIFIED_ACTIVE"

        limiter.reset()
        r_oc = await client.post(
            f"/api/v1/orders/{oid}/cancel",
            headers={"Authorization": f"Bearer {other_cust_tok}"},
        )
        assert r_oc.status_code == 403
        assert r_oc.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Non-customer role on customer cancel -> 403 FORBIDDEN_ROLE
        limiter.reset()
        r_nc = await client.post(
            f"/api/v1/orders/{oid}/cancel",
            headers={"Authorization": f"Bearer {non_cust_tok}"},
        )
        assert r_nc.status_code == 403
        assert r_nc.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # 404 on unknown order_id
        missing_id = uuid.uuid4()
        for path, tok, body in (
            (f"/api/v1/seller/orders/{missing_id}/accept", seller_tok, {"eta_minutes": 30}),
            (f"/api/v1/seller/orders/{missing_id}/reject", seller_tok, {"reason": "no"}),
            (f"/api/v1/seller/orders/{missing_id}/start-preparing", seller_tok, None),
            (f"/api/v1/seller/orders/{missing_id}/ready-for-pickup", seller_tok, None),
            (f"/api/v1/seller/orders/{missing_id}/dispatch", seller_tok, None),
            (f"/api/v1/orders/{missing_id}/cancel", cust_tok, None),
        ):
            limiter.reset()
            r404 = await client.post(path, headers={"Authorization": f"Bearer {tok}"}, json=body)
            assert r404.status_code == 404
            assert r404.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

        # Accept DELIVERY + IMMEDIATE without eta_minutes -> 422 ETA_MINUTES_REQUIRED
        limiter.reset()
        r_no_eta = await client.post(
            f"/api/v1/seller/orders/{oid}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={},
        )
        assert r_no_eta.status_code == 422
        assert r_no_eta.json()["error"]["code"] == "VALIDATION_ERROR"
        assert r_no_eta.json()["error"]["details"]["reason"] == "ETA_MINUTES_REQUIRED"

        # Accept with out-of-range eta_minutes -> 422
        for bad_eta in (4, 241):
            limiter.reset()
            r_eta = await client.post(
                f"/api/v1/seller/orders/{oid}/accept",
                headers={"Authorization": f"Bearer {seller_tok}"},
                json={"eta_minutes": bad_eta},
            )
            assert r_eta.status_code == 422

        # Reject with blank reason -> 422
        limiter.reset()
        r_blank = await client.post(
            f"/api/v1/seller/orders/{oid}/reject",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"reason": "   "},
        )
        assert r_blank.status_code == 422

        # Accept when listing is unavailable -> 409 ITEM_UNAVAILABLE
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET seller_is_available = FALSE WHERE id = :lid"),
            {"lid": lid},
        )
        limiter.reset()
        r_unavail = await client.post(
            f"/api/v1/seller/orders/{oid}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"eta_minutes": 30},
        )
        assert r_unavail.status_code == 409
        assert r_unavail.json()["error"]["code"] == "ITEM_UNAVAILABLE"

        # Accept when stock_qty < active_quantity -> 409 INSUFFICIENT_STOCK
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET seller_is_available = TRUE, stock_qty = 1.000 WHERE id = :lid"),
            {"lid": lid},
        )
        limiter.reset()
        r_insuff = await client.post(
            f"/api/v1/seller/orders/{oid}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"eta_minutes": 30},
        )
        assert r_insuff.status_code == 409
        assert r_insuff.json()["error"]["code"] == "INSUFFICIENT_STOCK"

        # Prove rollback: nothing changed in DB after 409 ITEM_UNAVAILABLE / INSUFFICIENT_STOCK
        ord_after_fail = (
            await db_rollback_session.execute(
                text("SELECT order_status, stock_reserved_at FROM public.orders WHERE id = :oid"),
                {"oid": uuid.UUID(oid)},
            )
        ).mappings().one()
        assert ord_after_fail["order_status"] == "PLACED"
        assert ord_after_fail["stock_reserved_at"] is None
        op01_status = (
            await db_rollback_session.execute(
                text(
                    "SELECT status FROM public.scheduled_jobs "
                    "WHERE order_id = :oid AND job_type = 'OP01_SELLER_RESPONSE'"
                ),
                {"oid": uuid.UUID(oid)},
            )
        ).scalar_one()
        assert op01_status == "PENDING"
        qty_after_fail = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": lid},
            )
        ).scalar_one()
        assert Decimal(qty_after_fail) == Decimal("1.000")
        mov_cnt_after_fail = int(
            (
                await db_rollback_session.execute(
                    text("SELECT COUNT(*) FROM public.stock_movements WHERE order_id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).scalar_one()
        )
        assert mov_cnt_after_fail == 0
        hist_cnt_after_fail = int(
            (
                await db_rollback_session.execute(
                    text("SELECT COUNT(*) FROM public.order_status_history WHERE order_id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).scalar_one()
        )
        assert hist_cnt_after_fail == 1

        # Multi-item 409 INSUFFICIENT_STOCK rollback check: item 1 sufficient, item 2 insufficient
        lid_ok = await _add_listing(
            db_rollback_session,
            seller_id=seller_id,
            category_id=cat_id,
            title_en="Potato",
            stock_qty=Decimal("8.000"),
        )
        lid_short = await _add_listing(
            db_rollback_session,
            seller_id=seller_id,
            category_id=cat_id,
            title_en="Ginger",
            stock_qty=Decimal("5.000"),
        )
        o_multi = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[
                {"listing_id": str(lid_ok), "quantity": "2.000"},
                {"listing_id": str(lid_short), "quantity": "3.000"},
            ],
        )
        oid_multi = uuid.UUID(o_multi["id"])
        # Reduce item 2 stock below requested qty after placement
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET stock_qty = 1.000 WHERE id = :lid"),
            {"lid": lid_short},
        )
        limiter.reset()
        r_multi_insuff = await client.post(
            f"/api/v1/seller/orders/{oid_multi}/accept",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_multi_insuff.status_code == 409
        assert r_multi_insuff.json()["error"]["code"] == "INSUFFICIENT_STOCK"

        # Verify item 1 stock unchanged, 0 movements, order still PLACED, OP01 still PENDING
        ok_qty = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": lid_ok},
            )
        ).scalar_one()
        assert Decimal(ok_qty) == Decimal("8.000")
        multi_ord = (
            await db_rollback_session.execute(
                text("SELECT order_status, stock_reserved_at FROM public.orders WHERE id = :oid"),
                {"oid": oid_multi},
            )
        ).mappings().one()
        assert multi_ord["order_status"] == "PLACED"
        assert multi_ord["stock_reserved_at"] is None
        multi_op01 = (
            await db_rollback_session.execute(
                text(
                    "SELECT status FROM public.scheduled_jobs "
                    "WHERE order_id = :oid AND job_type = 'OP01_SELLER_RESPONSE'"
                ),
                {"oid": oid_multi},
            )
        ).scalar_one()
        assert multi_op01 == "PENDING"
        multi_movs = int(
            (
                await db_rollback_session.execute(
                    text("SELECT COUNT(*) FROM public.stock_movements WHERE order_id = :oid"),
                    {"oid": oid_multi},
                )
            ).scalar_one()
        )
        assert multi_movs == 0
        multi_hist = int(
            (
                await db_rollback_session.execute(
                    text("SELECT COUNT(*) FROM public.order_status_history WHERE order_id = :oid"),
                    {"oid": oid_multi},
                )
            ).scalar_one()
        )
        assert multi_hist == 1

        # Restore stock & accept
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET stock_qty = 5.000 WHERE id = :lid"),
            {"lid": lid},
        )
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid}/accept",
                headers={"Authorization": f"Bearer {seller_tok}"},
                json={"eta_minutes": 30},
            )
        ).status_code == 200

        # Cannot reject after ACCEPTED -> 409 INVALID_STATE_TRANSITION
        limiter.reset()
        r_rej_acc = await client.post(
            f"/api/v1/seller/orders/{oid}/reject",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"reason": "Too late"},
        )
        assert r_rej_acc.status_code == 409
        assert r_rej_acc.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Sub-workflow block on start-preparing / ready-for-pickup / dispatch
        for blocked_state in ("MODIFICATION_REQUESTED", "PREP_CANCEL_REQUESTED", "ADMIN_ESCALATED"):
            await db_rollback_session.execute(
                text("UPDATE public.orders SET order_status = :st WHERE id = :oid"),
                {"st": blocked_state, "oid": uuid.UUID(oid)},
            )
            for ep in ("start-preparing", "ready-for-pickup", "dispatch"):
                limiter.reset()
                rb = await client.post(
                    f"/api/v1/seller/orders/{oid}/{ep}",
                    headers={"Authorization": f"Bearer {seller_tok}"},
                )
                assert rb.status_code == 409, f"{blocked_state} on {ep}: {rb.text}"
                assert rb.json()["error"]["code"] == "BLOCKED_BY_ACTIVE_SUB_WORKFLOW"

        # Move to PREPARING: ready-for-pickup on DELIVERY -> 409 INVALID_STATE_TRANSITION
        await db_rollback_session.execute(
            text("UPDATE public.orders SET order_status = 'PREPARING' WHERE id = :oid"),
            {"oid": uuid.UUID(oid)},
        )
        limiter.reset()
        r_rfp_del = await client.post(
            f"/api/v1/seller/orders/{oid}/ready-for-pickup",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_rfp_del.status_code == 409
        assert r_rfp_del.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Customer cannot cancel OUT_FOR_DELIVERY (normal DISPATCHED_BY_SELLER) -> 409 INVALID_STATE_TRANSITION
        await db_rollback_session.execute(
            text(
                "UPDATE public.orders "
                "SET order_status = 'OUT_FOR_DELIVERY', delivery_status = 'DISPATCHED_BY_SELLER' "
                "WHERE id = :oid"
            ),
            {"oid": uuid.UUID(oid)},
        )
        limiter.reset()
        r_c_disp = await client.post(
            f"/api/v1/orders/{oid}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_c_disp.status_code == 409
        assert r_c_disp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # PICKUP order cannot be dispatched -> 409 INVALID_STATE_TRANSITION
        o_pk = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(lid), "quantity": "1.000"}],
        )
        oid_pk = o_pk["id"]
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_pk}/accept",
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid_pk}/start-preparing",
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        r_disp_pk = await client.post(
            f"/api/v1/seller/orders/{oid_pk}/dispatch",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_disp_pk.status_code == 409
        assert r_disp_pk.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


# ---------------------------------------------------------------------------
# 6. Real-DB Concurrency Tests (real get_db, independent sessions, zero sleeps)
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


def _seed_real_db_m5a_fixture(*, stock_a: Decimal = Decimal("10.000"), stock_b: Decimal = Decimal("10.000")) -> dict[str, uuid.UUID]:
    dsn = _load_migration_dsn()
    customer_id = uuid.uuid4()
    seller_uid = uuid.uuid4()
    seller_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    listing_a = uuid.uuid4()
    listing_b = uuid.uuid4()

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
            (customer_id, f"{customer_id}@m5aconc.local", ("customer",)),
            (seller_uid, f"{seller_uid}@m5aconc.local", ("customer", "seller")),
        ]:
            conn.execute(
                """
                INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
                VALUES (%s, 'Conc User', %s, '+923001234567', 'en')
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
                'M5a Conc Shop', 'دکان', 'Owner', '+923009990000', 'Road 1',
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
                "INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time) "
                "VALUES (%s, %s, TIME '08:00:00', TIME '22:00:00')",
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
            VALUES (%s, %s, %s, 'Item A', 'آئٹم اے', 100.00, 'kg', 'NUMERICAL', %s, TRUE)
            """,
            (listing_a, seller_id, cat_id, stock_a),
        )
        conn.execute(
            """
            INSERT INTO public.seller_listings (
                id, seller_id, seller_category_id, title_en, title_ur,
                price_pkr, unit_type, stock_mode, stock_qty, seller_is_available
            )
            VALUES (%s, %s, %s, 'Item B', 'آئٹم بی', 120.00, 'kg', 'NUMERICAL', %s, TRUE)
            """,
            (listing_b, seller_id, cat_id, stock_b),
        )

    return {
        "customer_id": customer_id,
        "seller_uid": seller_uid,
        "seller_id": seller_id,
        "cat_id": cat_id,
        "listing_a": listing_a,
        "listing_b": listing_b,
    }


def _purge_real_db_m5a_fixture(ids: dict[str, uuid.UUID]) -> None:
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
            conn.execute("DELETE FROM public.stock_movements WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_change_proposals WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_item_snapshots WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (order_ids,))

        conn.execute("DELETE FROM public.carts WHERE customer_id = %s OR seller_id = %s", (cid, sid))
        conn.execute("DELETE FROM public.seller_listings WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_categories WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_opening_hours WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_service_areas WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_profiles WHERE id = %s", (sid,))
        conn.execute("DELETE FROM public.user_roles WHERE user_id = ANY(%s)", ([cid, suid],))
        conn.execute("DELETE FROM public.user_profiles WHERE id = ANY(%s)", ([cid, suid],))


def _make_real_db_app(app_engine: Any, keys: LocalES256Keys) -> FastAPI:
    app = create_app()
    app.state.engine = app_engine
    app.state.session_factory = create_session_factory(app_engine)
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)
    app.dependency_overrides[get_orders_utc_now] = lambda: FIXED_NOW
    app.dependency_overrides[get_seller_orders_utc_now] = lambda: FIXED_NOW
    assert get_db not in app.dependency_overrides
    return app


async def test_real_db_concurrent_competing_accepts_for_last_stock(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Two PLACED orders each wanting 6.000 kg on 10.000 kg stock -> [200, 409 INSUFFICIENT_STOCK], 4.000 left."""
    settings = get_settings()
    ids = _seed_real_db_m5a_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o1 = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "6.000"}],
            )
            o2 = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "6.000"}],
            )

            limiter.reset()
            r1, r2 = await asyncio.gather(
                client.post(f"/api/v1/seller/orders/{o1['id']}/accept", headers={"Authorization": f"Bearer {seller_tok}"}),
                client.post(f"/api/v1/seller/orders/{o2['id']}/accept", headers={"Authorization": f"Bearer {seller_tok}"}),
            )

        assert sorted([r1.status_code, r2.status_code]) == [200, 409], f"{r1.status_code}/{r2.status_code}: {r1.text} | {r2.text}"
        loser = r1 if r1.status_code == 409 else r2
        loser_oid = uuid.UUID(o1["id"]) if r1.status_code == 409 else uuid.UUID(o2["id"])
        assert loser.json()["error"]["code"] == "INSUFFICIENT_STOCK"

        async with verify_engine.connect() as conn:
            qty = (
                await conn.execute(
                    text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                    {"lid": ids["listing_a"]},
                )
            ).scalar_one()
            assert Decimal(qty) == Decimal("4.000")
            mov_cnt = int(
                (
                    await conn.execute(
                        text("SELECT COUNT(*) FROM public.stock_movements WHERE listing_id = :lid"),
                        {"lid": ids["listing_a"]},
                    )
                ).scalar_one()
            )
            assert mov_cnt == 1

            # Verify losing order rolled back cleanly (nothing changed)
            loser_ord = (
                await conn.execute(
                    text(
                        "SELECT order_status, stock_reserved_at, accepted_at "
                        "FROM public.orders WHERE id = :oid"
                    ),
                    {"oid": loser_oid},
                )
            ).mappings().one()
            assert loser_ord["order_status"] == "PLACED"
            assert loser_ord["stock_reserved_at"] is None
            assert loser_ord["accepted_at"] is None

            loser_op01 = (
                await conn.execute(
                    text(
                        "SELECT status FROM public.scheduled_jobs "
                        "WHERE order_id = :oid AND job_type = 'OP01_SELLER_RESPONSE'"
                    ),
                    {"oid": loser_oid},
                )
            ).scalar_one()
            assert loser_op01 == "PENDING"

            loser_hist = int(
                (
                    await conn.execute(
                        text("SELECT COUNT(*) FROM public.order_status_history WHERE order_id = :oid"),
                        {"oid": loser_oid},
                    )
                ).scalar_one()
            )
            assert loser_hist == 1

            loser_acc_notifs = int(
                (
                    await conn.execute(
                        text(
                            "SELECT COUNT(*) FROM public.notifications "
                            "WHERE order_id = :oid AND idempotency_key LIKE '%:ORDER_ACCEPTED:%'"
                        ),
                        {"oid": loser_oid},
                    )
                ).scalar_one()
            )
            assert loser_acc_notifs == 0
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5a_fixture(ids)


async def test_real_db_concurrent_multi_listing_deadlock_free_accept(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Two PLACED orders referencing (A, B) and (B, A) accept concurrently without deadlock (ORDER BY id ASC)."""
    settings = get_settings()
    ids = _seed_real_db_m5a_fixture(stock_a=Decimal("10.000"), stock_b=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o1 = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[
                    {"listing_id": str(ids["listing_a"]), "quantity": "2.000"},
                    {"listing_id": str(ids["listing_b"]), "quantity": "3.000"},
                ],
            )
            o2 = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[
                    {"listing_id": str(ids["listing_b"]), "quantity": "4.000"},
                    {"listing_id": str(ids["listing_a"]), "quantity": "1.000"},
                ],
            )

            limiter.reset()
            r1, r2 = await asyncio.gather(
                client.post(f"/api/v1/seller/orders/{o1['id']}/accept", headers={"Authorization": f"Bearer {seller_tok}"}),
                client.post(f"/api/v1/seller/orders/{o2['id']}/accept", headers={"Authorization": f"Bearer {seller_tok}"}),
            )

        assert r1.status_code == 200, r1.text
        assert r2.status_code == 200, r2.text

        async with verify_engine.connect() as conn:
            qa = (
                await conn.execute(
                    text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                    {"lid": ids["listing_a"]},
                )
            ).scalar_one()
            qb = (
                await conn.execute(
                    text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                    {"lid": ids["listing_b"]},
                )
            ).scalar_one()
            assert Decimal(qa) == Decimal("7.000")
            assert Decimal(qb) == Decimal("3.000")
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5a_fixture(ids)


async def test_real_db_concurrent_double_accept_and_double_cancel_idempotency(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Simultaneous double accept -> single RESERVE; simultaneous double cancel -> single RESTORE."""
    settings = get_settings()
    ids = _seed_real_db_m5a_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o1 = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "4.000"}],
            )
            oid = o1["id"]

            # Double concurrent accept
            limiter.reset()
            ra1, ra2 = await asyncio.gather(
                client.post(f"/api/v1/seller/orders/{oid}/accept", headers={"Authorization": f"Bearer {seller_tok}"}),
                client.post(f"/api/v1/seller/orders/{oid}/accept", headers={"Authorization": f"Bearer {seller_tok}"}),
            )
            assert ra1.status_code == 200, ra1.text
            assert ra2.status_code == 200, ra2.text

            async with verify_engine.connect() as conn:
                qty_after_acc = (
                    await conn.execute(
                        text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                        {"lid": ids["listing_a"]},
                    )
                ).scalar_one()
                assert Decimal(qty_after_acc) == Decimal("6.000")
                res_cnt = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM public.stock_movements "
                                "WHERE order_id = :oid AND movement_type = 'RESERVE'"
                            ),
                            {"oid": uuid.UUID(oid)},
                        )
                    ).scalar_one()
                )
                assert res_cnt == 1

            # Double concurrent cancel
            limiter.reset()
            rc1, rc2 = await asyncio.gather(
                client.post(f"/api/v1/orders/{oid}/cancel", headers={"Authorization": f"Bearer {cust_tok}"}),
                client.post(f"/api/v1/orders/{oid}/cancel", headers={"Authorization": f"Bearer {cust_tok}"}),
            )
            assert rc1.status_code == 200, rc1.text
            assert rc2.status_code == 200, rc2.text

            async with verify_engine.connect() as conn:
                qty_after_cancel = (
                    await conn.execute(
                        text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                        {"lid": ids["listing_a"]},
                    )
                ).scalar_one()
                assert Decimal(qty_after_cancel) == Decimal("10.000")
                rest_cnt = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM public.stock_movements "
                                "WHERE order_id = :oid AND movement_type = 'RESTORE'"
                            ),
                            {"oid": uuid.UUID(oid)},
                        )
                    ).scalar_one()
                )
                assert rest_cnt == 1
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5a_fixture(ids)


async def test_real_db_concurrent_accept_vs_cancel_on_same_placed_order(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Simultaneous seller accept vs customer cancel serializes on orders FOR UPDATE with exact stock invariant."""
    settings = get_settings()
    ids = _seed_real_db_m5a_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o1 = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "3.000"}],
            )
            oid = o1["id"]

            limiter.reset()
            r_acc, r_can = await asyncio.gather(
                client.post(f"/api/v1/seller/orders/{oid}/accept", headers={"Authorization": f"Bearer {seller_tok}"}),
                client.post(f"/api/v1/orders/{oid}/cancel", headers={"Authorization": f"Bearer {cust_tok}"}),
            )

        # Cancel ALWAYS succeeds (either from PLACED or from ACCEPTED);
        # Accept either succeeded first (200) or saw CANCELLED (409 INVALID_STATE_TRANSITION).
        assert r_can.status_code == 200, r_can.text
        assert r_acc.status_code in (200, 409), r_acc.text
        if r_acc.status_code == 409:
            assert r_acc.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        async with verify_engine.connect() as conn:
            final_order = (
                await conn.execute(
                    text("SELECT order_status, stock_reserved_at, stock_restored_at FROM public.orders WHERE id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).mappings().one()
            assert final_order["order_status"] == "CANCELLED"

            final_qty = (
                await conn.execute(
                    text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                    {"lid": ids["listing_a"]},
                )
            ).scalar_one()
            assert Decimal(final_qty) == Decimal("10.000")

            movs = (
                await conn.execute(
                    text("SELECT movement_type FROM public.stock_movements WHERE order_id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).scalars().all()
            if r_acc.status_code == 200:
                assert final_order["stock_reserved_at"] is not None
                assert final_order["stock_restored_at"] is not None
                assert sorted(movs) == ["RESERVE", "RESTORE"]
            else:
                assert final_order["stock_reserved_at"] is None
                assert final_order["stock_restored_at"] is None
                assert movs == []
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5a_fixture(ids)
