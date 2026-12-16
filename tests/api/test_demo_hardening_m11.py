"""Milestone M11 end-to-end demo & production-hardening tests.

All tests are strictly `pytest -n 4`-safe:
  - Fresh `uuid.uuid4()` entities per test
  - Zero real-time sleeps (pinned UTC clocks + mocked FCM/Storage/JWKS)
  - Zero `platform_settings` mutations
  - Real-DB multi-connection tests purge all committed rows via `MIGRATION_DATABASE_URL`
"""

from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1 import (
    cart as cart_router,
    discovery as discovery_router,
    orders as orders_router,
)
from app.core.config import get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.core.rate_limit import limiter
from app.main import create_app
from app.worker import timers as timers_mod
from app.worker.fcm import FCMDeliveryStatus
from app.worker.outbox import run_outbox_poll_cycle
from app.worker.timers import run_timer_poll_cycle
from scripts.run_backend_demo import (
    DEMO_NOW_UTC,
    configure_demo_app_overrides,
    run_asgi_demo,
    run_demo_flow,
)
from scripts.seed_super_admin import seed_super_admin_in_session
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = REPO_ROOT / ".env"

# 2026-12-16 07:00:00 UTC == 12:00:00 Asia/Karachi (Wednesday, dow=2)
PINNED_OPEN_NOW = DEMO_NOW_UTC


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
        pytest.fail("MIGRATION_DATABASE_URL is required for M11 real-DB test teardown.")
    return dsn


