"""Integration & real-DB concurrency tests for Milestone 5b:
Handover, COD discrepancy matrix, failed handover (incl. pickup no-show window),
customer cancel Branch B, seller prep-cancel/respond, seller emergency-cancel,
customer confirm-received, and NUL-byte validation (`06` §8.1, §8.3).
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Awaitable, Callable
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

from app.api.deps import DownloadUrlSigner, get_download_url_signer
from app.api.v1.orders import get_utc_now as get_orders_utc_now
from app.api.v1.seller_orders import get_utc_now as get_seller_orders_utc_now
from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.core.rate_limit import limiter
from app.main import create_app
from app.services.storage import (
    DISPUTE_EVIDENCE_BUCKET,
    VERIFICATION_DOCS_BUCKET,
    create_signed_download_url,
)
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
    download_url_signer: DownloadUrlSigner | None = None,
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        async with session.begin_nested():
            yield session

    def _now() -> datetime:
        return clock["now"] if clock is not None else fixed_now

    async def _noop_signer(bucket: str, storage_path: str) -> str | None:
        return None

    active_signer = download_url_signer or _noop_signer
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_orders_utc_now] = _now
    app.dependency_overrides[get_seller_orders_utc_now] = _now
    app.dependency_overrides[get_download_url_signer] = lambda: active_signer
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "M5b User",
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
            "email": f"{uid}@m5b.local",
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
    shop_name_en: str = "M5b Fresh Mart",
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
                VALUES (:sid, :dow, :open_t, :close_t)
                """
            ),
            {"sid": sid, "dow": dow, "open_t": open_time, "close_t": close_time},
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
                VALUES (:uid, :cid, :aid, 'Home', 'House 12 Street 3', 'Near Park', 31.4120, 73.1090, TRUE)
                RETURNING id
                """
            ),
            {"uid": user_id, "cid": city_id, "aid": area_id},
        )
    ).scalar_one()


async def _seed_listing(
    session: AsyncSession,
    *,
    seller_id: uuid.UUID,
    cat_id: uuid.UUID,
    title_en: str = "Tomato",
    price_pkr: Decimal = Decimal("100.00"),
    stock_mode: str = "NUMERICAL",
    stock_qty: Decimal | None = Decimal("10.000"),
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id, title_en, title_ur,
                    price_pkr, unit_type, stock_mode, stock_qty, seller_is_available
                )
                VALUES (
                    :sid, :cat_id, :title_en, 'ٹماٹر',
                    :price_pkr, 'kg', :stock_mode, :stock_qty, TRUE
                )
                RETURNING id
                """
            ),
            {
                "sid": seller_id,
                "cat_id": cat_id,
                "title_en": title_en,
                "price_pkr": price_pkr,
                "stock_mode": stock_mode,
                "stock_qty": stock_qty,
            },
        )
    ).scalar_one()


