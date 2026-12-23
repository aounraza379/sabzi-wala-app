"""Integration & real-DB concurrency tests for Milestone M6:
Unavailable Items (OP-05) — seller flagging across CANCEL_ENTIRE_ORDER,
REMOVE_AND_DELIVER_REST, and ASK_ME_FIRST, plus customer proposal respond
(APPROVE/REJECT, idempotent replay, multi-round OP-05, late-approval stock
shortage, and 1-to-1 stock ledger invariants) (`06` §8.2).
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, time, timedelta, timezone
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
    clock: dict[str, datetime] | None = None,
    fixed_now: datetime = FIXED_NOW,
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        async with session.begin_nested():
            yield session

    def _now() -> datetime:
        return clock["now"] if clock is not None else fixed_now

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_orders_utc_now] = _now
    app.dependency_overrides[get_seller_orders_utc_now] = _now
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "M6 User",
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
            "email": f"{uid}@m6.local",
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
    open_time: time = time(8, 0, 0),
    close_time: time = time(22, 0, 0),
    shop_name_en: str = "M6 Fresh Mart",
    shop_name_ur: str = "ایم 6 تازہ مارٹ",
    default_delivery_fee_pkr: Decimal = Decimal("50.00"),
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    seller_uid = await _seed_user(session, roles=("customer", "seller"), full_name="M6 Seller")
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
                    'M6 Owner', '+923009876543', 'Plot 10, Faisalabad',
                    31.418000, 73.079000, :vstatus, TRUE,
                    TRUE, TRUE,
                    :delivery_fee, 50.00, 15.0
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
                "vstatus": verification_status,
                "delivery_fee": default_delivery_fee_pkr,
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
        {"sid": sid, "area_id": area_id},
    )

    for dow in range(7):
        await session.execute(
            text(
                """
                INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time)
                VALUES (:sid, :dow, :open_time, :close_time)
                """
            ),
            {"sid": sid, "dow": dow, "open_time": open_time, "close_time": close_time},
        )

    cat_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_categories (seller_id, name_en, name_ur, display_order)
                VALUES (:sid, 'Vegetables', 'سبزیاں', 1)
                RETURNING id
                """
            ),
            {"sid": sid},
        )
    ).scalar_one()

    return seller_uid, sid, cat_id


async def _seed_listing(
    session: AsyncSession,
    *,
    seller_id: uuid.UUID,
    seller_category_id: uuid.UUID,
    title_en: str = "Tomatoes",
    title_ur: str = "ٹماٹر",
    price_pkr: Decimal = Decimal("100.00"),
    stock_mode: str = "NUMERICAL",
    stock_qty: Decimal | None = Decimal("10.000"),
    seller_is_available: bool = True,
    moderation_status: str = "ACTIVE",
    deleted_at: datetime | None = None,
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id,
                    title_en, title_ur, price_pkr,
                    unit_type,
                    stock_mode, stock_qty,
                    seller_is_available, moderation_status, deleted_at
                )
                VALUES (
                    :sid, :cat_id,
                    :title_en, :title_ur, :price_pkr,
                    'kg',
                    :stock_mode, :stock_qty,
                    :avail, :mod_status, :deleted_at
                )
                RETURNING id
                """
            ),
            {
                "sid": seller_id,
                "cat_id": seller_category_id,
                "title_en": title_en,
                "title_ur": title_ur,
                "price_pkr": price_pkr,
                "stock_mode": stock_mode,
                "stock_qty": stock_qty if stock_mode == "NUMERICAL" else None,
                "avail": seller_is_available,
                "mod_status": moderation_status,
                "deleted_at": deleted_at,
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
                    user_id, city_id, area_id, label, street_address, lat, lng, is_default
                )
                VALUES (:uid, :city_id, :area_id, 'Home', 'House 12, Street 4', 31.419000, 73.080000, TRUE)
                RETURNING id
                """
            ),
            {"uid": user_id, "city_id": city_id, "area_id": area_id},
        )
    ).scalar_one()