@dataclass
class _RealDbCleanup:
    """Purges committed rows created by multi-connection hardening tests."""

    order_ids: list[uuid.UUID] = field(default_factory=list)
    seller_ids: list[uuid.UUID] = field(default_factory=list)
    user_ids: list[uuid.UUID] = field(default_factory=list)

    def purge(self) -> None:
        dsn = _load_migration_dsn()
        with psycopg.connect(dsn, autocommit=True) as conn:
            if self.order_ids:
                oids = list(self.order_ids)
                conn.execute("DELETE FROM public.reviews WHERE order_id = ANY(%s)", (oids,))
                conn.execute(
                    """
                    DELETE FROM public.notification_outbox
                    WHERE notification_id IN (
                        SELECT id FROM public.notifications WHERE order_id = ANY(%s)
                    )
                    """,
                    (oids,),
                )
                conn.execute("DELETE FROM public.notifications WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.order_status_history WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.scheduled_jobs WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.order_monitor_states WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.stock_movements WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.order_item_snapshots WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (oids,))

            if self.seller_ids:
                sids = list(self.seller_ids)
                conn.execute(
                    """
                    DELETE FROM public.cart_items
                    WHERE cart_id IN (SELECT id FROM public.carts WHERE seller_id = ANY(%s))
                    """,
                    (sids,),
                )
                conn.execute("DELETE FROM public.carts WHERE seller_id = ANY(%s)", (sids,))
                conn.execute(
                    """
                    DELETE FROM public.seller_verification_documents
                    WHERE verification_request_id IN (
                        SELECT id FROM public.seller_verification_requests WHERE seller_id = ANY(%s)
                    )
                    """,
                    (sids,),
                )
                conn.execute("DELETE FROM public.seller_verification_requests WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_listings WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_categories WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_opening_hours WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_service_areas WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_profiles WHERE id = ANY(%s)", (sids,))

            if self.user_ids:
                uids = list(self.user_ids)
                conn.execute("DELETE FROM public.notification_outbox WHERE target_user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.notifications WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_device_tokens WHERE user_id = ANY(%s)", (uids,))
                conn.execute(
                    """
                    DELETE FROM public.cart_items
                    WHERE cart_id IN (SELECT id FROM public.carts WHERE customer_id = ANY(%s))
                    """,
                    (uids,),
                )
                conn.execute("DELETE FROM public.carts WHERE customer_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_addresses WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_security_events WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_roles WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_profiles WHERE id = ANY(%s)", (uids,))


async def _seed_committed_shop_and_customer(
    session_factory: async_sessionmaker[AsyncSession],
    cleanup: _RealDbCleanup,
    *,
    now_utc: datetime = PINNED_OPEN_NOW,
) -> dict[str, Any]:
    """Commit an isolated active seller, listing, customer, and address for multi-connection tests."""
    seller_uid = uuid.uuid4()
    customer_uid = uuid.uuid4()
    seller_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    listing_id = uuid.uuid4()
    address_id = uuid.uuid4()
    tag = uuid.uuid4().hex[:8]

    cleanup.user_ids.extend([seller_uid, customer_uid])
    cleanup.seller_ids.append(seller_id)

    async with session_factory() as session:
        async with session.begin():
            geo_row = (
                await session.execute(
                    text(
                        """
                        SELECT c.id AS city_id,
                               a.id AS area_id,
                               a.centroid_lat,
                               a.centroid_lng
                        FROM public.cities c
                        JOIN public.faisalabad_areas a ON a.city_id = c.id
                        WHERE c.is_active = TRUE AND a.is_active = TRUE
                        ORDER BY (c.slug = 'faisalabad') DESC, a.name_en ASC
                        LIMIT 1
                        """
                    )
                )
            ).mappings().one()
            city_id = geo_row["city_id"]
            area_id = geo_row["area_id"]
            lat = float(geo_row["centroid_lat"])
            lng = float(geo_row["centroid_lng"])

            for uid, name, email, role in (
                (seller_uid, f"Seller {tag}", f"m11-seller-{tag}@test.local", "seller"),
                (customer_uid, f"Customer {tag}", f"m11-customer-{tag}@test.local", "customer"),
            ):
                await session.execute(
                    text(
                        """
                        INSERT INTO public.user_profiles (
                            id, full_name, email, contact_phone, preferred_language, created_at, updated_at
                        )
                        VALUES (:uid, :name, :email, '+923001234567', 'en', :ts, :ts)
                        """
                    ),
                    {"uid": uid, "name": name, "email": email, "ts": now_utc},
                )
                await session.execute(
                    text(
                        """
                        INSERT INTO public.user_roles (user_id, role, granted_by, created_at)
                        VALUES (:uid, :role, :uid, :ts)
                        """
                    ),
                    {"uid": uid, "role": role, "ts": now_utc},
                )

            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_profiles (
                        id, user_id, city_id, area_id,
                        shop_name_en, shop_name_ur, owner_full_name, contact_phone, shop_address,
                        lat, lng, pickup_enabled, delivery_enabled,
                        max_delivery_radius_km, default_delivery_fee_pkr, min_order_amount_pkr,
                        verification_status, is_manually_open, created_at, updated_at
                    )
                    VALUES (
                        :sid, :uid, :cid, :aid,
                        :name_en, :name_ur, 'Owner', '+923001112233', 'Main Bazaar',
                        :lat, :lng, TRUE, TRUE,
                        10.00, 40.00, 50.00,
                        'VERIFIED_ACTIVE', TRUE, :ts, :ts
                    )
                    """
                ),
                {
                    "sid": seller_id,
                    "uid": seller_uid,
                    "cid": city_id,
                    "aid": area_id,
                    "name_en": f"M11 Shop {tag}",
                    "name_ur": f"دکان {tag}",
                    "lat": lat,
                    "lng": lng,
                    "ts": now_utc,
                },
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

            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_service_areas (seller_id, area_id, delivery_fee_override_pkr, created_at)
                    VALUES (:sid, :aid, 40.00, :ts)
                    """
                ),
                {"sid": seller_id, "aid": area_id, "ts": now_utc},
            )

            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_categories (id, seller_id, name_en, name_ur, display_order, created_at)
                    VALUES (:cat_id, :sid, 'Vegetables', 'سبزیاں', 1, :ts)
                    """
                ),
                {"cat_id": cat_id, "sid": seller_id, "ts": now_utc},
            )

            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_listings (
                        id, seller_id, seller_category_id, title_en, title_ur,
                        price_pkr, unit_type, stock_mode, stock_qty,
                        seller_is_available, moderation_status, created_at, updated_at
                    )
                    VALUES (
                        :lid, :sid, :cat_id, 'Fresh Potatoes', 'تازہ آلو',
                        100.00, 'kg', 'NUMERICAL', 50.000,
                        TRUE, 'ACTIVE', :ts, :ts
                    )
                    """
                ),
                {"lid": listing_id, "sid": seller_id, "cat_id": cat_id, "ts": now_utc},
            )

            await session.execute(
                text(
                    """
                    INSERT INTO public.user_addresses (
                        id, user_id, city_id, area_id, label, street_address,
                        lat, lng, is_default, created_at
                    )
                    VALUES (
                        :addr_id, :uid, :cid, :aid, 'Home', 'House 10, Faisalabad',
                        :lat, :lng, TRUE, :ts
                    )
                    """
                ),
                {
                    "addr_id": address_id,
                    "uid": customer_uid,
                    "cid": city_id,
                    "aid": area_id,
                    "lat": lat,
                    "lng": lng,
                    "ts": now_utc,
                },
            )

    return {
        "city_id": city_id,
        "area_id": area_id,
        "lat": lat,
        "lng": lng,
        "seller_uid": seller_uid,
        "customer_uid": customer_uid,
        "seller_id": seller_id,
        "listing_id": listing_id,
        "address_id": address_id,
    }