async def _place_order_via_api(
    client: httpx.AsyncClient,
    *,
    cust_tok: str,
    seller_id: uuid.UUID,
    fulfilment_type: str,
    items: list[dict[str, Any]],
    address_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    limiter.reset()
    body: dict[str, Any] = {
        "seller_id": str(seller_id),
        "fulfilment_type": fulfilment_type,
        "schedule_type": "IMMEDIATE",
        "contact_phone": "+923001112233",
        "items": items,
    }
    if address_id is not None:
        body["delivery_address_id"] = str(address_id)
    resp = await client.post(
        "/api/v1/orders",
        json=body,
        headers={
            "Authorization": f"Bearer {cust_tok}",
            "Idempotency-Key": str(uuid.uuid4()),
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _advance_to_out_for_delivery(
    client: httpx.AsyncClient,
    *,
    seller_tok: str,
    oid: str,
) -> dict[str, Any]:
    limiter.reset()
    r = await client.post(
        f"/api/v1/seller/orders/{oid}/accept",
        json={"eta_minutes": 30},
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    limiter.reset()
    r = await client.post(
        f"/api/v1/seller/orders/{oid}/start-preparing",
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    limiter.reset()
    r = await client.post(
        f"/api/v1/seller/orders/{oid}/dispatch",
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _advance_to_ready_for_pickup(
    client: httpx.AsyncClient,
    *,
    seller_tok: str,
    oid: str,
) -> dict[str, Any]:
    limiter.reset()
    r = await client.post(
        f"/api/v1/seller/orders/{oid}/accept",
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    limiter.reset()
    r = await client.post(
        f"/api/v1/seller/orders/{oid}/start-preparing",
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    limiter.reset()
    r = await client.post(
        f"/api/v1/seller/orders/{oid}/ready-for-pickup",
        headers={"Authorization": f"Bearer {seller_tok}"},
    )
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------------------
# 1. Handover Happy Paths, COD Matrix & Idempotency
# ---------------------------------------------------------------------------


async def test_handover_exact_cash_delivery_and_pickup_and_idempotency(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Exact cash handover from OUT_FOR_DELIVERY and READY_FOR_PICKUP cancels OP07, schedules OP06, and is idempotent."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, price_pkr=Decimal("200.00"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # DELIVERY: 2 * 200 + 50 delivery_fee = 450.00
        order_del = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            address_id=addr_id,
            items=[{"listing_id": str(listing_id), "quantity": "2.000"}],
        )
        oid_del = order_del["id"]
        await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=oid_del)

        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid_del}/handover",
            json={"cash_received": True, "collected_cash_pkr": "450.00", "discrepancy_note": None},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["order_status"] == "DELIVERED_PENDING_CONFIRM"
        assert data["delivery_status"] == "HANDED_OVER"
        assert data["payment_status"] == "COD_COLLECTED"
        assert Decimal(data["collected_cash_pkr"]) == Decimal("450.00")
        assert data["handed_over_at"] is not None
        assert data["issue_window_ends_at"] is not None
        assert data["cod_discrepancy"] is None

        # Verify OP07 cancelled and OP06 scheduled at ts + 2h
        jobs = (
            await db_rollback_session.execute(
                text(
                    "SELECT job_type, status, run_at FROM public.scheduled_jobs "
                    "WHERE order_id = :oid"
                ),
                {"oid": uuid.UUID(oid_del)},
            )
        ).mappings().all()
        job_map = {j["job_type"]: j for j in jobs}
        assert job_map["OP07_MISSED_SLOT_CHECK"]["status"] == "CANCELLED"
        assert job_map["OP06_HANDOVER_AUTOCOMPLETE"]["status"] == "PENDING"
        assert job_map["OP06_HANDOVER_AUTOCOMPLETE"]["run_at"] == FIXED_NOW + timedelta(hours=2)

        # Exact idempotent replay -> 200 OK
        limiter.reset()
        r_dup = await client.post(
            f"/api/v1/seller/orders/{oid_del}/handover",
            json={"cash_received": True, "collected_cash_pkr": "450.00"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_dup.status_code == 200, r_dup.text

        # Conflicting replay -> 409 INVALID_STATE_TRANSITION
        limiter.reset()
        r_conflict = await client.post(
            f"/api/v1/seller/orders/{oid_del}/handover",
            json={"cash_received": False, "collected_cash_pkr": "400.00", "discrepancy_note": "Short 50"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_conflict.status_code == 409
        assert r_conflict.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # PICKUP handover from READY_FOR_PICKUP: 1 * 200 = 200.00
        order_pk = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        oid_pk = order_pk["id"]
        await _advance_to_ready_for_pickup(client, seller_tok=seller_tok, oid=oid_pk)

        limiter.reset()
        r_pk = await client.post(
            f"/api/v1/seller/orders/{oid_pk}/handover",
            json={"cash_received": True, "collected_cash_pkr": "200.00"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_pk.status_code == 200, r_pk.text
        assert r_pk.json()["order_status"] == "DELIVERED_PENDING_CONFIRM"
        assert r_pk.json()["payment_status"] == "COD_COLLECTED"


async def test_handover_cod_discrepancy_zero_partial_excess_and_422_matrix(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """COD discrepancy handles zero, partial, and excess amounts; 422 matrix rejects all invalid combinations."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, price_pkr=Decimal("100.00"), stock_qty=Decimal("50.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Place 4 pickup orders (total_cod_due_pkr = 200.00 each)
        oids = []
        for _ in range(4):
            o = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=seller_id,
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(listing_id), "quantity": "2.000"}],
            )
            await _advance_to_ready_for_pickup(client, seller_tok=seller_tok, oid=o["id"])
            oids.append(o["id"])

        # 422 matrix on oids[0]
        bad_cases = [
            # cash_received=True with wrong amount
            ({"cash_received": True, "collected_cash_pkr": "150.00"}, "COD_AMOUNT_MISMATCH"),
            # cash_received=True with discrepancy_note
            ({"cash_received": True, "collected_cash_pkr": "200.00", "discrepancy_note": "extra note"}, "DISCREPANCY_NOTE_NOT_ALLOWED_WHEN_CASH_RECEIVED"),
            # cash_received=False with exact due
            ({"cash_received": False, "collected_cash_pkr": "200.00", "discrepancy_note": "none"}, "COD_DISCREPANCY_AMOUNT_CANNOT_EQUAL_DUE"),
            # cash_received=False without note
            ({"cash_received": False, "collected_cash_pkr": "100.00", "discrepancy_note": "   "}, "DISCREPANCY_NOTE_REQUIRED"),
        ]
        for payload, expected_reason in bad_cases:
            limiter.reset()
            resp = await client.post(
                f"/api/v1/seller/orders/{oids[0]}/handover",
                json=payload,
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert resp.status_code == 422, resp.text
            err = resp.json()["error"]
            assert err["code"] == "VALIDATION_ERROR"
            assert err["details"]["reason"] == expected_reason

        # >2dp and negative rejected with 422
        for bad_amt in ("100.123", "100.000", "-5.00"):
            limiter.reset()
            resp = await client.post(
                f"/api/v1/seller/orders/{oids[0]}/handover",
                json={"cash_received": False, "collected_cash_pkr": bad_amt, "discrepancy_note": "bad"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert resp.status_code == 422, resp.text

        # Zero (0.00), Partial (150.00), Excess (250.00)
        for oid, amt, note in [
            (oids[1], "0.00", "Customer promised to pay later"),
            (oids[2], "150.00", "Short by 50 PKR"),
            (oids[3], "250.00", "Customer paid 250 without change"),
        ]:
            limiter.reset()
            resp = await client.post(
                f"/api/v1/seller/orders/{oid}/handover",
                json={"cash_received": False, "collected_cash_pkr": amt, "discrepancy_note": note},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert resp.status_code == 200, resp.text
            d = resp.json()
            assert d["order_status"] == "DELIVERED_PENDING_CONFIRM"
            assert d["payment_status"] == "DISCREPANCY_REPORTED"
            assert Decimal(d["collected_cash_pkr"]) == Decimal(amt)
            assert d["cod_discrepancy"] is not None
            assert Decimal(d["cod_discrepancy"]["expected_cash_pkr"]) == Decimal("200.00")
            assert Decimal(d["cod_discrepancy"]["claimed_cash_pkr"]) == Decimal(amt)
            assert d["cod_discrepancy"]["description"] == note
            assert d["cod_discrepancy"]["reported_by_role"] == "seller"
            assert d["cod_discrepancy"]["status"] == "DISCREPANCY_REPORTED"

            # Customer detail view also exposes cod_discrepancy
            limiter.reset()
            r_cust = await client.get(
                f"/api/v1/orders/{oid}",
                headers={"Authorization": f"Bearer {cust_tok}"},
            )
            assert r_cust.status_code == 200, r_cust.text
            assert r_cust.json()["cod_discrepancy"]["description"] == note

        # Idempotent replay on discrepancy (matching) -> 200; mismatched note -> 409
        limiter.reset()
        r_ok = await client.post(
            f"/api/v1/seller/orders/{oids[2]}/handover",
            json={"cash_received": False, "collected_cash_pkr": "150.00", "discrepancy_note": "Short by 50 PKR"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ok.status_code == 200, r_ok.text

        limiter.reset()
        r_bad = await client.post(
            f"/api/v1/seller/orders/{oids[2]}/handover",
            json={"cash_received": False, "collected_cash_pkr": "150.00", "discrepancy_note": "Different note"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_bad.status_code == 409
        assert r_bad.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


async def test_handover_from_dispatch_intercept_requested_cancels_op04(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Handover from DISPATCH_INTERCEPT_REQUESTED succeeds and cancels OP04_DISPATCH_INTERCEPT."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, price_pkr=Decimal("100.00"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            address_id=addr_id,
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        oid = o["id"]
        await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=oid)

        # Put order in DISPATCH_INTERCEPT_REQUESTED with a PENDING OP04 job
        await db_rollback_session.execute(
            text("UPDATE public.orders SET order_status = 'DISPATCH_INTERCEPT_REQUESTED' WHERE id = :oid"),
            {"oid": uuid.UUID(oid)},
        )
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.scheduled_jobs (order_id, job_type, status, run_at, next_retry_at)
                VALUES (:oid, 'OP04_DISPATCH_INTERCEPT', 'PENDING', :run_at, :run_at)
                """
            ),
            {"oid": uuid.UUID(oid), "run_at": FIXED_NOW + timedelta(minutes=5)},
        )

        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid}/handover",
            json={"cash_received": True, "collected_cash_pkr": "150.00"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["order_status"] == "DELIVERED_PENDING_CONFIRM"

        op04_status = (
            await db_rollback_session.execute(
                text(
                    "SELECT status FROM public.scheduled_jobs "
                    "WHERE order_id = :oid AND job_type = 'OP04_DISPATCH_INTERCEPT'"
                ),
                {"oid": uuid.UUID(oid)},
            )
        ).scalar_one()
        assert op04_status == "CANCELLED"


# ---------------------------------------------------------------------------
# 2. Failed Handover, restore_stock, Evidence Path & Pickup No-Show Window
# ---------------------------------------------------------------------------


async def test_failed_handover_restore_stock_true_vs_false_and_evidence_path(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Failed handover honours restore_stock=true vs false, validates evidence_image_path, and rejects CUS_PICKUP_NO_SHOW on DELIVERY."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, stock_qty=Decimal("10.000"))

    signer_calls: list[tuple[str, str]] = []

    async def _mock_signer(bucket: str, storage_path: str) -> str | None:
        signer_calls.append((bucket, storage_path))
        return f"https://signed.example/{bucket}/{storage_path}"

    app = _build_app(
        db_rollback_session,
        local_es256_keys,
        download_url_signer=_mock_signer,
    )
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o1 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            address_id=addr_id,
            items=[{"listing_id": str(listing_id), "quantity": "3.000"}],
        )
        o2 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            address_id=addr_id,
            items=[{"listing_id": str(listing_id), "quantity": "2.000"}],
        )
        await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=o1["id"])
        await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=o2["id"])
        # Stock is now 10 - 3 - 2 = 5.000

        # CUS_PICKUP_NO_SHOW on DELIVERY -> 422
        limiter.reset()
        r_bad_reason = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "No show", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_bad_reason.status_code == 422
        assert r_bad_reason.json()["error"]["code"] == "VALIDATION_ERROR"

        # Disallowed evidence_image_path values (schema segment validation + cross-order IDOR) -> 422
        for bad_path in (
            "../etc/passwd",
            "a\\b.jpg",
            "/leading/slash.jpg",
            "https://evil.com/a.jpg",
            f"orders/{o1['id']}/%2e%2e/secret.jpg",
            f"orders/{o1['id']}/a.jpg?x=1",
            f"orders/{o1['id']}/a.jpg#frag",
            f"orders/{o1['id']}/a\nb.jpg",
            f"orders/{o1['id']}/",
        ):
            limiter.reset()
            r_bp = await client.post(
                f"/api/v1/seller/orders/{o1['id']}/failed-handover",
                json={
                    "reason": "CUS_UNREACHABLE",
                    "note": "No answer",
                    "evidence_image_path": bad_path,
                    "restore_stock": True,
                },
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
            assert r_bp.status_code == 422, f"Expected 422 for {bad_path!r}: {r_bp.text}"

        # Cross-order evidence_image_path IDOR -> 422 VALIDATION_ERROR (INVALID_EVIDENCE_IMAGE_PATH)
        limiter.reset()
        r_idor = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/failed-handover",
            json={
                "reason": "CUS_UNREACHABLE",
                "note": "No answer",
                "evidence_image_path": f"orders/{o2['id']}/photo.jpg",
                "restore_stock": True,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_idor.status_code == 422, r_idor.text
        assert r_idor.json()["error"]["code"] == "VALIDATION_ERROR"
        assert r_idor.json()["error"]["details"]["reason"] == "INVALID_EVIDENCE_IMAGE_PATH"

        # o1 with restore_stock=True + valid evidence_image_path (injected signer, zero live HTTP)
        valid_path = f"orders/{o1['id']}/gate.jpg"
        expected_signed = f"https://signed.example/{DISPUTE_EVIDENCE_BUCKET}/{valid_path}"
        limiter.reset()
        r1 = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/failed-handover",
            json={
                "reason": "CUS_UNREACHABLE",
                "note": "Phone switched off",
                "evidence_image_path": valid_path,
                "restore_stock": True,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["order_status"] == "FAILED_HANDOVER"
        assert d1["payment_status"] == "NOT_APPLICABLE_CANCELLED"
        assert d1["delivery_status"] == "FAILED_ATTEMPT"
        assert d1["failed_handover_reason"] == "CUS_UNREACHABLE"
        assert d1["failed_handover_admin_status"] == "PENDING_REVIEW"
        assert d1["failed_handover_image_path"] == valid_path
        assert d1["failed_handover_image_signed_url"] == expected_signed
        assert d1["stock_restored_at"] is not None

        # Detail views (seller & customer) also populate signed URL via injected post-commit signer
        limiter.reset()
        r_get_s = await client.get(
            f"/api/v1/seller/orders/{o1['id']}",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_get_s.status_code == 200, r_get_s.text
        assert r_get_s.json()["failed_handover_image_signed_url"] == expected_signed

        limiter.reset()
        r_get_c = await client.get(
            f"/api/v1/orders/{o1['id']}",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_get_c.status_code == 200, r_get_c.text
        assert r_get_c.json()["failed_handover_image_signed_url"] == expected_signed

        # Stock restored by +3 -> 8.000
        qty1 = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": listing_id},
            )
        ).scalar_one()
        assert Decimal(qty1) == Decimal("8.000")

        # Idempotent replay on o1 (exact match) -> 200 (still uses injected signer, zero live HTTP)
        limiter.reset()
        r1_dup = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/failed-handover",
            json={
                "reason": "CUS_UNREACHABLE",
                "note": "Phone switched off",
                "evidence_image_path": valid_path,
                "restore_stock": True,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r1_dup.status_code == 200, r1_dup.text
        assert r1_dup.json()["failed_handover_image_signed_url"] == expected_signed
        assert len(signer_calls) == 4

        limiter.reset()
        r1_mismatch = await client.post(
            f"/api/v1/seller/orders/{o1['id']}/failed-handover",
            json={
                "reason": "CUS_UNREACHABLE",
                "note": "Phone switched off",
                "evidence_image_path": f"orders/{o1['id']}/gate.jpg",
                "restore_stock": False,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r1_mismatch.status_code == 409

        # o2 with restore_stock=False -> stock stays 8.000, stock_restored_at IS NULL
        limiter.reset()
        r2 = await client.post(
            f"/api/v1/seller/orders/{o2['id']}/failed-handover",
            json={
                "reason": "CUS_REFUSED_COD",
                "note": "Perishable produce spoiled in transit",
                "restore_stock": False,
            },
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r2.status_code == 200, r2.text
        assert r2.json()["stock_restored_at"] is None

        qty2 = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": listing_id},
            )
        ).scalar_one()
        assert Decimal(qty2) == Decimal("8.000")


async def test_pickup_noshow_window_all_five_clock_cases(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Verify all 5 CUS_PICKUP_NO_SHOW window rules with injected clock (zero sleeps):
    1) Standard 2h wait
    2) Shop close earlier than 2h
    3) Post-midnight after shop close
    4) pickup_paused_seconds extends 2h deadline
    5) Ready after shop close falls back to 2h deadline
    """
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        open_time=time(8, 0, 0),
        close_time=time(22, 0, 0),
    )
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, stock_qty=Decimal("50.000"))

    clock = {"now": FIXED_NOW}
    app = _build_app(db_rollback_session, local_es256_keys, clock=clock)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async def _make_ready_pickup(ready_utc: datetime) -> str:
        clock["now"] = FIXED_NOW  # place while shop is open (12:00 PKT)
        o = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        await _advance_to_ready_for_pickup(client, seller_tok=seller_tok, oid=o["id"])
        await db_rollback_session.execute(
            text("UPDATE public.orders SET ready_for_pickup_at = :ts WHERE id = :oid"),
            {"ts": ready_utc, "oid": uuid.UUID(o["id"])},
        )
        return o["id"]

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Case 1: Ready at 12:00 PKT (07:00Z), shop closes 22:00 PKT -> deadline 14:00 PKT (09:00Z)
        oid1 = await _make_ready_pickup(datetime(2026, 12, 9, 7, 0, 0, tzinfo=timezone.utc))
        clock["now"] = datetime(2026, 12, 9, 8, 59, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid1}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "Too early", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "PICKUP_NOSHOW_WINDOW_NOT_MET"

        clock["now"] = datetime(2026, 12, 9, 9, 0, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid1}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "Waited 2h", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 200, r.text

        # Case 2: Ready at 21:00 PKT (16:00Z), shop closes 22:00 PKT (17:00Z) -> deadline 17:00Z
        oid2 = await _make_ready_pickup(datetime(2026, 12, 9, 16, 0, 0, tzinfo=timezone.utc))
        clock["now"] = datetime(2026, 12, 9, 16, 59, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid2}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "Before close", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "PICKUP_NOSHOW_WINDOW_NOT_MET"

        clock["now"] = datetime(2026, 12, 9, 17, 0, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid2}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "At close", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 200, r.text

        # Case 3: Post-midnight: Ready at 21:30 PKT (16:30Z), shop closed 22:00 PKT (17:00Z);
        # seller logs at next-day 00:15 PKT (19:15Z) -> must succeed (anchored to ready_local.date()).
        oid3 = await _make_ready_pickup(datetime(2026, 12, 9, 16, 30, 0, tzinfo=timezone.utc))
        clock["now"] = datetime(2026, 12, 9, 19, 15, 0, tzinfo=timezone.utc)  # 2026-12-10 00:15 PKT
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid3}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "Post midnight", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 200, r.text

        # Case 4: pickup_paused_seconds = 1800 (30m) extends 12:00 PKT + 2h to 14:30 PKT (09:30Z)
        oid4 = await _make_ready_pickup(datetime(2026, 12, 9, 7, 0, 0, tzinfo=timezone.utc))
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.order_monitor_states (order_id, pickup_paused_seconds)
                VALUES (:oid, 1800)
                """
            ),
            {"oid": uuid.UUID(oid4)},
        )
        clock["now"] = datetime(2026, 12, 9, 9, 15, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid4}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "During paused ext", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "PICKUP_NOSHOW_WINDOW_NOT_MET"

        clock["now"] = datetime(2026, 12, 9, 9, 30, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid4}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "After paused ext", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 200, r.text

        # Case 5: Ready AFTER shop close (22:30 PKT = 17:30Z, close=22:00 PKT) -> requires 2h (00:30 PKT = 19:30Z)
        oid5 = await _make_ready_pickup(datetime(2026, 12, 9, 17, 30, 0, tzinfo=timezone.utc))
        clock["now"] = datetime(2026, 12, 9, 18, 0, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid5}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "Too early after close", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "PICKUP_NOSHOW_WINDOW_NOT_MET"

        clock["now"] = datetime(2026, 12, 9, 19, 30, 0, tzinfo=timezone.utc)
        limiter.reset()
        r = await client.post(
            f"/api/v1/seller/orders/{oid5}/failed-handover",
            json={"reason": "CUS_PICKUP_NO_SHOW", "note": "2h after late ready", "restore_stock": True},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------
# 3. Customer Cancel Branch B, Prep-Cancel Respond, One-Time Limit & Regressions
# ---------------------------------------------------------------------------


async def test_branch_b_cancel_and_prep_cancel_respond_accept_and_reject(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Branch B cancel from PREPARING and READY_FOR_PICKUP; seller ACCEPT restores stock & clears pause; REJECT escalates."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, stock_qty=Decimal("10.000"))

    clock = {"now": FIXED_NOW}
    app = _build_app(db_rollback_session, local_es256_keys, clock=clock)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Order 1: PREPARING -> Branch B -> seller ACCEPT
        o1 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "3.000"}],
        )
        oid1 = o1["id"]
        limiter.reset()
        assert (await client.post(f"/api/v1/seller/orders/{oid1}/accept", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200
        limiter.reset()
        assert (await client.post(f"/api/v1/seller/orders/{oid1}/start-preparing", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200

        limiter.reset()
        r_req = await client.post(
            f"/api/v1/orders/{oid1}/cancel",
            json={"note": "Need to cancel"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_req.status_code == 200, r_req.text
        d_req = r_req.json()
        assert d_req["order_status"] == "PREP_CANCEL_REQUESTED"
        assert d_req["prep_cancel_used"] is True
        assert d_req["prep_cancel_origin_state"] == "PREPARING"
        assert d_req["prep_cancel_requested_at"] is not None

        # Verify order_monitor_states.escalation_paused_at set and OP03_PREP_CANCEL_SELLER scheduled
        paused_at = (
            await db_rollback_session.execute(
                text("SELECT escalation_paused_at FROM public.order_monitor_states WHERE order_id = :oid"),
                {"oid": uuid.UUID(oid1)},
            )
        ).scalar_one()
        assert paused_at == FIXED_NOW

        op03_seller = (
            await db_rollback_session.execute(
                text(
                    "SELECT status, run_at FROM public.scheduled_jobs "
                    "WHERE order_id = :oid AND job_type = 'OP03_PREP_CANCEL_SELLER'"
                ),
                {"oid": uuid.UUID(oid1)},
            )
        ).mappings().one()
        assert op03_seller["status"] == "PENDING"
        assert op03_seller["run_at"] == FIXED_NOW + timedelta(minutes=5)

        # Second cancel while PREP_CANCEL_REQUESTED -> 409 BLOCKED_BY_ACTIVE_SUB_WORKFLOW
        limiter.reset()
        r_blk = await client.post(
            f"/api/v1/orders/{oid1}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_blk.status_code == 409
        assert r_blk.json()["error"]["code"] == "BLOCKED_BY_ACTIVE_SUB_WORKFLOW"

        # Seller ACCEPT
        limiter.reset()
        r_acc = await client.post(
            f"/api/v1/seller/orders/{oid1}/prep-cancel/respond",
            json={"decision": "ACCEPT", "note": "Okay no problem"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_acc.status_code == 200, r_acc.text
        d_acc = r_acc.json()
        assert d_acc["order_status"] == "CANCELLED"
        assert d_acc["cancellation_actor"] == "CUSTOMER"
        assert d_acc["cancellation_reason_code"] == "CUS_PREP_CANCEL_APPROVED"
        assert d_acc["cancellation_note"] == "Okay no problem"
        assert d_acc["stock_restored_at"] is not None

        # Monitor pause cleared, OP03_PREP_CANCEL_SELLER cancelled, stock restored to 10.000
        paused_after = (
            await db_rollback_session.execute(
                text("SELECT escalation_paused_at FROM public.order_monitor_states WHERE order_id = :oid"),
                {"oid": uuid.UUID(oid1)},
            )
        ).scalar_one()
        assert paused_after is None

        qty_after = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": listing_id},
            )
        ).scalar_one()
        assert Decimal(qty_after) == Decimal("10.000")

        # Idempotent replay ACCEPT -> 200; conflicting REJECT -> 409
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid1}/prep-cancel/respond",
                json={"decision": "ACCEPT", "note": "Okay no problem"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid1}/prep-cancel/respond",
                json={"decision": "REJECT"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 409

        # Order 2: READY_FOR_PICKUP -> Branch B -> seller REJECT -> ADMIN_ESCALATED
        o2 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "2.000"}],
        )
        oid2 = o2["id"]
        await _advance_to_ready_for_pickup(client, seller_tok=seller_tok, oid=oid2)

        clock["now"] = FIXED_NOW
        limiter.reset()
        r_req2 = await client.post(
            f"/api/v1/orders/{oid2}/cancel",
            json={"note": "Cannot pick up"},
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_req2.status_code == 200, r_req2.text
        assert r_req2.json()["prep_cancel_origin_state"] == "READY_FOR_PICKUP"

        # Seller rejects 2 minutes later -> OP03_PREP_CANCEL_ADMIN run_at = prep_cancel_requested_at + 20m
        clock["now"] = FIXED_NOW + timedelta(minutes=2)
        limiter.reset()
        r_rej2 = await client.post(
            f"/api/v1/seller/orders/{oid2}/prep-cancel/respond",
            json={"decision": "REJECT", "note": "Already packed"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_rej2.status_code == 200, r_rej2.text
        assert r_rej2.json()["order_status"] == "ADMIN_ESCALATED"

        jobs2 = {
            j["job_type"]: j
            for j in (
                await db_rollback_session.execute(
                    text("SELECT job_type, status, run_at FROM public.scheduled_jobs WHERE order_id = :oid"),
                    {"oid": uuid.UUID(oid2)},
                )
            ).mappings().all()
        }
        assert jobs2["OP03_PREP_CANCEL_SELLER"]["status"] == "CANCELLED"
        assert jobs2["OP03_PREP_CANCEL_ADMIN"]["status"] == "PENDING"
        assert jobs2["OP03_PREP_CANCEL_ADMIN"]["run_at"] == FIXED_NOW + timedelta(minutes=20)

        # Idempotent replay REJECT -> 200; ACCEPT -> 409
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid2}/prep-cancel/respond",
                json={"decision": "REJECT"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid2}/prep-cancel/respond",
                json={"decision": "ACCEPT"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 409

        # Customer cancel while ADMIN_ESCALATED -> 409 BLOCKED_BY_ACTIVE_SUB_WORKFLOW
        limiter.reset()
        r_blk2 = await client.post(
            f"/api/v1/orders/{oid2}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_blk2.status_code == 409
        assert r_blk2.json()["error"]["code"] == "BLOCKED_BY_ACTIVE_SUB_WORKFLOW"

        # Simulate admin returning order to READY_FOR_PICKUP: second Branch B cancel -> 409 PREP_CANCEL_ALREADY_USED
        await db_rollback_session.execute(
            text("UPDATE public.orders SET order_status = 'READY_FOR_PICKUP' WHERE id = :oid"),
            {"oid": uuid.UUID(oid2)},
        )
        limiter.reset()
        r_used = await client.post(
            f"/api/v1/orders/{oid2}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_used.status_code == 409
        assert r_used.json()["error"]["code"] == "PREP_CANCEL_ALREADY_USED"


async def test_cancel_regressions_missed_slot_vs_dispatched_vs_completed(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Regression: OUT_FOR_DELIVERY+MISSED_SLOT_REVISED_ETA cancels 200; DISPATCHED_BY_SELLER & COMPLETED return 409."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    addr_id = await _seed_address(db_rollback_session, user_id=customer_id, city_id=city_id, area_id=area_id)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, stock_qty=Decimal("20.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1) OUT_FOR_DELIVERY + MISSED_SLOT_REVISED_ETA -> 200 OK (Branch A)
        o_ms = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            address_id=addr_id,
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=o_ms["id"])
        await db_rollback_session.execute(
            text("UPDATE public.orders SET delivery_status = 'MISSED_SLOT_REVISED_ETA' WHERE id = :oid"),
            {"oid": uuid.UUID(o_ms["id"])},
        )
        limiter.reset()
        r_ms = await client.post(
            f"/api/v1/orders/{o_ms['id']}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_ms.status_code == 200, r_ms.text
        assert r_ms.json()["cancellation_reason_code"] == "CUS_MISSED_DELIVERY_SLOT"

        # 2) OUT_FOR_DELIVERY + DISPATCHED_BY_SELLER -> 409 INVALID_STATE_TRANSITION
        o_disp = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="DELIVERY",
            address_id=addr_id,
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=o_disp["id"])
        limiter.reset()
        r_disp = await client.post(
            f"/api/v1/orders/{o_disp['id']}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_disp.status_code == 409
        assert r_disp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # 3) Handover + confirm-received -> COMPLETED -> cancel returns 409 INVALID_STATE_TRANSITION
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{o_disp['id']}/handover",
                json={"cash_received": True, "collected_cash_pkr": "150.00"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/orders/{o_disp['id']}/confirm-received",
                headers={"Authorization": f"Bearer {cust_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        r_comp = await client.post(
            f"/api/v1/orders/{o_disp['id']}/cancel",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_comp.status_code == 409
        assert r_comp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


# ---------------------------------------------------------------------------
# 4. Seller Emergency Cancel & Customer Confirm Received
# ---------------------------------------------------------------------------


async def test_emergency_cancel_from_accepted_and_preparing_and_guards(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Seller emergency-cancel works in ACCEPTED & PREPARING, restores stock 1-to-1, cancels jobs/proposals, and is idempotent."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, stock_qty=Decimal("10.000"))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o1 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "4.000"}],
        )
        oid1 = o1["id"]

        # PLACED -> 409 INVALID_STATE_TRANSITION
        limiter.reset()
        r_pl = await client.post(
            f"/api/v1/seller/orders/{oid1}/emergency-cancel",
            json={"reason_code": "SEL_EMERGENCY_CANCEL", "note": "Emergency"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_pl.status_code == 409
        assert r_pl.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Accept -> PREPARING -> emergency-cancel
        limiter.reset()
        assert (await client.post(f"/api/v1/seller/orders/{oid1}/accept", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200
        limiter.reset()
        assert (await client.post(f"/api/v1/seller/orders/{oid1}/start-preparing", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200

        limiter.reset()
        r_ec = await client.post(
            f"/api/v1/seller/orders/{oid1}/emergency-cancel",
            json={"reason_code": "SEL_SHOP_CLOSED_UNAVAILABLE", "note": "Power outage"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ec.status_code == 200, r_ec.text
        d_ec = r_ec.json()
        assert d_ec["order_status"] == "CANCELLED"
        assert d_ec["cancellation_actor"] == "SELLER"
        assert d_ec["cancellation_reason_code"] == "SEL_SHOP_CLOSED_UNAVAILABLE"
        assert d_ec["cancellation_note"] == "Power outage"
        assert d_ec["stock_restored_at"] is not None

        qty = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": listing_id},
            )
        ).scalar_one()
        assert Decimal(qty) == Decimal("10.000")

        # Exact idempotent replay -> 200; mismatched note -> 409
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid1}/emergency-cancel",
                json={"reason_code": "SEL_SHOP_CLOSED_UNAVAILABLE", "note": "Power outage"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{oid1}/emergency-cancel",
                json={"reason_code": "SEL_OUT_OF_STOCK", "note": "Different"},
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 409

        # Also verify ACCEPTED -> emergency-cancel (SEL_DELIVERY_UNABLE) restores stock 1-to-1
        o_acc = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "2.000"}],
        )
        limiter.reset()
        assert (
            await client.post(
                f"/api/v1/seller/orders/{o_acc['id']}/accept",
                headers={"Authorization": f"Bearer {seller_tok}"},
            )
        ).status_code == 200
        limiter.reset()
        r_ec_acc = await client.post(
            f"/api/v1/seller/orders/{o_acc['id']}/emergency-cancel",
            json={"reason_code": "SEL_DELIVERY_UNABLE", "note": "Rider unavailable"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ec_acc.status_code == 200, r_ec_acc.text
        assert r_ec_acc.json()["order_status"] == "CANCELLED"
        assert r_ec_acc.json()["cancellation_reason_code"] == "SEL_DELIVERY_UNABLE"
        assert r_ec_acc.json()["stock_restored_at"] is not None

        qty_acc = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": listing_id},
            )
        ).scalar_one()
        assert Decimal(qty_acc) == Decimal("10.000")

        # Blocked in PREP_CANCEL_REQUESTED
        o2 = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        oid2 = o2["id"]
        limiter.reset()
        assert (await client.post(f"/api/v1/seller/orders/{oid2}/accept", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200
        limiter.reset()
        assert (await client.post(f"/api/v1/seller/orders/{oid2}/start-preparing", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200
        limiter.reset()
        assert (await client.post(f"/api/v1/orders/{oid2}/cancel", headers={"Authorization": f"Bearer {cust_tok}"})).status_code == 200

        limiter.reset()
        r_blk = await client.post(
            f"/api/v1/seller/orders/{oid2}/emergency-cancel",
            json={"reason_code": "SEL_EMERGENCY_CANCEL", "note": "Cannot"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_blk.status_code == 409
        assert r_blk.json()["error"]["code"] == "BLOCKED_BY_ACTIVE_SUB_WORKFLOW"


async def test_confirm_received_preserves_issue_window_and_op06_and_is_idempotent(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """confirm-received sets COMPLETED, keeps issue_window_ends_at & OP06 PENDING untouched, unlocks can_review, and is idempotent."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id, price_pkr=Decimal("100.00"))

    clock = {"now": FIXED_NOW}
    app = _build_app(db_rollback_session, local_es256_keys, clock=clock)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "2.000"}],
        )
        oid = o["id"]
        await _advance_to_ready_for_pickup(client, seller_tok=seller_tok, oid=oid)

        # Before handover -> 409
        limiter.reset()
        r_early = await client.post(
            f"/api/v1/orders/{oid}/confirm-received",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_early.status_code == 409
        assert r_early.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Handover at FIXED_NOW -> issue_window_ends_at = FIXED_NOW + 2h
        limiter.reset()
        r_ho = await client.post(
            f"/api/v1/seller/orders/{oid}/handover",
            json={"cash_received": True, "collected_cash_pkr": "200.00"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_ho.status_code == 200, r_ho.text
        orig_window = r_ho.json()["issue_window_ends_at"]

        # Customer confirms 10 minutes later
        clock["now"] = FIXED_NOW + timedelta(minutes=10)
        limiter.reset()
        r_cf = await client.post(
            f"/api/v1/orders/{oid}/confirm-received",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_cf.status_code == 200, r_cf.text
        d_cf = r_cf.json()
        assert d_cf["order_status"] == "COMPLETED"
        assert d_cf["completed_at"] is not None
        assert d_cf["issue_window_ends_at"] == orig_window
        assert d_cf["payment_status"] == "COD_COLLECTED"
        assert d_cf["delivery_status"] == "HANDED_OVER"
        assert d_cf["can_review"] is True

        # OP06_HANDOVER_AUTOCOMPLETE must remain PENDING
        op06 = (
            await db_rollback_session.execute(
                text(
                    "SELECT status FROM public.scheduled_jobs "
                    "WHERE order_id = :oid AND job_type = 'OP06_HANDOVER_AUTOCOMPLETE'"
                ),
                {"oid": uuid.UUID(oid)},
            )
        ).scalar_one()
        assert op06 == "PENDING"

        # Idempotent replay -> 200 OK
        limiter.reset()
        r_cf2 = await client.post(
            f"/api/v1/orders/{oid}/confirm-received",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_cf2.status_code == 200, r_cf2.text


# ---------------------------------------------------------------------------
# 5. NUL-Byte Validation Across M5a + M5b & Ownership/Role/Verification Guards
# ---------------------------------------------------------------------------


async def test_nul_bytes_rejected_across_m5a_and_m5b_text_endpoints(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Every M5a + M5b free-text schema rejects ASCII NUL (`\\x00`) bytes with 422."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id)

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        oid = o["id"]

        cases = [
            (f"/api/v1/seller/orders/{oid}/reject", seller_tok, {"reason": "bad\x00reason"}),
            (f"/api/v1/orders/{oid}/cancel", cust_tok, {"note": "bad\x00note"}),
            (
                f"/api/v1/seller/orders/{oid}/handover",
                seller_tok,
                {"cash_received": False, "collected_cash_pkr": "50.00", "discrepancy_note": "short\x00note"},
            ),
            (
                f"/api/v1/seller/orders/{oid}/failed-handover",
                seller_tok,
                {"reason": "SEL_FAILED", "note": "bad\x00note", "restore_stock": True},
            ),
            (
                f"/api/v1/seller/orders/{oid}/failed-handover",
                seller_tok,
                {
                    "reason": "SEL_FAILED",
                    "note": "ok",
                    "evidence_image_path": "orders/a\x00b.jpg",
                    "restore_stock": True,
                },
            ),
            (
                f"/api/v1/seller/orders/{oid}/prep-cancel/respond",
                seller_tok,
                {"decision": "ACCEPT", "note": "bad\x00note"},
            ),
            (
                f"/api/v1/seller/orders/{oid}/emergency-cancel",
                seller_tok,
                {"reason_code": "SEL_EMERGENCY_CANCEL", "note": "bad\x00note"},
            ),
        ]
        for url, tok, body in cases:
            limiter.reset()
            resp = await client.post(url, json=body, headers={"Authorization": f"Bearer {tok}"})
            assert resp.status_code == 422, f"Expected 422 on {url}: {resp.status_code} {resp.text}"


async def test_m5b_ownership_role_verification_and_404_guards(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """Enforce 403 RESOURCE_OWNERSHIP_DENIED, 403 FORBIDDEN_ROLE, 403 SELLER_NOT_VERIFIED_ACTIVE, and 404."""
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session)
    other_customer_id = await _seed_user(db_rollback_session)
    seller_uid, seller_id, cat_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    other_seller_uid, _, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    unverified_seller_uid, _, _ = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, verification_status="PENDING_VERIFICATION"
    )
    admin_only_uid = await _seed_user(db_rollback_session, roles=("operational_admin",), full_name="Admin Only")
    listing_id = await _seed_listing(db_rollback_session, seller_id=seller_id, cat_id=cat_id)

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    other_cust_tok = local_es256_keys.mint_token(sub=str(other_customer_id))
    other_seller_tok = local_es256_keys.mint_token(sub=str(other_seller_uid))
    unverified_tok = local_es256_keys.mint_token(sub=str(unverified_seller_uid))
    admin_only_tok = local_es256_keys.mint_token(sub=str(admin_only_uid))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        o = await _place_order_via_api(
            client,
            cust_tok=cust_tok,
            seller_id=seller_id,
            fulfilment_type="PICKUP",
            items=[{"listing_id": str(listing_id), "quantity": "1.000"}],
        )
        oid = o["id"]
        missing_oid = str(uuid.uuid4())

        # Other seller -> 403 FORBIDDEN_OWNERSHIP
        seller_calls = [
            (f"/api/v1/seller/orders/{oid}/handover", {"cash_received": True, "collected_cash_pkr": "100.00"}),
            (f"/api/v1/seller/orders/{oid}/failed-handover", {"reason": "SEL_FAILED", "note": "x", "restore_stock": True}),
            (f"/api/v1/seller/orders/{oid}/prep-cancel/respond", {"decision": "ACCEPT"}),
            (f"/api/v1/seller/orders/{oid}/emergency-cancel", {"reason_code": "SEL_EMERGENCY_CANCEL", "note": "x"}),
        ]
        for url, body in seller_calls:
            limiter.reset()
            r = await client.post(url, json=body, headers={"Authorization": f"Bearer {other_seller_tok}"})
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

            # Customer role -> 403 FORBIDDEN_ROLE
            limiter.reset()
            r_role = await client.post(url, json=body, headers={"Authorization": f"Bearer {cust_tok}"})
            assert r_role.status_code == 403
            assert r_role.json()["error"]["code"] == "FORBIDDEN_ROLE"

            # Unverified seller -> 403 SELLER_NOT_VERIFIED_ACTIVE
            limiter.reset()
            r_unv = await client.post(url, json=body, headers={"Authorization": f"Bearer {unverified_tok}"})
            assert r_unv.status_code == 403
            assert r_unv.json()["error"]["code"] == "SELLER_NOT_VERIFIED_ACTIVE"

        # Other customer -> 403 RESOURCE_OWNERSHIP_DENIED on confirm-received
        limiter.reset()
        r_oc = await client.post(
            f"/api/v1/orders/{oid}/confirm-received",
            headers={"Authorization": f"Bearer {other_cust_tok}"},
        )
        assert r_oc.status_code == 403
        assert r_oc.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Non-customer role -> 403 FORBIDDEN_ROLE on confirm-received
        limiter.reset()
        r_role_cf = await client.post(
            f"/api/v1/orders/{oid}/confirm-received",
            headers={"Authorization": f"Bearer {admin_only_tok}"},
        )
        assert r_role_cf.status_code == 403
        assert r_role_cf.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # 404 RESOURCE_NOT_FOUND
        limiter.reset()
        r_404_c = await client.post(
            f"/api/v1/orders/{missing_oid}/confirm-received",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_404_c.status_code == 404
        assert r_404_c.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

        limiter.reset()
        r_404_s = await client.post(
            f"/api/v1/seller/orders/{missing_oid}/handover",
            json={"cash_received": True, "collected_cash_pkr": "100.00"},
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_404_s.status_code == 404
        assert r_404_s.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


# ---------------------------------------------------------------------------
# 6. Four Real-DB Concurrency Tests (real get_db, independent sessions)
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


def _seed_real_db_m5b_fixture(*, stock_a: Decimal = Decimal("10.000")) -> dict[str, uuid.UUID]:
    dsn = _load_migration_dsn()
    customer_id = uuid.uuid4()
    seller_uid = uuid.uuid4()
    seller_id = uuid.uuid4()
    address_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    listing_a = uuid.uuid4()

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
            (customer_id, f"{customer_id}@m5bconc.local", ("customer",)),
            (seller_uid, f"{seller_uid}@m5bconc.local", ("customer", "seller")),
        ]:
            conn.execute(
                """
                INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
                VALUES (%s, 'M5b Conc User', %s, '+923001234567', 'en')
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
            INSERT INTO public.user_addresses (
                id, user_id, city_id, area_id, label, street_address, landmark, lat, lng, is_default
            )
            VALUES (%s, %s, %s, %s, 'Home', 'House 1', 'Near Gate', 31.4120, 73.1090, TRUE)
            """,
            (address_id, customer_id, city_id, area_id),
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
                'M5b Conc Shop', 'دکان', 'Owner', '+923009990000', 'Road 1',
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

    return {
        "customer_id": customer_id,
        "seller_uid": seller_uid,
        "seller_id": seller_id,
        "address_id": address_id,
        "cat_id": cat_id,
        "listing_a": listing_a,
    }


def _purge_real_db_m5b_fixture(ids: dict[str, uuid.UUID]) -> None:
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
            conn.execute("DELETE FROM public.notification_outbox WHERE target_user_id IN (%s, %s)", (cid, suid))
            conn.execute("DELETE FROM public.notifications WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.scheduled_jobs WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_monitor_states WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.cod_discrepancies WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_status_history WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.stock_movements WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_change_proposals WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.order_item_snapshots WHERE order_id = ANY(%s)", (order_ids,))
            conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (order_ids,))

        conn.execute("DELETE FROM public.seller_listings WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_categories WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_opening_hours WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_service_areas WHERE seller_id = %s", (sid,))
        conn.execute("DELETE FROM public.seller_profiles WHERE id = %s", (sid,))
        conn.execute("DELETE FROM public.user_addresses WHERE user_id IN (%s, %s)", (cid, suid))
        conn.execute("DELETE FROM public.user_roles WHERE user_id IN (%s, %s)", (cid, suid))
        conn.execute("DELETE FROM public.user_profiles WHERE id IN (%s, %s)", (cid, suid))


def _make_real_db_app(
    engine,
    keys: LocalES256Keys,
    *,
    download_url_signer: DownloadUrlSigner | None = None,
) -> FastAPI:
    app = create_app()
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)
    app.dependency_overrides[get_orders_utc_now] = lambda: FIXED_NOW
    app.dependency_overrides[get_seller_orders_utc_now] = lambda: FIXED_NOW
    if download_url_signer is not None:
        app.dependency_overrides[get_download_url_signer] = lambda: download_url_signer
    assert get_db not in app.dependency_overrides
    return app


async def test_real_db_concurrent_double_handover_discrepancy(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Simultaneous identical handover with COD discrepancy -> both 200 OK, single cod_discrepancies row, single OP06 job."""
    settings = get_settings()
    ids = _seed_real_db_m5b_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "2.000"}],
            )
            oid = o["id"]
            await _advance_to_ready_for_pickup(client, seller_tok=seller_tok, oid=oid)

            payload = {"cash_received": False, "collected_cash_pkr": "150.00", "discrepancy_note": "Short 50"}
            limiter.reset()
            r1, r2 = await asyncio.gather(
                client.post(f"/api/v1/seller/orders/{oid}/handover", json=payload, headers={"Authorization": f"Bearer {seller_tok}"}),
                client.post(f"/api/v1/seller/orders/{oid}/handover", json=payload, headers={"Authorization": f"Bearer {seller_tok}"}),
            )

        assert r1.status_code == 200, r1.text
        assert r2.status_code == 200, r2.text

        async with verify_engine.connect() as conn:
            disc_cnt = int(
                (
                    await conn.execute(
                        text("SELECT COUNT(*) FROM public.cod_discrepancies WHERE order_id = :oid"),
                        {"oid": uuid.UUID(oid)},
                    )
                ).scalar_one()
            )
            assert disc_cnt == 1

            op06_cnt = int(
                (
                    await conn.execute(
                        text(
                            "SELECT COUNT(*) FROM public.scheduled_jobs "
                            "WHERE order_id = :oid AND job_type = 'OP06_HANDOVER_AUTOCOMPLETE' AND status = 'PENDING'"
                        ),
                        {"oid": uuid.UUID(oid)},
                    )
                ).scalar_one()
            )
            assert op06_cnt == 1
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5b_fixture(ids)


async def test_real_db_concurrent_handover_vs_failed_handover(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Simultaneous handover vs failed-handover on OUT_FOR_DELIVERY -> exactly one 200 and one 409; stock & state consistent."""
    settings = get_settings()
    ids = _seed_real_db_m5b_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="DELIVERY",
                address_id=ids["address_id"],
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "3.000"}],
            )
            oid = o["id"]
            await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=oid)

            limiter.reset()
            r_ho, r_fh = await asyncio.gather(
                client.post(
                    f"/api/v1/seller/orders/{oid}/handover",
                    json={"cash_received": True, "collected_cash_pkr": "350.00"},
                    headers={"Authorization": f"Bearer {seller_tok}"},
                ),
                client.post(
                    f"/api/v1/seller/orders/{oid}/failed-handover",
                    json={"reason": "CUS_UNREACHABLE", "note": "No answer", "restore_stock": True},
                    headers={"Authorization": f"Bearer {seller_tok}"},
                ),
            )

        assert sorted([r_ho.status_code, r_fh.status_code]) == [200, 409], (r_ho.text, r_fh.text)

        async with verify_engine.connect() as conn:
            final_ord = (
                await conn.execute(
                    text("SELECT order_status, stock_restored_at FROM public.orders WHERE id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).mappings().one()
            final_qty = (
                await conn.execute(
                    text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                    {"lid": ids["listing_a"]},
                )
            ).scalar_one()

            if r_ho.status_code == 200:
                assert final_ord["order_status"] == "DELIVERED_PENDING_CONFIRM"
                assert final_ord["stock_restored_at"] is None
                assert Decimal(final_qty) == Decimal("7.000")
            else:
                assert final_ord["order_status"] == "FAILED_HANDOVER"
                assert final_ord["stock_restored_at"] is not None
                assert Decimal(final_qty) == Decimal("10.000")
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5b_fixture(ids)


async def test_real_db_concurrent_branch_b_cancel_vs_emergency_cancel(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Simultaneous Branch B customer cancel vs seller emergency-cancel on PREPARING -> exactly one 200 and one 409."""
    settings = get_settings()
    ids = _seed_real_db_m5b_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "4.000"}],
            )
            oid = o["id"]
            limiter.reset()
            assert (await client.post(f"/api/v1/seller/orders/{oid}/accept", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200
            limiter.reset()
            assert (await client.post(f"/api/v1/seller/orders/{oid}/start-preparing", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200

            limiter.reset()
            r_cust, r_sel = await asyncio.gather(
                client.post(
                    f"/api/v1/orders/{oid}/cancel",
                    json={"note": "Customer cancel"},
                    headers={"Authorization": f"Bearer {cust_tok}"},
                ),
                client.post(
                    f"/api/v1/seller/orders/{oid}/emergency-cancel",
                    json={"reason_code": "SEL_EMERGENCY_CANCEL", "note": "Seller emergency"},
                    headers={"Authorization": f"Bearer {seller_tok}"},
                ),
            )

        assert sorted([r_cust.status_code, r_sel.status_code]) == [200, 409], (r_cust.text, r_sel.text)

        async with verify_engine.connect() as conn:
            final_ord = (
                await conn.execute(
                    text("SELECT order_status, stock_restored_at FROM public.orders WHERE id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).mappings().one()
            final_qty = (
                await conn.execute(
                    text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                    {"lid": ids["listing_a"]},
                )
            ).scalar_one()

            if r_cust.status_code == 200:
                assert final_ord["order_status"] == "PREP_CANCEL_REQUESTED"
                assert final_ord["stock_restored_at"] is None
                assert Decimal(final_qty) == Decimal("6.000")
                assert r_sel.json()["error"]["code"] == "BLOCKED_BY_ACTIVE_SUB_WORKFLOW"
            else:
                assert final_ord["order_status"] == "CANCELLED"
                assert final_ord["stock_restored_at"] is not None
                assert Decimal(final_qty) == Decimal("10.000")
                assert r_cust.json()["error"]["code"] == "INVALID_STATE_TRANSITION"
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5b_fixture(ids)


async def test_real_db_concurrent_prep_cancel_respond_accept_vs_reject(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Simultaneous prep-cancel/respond ACCEPT vs REJECT -> exactly one 200 and one 409; stock & timers match winner."""
    settings = get_settings()
    ids = _seed_real_db_m5b_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    app = _make_real_db_app(app_engine, local_es256_keys)

    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="PICKUP",
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "3.000"}],
            )
            oid = o["id"]
            limiter.reset()
            assert (await client.post(f"/api/v1/seller/orders/{oid}/accept", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200
            limiter.reset()
            assert (await client.post(f"/api/v1/seller/orders/{oid}/start-preparing", headers={"Authorization": f"Bearer {seller_tok}"})).status_code == 200
            limiter.reset()
            assert (await client.post(f"/api/v1/orders/{oid}/cancel", headers={"Authorization": f"Bearer {cust_tok}"})).status_code == 200

            limiter.reset()
            r_acc, r_rej = await asyncio.gather(
                client.post(
                    f"/api/v1/seller/orders/{oid}/prep-cancel/respond",
                    json={"decision": "ACCEPT", "note": "Accepting"},
                    headers={"Authorization": f"Bearer {seller_tok}"},
                ),
                client.post(
                    f"/api/v1/seller/orders/{oid}/prep-cancel/respond",
                    json={"decision": "REJECT", "note": "Rejecting"},
                    headers={"Authorization": f"Bearer {seller_tok}"},
                ),
            )

        assert sorted([r_acc.status_code, r_rej.status_code]) == [200, 409], (r_acc.text, r_rej.text)

        async with verify_engine.connect() as conn:
            final_ord = (
                await conn.execute(
                    text("SELECT order_status, stock_restored_at FROM public.orders WHERE id = :oid"),
                    {"oid": uuid.UUID(oid)},
                )
            ).mappings().one()
            final_qty = (
                await conn.execute(
                    text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                    {"lid": ids["listing_a"]},
                )
            ).scalar_one()
            admin_jobs = int(
                (
                    await conn.execute(
                        text(
                            "SELECT COUNT(*) FROM public.scheduled_jobs "
                            "WHERE order_id = :oid AND job_type = 'OP03_PREP_CANCEL_ADMIN' AND status = 'PENDING'"
                        ),
                        {"oid": uuid.UUID(oid)},
                    )
                ).scalar_one()
            )

            if r_acc.status_code == 200:
                assert final_ord["order_status"] == "CANCELLED"
                assert final_ord["stock_restored_at"] is not None
                assert Decimal(final_qty) == Decimal("10.000")
                assert admin_jobs == 0
            else:
                assert final_ord["order_status"] == "ADMIN_ESCALATED"
                assert final_ord["stock_restored_at"] is None
                assert Decimal(final_qty) == Decimal("7.000")
                assert admin_jobs == 1
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5b_fixture(ids)


# ---------------------------------------------------------------------------
# 7. Storage Signed Download URL Hardening & Post-Commit Signing Spy Test
# ---------------------------------------------------------------------------


async def test_create_signed_download_url_mock_transport_and_hardening() -> None:
    """Unit tests for create_signed_download_url via httpx.MockTransport:
    valid signing, missing service key, bucket allow-list, unsafe paths, InvalidURL, and HTTP errors.
    """
    base_settings = get_settings()
    settings_with_key = base_settings.model_copy(
        update={
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
        }
    )
    settings_no_key = base_settings.model_copy(
        update={
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_SERVICE_ROLE_KEY": None,
        }
    )

    # 1) Valid signing with relative signedURL resolution
    seen_requests: list[httpx.Request] = []

    def _ok_handler(req: httpx.Request) -> httpx.Response:
        seen_requests.append(req)
        return httpx.Response(
            200,
            json={"signedURL": "/object/sign/dispute-evidence/orders/123/pic.jpg?token=abc"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as mock_client:
        url = await create_signed_download_url(
            bucket=DISPUTE_EVIDENCE_BUCKET,
            storage_path="orders/123/pic.jpg",
            settings=settings_with_key,
            http_client=mock_client,
        )
        assert url == "https://project.supabase.co/storage/v1/object/sign/dispute-evidence/orders/123/pic.jpg?token=abc"
        assert len(seen_requests) == 1
        assert seen_requests[0].headers["apikey"] == "test-service-role-key"

        # 2) Missing service key -> None (no HTTP call)
        assert (
            await create_signed_download_url(
                bucket=VERIFICATION_DOCS_BUCKET,
                storage_path="sellers/u1/cnic.jpg",
                settings=settings_no_key,
                http_client=mock_client,
            )
            is None
        )
        assert len(seen_requests) == 1

        # 3) Disallowed bucket -> None (no HTTP call)
        assert (
            await create_signed_download_url(
                bucket="arbitrary-bucket",
                storage_path="orders/123/pic.jpg",
                settings=settings_with_key,
                http_client=mock_client,
            )
            is None
        )
        assert len(seen_requests) == 1

        # 4) Unsafe storage paths -> None (no HTTP call)
        for bad_path in (
            "",
            "/leading.jpg",
            "trailing/",
            "orders/../secret.jpg",
            "orders/./pic.jpg",
            "orders//pic.jpg",
            "orders/%2e%2e/secret.jpg",
            "orders/pic.jpg?x=1",
            "orders/pic.jpg#frag",
            "orders/a\\b.jpg",
            "orders/a\nb.jpg",
        ):
            assert (
                await create_signed_download_url(
                    bucket=DISPUTE_EVIDENCE_BUCKET,
                    storage_path=bad_path,
                    settings=settings_with_key,
                    http_client=mock_client,
                )
                is None
            ), f"Expected None for {bad_path!r}"
        assert len(seen_requests) == 1

    # 5) httpx.InvalidURL (e.g. malformed SUPABASE_URL port) -> returns None without crashing
    bad_url_settings = settings_with_key.model_copy(update={"SUPABASE_URL": "http://example.com:notaport"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as mock_client:
        assert (
            await create_signed_download_url(
                bucket=DISPUTE_EVIDENCE_BUCKET,
                storage_path="orders/123/pic.jpg",
                settings=bad_url_settings,
                http_client=mock_client,
            )
            is None
        )

    # 6) HTTP 500 & httpx.ConnectError -> returns None gracefully
    def _500_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "storage down"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_500_handler)) as client_500:
        assert (
            await create_signed_download_url(
                bucket=DISPUTE_EVIDENCE_BUCKET,
                storage_path="orders/123/pic.jpg",
                settings=settings_with_key,
                http_client=client_500,
            )
            is None
        )

    def _err_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down", request=req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(_err_handler)) as client_err:
        assert (
            await create_signed_download_url(
                bucket=DISPUTE_EVIDENCE_BUCKET,
                storage_path="orders/123/pic.jpg",
                settings=settings_with_key,
                http_client=client_err,
            )
            is None
        )


async def test_real_db_failed_handover_commits_before_storage_signing(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Real-DB spy test proving DB commit completes BEFORE external Storage signing runs on POST /failed-handover."""
    settings = get_settings()
    ids = _seed_real_db_m5b_fixture(stock_a=Decimal("10.000"))
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)
    observed_status_during_sign: list[str] = []
    target_order_id: dict[str, uuid.UUID] = {}

    async def _spy_signer(bucket: str, storage_path: str) -> str | None:
        # Independent DB connection MUST already see FAILED_HANDOVER committed
        async with verify_engine.connect() as conn:
            status = (
                await conn.execute(
                    text("SELECT order_status FROM public.orders WHERE id = :oid"),
                    {"oid": target_order_id["oid"]},
                )
            ).scalar_one()
        observed_status_during_sign.append(status)
        return f"https://signed.example/{bucket}/{storage_path}"

    app = _make_real_db_app(app_engine, local_es256_keys, download_url_signer=_spy_signer)
    cust_tok = local_es256_keys.mint_token(sub=str(ids["customer_id"]))
    seller_tok = local_es256_keys.mint_token(sub=str(ids["seller_uid"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            o = await _place_order_via_api(
                client,
                cust_tok=cust_tok,
                seller_id=ids["seller_id"],
                fulfilment_type="DELIVERY",
                address_id=ids["address_id"],
                items=[{"listing_id": str(ids["listing_a"]), "quantity": "2.000"}],
            )
            oid = o["id"]
            target_order_id["oid"] = uuid.UUID(oid)
            await _advance_to_out_for_delivery(client, seller_tok=seller_tok, oid=oid)

            valid_path = f"orders/{oid}/door.jpg"
            limiter.reset()
            r = await client.post(
                f"/api/v1/seller/orders/{oid}/failed-handover",
                json={
                    "reason": "CUS_UNREACHABLE",
                    "note": "No response at gate",
                    "evidence_image_path": valid_path,
                    "restore_stock": True,
                },
                headers={"Authorization": f"Bearer {seller_tok}"},
            )

        assert r.status_code == 200, r.text
        assert observed_status_during_sign == ["FAILED_HANDOVER"]
        assert r.json()["failed_handover_image_signed_url"] == f"https://signed.example/{DISPUTE_EVIDENCE_BUCKET}/{valid_path}"
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_m5b_fixture(ids)