async def _place_order(
    client: httpx.AsyncClient,
    *,
    cust_tok: str,
    seller_id: uuid.UUID,
    items: list[dict[str, str]],
    unavailable_pref: str = "ASK_ME_FIRST",
    fulfilment_type: str = "DELIVERY",
    address_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    limiter.reset()
    body: dict[str, Any] = {
        "seller_id": str(seller_id),
        "fulfilment_type": fulfilment_type,
        "schedule_type": "IMMEDIATE",
        "contact_phone": "+923001234567",
        "unavailable_pref": unavailable_pref,
        "items": items,
    }
    if fulfilment_type == "DELIVERY":
        assert address_id is not None
        body["delivery_address_id"] = str(address_id)
    r = await client.post(
        "/api/v1/orders",
        json=body,
        headers={
            "Authorization": f"Bearer {cust_tok}",
            "Idempotency-Key": f"m6-{uuid.uuid4()}",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _accept_order(
    client: httpx.AsyncClient,
    *,
    seller_tok: str,
    order_id: str,
    eta_minutes: int | None = 45,
) -> dict[str, Any]:
    limiter.reset()
    body = {"eta_minutes": eta_minutes} if eta_minutes is not None else {}
    r = await client.post(
        f"/api/v1/seller/orders/{order_id}/accept",
        json=body,
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _start_preparing(
    client: httpx.AsyncClient,
    *,
    seller_tok: str,
    order_id: str,
) -> dict[str, Any]:
    limiter.reset()
    r = await client.post(
        f"/api/v1/seller/orders/{order_id}/start-preparing",
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _get_listing_stock(session: AsyncSession, listing_id: uuid.UUID) -> tuple[Decimal | None, bool]:
    row = (
        await session.execute(
            text(
                "SELECT stock_qty, seller_is_available FROM public.seller_listings WHERE id = :lid"
            ),
            {"lid": listing_id},
        )
    ).mappings().one()
    return (
        Decimal(row["stock_qty"]).quantize(Decimal("0.001")) if row["stock_qty"] is not None else None,
        bool(row["seller_is_available"]),
    )


async def _get_jobs(session: AsyncSession, order_id: str) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                """
                SELECT job_type, status, run_at
                FROM public.scheduled_jobs
                WHERE order_id = :oid
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"oid": uuid.UUID(order_id)},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def _get_movements(session: AsyncSession, order_id: str) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                """
                SELECT id, listing_id, movement_type, operation_id, quantity_delta, reversed_movement_id
                FROM public.stock_movements
                WHERE order_id = :oid
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"oid": uuid.UUID(order_id)},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


def _assert_one_to_one_ledger(movements: list[dict[str, Any]]) -> None:
    """Assert every RESTORE/RESTORE_ADJUST pairs 1-to-1 with its reservation row."""
    by_id = {m["id"]: m for m in movements}
    reversed_ids: set[uuid.UUID] = set()
    for m in movements:
        mtype = m["movement_type"]
        if mtype in ("RESERVE", "RESERVE_ADJUST"):
            assert Decimal(m["quantity_delta"]) < 0
            assert m["reversed_movement_id"] is None
            if mtype == "RESERVE":
                assert m["operation_id"] is None
            else:
                assert m["operation_id"] is not None
        else:
            assert Decimal(m["quantity_delta"]) > 0
            target_id = m["reversed_movement_id"]
            assert target_id is not None
            assert target_id not in reversed_ids, "Duplicate reversal of same movement"
            reversed_ids.add(target_id)
            target = by_id[target_id]
            assert Decimal(m["quantity_delta"]) == abs(Decimal(target["quantity_delta"]))
            if mtype == "RESTORE":
                assert target["movement_type"] == "RESERVE"
                assert m["operation_id"] is None
            else:
                assert target["movement_type"] == "RESERVE_ADJUST"
                assert m["operation_id"] == target["operation_id"]


# =============================================================================
# 1. Auth, Ownership, Validation & State Guards
# =============================================================================


async def test_op05_auth_ownership_and_validation(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    other_seller_uid, other_seller_id, other_cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, shop_name_en="Other Shop"
    )
    unverified_uid, _, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="PENDING_VERIFICATION",
        shop_name_en="Pending Shop",
    )
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    other_customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item A", price_pkr=Decimal("100.00"), stock_qty=Decimal("10.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item B", price_pkr=Decimal("120.00"), stock_qty=Decimal("10.000"))
    l_other_seller = await _seed_listing(db_rollback_session, seller_id=other_seller_id, seller_category_id=other_cat_id, title_en="Other Seller Item")
    l_unavail = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Unavail", seller_is_available=False)
    l_low = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="LowStock", stock_qty=Decimal("1.000"))
    l_deleted = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Deleted", deleted_at=FIXED_NOW)

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    other_cust_tok = local_es256_keys.mint_token(sub=str(other_customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))
    other_seller_tok = local_es256_keys.mint_token(sub=str(other_seller_uid))
    unverified_tok = local_es256_keys.mint_token(sub=str(unverified_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[
                {"listing_id": str(l_a), "quantity": "2.000"},
                {"listing_id": str(l_b), "quantity": "2.000"},
            ],
        )
        oid = o["id"]

        # Unauthenticated -> 401
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
        )
        assert r.status_code == 401

        # Customer calling seller endpoint -> 403 FORBIDDEN_ROLE
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Unverified seller -> 403 SELLER_NOT_VERIFIED_ACTIVE
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {unverified_tok}"},
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "SELLER_NOT_VERIFIED_ACTIVE"

        # Other seller -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {other_seller_tok}"},
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Invalid UUID path -> 422
        r = await client.post(
            "/api/v1/seller/orders/not-a-uuid/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 422

        # NUL-byte in reason_note -> 422
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={
                "unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}],
                "reason_note": "out of stock\x00bad",
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 422

        # Schema action violations -> 422
        bad_payloads = [
            # REMOVE with non-zero qty
            {"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "1.000"}]},
            # REMOVE with target_listing_id
            {"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "target_listing_id": str(l_b), "new_quantity": "0.000"}]},
            # SET_QTY with zero qty
            {"unavailable_items": [{"listing_id": str(l_a), "action": "SET_QTY", "new_quantity": "0.000"}]},
            # SET_QTY with qty >= active_quantity (2.000)
            {"unavailable_items": [{"listing_id": str(l_a), "action": "SET_QTY", "new_quantity": "2.000"}]},
            # SUBSTITUTE missing target
            {"unavailable_items": [{"listing_id": str(l_a), "action": "SUBSTITUTE", "new_quantity": "1.000"}]},
            # SUBSTITUTE same target as source
            {"unavailable_items": [{"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_a), "new_quantity": "1.000"}]},
            # SUBSTITUTE target already in order
            {"unavailable_items": [{"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_b), "new_quantity": "1.000"}]},
            # Duplicate listing_id
            {
                "unavailable_items": [
                    {"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"},
                    {"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"},
                ]
            },
        ]
        for bp in bad_payloads:
            limiter.reset()
            r = await client.post(
                f"/api/v1/seller/orders/{oid}/unavailable-items",
                json=bp,
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert r.status_code == 422, f"Expected 422 for {bp}, got {r.status_code}: {r.text}"

        # Missing snapshot listing -> 404
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(uuid.uuid4()), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 404

        # SUBSTITUTE wrong-seller or deleted target -> 404
        for bad_target in (l_other_seller, l_deleted):
            limiter.reset()
            r = await client.post(
                f"/api/v1/seller/orders/{oid}/unavailable-items",
                json={"unavailable_items": [{"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(bad_target), "new_quantity": "1.000"}]},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert r.status_code == 404, r.text

        # SUBSTITUTE unavailable target -> 409 ITEM_UNAVAILABLE
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_unavail), "new_quantity": "1.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "ITEM_UNAVAILABLE"

        # SUBSTITUTE insufficient stock -> 409 INSUFFICIENT_STOCK
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_low), "new_quantity": "3.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "INSUFFICIENT_STOCK"

        # Customer respond before proposal exists -> 409 INVALID_STATE_TRANSITION
        r = await client.post(
            f"/api/v1/orders/{oid}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Other customer respond -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.post(
            f"/api/v1/orders/{oid}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {other_cust_tok}"},
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # NUL-byte in customer respond note -> 422
        r = await client.post(
            f"/api/v1/orders/{oid}/unavailable-proposal/respond",
            json={"decision": "APPROVE", "note": "ok\x00bad"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r.status_code == 422


async def test_op05_origin_state_guards(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item A", stock_qty=Decimal("10.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item B", stock_qty=Decimal("10.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Order 1: move to PREP_CANCEL_REQUESTED -> 409 BLOCKED_BY_ACTIVE_SUB_WORKFLOW
        o1 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            items=[{"listing_id": str(l_a), "quantity": "1.000"}, {"listing_id": str(l_b), "quantity": "1.000"}],
        )
        await _accept_order(client, seller_tok=seller_tok, order_id=o1["id"])
        await _start_preparing(client, seller_tok=seller_tok, order_id=o1["id"])
        limiter.reset()
        r_cancel = await client.post(
            f"/api/v1/orders/{o1['id']}/cancel",
            json={"note": "Need to cancel"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_cancel.status_code == 200
        assert r_cancel.json()["order_status"] == "PREP_CANCEL_REQUESTED"

        limiter.reset()
        r_flag = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_flag.status_code == 409
        assert r_flag.json()["error"]["code"] == "BLOCKED_BY_ACTIVE_SUB_WORKFLOW"

        # Order 2: move to OUT_FOR_DELIVERY -> 409 INVALID_STATE_TRANSITION
        o2 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            items=[{"listing_id": str(l_a), "quantity": "1.000"}, {"listing_id": str(l_b), "quantity": "1.000"}],
        )
        await _accept_order(client, seller_tok=seller_tok, order_id=o2["id"])
        await _start_preparing(client, seller_tok=seller_tok, order_id=o2["id"])
        limiter.reset()
        r_disp = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/dispatch",
            json={},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_disp.status_code == 200

        limiter.reset()
        r_flag2 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_flag2.status_code == 409
        assert r_flag2.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


# =============================================================================
# 2. Branch 1: CANCEL_ENTIRE_ORDER (PLACED & PREPARING)
# =============================================================================


async def test_op05_cancel_entire_order_placed_and_preparing(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item A", stock_qty=Decimal("10.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item B", stock_qty=Decimal("8.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Case 1: PLACED -> CANCELLED (0 stock movements)
        o1 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="CANCEL_ENTIRE_ORDER",
            items=[{"listing_id": str(l_a), "quantity": "2.000"}, {"listing_id": str(l_b), "quantity": "1.000"}],
        )
        limiter.reset()
        r1 = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
            json={
                "unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}],
                "reason_note": "Out of fresh stock",
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["order_status"] == "CANCELLED"
        assert d1["payment_status"] == "NOT_APPLICABLE_CANCELLED"
        assert d1["delivery_status"] == "NOT_FULFILLED_CANCELLED"
        assert d1["cancellation_actor"] == "SELLER"
        assert d1["cancellation_reason_code"] == "SEL_OUT_OF_STOCK"
        assert d1["cancellation_note"] == "Out of fresh stock"
        assert d1["stock_restored_at"] is None
        assert await _get_movements(db_rollback_session, o1["id"]) == []
        jobs1 = await _get_jobs(db_rollback_session, o1["id"])
        assert all(j["status"] == "CANCELLED" for j in jobs1)

        # Case 2: PREPARING -> CANCELLED (1-to-1 stock restore)
        o2 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="CANCEL_ENTIRE_ORDER",
            items=[{"listing_id": str(l_a), "quantity": "3.000"}, {"listing_id": str(l_b), "quantity": "2.000"}],
        )
        await _accept_order(client, seller_tok=seller_tok, order_id=o2["id"])
        await _start_preparing(client, seller_tok=seller_tok, order_id=o2["id"])
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("7.000")
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("6.000")

        limiter.reset()
        r2 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        assert d2["order_status"] == "CANCELLED"
        assert d2["cancellation_reason_code"] == "SEL_OUT_OF_STOCK"
        assert d2["stock_restored_at"] is not None

        assert (await _get_listing_stock(db_rollback_session, l_a)) == (Decimal("10.000"), True)
        assert (await _get_listing_stock(db_rollback_session, l_b)) == (Decimal("8.000"), True)
        m2 = await _get_movements(db_rollback_session, o2["id"])
        assert len(m2) == 4  # 2 RESERVE + 2 RESTORE
        _assert_one_to_one_ledger(m2)
        jobs2 = await _get_jobs(db_rollback_session, o2["id"])
        assert all(j["status"] == "CANCELLED" for j in jobs2)


# =============================================================================
# 3. Branch 2: REMOVE_AND_DELIVER_REST (PLACED, ACCEPTED/PREPARING, all-removed)
# =============================================================================


async def test_op05_remove_and_deliver_rest_placed_accepted_and_all_removed(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, default_delivery_fee_pkr=Decimal("60.00")
    )
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Potatoes", price_pkr=Decimal("80.00"), stock_qty=Decimal("10.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Onions", price_pkr=Decimal("100.00"), stock_qty=Decimal("10.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Case 1: PLACED, remove 1 of 2 -> requires accept_remaining_if_placed & eta_minutes
        o1 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="REMOVE_AND_DELIVER_REST",
            items=[{"listing_id": str(l_a), "quantity": "2.000"}, {"listing_id": str(l_b), "quantity": "1.500"}],
        )
        # SET_QTY rejected with 422 on REMOVE_AND_DELIVER_REST
        r_bad = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "SET_QTY", "new_quantity": "1.000"}], "accept_remaining_if_placed": True, "eta_minutes": 30},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_bad.status_code == 422

        # accept_remaining_if_placed=False -> 422
        r_no_acc = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}], "accept_remaining_if_placed": False, "eta_minutes": 30},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_no_acc.status_code == 422

        # Missing eta_minutes on IMMEDIATE DELIVERY -> 422
        r_no_eta = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}], "accept_remaining_if_placed": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_no_eta.status_code == 422

        # Valid 1-tap remove & accept
        limiter.reset()
        r1 = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
            json={
                "unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}],
                "accept_remaining_if_placed": True,
                "eta_minutes": 40,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["order_status"] == "ACCEPTED"
        assert d1["stock_reserved_at"] is not None
        assert Decimal(d1["items_subtotal_pkr"]) == Decimal("150.00")  # 1.5 * 100
        assert Decimal(d1["delivery_fee_pkr"]) == Decimal("60.00")     # frozen
        assert Decimal(d1["total_cod_due_pkr"]) == Decimal("210.00")   # 150 + 60
        items_by_lid = {it["listing_id"]: it for it in d1["items"]}
        assert items_by_lid[str(l_a)]["line_status"] == "REMOVED_UNAVAILABLE"
        assert Decimal(items_by_lid[str(l_a)]["active_quantity"]) == Decimal("0.000")
        assert items_by_lid[str(l_b)]["line_status"] == "ACTIVE"
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("10.000")  # untouched
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("8.500")   # 10 - 1.5
        jobs1 = await _get_jobs(db_rollback_session, o1["id"])
        assert any(j["job_type"] == "OP01_SELLER_RESPONSE" and j["status"] == "CANCELLED" for j in jobs1)
        assert any(j["job_type"] == "OP07_MISSED_SLOT_CHECK" and j["status"] == "PENDING" for j in jobs1)

        # Case 2: ACCEPTED -> remove 1 of 2 -> stays ACCEPTED, ONLY removed line restored 1-to-1
        o2 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="REMOVE_AND_DELIVER_REST",
            items=[{"listing_id": str(l_a), "quantity": "2.000"}, {"listing_id": str(l_b), "quantity": "1.000"}],
        )
        await _accept_order(client, seller_tok=seller_tok, order_id=o2["id"])
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("8.000")
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("7.500")

        limiter.reset()
        r2 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        assert d2["order_status"] == "ACCEPTED"
        assert Decimal(d2["items_subtotal_pkr"]) == Decimal("100.00")
        assert Decimal(d2["total_cod_due_pkr"]) == Decimal("160.00")
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("10.000")  # restored!
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("7.500")   # still reserved!
        m2 = await _get_movements(db_rollback_session, o2["id"])
        assert len(m2) == 3  # 2 RESERVE + 1 RESTORE (for l_a only)
        _assert_one_to_one_ledger(m2)

        # Case 3: Remove remaining last active item on o2 -> CANCELLED (SEL_OUT_OF_STOCK) + restore l_b
        limiter.reset()
        r3 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_b), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r3.status_code == 200, r3.text
        d3 = r3.json()
        assert d3["order_status"] == "CANCELLED"
        assert d3["cancellation_reason_code"] == "SEL_OUT_OF_STOCK"
        assert d3["stock_restored_at"] is not None
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("8.500")
        m3 = await _get_movements(db_rollback_session, o2["id"])
        assert len(m3) == 4  # 2 RESERVE + 2 RESTORE
        _assert_one_to_one_ledger(m3)


# =============================================================================
# 4. Branch 3: ASK_ME_FIRST from PLACED (REMOVE + SET_QTY + SUBSTITUTE + APPROVE/REJECT + Replay)
# =============================================================================


async def test_op05_ask_me_first_placed_approve_reject_and_idempotency(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, default_delivery_fee_pkr=Decimal("50.00")
    )
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_rm = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Spinach", price_pkr=Decimal("60.00"), stock_qty=Decimal("10.000"))
    l_set = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Carrots", price_pkr=Decimal("90.00"), stock_qty=Decimal("10.000"))
    l_sub_src = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Red Onion", price_pkr=Decimal("100.00"), stock_qty=Decimal("10.000"))
    l_sub_tgt = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="White Onion", price_pkr=Decimal("110.00"), stock_qty=Decimal("10.000"))
    l_toggle = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Coriander", price_pkr=Decimal("30.00"), stock_mode="TOGGLE", stock_qty=None)

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Order 1: PLACED -> ASK_ME_FIRST (REMOVE + SET_QTY + SUBSTITUTE + surviving TOGGLE) -> APPROVE
        o1 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[
                {"listing_id": str(l_rm), "quantity": "2.000"},
                {"listing_id": str(l_set), "quantity": "3.000"},
                {"listing_id": str(l_sub_src), "quantity": "2.000"},
                {"listing_id": str(l_toggle), "quantity": "1.000"},
            ],
        )
        oid1 = o1["id"]

        limiter.reset()
        r_prop = await client.post(
            f"/api/v1/seller/orders/{oid1}/unavailable-items",
            json={
                "unavailable_items": [
                    {"listing_id": str(l_rm), "action": "REMOVE", "new_quantity": "0.000"},
                    {"listing_id": str(l_set), "action": "SET_QTY", "new_quantity": "1.500"},
                    {
                        "listing_id": str(l_sub_src),
                        "action": "SUBSTITUTE",
                        "target_listing_id": str(l_sub_tgt),
                        "new_quantity": "2.000",
                    },
                ],
                "reason_note": "Red onions finished, white onions fresh",
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_prop.status_code == 200, r_prop.text
        dp = r_prop.json()
        assert dp["order_status"] == "AWAITING_CUSTOMER_ITEM_APPROVAL"
        assert dp["unavailable_origin_state"] == "PLACED"
        assert len(dp["active_proposals"]) == 1
        prop = dp["active_proposals"][0]
        assert prop["proposal_type"] == "UNAVAILABLE_ASK_FIRST"
        assert prop["origin_state"] == "PLACED"
        assert prop["status"] == "PENDING"
        # Expected proposed subtotal: 1.5*90 (135) + 2*110 (220) + 1*30 (30) = 385.00
        assert Decimal(prop["proposed_subtotal_pkr"]) == Decimal("385.00")
        assert prop["promised_eta_at"] is not None  # default +45m

        # Flagging again while AWAITING_CUSTOMER_ITEM_APPROVAL -> 409 INVALID_STATE_TRANSITION
        r_dup = await client.post(
            f"/api/v1/seller/orders/{oid1}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_rm), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Customer APPROVE
        limiter.reset()
        r_app = await client.post(
            f"/api/v1/orders/{oid1}/unavailable-proposal/respond",
            json={"decision": "APPROVE", "note": "Sounds good"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_app.status_code == 200, r_app.text
        da = r_app.json()
        assert da["order_status"] == "ACCEPTED"
        assert da["unavailable_origin_state"] is None
        assert da["stock_reserved_at"] is not None
        assert da["active_proposals"] == []
        assert Decimal(da["items_subtotal_pkr"]) == Decimal("385.00")
        assert Decimal(da["delivery_fee_pkr"]) == Decimal("50.00")
        assert Decimal(da["total_cod_due_pkr"]) == Decimal("435.00")

        by_lid = {it["listing_id"]: it for it in da["items"]}
        assert by_lid[str(l_rm)]["line_status"] == "REMOVED_UNAVAILABLE"
        assert by_lid[str(l_sub_src)]["line_status"] == "REMOVED_UNAVAILABLE"
        assert Decimal(by_lid[str(l_set)]["active_quantity"]) == Decimal("1.500")
        assert Decimal(by_lid[str(l_sub_tgt)]["original_quantity"]) == Decimal("0.000")
        assert Decimal(by_lid[str(l_sub_tgt)]["active_quantity"]) == Decimal("2.000")
        assert by_lid[str(l_sub_tgt)]["added_via_proposal_id"] == prop["id"]

        # Stock assertions: l_rm untouched, l_set -1.5, l_sub_src untouched, l_sub_tgt -2.0, l_toggle NULL
        assert (await _get_listing_stock(db_rollback_session, l_rm))[0] == Decimal("10.000")
        assert (await _get_listing_stock(db_rollback_session, l_set))[0] == Decimal("8.500")
        assert (await _get_listing_stock(db_rollback_session, l_sub_src))[0] == Decimal("10.000")
        assert (await _get_listing_stock(db_rollback_session, l_sub_tgt))[0] == Decimal("8.000")
        assert (await _get_listing_stock(db_rollback_session, l_toggle))[0] is None

        m1 = await _get_movements(db_rollback_session, oid1)
        assert len(m1) == 2  # RESERVE for l_set and l_sub_tgt ONLY (TOGGLE has 0 movements)
        assert all(m["movement_type"] == "RESERVE" and m["operation_id"] is None for m in m1)
        _assert_one_to_one_ledger(m1)

        jobs1 = await _get_jobs(db_rollback_session, oid1)
        assert any(j["job_type"] == "OP05_UNAVAILABLE_TIMEOUT" and j["status"] == "CANCELLED" for j in jobs1)
        assert any(j["job_type"] == "OP07_MISSED_SLOT_CHECK" and j["status"] == "PENDING" for j in jobs1)

        # Idempotent replay of APPROVE -> 200 OK
        limiter.reset()
        r_replay = await client.post(
            f"/api/v1/orders/{oid1}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_replay.status_code == 200
        assert r_replay.json()["order_status"] == "ACCEPTED"

        # Mismatched decision REJECT after APPROVE -> 409 INVALID_STATE_TRANSITION
        r_mismatch = await client.post(
            f"/api/v1/orders/{oid1}/unavailable-proposal/respond",
            json={"decision": "REJECT"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_mismatch.status_code == 409
        assert r_mismatch.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Order 2: PLACED -> ASK_ME_FIRST -> REJECT + idempotent replay
        o2 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[{"listing_id": str(l_rm), "quantity": "1.000"}, {"listing_id": str(l_set), "quantity": "1.000"}],
        )
        limiter.reset()
        r_p2 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_rm), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_p2.status_code == 200

        limiter.reset()
        r_rej = await client.post(
            f"/api/v1/orders/{o2['id']}/unavailable-proposal/respond",
            json={"decision": "REJECT", "note": "Need spinach"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_rej.status_code == 200
        dr = r_rej.json()
        assert dr["order_status"] == "CANCELLED"
        assert dr["cancellation_actor"] == "CUSTOMER"
        assert dr["cancellation_reason_code"] == "CUS_REJECTED_UNAVAILABLE_CHANGE"
        assert dr["cancellation_note"] == "Need spinach"
        assert await _get_movements(db_rollback_session, o2["id"]) == []

        # Idempotent replay of REJECT -> 200 OK; mismatched APPROVE -> 409
        r_rej_replay = await client.post(
            f"/api/v1/orders/{o2['id']}/unavailable-proposal/respond",
            json={"decision": "REJECT"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_rej_replay.status_code == 200
        r_rej_mismatch = await client.post(
            f"/api/v1/orders/{o2['id']}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_rej_mismatch.status_code == 409


# =============================================================================
# 5. Branch 3: ASK_ME_FIRST from ACCEPTED/PREPARING + Multi-Round OP-05 + Emergency Cancel
# =============================================================================


async def test_op05_ask_me_first_preparing_multi_round_and_ledger_invariants(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, default_delivery_fee_pkr=Decimal("40.00")
    )
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Apples", price_pkr=Decimal("200.00"), stock_qty=Decimal("5.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Bananas", price_pkr=Decimal("100.00"), stock_qty=Decimal("6.000"))
    l_sub = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Oranges", price_pkr=Decimal("150.00"), stock_qty=Decimal("10.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[
                {"listing_id": str(l_a), "quantity": "5.000"},  # reserves all 5 -> stock becomes 0!
                {"listing_id": str(l_b), "quantity": "2.000"},  # reserves 2 -> stock becomes 4
            ],
        )
        oid = o["id"]
        await _accept_order(client, seller_tok=seller_tok, order_id=oid)
        await _start_preparing(client, seller_tok=seller_tok, order_id=oid)

        # Verify l_a stock is 0.000 on shelf (all 5 reserved by this order)
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("0.000")
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("4.000")

        # Round 1: SET_QTY l_a 5 -> 3 AND SUBSTITUTE l_b -> l_sub (2.000)
        limiter.reset()
        r1 = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={
                "unavailable_items": [
                    {"listing_id": str(l_a), "action": "SET_QTY", "new_quantity": "3.000"},
                    {"listing_id": str(l_b), "action": "SUBSTITUTE", "target_listing_id": str(l_sub), "new_quantity": "2.000"},
                ]
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r1.status_code == 200, r1.text
        prop1_id = uuid.UUID(r1.json()["active_proposals"][0]["id"])

        limiter.reset()
        r1_app = await client.post(
            f"/api/v1/orders/{oid}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r1_app.status_code == 200, r1_app.text
        assert r1_app.json()["order_status"] == "PREPARING"  # resumed exact origin_state!
        assert Decimal(r1_app.json()["items_subtotal_pkr"]) == Decimal("900.00")  # 3*200 + 2*150
        assert Decimal(r1_app.json()["total_cod_due_pkr"]) == Decimal("940.00")

        # Stock after Round 1: l_a=2.000 (0+5-3), l_b=6.000 (4+2), l_sub=8.000 (10-2)
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("2.000")
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("6.000")
        assert (await _get_listing_stock(db_rollback_session, l_sub))[0] == Decimal("8.000")

        # Round 2: SET_QTY l_a 3 -> 1 (reverses RESERVE_ADJUST with RESTORE_ADJUST matching prop1_id!)
        limiter.reset()
        r2 = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "SET_QTY", "new_quantity": "1.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r2.status_code == 200, r2.text
        prop2_id = uuid.UUID(r2.json()["active_proposals"][0]["id"])

        limiter.reset()
        r2_app = await client.post(
            f"/api/v1/orders/{oid}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r2_app.status_code == 200, r2_app.text
        assert r2_app.json()["order_status"] == "PREPARING"
        assert Decimal(r2_app.json()["items_subtotal_pkr"]) == Decimal("500.00")  # 1*200 + 2*150
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("4.000")

        # Verify distinct notifications across both rounds (no idempotency key collision)
        notif_count = int(
            (
                await db_rollback_session.execute(
                    text("SELECT COUNT(*) FROM public.notifications WHERE order_id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).scalar_one()
        )
        assert notif_count >= 6  # placement(2) + accept + prep + r1_prop + r1_app + r2_prop + r2_app

        # Emergency cancel restores remaining RESERVE_ADJUST rows (l_a prop2 & l_sub prop1) strictly 1-to-1
        limiter.reset()
        r_ec = await client.post(
            f"/api/v1/seller/orders/{oid}/emergency-cancel",
            json={"reason_code": "SEL_EMERGENCY_CANCEL", "note": "Power outage"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ec.status_code == 200, r_ec.text

        # All stocks back to exact initial quantities!
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("5.000")
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("6.000")
        assert (await _get_listing_stock(db_rollback_session, l_sub))[0] == Decimal("10.000")

        movements = await _get_movements(db_rollback_session, oid)
        _assert_one_to_one_ledger(movements)
        # Verify prop1_id and prop2_id RESERVE_ADJUST + RESTORE_ADJUST pairs exist
        assert any(m["movement_type"] == "RESTORE_ADJUST" and m["operation_id"] == prop1_id for m in movements)
        assert any(m["movement_type"] == "RESTORE_ADJUST" and m["operation_id"] == prop2_id for m in movements)
        # Net stock delta across entire order == 0 for every listing
        for lid in (l_a, l_b, l_sub):
            net = sum((Decimal(m["quantity_delta"]) for m in movements if m["listing_id"] == lid), Decimal("0.000"))
            assert net == Decimal("0.000")


# =============================================================================
# 6. Late APPROVE with Insufficient Stock (PLACED & ACCEPTED) + ASK_ME_FIRST All Removed
# =============================================================================


async def test_op05_late_approve_insufficient_stock_and_all_removed(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item A", stock_qty=Decimal("5.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item B", stock_qty=Decimal("5.000"))
    l_sub = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Sub Item", stock_qty=Decimal("5.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Case 1: Late APPROVE from PLACED with drained stock -> 200 OK CANCELLED (SEL_OUT_OF_STOCK), 0 movements
        o1 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[{"listing_id": str(l_a), "quantity": "2.000"}, {"listing_id": str(l_b), "quantity": "3.000"}],
        )
        r_p1 = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_p1.status_code == 200

        # Drain l_b stock below 3.000 before customer approves
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET stock_qty = 1.000 WHERE id = :lid"),
            {"lid": l_b},
        )

        limiter.reset()
        r_a1 = await client.post(
            f"/api/v1/orders/{o1['id']}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_a1.status_code == 200, r_a1.text
        d1 = r_a1.json()
        assert d1["order_status"] == "CANCELLED"
        assert d1["cancellation_actor"] == "SELLER"
        assert d1["cancellation_reason_code"] == "SEL_OUT_OF_STOCK"
        assert await _get_movements(db_rollback_session, o1["id"]) == []
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("1.000")

        # Restore l_b stock for next case
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET stock_qty = 5.000 WHERE id = :lid"),
            {"lid": l_b},
        )

        # Case 2: Late APPROVE from ACCEPTED when substitute target drains -> CANCELLED (SEL_OUT_OF_STOCK) + 1-to-1 restore ALL
        o2 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[{"listing_id": str(l_a), "quantity": "2.000"}, {"listing_id": str(l_b), "quantity": "2.000"}],
        )
        await _accept_order(client, seller_tok=seller_tok, order_id=o2["id"])
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("3.000")
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("3.000")

        r_p2 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
            json={
                "unavailable_items": [
                    {"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_sub), "new_quantity": "3.000"}
                ]
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_p2.status_code == 200

        # Drain l_sub stock below 3.000 before customer approves
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET stock_qty = 1.000 WHERE id = :lid"),
            {"lid": l_sub},
        )

        limiter.reset()
        r_a2 = await client.post(
            f"/api/v1/orders/{o2['id']}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_a2.status_code == 200, r_a2.text
        d2 = r_a2.json()
        assert d2["order_status"] == "CANCELLED"
        assert d2["cancellation_actor"] == "SELLER"
        assert d2["cancellation_reason_code"] == "SEL_OUT_OF_STOCK"
        assert d2["stock_restored_at"] is not None
        # Both l_a and l_b fully restored 1-to-1; l_sub untouched
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("5.000")
        assert (await _get_listing_stock(db_rollback_session, l_b))[0] == Decimal("5.000")
        assert (await _get_listing_stock(db_rollback_session, l_sub))[0] == Decimal("1.000")
        m2 = await _get_movements(db_rollback_session, o2["id"])
        assert len(m2) == 4
        _assert_one_to_one_ledger(m2)
        jobs2 = await _get_jobs(db_rollback_session, o2["id"])
        assert all(j["status"] == "CANCELLED" for j in jobs2)

        # Case 3: ASK_ME_FIRST with all items removed -> immediate CANCELLED (no proposal)
        o3 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[{"listing_id": str(l_a), "quantity": "1.000"}],
        )
        await _accept_order(client, seller_tok=seller_tok, order_id=o3["id"])
        limiter.reset()
        r_all = await client.post(
            f"/api/v1/seller/orders/{o3['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_all.status_code == 200, r_all.text
        d3 = r_all.json()
        assert d3["order_status"] == "CANCELLED"
        assert d3["cancellation_reason_code"] == "SEL_OUT_OF_STOCK"
        assert d3["active_proposals"] == []
        assert (await _get_listing_stock(db_rollback_session, l_a))[0] == Decimal("5.000")


# =============================================================================
# 7. Real-DB Concurrency Race Tests (APPROVE vs REJECT & Double APPROVE)
# =============================================================================


def _get_owner_dsn() -> str:
    dsn = os.environ.get("MIGRATION_DATABASE_URL")
    if dsn:
        return dsn
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("MIGRATION_DATABASE_URL=") and not s.startswith("#"):
                return s.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("MIGRATION_DATABASE_URL not found for real-DB concurrency test")


def _seed_real_db_m6_fixture(
    *,
    stock_a: Decimal = Decimal("10.000"),
    stock_b: Decimal = Decimal("10.000"),
) -> dict[str, uuid.UUID]:
    dsn = _get_owner_dsn()
    customer_id = uuid.uuid4()
    seller_uid = uuid.uuid4()

    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute(
            """
            SELECT c.id AS city_id, a.id AS area_id
            FROM public.cities c
            JOIN public.faisalabad_areas a ON a.city_id = c.id
            WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
            ORDER BY a.name_en ASC
            LIMIT 1
            """
        ).fetchone()
        assert row is not None
        city_id, area_id = row[0], row[1]

        for uid, name, phone in (
            (customer_id, "M6 Race Customer", "+923001112233"),
            (seller_uid, "M6 Race Seller", "+923009998877"),
        ):
            conn.execute(
                """
                INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
                VALUES (%s, %s, %s, %s, 'en')
                """,
                (uid, name, f"{uid}@m6race.local", phone),
            )
        conn.execute("INSERT INTO public.user_roles (user_id, role) VALUES (%s, 'customer')", (customer_id,))
        conn.execute("INSERT INTO public.user_roles (user_id, role) VALUES (%s, 'customer')", (seller_uid,))
        conn.execute("INSERT INTO public.user_roles (user_id, role) VALUES (%s, 'seller')", (seller_uid,))

        seller_id = conn.execute(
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
                %s, %s, %s,
                'M6 Race Mart', 'ریس مارٹ',
                'Race Owner', '+923009998877', 'Plot 99, Faisalabad',
                31.418000, 73.079000, 'VERIFIED_ACTIVE', TRUE,
                TRUE, TRUE,
                50.00, 50.00, 15.0
            )
            RETURNING id
            """,
            (seller_uid, city_id, area_id),
        ).fetchone()[0]

        conn.execute(
            "INSERT INTO public.seller_service_areas (seller_id, area_id) VALUES (%s, %s)",
            (seller_id, area_id),
        )
        for dow in range(7):
            conn.execute(
                """
                INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time)
                VALUES (%s, %s, '08:00:00', '22:00:00')
                """,
                (seller_id, dow),
            )
        cat_id = conn.execute(
            """
            INSERT INTO public.seller_categories (seller_id, name_en, name_ur, display_order)
            VALUES (%s, 'Race Veg', 'سبزیاں', 1)
            RETURNING id
            """,
            (seller_id,),
        ).fetchone()[0]

        listing_a = conn.execute(
            """
            INSERT INTO public.seller_listings (
                seller_id, seller_category_id, title_en, title_ur, price_pkr,
                unit_type, stock_mode, stock_qty,
                seller_is_available, moderation_status
            )
            VALUES (%s, %s, 'Race Item A', 'آئٹم اے', 100.00, 'kg', 'NUMERICAL', %s, TRUE, 'ACTIVE')
            RETURNING id
            """,
            (seller_id, cat_id, stock_a),
        ).fetchone()[0]

        listing_b = conn.execute(
            """
            INSERT INTO public.seller_listings (
                seller_id, seller_category_id, title_en, title_ur, price_pkr,
                unit_type, stock_mode, stock_qty,
                seller_is_available, moderation_status
            )
            VALUES (%s, %s, 'Race Item B', 'آئٹم بی', 120.00, 'kg', 'NUMERICAL', %s, TRUE, 'ACTIVE')
            RETURNING id
            """,
            (seller_id, cat_id, stock_b),
        ).fetchone()[0]

        address_id = conn.execute(
            """
            INSERT INTO public.user_addresses (
                user_id, city_id, area_id, label, street_address, lat, lng, is_default
            )
            VALUES (%s, %s, %s, 'Home', 'House 9, Race St', 31.419000, 73.080000, TRUE)
            RETURNING id
            """,
            (customer_id, city_id, area_id),
        ).fetchone()[0]

    return {
        "customer_id": customer_id,
        "seller_uid": seller_uid,
        "seller_id": seller_id,
        "listing_a": listing_a,
        "listing_b": listing_b,
        "address_id": address_id,
    }


def _purge_real_db_m6_fixture(ids: dict[str, uuid.UUID]) -> None:
    dsn = _get_owner_dsn()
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
            conn.execute("DELETE FROM public.notification_outbox WHERE target_user_id IN (%s, %s)", (cid, suid))
            conn.execute("DELETE FROM public.notifications WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.scheduled_jobs WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_status_history WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.stock_movements WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_item_snapshots WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_change_proposals WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (order_ids,))

        conn.execute("DELETE FROM public.seller_listings WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_categories WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_opening_hours WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_service_areas WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_profiles WHERE id = %s", (sid,))
        conn.execute("DELETE FROM public.user_addresses WHERE user_id IN (%s, %s)", (cid, suid))
        conn.execute("DELETE FROM public.user_roles WHERE user_id IN (%s, %s)", (cid, suid))
        conn.execute("DELETE FROM public.user_profiles WHERE id IN (%s, %s)", (cid, suid))


def _make_real_db_app(engine, keys: LocalES256Keys) -> FastAPI:
    app = create_app()
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)
    app.dependency_overrides[get_orders_utc_now] = lambda: FIXED_NOW
    app.dependency_overrides[get_seller_orders_utc_now] = lambda: FIXED_NOW
    assert get_db not in app.dependency_overrides
    return app


async def test_real_db_concurrent_approve_vs_reject_and_double_approve(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Real-DB concurrency: (1) simultaneous APPROVE vs REJECT -> one 200, one 409;
    (2) simultaneous double APPROVE -> both 200 OK with single RESERVE_ADJUST and exact stock."""
    settings = get_settings()
    ids = _seed_real_db_m6_fixture(stock_a=Decimal("10.000"), stock_b=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Race 1: Simultaneous APPROVE vs REJECT on ACCEPTED order
            o1 = await _place_order(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                address_id=ids["address_id"],
                unavailable_pref="ASK_ME_FIRST",
                items=[
                    {"listing_id": str(ids["listing_a"]), "quantity": "3.000"},
                    {"listing_id": str(ids["listing_b"]), "quantity": "2.000"},
                ],
            )
            await _accept_order(client, seller_tok=seller_tok, order_id=o1["id"])
            limiter.reset()
            r_p1 = await client.post(
                f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
                json={"unavailable_items": [{"listing_id": str(ids["listing_a"]), "action": "SET_QTY", "new_quantity": "1.000"}]},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert r_p1.status_code == 200

            limiter.reset()
            r_app, r_rej = await asyncio.gather(
                client.post(
                    f"/api/v1/orders/{o1['id']}/unavailable-proposal/respond",
                    json={"decision": "APPROVE"},
                    headers={"Authorization": f"Bearer {cust_tok}"},
                ),
                client.post(
                    f"/api/v1/orders/{o1['id']}/unavailable-proposal/respond",
                    json={"decision": "REJECT"},
                    headers={"Authorization": f"Bearer {cust_tok}"},
                ),
            )
            statuses = sorted([r_app.status_code, r_rej.status_code])
            assert statuses == [200, 409], f"Expected [200, 409], got {statuses}: {r_app.text} | {r_rej.text}"

            # Race 2: Simultaneous double APPROVE on ACCEPTED order -> both 200 OK, exact ledger
            o2 = await _place_order(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                address_id=ids["address_id"],
                unavailable_pref="ASK_ME_FIRST",
                items=[
                    {"listing_id": str(ids["listing_a"]), "quantity": "2.000"},
                    {"listing_id": str(ids["listing_b"]), "quantity": "1.000"},
                ],
            )
            await _accept_order(client, seller_tok=seller_tok, order_id=o2["id"])
            limiter.reset()
            r_p2 = await client.post(
                f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
                json={"unavailable_items": [{"listing_id": str(ids["listing_a"]), "action": "SET_QTY", "new_quantity": "1.000"}]},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert r_p2.status_code == 200

            limiter.reset()
            ra1, ra2 = await asyncio.gather(
                client.post(
                    f"/api/v1/orders/{o2['id']}/unavailable-proposal/respond",
                    json={"decision": "APPROVE"},
                    headers={"Authorization": f"Bearer {cust_tok}"},
                ),
                client.post(
                    f"/api/v1/orders/{o2['id']}/unavailable-proposal/respond",
                    json={"decision": "APPROVE"},
                    headers={"Authorization": f"Bearer {cust_tok}"},
                ),
            )
            assert ra1.status_code == 200, ra1.text
            assert ra2.status_code == 200, ra2.text
            assert ra1.json()["order_status"] == "ACCEPTED"
            assert ra2.json()["order_status"] == "ACCEPTED"

        async with verify_engine.connect() as conn:
            m2_rows = (
                await conn.execute(
                    text(
                        """
                        SELECT id, listing_id, movement_type, operation_id, quantity_delta, reversed_movement_id
                        FROM public.stock_movements
                        WHERE order_id = :oid
                        ORDER BY created_at ASC, id ASC
                        """
                    ),
                    {"oid": uuid.UUID(o2["id"])},
                )
            ).mappings().all()
            m2 = [dict(r) for r in m2_rows]
            _assert_one_to_one_ledger(m2)
            # 2 initial RESERVE + 1 RESTORE (l_a) + 1 RESERVE_ADJUST (l_a) = 4 rows
            assert len(m2) == 4
            assert sum(1 for m in m2 if m["movement_type"] == "RESERVE_ADJUST") == 1
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m6_fixture(ids)


# =============================================================================
# 8. Reviewer & Auditor Regression Tests (a)-(g)
# =============================================================================


async def test_op05_expired_proposal_rejects_approve_and_reject(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """(a) APPROVE and REJECT with mocked clock >= expires_at return 409 INVALID_STATE_TRANSITION."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item A", stock_qty=Decimal("10.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item B", stock_qty=Decimal("10.000"))

    clock = {"now": FIXED_NOW}
    app = _build_app(db_rollback_session, local_es256_keys, clock=clock)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[{"listing_id": str(l_a), "quantity": "1.000"}, {"listing_id": str(l_b), "quantity": "1.000"}],
        )
        r_flag = await client.post(
            f"/api/v1/seller/orders/{o['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_flag.status_code == 200

        # Advance mocked clock to exact expiry boundary (+10m)
        clock["now"] = FIXED_NOW + timedelta(minutes=10)
        for decision in ("APPROVE", "REJECT"):
            limiter.reset()
            r = await client.post(
                f"/api/v1/orders/{o['id']}/unavailable-proposal/respond",
                json={"decision": decision},
                headers={"Authorization": f"Bearer {cust_tok}"},
            )
            assert r.status_code == 409, r.text
            assert r.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


async def test_op05_amount_overflow_and_sub_3dp_validation(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """(b) NUMERIC(10,2) overflow -> 422 AMOUNT_OVERFLOW; (c) sub-3dp new_quantity -> 422."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, default_delivery_fee_pkr=Decimal("50.00")
    )
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Item A", price_pkr=Decimal("100.00"), stock_qty=Decimal("10.000"))
    l_big = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Big Item", price_pkr=Decimal("100000.00"), stock_qty=Decimal("1000.000"))
    l_sub_huge = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Sub Huge", price_pkr=Decimal("500000.00"), stock_qty=Decimal("500.000"))
    l_sub_edge = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Sub Edge", price_pkr=Decimal("999999.90"), stock_qty=Decimal("200.000"))

    # Raise COD cap inside this rolled-back session so the 50M PKR NUMERIC(10,2) overflow test reaches OP-05
    await db_rollback_session.execute(
        text("UPDATE public.platform_settings SET cod_new_user_cap_pkr = 99999999.99")
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Order with surviving line = 100000 * 500 = 50,000,000.00 + l_a
        o = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[
                {"listing_id": str(l_a), "quantity": "2.000"},
                {"listing_id": str(l_big), "quantity": "500.000"},
            ],
        )
        oid = o["id"]

        # (c) Sub-3dp quantities rejected with 422
        for bad_item in (
            {"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.0004"},
            {"listing_id": str(l_a), "action": "SET_QTY", "new_quantity": "1.0004"},
        ):
            limiter.reset()
            r_dp = await client.post(
                f"/api/v1/seller/orders/{oid}/unavailable-items",
                json={"unavailable_items": [bad_item]},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert r_dp.status_code == 422, r_dp.text

        # (b1) Single line_total overflow: 500000 * 200 = 100,000,000.00 > 99,999,999.99
        limiter.reset()
        r_ov1 = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={
                "unavailable_items": [
                    {"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_sub_huge), "new_quantity": "200.000"}
                ]
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ov1.status_code == 422, r_ov1.text
        assert r_ov1.json()["error"]["details"]["reason"] == "AMOUNT_OVERFLOW"

        # (b2) Proposed subtotal overflow: surviving 50,000,000 + sub (500,000 * 100 = 50,000,000) = 100,000,000.00
        limiter.reset()
        r_ov2 = await client.post(
            f"/api/v1/seller/orders/{oid}/unavailable-items",
            json={
                "unavailable_items": [
                    {"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_sub_huge), "new_quantity": "100.000"}
                ]
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ov2.status_code == 422, r_ov2.text
        assert r_ov2.json()["error"]["details"]["reason"] == "AMOUNT_OVERFLOW"

        # (b3) Total COD overflow: subtotal = 99,999,990.00 <= MAX, but + delivery_fee (50.00) = 100,000,040.00 > MAX
        o2 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[{"listing_id": str(l_a), "quantity": "1.000"}],
        )
        limiter.reset()
        r_ov3 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/unavailable-items",
            json={
                "unavailable_items": [
                    {"listing_id": str(l_a), "action": "SUBSTITUTE", "target_listing_id": str(l_sub_edge), "new_quantity": "100.000"}
                ]
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ov3.status_code == 422, r_ov3.text
        assert r_ov3.json()["error"]["details"]["reason"] == "AMOUNT_OVERFLOW"


async def test_op05_set_qty_in_accepted_succeeds_when_seller_is_available_false(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """(d) SET_QTY in ACCEPTED/PREPARING succeeds on APPROVE even when seller_is_available = FALSE (NUMERICAL & TOGGLE)."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_num = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Num Item", price_pkr=Decimal("100.00"), stock_qty=Decimal("3.000"))
    l_tog = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Tog Item", price_pkr=Decimal("50.00"), stock_mode="TOGGLE", stock_qty=None)

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="ASK_ME_FIRST",
            items=[
                {"listing_id": str(l_num), "quantity": "3.000"},
                {"listing_id": str(l_tog), "quantity": "2.000"},
            ],
        )
        await _accept_order(client, seller_tok=seller_tok, order_id=o["id"])

        # Seller pauses both listings (seller_is_available = FALSE) because shelf is empty
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET seller_is_available = FALSE WHERE id = ANY(:lids)"),
            {"lids": [l_num, l_tog]},
        )

        limiter.reset()
        r_flag = await client.post(
            f"/api/v1/seller/orders/{o['id']}/unavailable-items",
            json={
                "unavailable_items": [
                    {"listing_id": str(l_num), "action": "SET_QTY", "new_quantity": "1.000"},
                    {"listing_id": str(l_tog), "action": "SET_QTY", "new_quantity": "1.000"},
                ]
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_flag.status_code == 200, r_flag.text

        limiter.reset()
        r_app = await client.post(
            f"/api/v1/orders/{o['id']}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_app.status_code == 200, r_app.text
        da = r_app.json()
        assert da["order_status"] == "ACCEPTED"
        assert Decimal(da["items_subtotal_pkr"]) == Decimal("150.00")  # 1*100 + 1*50
        # l_num stock restored by 3 - 1 = +2.000, seller_is_available still FALSE!
        assert (await _get_listing_stock(db_rollback_session, l_num)) == (Decimal("2.000"), False)
        assert (await _get_listing_stock(db_rollback_session, l_tog)) == (None, False)
        m = await _get_movements(db_rollback_session, o["id"])
        assert len(m) == 3  # RESERVE -3, RESTORE +3, RESERVE_ADJUST -1
        _assert_one_to_one_ledger(m)


async def test_op05_commission_platform_fee_and_pickup_no_op07(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """(f) Non-zero commission_rate_bps + platform_fee_pkr ROUND_HALF_UP;
    (g) PICKUP from PLACED requires no eta_minutes and schedules zero OP07_MISSED_SLOT_CHECK."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, default_delivery_fee_pkr=Decimal("50.00")
    )
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)

    l_a = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Frac A", price_pkr=Decimal("100.05"), stock_qty=Decimal("10.000"))
    l_b = await _seed_listing(db_rollback_session, seller_id=seller_id, seller_category_id=cat_id, title_en="Frac B", price_pkr=Decimal("75.00"), stock_qty=Decimal("10.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # (f) DELIVERY order with non-zero commission_rate_bps=250 & platform_fee_pkr=15.00
        o_comm = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            address_id=addr_id,
            unavailable_pref="REMOVE_AND_DELIVER_REST",
            items=[
                {"listing_id": str(l_a), "quantity": "0.333"},  # 0.333 * 100.05 = 33.31665 -> 33.32
                {"listing_id": str(l_b), "quantity": "1.000"},  # 75.00
            ],
        )
        # Set non-zero commission_rate_bps & platform_fee_pkr on this test order only (never touching platform_settings)
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.orders
                SET commission_rate_bps = 250,
                    platform_fee_pkr = 15.00,
                    commission_amount_pkr = ROUND(items_subtotal_pkr * 250 / 10000.0, 2),
                    total_cod_due_pkr = items_subtotal_pkr + delivery_fee_pkr + 15.00
                WHERE id = :oid
                """
            ),
            {"oid": uuid.UUID(o_comm["id"])},
        )
        limiter.reset()
        r_comm = await client.post(
            f"/api/v1/seller/orders/{o_comm['id']}/unavailable-items",
            json={
                "unavailable_items": [{"listing_id": str(l_b), "action": "REMOVE", "new_quantity": "0.000"}],
                "accept_remaining_if_placed": True,
                "eta_minutes": 30,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_comm.status_code == 200, r_comm.text
        dc = r_comm.json()
        # Surviving subtotal = 33.32; commission = 33.32 * 0.025 = 0.833 -> 0.83 (ROUND_HALF_UP)
        # total_cod_due_pkr = 33.32 + 50.00 (frozen) + 15.00 (frozen) = 98.32
        assert Decimal(dc["items_subtotal_pkr"]) == Decimal("33.32")
        assert Decimal(dc["commission_amount_pkr"]) == Decimal("0.83")
        assert Decimal(dc["delivery_fee_pkr"]) == Decimal("50.00")
        assert Decimal(dc["platform_fee_pkr"]) == Decimal("15.00")
        assert Decimal(dc["total_cod_due_pkr"]) == Decimal("98.32")

        # (g1) PICKUP + REMOVE_AND_DELIVER_REST from PLACED: no eta_minutes required, 0 OP07 jobs
        o_p1 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            unavailable_pref="REMOVE_AND_DELIVER_REST",
            items=[{"listing_id": str(l_a), "quantity": "1.000"}, {"listing_id": str(l_b), "quantity": "1.000"}],
        )
        limiter.reset()
        r_p1 = await client.post(
            f"/api/v1/seller/orders/{o_p1['id']}/unavailable-items",
            json={
                "unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}],
                "accept_remaining_if_placed": True,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_p1.status_code == 200, r_p1.text
        assert r_p1.json()["order_status"] == "ACCEPTED"
        assert r_p1.json()["promised_eta_at"] is None
        jobs_p1 = await _get_jobs(db_rollback_session, o_p1["id"])
        assert not any(j["job_type"] == "OP07_MISSED_SLOT_CHECK" for j in jobs_p1)

        # (g2) PICKUP + ASK_ME_FIRST from PLACED: no eta_minutes, APPROVE -> ACCEPTED with 0 OP07 jobs
        o_p2 = await _place_order(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            unavailable_pref="ASK_ME_FIRST",
            items=[{"listing_id": str(l_a), "quantity": "1.000"}, {"listing_id": str(l_b), "quantity": "1.000"}],
        )
        limiter.reset()
        r_p2_flag = await client.post(
            f"/api/v1/seller/orders/{o_p2['id']}/unavailable-items",
            json={"unavailable_items": [{"listing_id": str(l_a), "action": "REMOVE", "new_quantity": "0.000"}]},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_p2_flag.status_code == 200, r_p2_flag.text
        assert r_p2_flag.json()["active_proposals"][0]["promised_eta_at"] is None

        limiter.reset()
        r_p2_app = await client.post(
            f"/api/v1/orders/{o_p2['id']}/unavailable-proposal/respond",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_p2_app.status_code == 200, r_p2_app.text
        assert r_p2_app.json()["order_status"] == "ACCEPTED"
        assert r_p2_app.json()["promised_eta_at"] is None
        jobs_p2 = await _get_jobs(db_rollback_session, o_p2["id"])
        assert not any(j["job_type"] == "OP07_MISSED_SLOT_CHECK" for j in jobs_p2)


async def test_real_db_concurrent_substitute_vs_accept_no_deadlock(
    local_es256_keys: LocalES256Keys,
) -> None:
    """(e) Real-DB concurrent flag_unavailable_items (SUBSTITUTE L1 -> L2) vs accept_order ([L1, L2]): zero 40P01 deadlocks."""
    settings = get_settings()
    ids = _seed_real_db_m6_fixture(stock_a=Decimal("10.000"), stock_b=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Order 1 has L1 only -> will SUBSTITUTE L1 -> L2 (locks {L1, L2} in id ASC order FOR SHARE)
            o1 = await _place_order(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                address_id=ids["address_id"],
                unavailable_pref="ASK_ME_FIRST",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "2.000"}],
            )
            # Order 2 has [L1, L2] -> will accept_order (locks {L1, L2} in id ASC order FOR UPDATE)
            o2 = await _place_order(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                address_id=ids["address_id"],
                unavailable_pref="ASK_ME_FIRST",
                items=[
                    {"listing_id": str(ids["listing_a"]), "quantity": "2.000"},
                    {"listing_id": str(ids["listing_b"]), "quantity": "2.000"},
                ],
            )

            limiter.reset()
            r_sub, r_acc = await asyncio.gather(
                client.post(
                    f"/api/v1/seller/orders/{o1['id']}/unavailable-items",
                    json={
                        "unavailable_items": [
                            {
                                "listing_id": str(ids["listing_a"]),
                                "action": "SUBSTITUTE",
                                "target_listing_id": str(ids["listing_b"]),
                                "new_quantity": "2.000",
                            }
                        ]
                    },
                    headers={"Authorization": f"Bearer {seller_tok}"},
                ),
                client.post(
                    f"/api/v1/seller/orders/{o2['id']}/accept",
                    json={"eta_minutes": 45},
                    headers={"Authorization": f"Bearer {seller_tok}"},
                ),
            )
            assert r_sub.status_code == 200, r_sub.text
            assert r_acc.status_code == 200, r_acc.text
            assert r_sub.json()["order_status"] == "AWAITING_CUSTOMER_ITEM_APPROVAL"
            assert r_acc.json()["order_status"] == "ACCEPTED"
    finally:
        await app_engine.dispose()
        _purge_real_db_m6_fixture(ids)