class _FakeFCMSender:
    """In-memory FCMSender mock that records pushes and returns SENT."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, Any]] = []

    async def send(
        self,
        *,
        fcm_token: str,
        title: str,
        body: str,
        data: dict[str, str],
    ) -> tuple[FCMDeliveryStatus, str | None]:
        self.sent_messages.append(
            {"fcm_token": fcm_token, "title": title, "body": body, "data": data}
        )
        return ("SENT", None)


# ---------------------------------------------------------------------------
# Test 1: Full 3-stage backend demo flow + rollback script smoke check
# ---------------------------------------------------------------------------


async def test_full_backend_demo_flow_end_to_end(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    admin_uid = uuid.uuid4()
    seller_uid = uuid.uuid4()
    customer_uid = uuid.uuid4()

    async with db_rollback_session.begin_nested():
        await seed_super_admin_in_session(
            db_rollback_session,
            user_id=admin_uid,
            email=f"m11-admin-{admin_uid.hex[:8]}@sabziwala.pk",
            full_name="M11 Test Admin",
            now_utc=PINNED_OPEN_NOW,
        )

    app = create_app()
    configure_demo_app_overrides(
        app,
        session=db_rollback_session,
        jwks_client=make_mock_jwks_client(local_es256_keys.jwks_payload),
        now_utc=PINNED_OPEN_NOW,
    )

    admin_token = local_es256_keys.mint_token(sub=str(admin_uid), email=f"m11-admin-{admin_uid.hex[:8]}@sabziwala.pk")
    seller_token = local_es256_keys.mint_token(sub=str(seller_uid), email=f"m11-seller-{seller_uid.hex[:8]}@sabziwala.pk")
    customer_token = local_es256_keys.mint_token(sub=str(customer_uid), email=f"m11-customer-{customer_uid.hex[:8]}@sabziwala.pk")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo.test") as client:
        summary = await run_demo_flow(
            client,
            seller_headers={"Authorization": f"Bearer {seller_token}"},
            admin_headers={"Authorization": f"Bearer {admin_token}"},
            customer_headers={"Authorization": f"Bearer {customer_token}"},
            verbose=False,
        )

    assert summary["steps_completed"] == 25
    assert summary["final_order_status"] == "COMPLETED"
    assert summary["review_rating"] == 5

    listing_id = uuid.UUID(summary["listing_id"])
    order_id = uuid.UUID(summary["order_id"])
    seller_id = uuid.UUID(summary["seller_id"])

    # Verify NUMERICAL stock was decremented 10.000 -> 8.000 with 1 ORDER_RESERVE movement
    stock_qty = (
        await db_rollback_session.execute(
            text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
            {"lid": listing_id},
        )
    ).scalar_one()
    assert Decimal(str(stock_qty)) == Decimal("8.000")

    mv_rows = (
        await db_rollback_session.execute(
            text(
                """
                SELECT movement_type, quantity_delta
                FROM public.stock_movements
                WHERE order_id = :oid
                """
            ),
            {"oid": order_id},
        )
    ).mappings().all()
    assert len(mv_rows) == 1
    assert mv_rows[0]["movement_type"] == "RESERVE"
    assert Decimal(str(mv_rows[0]["quantity_delta"])) == Decimal("-2.000")

    # Verify order COMPLETED + exact COD collected
    order_row = (
        await db_rollback_session.execute(
            text(
                """
                SELECT order_status, total_cod_due_pkr, collected_cash_pkr
                FROM public.orders
                WHERE id = :oid
                """
            ),
            {"oid": order_id},
        )
    ).mappings().one()
    assert order_row["order_status"] == "COMPLETED"
    assert Decimal(str(order_row["collected_cash_pkr"])) == Decimal(str(order_row["total_cod_due_pkr"]))

    # Verify verified review + seller rating counters
    seller_rating = (
        await db_rollback_session.execute(
            text("SELECT rating_count, rating_sum FROM public.seller_profiles WHERE id = :sid"),
            {"sid": seller_id},
        )
    ).mappings().one()
    assert seller_rating["rating_count"] == 1
    assert seller_rating["rating_sum"] == 5

    # Smoke-run the standalone ASGI demo runner and prove zero rows persisted
    standalone_summary = await run_asgi_demo(verbose=False)
    assert standalone_summary["final_order_status"] == "COMPLETED"

    persisted_order = (
        await db_rollback_session.execute(
            text("SELECT id FROM public.orders WHERE id = :oid"),
            {"oid": uuid.UUID(standalone_summary["order_id"])},
        )
    ).scalar_one_or_none()
    persisted_seller = (
        await db_rollback_session.execute(
            text("SELECT id FROM public.seller_profiles WHERE id = :sid"),
            {"sid": uuid.UUID(standalone_summary["seller_id"])},
        )
    ).scalar_one_or_none()
    assert persisted_order is None
    assert persisted_seller is None


# ---------------------------------------------------------------------------
# Test 2: Health, DB role, X-Request-ID, and 429 RATE_LIMIT_EXCEEDED + Retry-After
# ---------------------------------------------------------------------------


async def test_health_and_rate_limit_headers_sanity(
    db_rollback_session: AsyncSession,
) -> None:
    limiter.reset()
    app = create_app()

    async def _override_get_db():
        yield db_rollback_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[discovery_router.get_utc_now] = lambda: PINNED_OPEN_NOW

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo.test") as client:
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok"}
        assert r_health.headers["X-Request-ID"].startswith("req_")

        r_db = await client.get("/health/db")
        assert r_db.status_code == 200
        assert r_db.json() == {"status": "ok", "db_role": "sabziwala_api_role"}
        assert r_db.headers["X-Request-ID"].startswith("req_")

        cities = (await client.get("/api/v1/cities")).json()["items"]
        city = next((c for c in cities if c["slug"] == "faisalabad"), cities[0])
        areas = (await client.get(f"/api/v1/cities/{city['id']}/areas")).json()["items"]
        area = areas[0]

        params = {
            "city_id": city["id"],
            "fulfilment_type": "DELIVERY",
            "area_id": area["id"],
            "lat": area["centroid_lat"],
            "lng": area["centroid_lng"],
        }

        limiter.reset()
        for idx in range(60):
            resp = await client.get("/api/v1/discovery/shops", params=params)
            assert resp.status_code == 200, f"Call {idx + 1}/60 failed: {resp.status_code}"
            assert resp.headers["X-Request-ID"].startswith("req_")

        r_61 = await client.get("/api/v1/discovery/shops", params=params)
        assert r_61.status_code == 429
        assert r_61.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in r_61.headers
        retry_values = [int(v.strip()) for v in r_61.headers["Retry-After"].split(",") if v.strip()]
        assert retry_values and all(v >= 1 for v in retry_values)
        assert r_61.headers["X-Request-ID"].startswith("req_")


# ---------------------------------------------------------------------------
# Test 3: Real multi-connection concurrent discovery + cart mutation burst
# ---------------------------------------------------------------------------


async def test_concurrent_discovery_and_cart_burst_sanity(
    local_es256_keys: LocalES256Keys,
) -> None:
    limiter.reset()
    settings = get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    cleanup = _RealDbCleanup()

    try:
        seeded = await _seed_committed_shop_and_customer(session_factory, cleanup)

        app = create_app()
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
        app.dependency_overrides[discovery_router.get_utc_now] = lambda: PINNED_OPEN_NOW
        app.dependency_overrides[cart_router.get_utc_now] = lambda: PINNED_OPEN_NOW

        customer_token = local_es256_keys.mint_token(
            sub=str(seeded["customer_uid"]),
            email="m11-burst-customer@test.local",
        )
        cust_headers = {"Authorization": f"Bearer {customer_token}"}

        discovery_params = {
            "city_id": str(seeded["city_id"]),
            "fulfilment_type": "DELIVERY",
            "area_id": str(seeded["area_id"]),
            "lat": seeded["lat"],
            "lng": seeded["lng"],
        }

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://demo.test") as client:
            discovery_tasks = [
                client.get("/api/v1/discovery/shops", params=discovery_params)
                for _ in range(6)
            ]
            cart_tasks = [
                client.put(
                    "/api/v1/cart/items",
                    headers=cust_headers,
                    json={
                        "listing_id": str(seeded["listing_id"]),
                        "quantity": f"{qty}.000",
                        "fulfilment_type": "DELIVERY",
                    },
                )
                for qty in (1, 2, 3, 2, 4, 3)
            ]
            results = await asyncio.gather(*discovery_tasks, *cart_tasks)

        statuses = [r.status_code for r in results]
        assert all(code < 500 for code in statuses), f"Unexpected 5xx responses: {statuses}"
        assert all(code == 200 for code in statuses[:6]), f"Discovery burst failed: {statuses[:6]}"
        assert all(code == 200 for code in statuses[6:]), f"Cart burst failed: {statuses[6:]}"

        async with session_factory() as check_session:
            qty_row = (
                await check_session.execute(
                    text(
                        """
                        SELECT ci.quantity
                        FROM public.cart_items ci
                        JOIN public.carts c ON c.id = ci.cart_id
                        WHERE c.customer_id = :uid AND ci.listing_id = :lid
                        """
                    ),
                    {"uid": seeded["customer_uid"], "lid": seeded["listing_id"]},
                )
            ).scalar_one_or_none()
            assert qty_row is not None
            assert Decimal(str(qty_row)) in {
                Decimal("1.000"),
                Decimal("2.000"),
                Decimal("3.000"),
                Decimal("4.000"),
            }
    finally:
        await engine.dispose()
        cleanup.purge()


# ---------------------------------------------------------------------------
# Test 4: Real multi-connection concurrent checkout idempotency burst
# ---------------------------------------------------------------------------


async def test_concurrent_checkout_idempotency_burst_sanity(
    local_es256_keys: LocalES256Keys,
) -> None:
    limiter.reset()
    settings = get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    cleanup = _RealDbCleanup()

    try:
        seeded = await _seed_committed_shop_and_customer(session_factory, cleanup)

        app = create_app()
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
        app.dependency_overrides[orders_router.get_utc_now] = lambda: PINNED_OPEN_NOW

        customer_token = local_es256_keys.mint_token(
            sub=str(seeded["customer_uid"]),
            email="m11-idem-customer@test.local",
        )
        idem_key = f"m11-burst-idem-{uuid.uuid4()}"
        headers = {
            "Authorization": f"Bearer {customer_token}",
            "Idempotency-Key": idem_key,
        }
        payload = {
            "seller_id": str(seeded["seller_id"]),
            "fulfilment_type": "DELIVERY",
            "schedule_type": "IMMEDIATE",
            "delivery_address_id": str(seeded["address_id"]),
            "contact_phone": "+923001234567",
            "unavailable_pref": "ASK_ME_FIRST",
            "items": [{"listing_id": str(seeded["listing_id"]), "quantity": "2.000"}],
        }

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://demo.test") as client:
            responses = await asyncio.gather(
                *[client.post("/api/v1/orders", headers=headers, json=payload) for _ in range(5)]
            )

        status_codes = [r.status_code for r in responses]
        assert status_codes.count(201) == 1, f"Expected 1x 201, got {status_codes}"
        assert status_codes.count(200) == 4, f"Expected 4x 200 replays, got {status_codes}"

        order_ids = {r.json()["id"] for r in responses}
        assert len(order_ids) == 1
        created_order_id = uuid.UUID(next(iter(order_ids)))
        cleanup.order_ids.append(created_order_id)

        for resp in responses:
            if resp.status_code == 200:
                assert resp.headers.get("X-Idempotency-Replay") == "true"

        async with session_factory() as check_session:
            order_count = (
                await check_session.execute(
                    text("SELECT COUNT(*) FROM public.orders WHERE customer_id = :uid"),
                    {"uid": seeded["customer_uid"]},
                )
            ).scalar_one()
            assert order_count == 1
    finally:
        await engine.dispose()
        cleanup.purge()


# ---------------------------------------------------------------------------
# Test 5: Scoped real-DB worker timer + outbox E2E sanity
# ---------------------------------------------------------------------------


async def test_worker_timer_and_outbox_e2e_sanity(
    local_es256_keys: LocalES256Keys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limiter.reset()
    settings = get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    cleanup = _RealDbCleanup()

    try:
        seeded = await _seed_committed_shop_and_customer(session_factory, cleanup, now_utc=PINNED_OPEN_NOW)

        app = create_app()
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
        app.dependency_overrides[orders_router.get_utc_now] = lambda: PINNED_OPEN_NOW

        customer_token = local_es256_keys.mint_token(
            sub=str(seeded["customer_uid"]),
            email="m11-worker-customer@test.local",
        )
        cust_headers = {"Authorization": f"Bearer {customer_token}"}

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://demo.test") as client:
            r_tok = await client.post(
                "/api/v1/account/device-tokens",
                headers=cust_headers,
                json={"fcm_token": f"m11-fcm-token-{uuid.uuid4()}", "platform": "android"},
            )
            assert r_tok.status_code == 200

            r_order = await client.post(
                "/api/v1/orders",
                headers={**cust_headers, "Idempotency-Key": f"m11-worker-{uuid.uuid4()}"},
                json={
                    "seller_id": str(seeded["seller_id"]),
                    "fulfilment_type": "DELIVERY",
                    "schedule_type": "IMMEDIATE",
                    "delivery_address_id": str(seeded["address_id"]),
                    "contact_phone": "+923001234567",
                    "unavailable_pref": "ASK_ME_FIRST",
                    "items": [{"listing_id": str(seeded["listing_id"]), "quantity": "1.000"}],
                },
            )
            assert r_order.status_code == 201
            order_id = uuid.UUID(r_order.json()["id"])
            cleanup.order_ids.append(order_id)

        # Scope Tx 0 discovery strictly to our order_id for -n 4 parallel safety
        real_discover = timers_mod.discover_due_jobs

        async def _scoped_discover(
            sf: async_sessionmaker[AsyncSession],
            *,
            limit: int = 50,
            now_utc: datetime | None = None,
        ) -> list[timers_mod.CandidateJob]:
            candidates = await real_discover(sf, limit=limit, now_utc=now_utc)
            return [c for c in candidates if c.order_id == order_id]

        monkeypatch.setattr(timers_mod, "discover_due_jobs", _scoped_discover)

        expire_now = PINNED_OPEN_NOW + timedelta(minutes=20)
        timer_outcomes = await run_timer_poll_cycle(
            session_factory,
            now_fn=lambda: expire_now,
        )
        assert any(o.order_id == order_id and o.outcome == "EXECUTED" for o in timer_outcomes)

        async with session_factory() as check_session:
            order_status = (
                await check_session.execute(
                    text("SELECT order_status FROM public.orders WHERE id = :oid"),
                    {"oid": order_id},
                )
            ).scalar_one()
            assert order_status == "EXPIRED_NO_RESPONSE"

        fake_fcm = _FakeFCMSender()
        outbox_outcomes = await run_outbox_poll_cycle(
            session_factory,
            sender=fake_fcm,
            now_fn=lambda: expire_now,
            target_user_ids=[seeded["customer_uid"]],
        )
        assert outbox_outcomes
        assert all(o.status == "SENT" for o in outbox_outcomes)
        assert len(fake_fcm.sent_messages) >= 1

        async with session_factory() as check_session:
            pending_count = (
                await check_session.execute(
                    text(
                        """
                        SELECT COUNT(*)
                        FROM public.notification_outbox
                        WHERE target_user_id = :uid AND status != 'SENT'
                        """
                    ),
                    {"uid": seeded["customer_uid"]},
                )
            ).scalar_one()
            assert pending_count == 0
    finally:
        await engine.dispose()
        cleanup.purge()
