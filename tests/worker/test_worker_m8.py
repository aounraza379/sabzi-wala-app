"""Real-DB integration & unit tests for Milestone M8:
  - 60s Periodic Flag Monitors (`order_monitor_states`, `06` §11.2)
  - Notification Outbox + FCM HTTP v1 Dispatcher (`notification_outbox`, `06` §11.3)
  - Keyset Anonymization Reconciliation + Ops CLI (`06` §3.1 Step C)

All DB operations execute as `sabziwala_api_role` under `READ COMMITTED` with real
committed transactions, zero real-time `sleep` (mocked clocks/HTTP/FCM), and fresh
`uuid.uuid4()` entities so tests are strictly `pytest -n 4`-safe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import psycopg
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory
from app.ops.reconcile_anonymization import run_cli
from app.services.order_events import NotificationSpec, emit_bilingual_notification
from app.worker import reconciliation as reconciliation_mod
from app.worker.fcm import (
    FCMDeliveryStatus,
    FCMHttpV1Sender,
    classify_fcm_http_response,
)
from app.worker.main import acquire_worker_lock, run_worker
from app.worker.monitors import run_monitor_sweep_cycle
from app.worker.outbox import run_outbox_poll_cycle
from app.worker.reconciliation import (
    ZERO_UUID,
    ReconciliationCursor,
    reconcile_single_user,
    run_reconciliation_batch,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

# Shared historical epoch (2020-06-15 12:00:00Z) so M8 tests never collide with 2026 API/M7 orders.
M8_NOW = datetime(2020, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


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
        pytest.fail("MIGRATION_DATABASE_URL is required for worker M8 test teardown.")
    return dsn


@dataclass
class _CleanupTracker:
    order_ids: list[uuid.UUID] = field(default_factory=list)
    seller_ids: list[uuid.UUID] = field(default_factory=list)
    user_ids: list[uuid.UUID] = field(default_factory=list)

    def purge(self) -> None:
        dsn = _load_migration_dsn()
        with psycopg.connect(dsn, autocommit=True) as conn:
            if self.order_ids:
                oids = list(self.order_ids)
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
                conn.execute("DELETE FROM public.cod_discrepancies WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.stock_movements WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.order_item_snapshots WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (oids,))

            if self.seller_ids:
                sids = list(self.seller_ids)
                conn.execute("DELETE FROM public.seller_verification_documents WHERE seller_id = ANY(%s)", (sids,))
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
                conn.execute("DELETE FROM public.user_security_events WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_roles WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_profiles WHERE id = ANY(%s)", (uids,))


@pytest.fixture
async def worker_db():
    """Real `sabziwala_api_role` session factory under `READ COMMITTED` + teardown tracker."""
    settings = get_settings()
    engine: AsyncEngine = create_db_engine(settings)
    factory: async_sessionmaker[AsyncSession] = create_session_factory(engine)
    async with factory() as session:
        async with session.begin():
            current_user = (await session.execute(text("SELECT CURRENT_USER"))).scalar_one()
            isolation = (await session.execute(text("SHOW transaction_isolation"))).scalar_one()
            assert current_user == "sabziwala_api_role"
            assert isolation == "read committed"
    tracker = _CleanupTracker()
    try:
        yield factory, tracker
    finally:
        await engine.dispose()
        tracker.purge()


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


async def _seed_user(
    session: AsyncSession,
    tracker: _CleanupTracker,
    *,
    roles: tuple[str, ...] = ("customer",),
    is_banned: bool = False,
    revoked_roles: tuple[str, ...] = (),
    anonymized_at: datetime | None = None,
) -> uuid.UUID:
    uid = uuid.uuid4()
    tracker.user_ids.append(uid)
    email = None if anonymized_at is not None else f"{uid}@m8.local"
    full_name = "Deleted User" if anonymized_at is not None else "M8 Test User"
    phone = None if anonymized_at is not None else "+923001112233"
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (
                id, full_name, email, contact_phone, preferred_language,
                is_banned, deleted_at, anonymized_at
            )
            VALUES (
                :uid, :full_name, :email, :phone, 'en',
                :is_banned, :deleted_at, :anonymized_at
            )
            """
        ),
        {
            "uid": uid,
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "is_banned": is_banned,
            "deleted_at": anonymized_at,
            "anonymized_at": anonymized_at,
        },
    )
    for role in roles:
        revoked_at = M8_NOW if role in revoked_roles else None
        await session.execute(
            text(
                """
                INSERT INTO public.user_roles (user_id, role, revoked_at)
                VALUES (:uid, :role, :revoked_at)
                """
            ),
            {"uid": uid, "role": role, "revoked_at": revoked_at},
        )
    return uid


async def _seed_order_fixture(
    factory: async_sessionmaker[AsyncSession],
    tracker: _CleanupTracker,
    *,
    order_status: str = "ACCEPTED",
    payment_status: str = "COD_PENDING",
    delivery_status: str = "NOT_STARTED",
    fulfilment_type: str = "DELIVERY",
    schedule_type: str = "IMMEDIATE",
    scheduled_slot_start: datetime | None = None,
    scheduled_slot_end: datetime | None = None,
    accepted_at: datetime | None = None,
    preparing_started_at: datetime | None = None,
    ready_for_pickup_at: datetime | None = None,
    dispatched_at: datetime | None = None,
    handed_over_at: datetime | None = None,
    escalation_paused_at: datetime | None = None,
    preparing_paused_seconds: int = 0,
    pickup_paused_seconds: int = 0,
    pickup_noshow_prompted_at: datetime | None = None,
    opening_hours: list[tuple[int, dt_time, dt_time]] | None = None,
) -> dict[str, Any]:
    async with factory() as session:
        async with session.begin():
            city_id, area_id = await _get_fsd_city_and_area(session)
            customer_id = await _seed_user(session, tracker, roles=("customer",))
            seller_user_id = await _seed_user(session, tracker, roles=("customer", "seller"))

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
                            'M8 Sabzi Shop', 'ایم 8 سبزی دکان',
                            'M8 Owner', '+923009998877', 'Shop 8, Faisalabad',
                            31.418000, 73.079000, 'VERIFIED_ACTIVE', TRUE,
                            TRUE, TRUE,
                            50.00, 50.00, 15.0
                        )
                        RETURNING id
                        """
                    ),
                    {"uid": seller_user_id, "city_id": city_id, "area_id": area_id},
                )
            ).scalar_one()
            tracker.seller_ids.append(seller_id)

            if opening_hours:
                for dow, open_t, close_t in opening_hours:
                    await session.execute(
                        text(
                            """
                            INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time)
                            VALUES (:sid, :dow, :open_t, :close_t)
                            """
                        ),
                        {"sid": seller_id, "dow": dow, "open_t": open_t, "close_t": close_t},
                    )

            order_number = f"M8-{uuid.uuid4().hex[:10].upper()}"
            idem_key = f"m8-idem-{uuid.uuid4().hex}"
            delivery_fee = Decimal("50.00") if fulfilment_type == "DELIVERY" else Decimal("0.00")
            subtotal = Decimal("200.00")
            total_cod = subtotal + delivery_fee

            order_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.orders (
                            order_number, customer_id, seller_id, city_id, idempotency_key,
                            order_status, payment_status, delivery_status,
                            fulfilment_type, schedule_type,
                            scheduled_slot_start, scheduled_slot_end,
                            items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr,
                            commission_rate_bps, commission_amount_pkr, total_cod_due_pkr,
                            accepted_at, preparing_started_at, ready_for_pickup_at,
                            dispatched_at, handed_over_at
                        )
                        VALUES (
                            :order_number, :customer_id, :seller_id, :city_id, :idem_key,
                            :order_status, :payment_status, :delivery_status,
                            :fulfilment_type, :schedule_type,
                            :scheduled_slot_start, :scheduled_slot_end,
                            :subtotal, :delivery_fee, 0.00,
                            0, 0.00, :total_cod,
                            :accepted_at, :preparing_started_at, :ready_for_pickup_at,
                            :dispatched_at, :handed_over_at
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "order_number": order_number,
                        "customer_id": customer_id,
                        "seller_id": seller_id,
                        "city_id": city_id,
                        "idem_key": idem_key,
                        "order_status": order_status,
                        "payment_status": payment_status,
                        "delivery_status": delivery_status,
                        "fulfilment_type": fulfilment_type,
                        "schedule_type": schedule_type,
                        "scheduled_slot_start": scheduled_slot_start,
                        "scheduled_slot_end": scheduled_slot_end,
                        "subtotal": subtotal,
                        "delivery_fee": delivery_fee,
                        "total_cod": total_cod,
                        "accepted_at": accepted_at,
                        "preparing_started_at": preparing_started_at,
                        "ready_for_pickup_at": ready_for_pickup_at,
                        "dispatched_at": dispatched_at,
                        "handed_over_at": handed_over_at,
                    },
                )
            ).scalar_one()
            tracker.order_ids.append(order_id)

            if (
                escalation_paused_at is not None
                or preparing_paused_seconds > 0
                or pickup_paused_seconds > 0
                or pickup_noshow_prompted_at is not None
            ):
                await session.execute(
                    text(
                        """
                        INSERT INTO public.order_monitor_states (
                            order_id, escalation_paused_at,
                            preparing_paused_seconds, pickup_paused_seconds,
                            pickup_noshow_prompted_at, updated_at
                        )
                        VALUES (
                            :order_id, :escalation_paused_at,
                            :preparing_paused_seconds, :pickup_paused_seconds,
                            :pickup_noshow_prompted_at, :ts
                        )
                        """
                    ),
                    {
                        "order_id": order_id,
                        "escalation_paused_at": escalation_paused_at,
                        "preparing_paused_seconds": preparing_paused_seconds,
                        "pickup_paused_seconds": pickup_paused_seconds,
                        "pickup_noshow_prompted_at": pickup_noshow_prompted_at,
                        "ts": M8_NOW,
                    },
                )

    return {
        "order_id": order_id,
        "order_number": order_number,
        "customer_id": customer_id,
        "seller_id": seller_id,
        "seller_user_id": seller_user_id,
        "city_id": city_id,
    }


async def _fetch_one(
    factory: async_sessionmaker[AsyncSession], sql: str, params: dict[str, Any]
) -> dict[str, Any] | None:
    async with factory() as session:
        async with session.begin():
            row = (await session.execute(text(sql), params)).mappings().first()
            return dict(row) if row is not None else None


async def _fetch_all(
    factory: async_sessionmaker[AsyncSession], sql: str, params: dict[str, Any]
) -> list[dict[str, Any]]:
    async with factory() as session:
        async with session.begin():
            rows = (await session.execute(text(sql), params)).mappings().all()
            return [dict(r) for r in rows]


# ===========================================================================
# PART 1: 60s Periodic Flag Monitors (`monitors.py`)
# ===========================================================================


async def test_monitor_advisory_lock_contention_skips_cleanly(worker_db) -> None:
    factory, tracker = worker_db
    custom_key = f"sabziwala_60s_sweep_{uuid.uuid4().hex}"
    fx = await _seed_order_fixture(
        factory,
        tracker,
        order_status="ACCEPTED",
        accepted_at=M8_NOW - timedelta(minutes=45),
    )

    # Hold the transaction-scoped advisory lock in another real DB connection
    async with factory() as holder_session:
        async with holder_session.begin():
            got_lock = (
                await holder_session.execute(
                    text("SELECT pg_catalog.pg_try_advisory_xact_lock(pg_catalog.hashtext(:k))"),
                    {"k": custom_key},
                )
            ).scalar_one()
            assert got_lock is True

            # Concurrent monitor sweep must immediately skip as no-op
            res_contended = await run_monitor_sweep_cycle(
                factory,
                now_fn=lambda: M8_NOW,
                lock_key=custom_key,
                order_ids=[fx["order_id"]],
            )
            assert res_contended.acquired_lock is False
            assert res_contended.accepted_warned == 0

    # Once holder tx commits, advisory lock is released and sweep succeeds
    res_ok = await run_monitor_sweep_cycle(
        factory,
        now_fn=lambda: M8_NOW,
        lock_key=custom_key,
        order_ids=[fx["order_id"]],
    )
    assert res_ok.acquired_lock is True
    assert res_ok.accepted_warned == 1
    assert res_ok.preparing_warned == 0
    assert res_ok.dispatched_warned == 0
    assert res_ok.pickup_noshow_prompted == 0
    assert res_ok.pickup_admin_flagged == 0
    assert res_ok.discrepancy_overdue_flagged == 0
    mon = await _fetch_one(
        factory,
        "SELECT accepted_warned_at FROM public.order_monitor_states WHERE order_id = :oid",
        {"oid": fx["order_id"]},
    )
    assert mon is not None
    assert mon["accepted_warned_at"] == M8_NOW


async def test_monitors_1_2_3_thresholds_paused_seconds_and_idempotency(worker_db) -> None:
    factory, tracker = worker_db
    lock_key = f"m8_mon123_{uuid.uuid4().hex}"

    # Monitor 1: ACCEPTED (immediate due, immediate not due, scheduled due)
    acc_due = await _seed_order_fixture(
        factory, tracker, order_status="ACCEPTED", accepted_at=M8_NOW - timedelta(minutes=31)
    )
    acc_not_due = await _seed_order_fixture(
        factory, tracker, order_status="ACCEPTED", accepted_at=M8_NOW - timedelta(minutes=29)
    )
    acc_sched_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="ACCEPTED",
        schedule_type="SCHEDULED",
        accepted_at=M8_NOW - timedelta(hours=4),
        scheduled_slot_start=M8_NOW - timedelta(minutes=30),
        scheduled_slot_end=M8_NOW + timedelta(minutes=30),
    )
    acc_sched_not_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="ACCEPTED",
        schedule_type="SCHEDULED",
        accepted_at=M8_NOW - timedelta(hours=4),
        scheduled_slot_start=M8_NOW - timedelta(minutes=15),
        scheduled_slot_end=M8_NOW + timedelta(minutes=45),
    )

    # Monitor 2: PREPARING with preparing_paused_seconds (60m + 600s = 70m)
    prep_paused_not_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PREPARING",
        preparing_started_at=M8_NOW - timedelta(minutes=65),
        preparing_paused_seconds=600,
    )
    prep_paused_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PREPARING",
        preparing_started_at=M8_NOW - timedelta(minutes=71),
        preparing_paused_seconds=600,
    )

    # Monitor 3: OUT_FOR_DELIVERY (3h threshold)
    disp_not_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="OUT_FOR_DELIVERY",
        delivery_status="DISPATCHED_BY_SELLER",
        dispatched_at=M8_NOW - timedelta(hours=2, minutes=59),
    )
    disp_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="OUT_FOR_DELIVERY",
        delivery_status="DISPATCHED_BY_SELLER",
        dispatched_at=M8_NOW - timedelta(hours=3, minutes=1),
    )

    all_order_ids = [
        acc_due["order_id"],
        acc_not_due["order_id"],
        acc_sched_due["order_id"],
        acc_sched_not_due["order_id"],
        prep_paused_not_due["order_id"],
        prep_paused_due["order_id"],
        disp_not_due["order_id"],
        disp_due["order_id"],
    ]
    res1 = await run_monitor_sweep_cycle(
        factory, now_fn=lambda: M8_NOW, lock_key=lock_key, order_ids=all_order_ids
    )
    assert res1.acquired_lock is True
    assert res1.accepted_warned == 2
    assert res1.preparing_warned == 1
    assert res1.dispatched_warned == 1
    assert res1.pickup_noshow_prompted == 0
    assert res1.pickup_admin_flagged == 0
    assert res1.discrepancy_overdue_flagged == 0

    # Verify due orders were stamped and notified
    for fx, col in (
        (acc_due, "accepted_warned_at"),
        (acc_sched_due, "accepted_warned_at"),
        (prep_paused_due, "preparing_warned_at"),
        (disp_due, "dispatched_warned_at"),
    ):
        mon = await _fetch_one(
            factory,
            f"SELECT {col} FROM public.order_monitor_states WHERE order_id = :oid",
            {"oid": fx["order_id"]},
        )
        assert mon is not None and mon[col] == M8_NOW
        notifs = await _fetch_all(
            factory, "SELECT * FROM public.notifications WHERE order_id = :oid", {"oid": fx["order_id"]}
        )
        assert len(notifs) == 1
        assert notifs[0]["user_id"] == fx["seller_user_id"]
        assert notifs[0]["target_role"] == "seller"

    # Verify not-yet-due orders were NOT stamped
    for fx, col in (
        (acc_not_due, "accepted_warned_at"),
        (acc_sched_not_due, "accepted_warned_at"),
        (prep_paused_not_due, "preparing_warned_at"),
        (disp_not_due, "dispatched_warned_at"),
    ):
        mon = await _fetch_one(
            factory,
            f"SELECT {col} FROM public.order_monitor_states WHERE order_id = :oid",
            {"oid": fx["order_id"]},
        )
        assert mon is None or mon[col] is None

    # Idempotency: 2nd sweep must NOT duplicate notifications or overwrite stamps
    res2 = await run_monitor_sweep_cycle(
        factory, now_fn=lambda: M8_NOW, lock_key=lock_key, order_ids=all_order_ids
    )
    assert res2.acquired_lock is True
    assert res2.accepted_warned == 0
    assert res2.preparing_warned == 0
    assert res2.dispatched_warned == 0
    for fx in (acc_due, acc_sched_due, prep_paused_due, disp_due):
        notifs = await _fetch_all(
            factory, "SELECT id FROM public.notifications WHERE order_id = :oid", {"oid": fx["order_id"]}
        )
        assert len(notifs) == 1


async def test_monitor_4_pickup_noshow_paused_shop_close_and_admin_flag(worker_db) -> None:
    factory, tracker = worker_db
    lock_key = f"m8_mon4_{uuid.uuid4().hex}"

    # Seed an active operational_admin, a revoked admin, and an anonymized admin
    async with factory() as session:
        async with session.begin():
            active_admin_id = await _seed_user(session, tracker, roles=("operational_admin",))
            revoked_admin_id = await _seed_user(
                session, tracker, roles=("operational_admin",), revoked_roles=("operational_admin",)
            )
            anon_admin_id = await _seed_user(
                session, tracker, roles=("super_admin",), anonymized_at=M8_NOW - timedelta(days=1)
            )

    # M8_NOW is 2020-06-15 12:00:00 UTC = 2020-06-15 17:00:00 Asia/Karachi (Monday, weekday=0)
    karachi = ZoneInfo("Asia/Karachi")
    ready_local = (M8_NOW - timedelta(minutes=45)).astimezone(karachi)  # 16:15 PKT
    assert ready_local.weekday() == 0

    # Case A: pickup_paused_seconds = 1800 (30m), ready 2h15m ago -> 2h30m not met yet -> NOT prompted
    pickup_paused_not_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="READY_FOR_PICKUP",
        fulfilment_type="PICKUP",
        delivery_status="AWAITING_PICKUP",
        ready_for_pickup_at=M8_NOW - timedelta(hours=2, minutes=15),
        pickup_paused_seconds=1800,
    )

    # Case B: ready 45m ago (16:15 PKT), but shop closes at 16:45 PKT -> MIN(2h, shop_close) = 16:45 PKT <= 17:00 PKT -> PROMPTED!
    pickup_shop_close_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="READY_FOR_PICKUP",
        fulfilment_type="PICKUP",
        delivery_status="AWAITING_PICKUP",
        ready_for_pickup_at=M8_NOW - timedelta(minutes=45),
        opening_hours=[(0, dt_time(8, 0), dt_time(16, 45))],
    )

    # Case C: already prompted 61m ago -> +60m admin flag triggered!
    pickup_admin_flag_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="READY_FOR_PICKUP",
        fulfilment_type="PICKUP",
        delivery_status="AWAITING_PICKUP",
        ready_for_pickup_at=M8_NOW - timedelta(hours=4),
        pickup_noshow_prompted_at=M8_NOW - timedelta(minutes=61),
    )

    res = await run_monitor_sweep_cycle(
        factory,
        now_fn=lambda: M8_NOW,
        lock_key=lock_key,
        order_ids=[
            pickup_paused_not_due["order_id"],
            pickup_shop_close_due["order_id"],
            pickup_admin_flag_due["order_id"],
        ],
        admin_user_ids=[active_admin_id, revoked_admin_id, anon_admin_id],
    )
    assert res.acquired_lock is True
    assert res.accepted_warned == 0
    assert res.preparing_warned == 0
    assert res.dispatched_warned == 0
    assert res.pickup_noshow_prompted == 1
    assert res.pickup_admin_flagged == 1
    assert res.discrepancy_overdue_flagged == 0

    # Case A not prompted
    mon_a = await _fetch_one(
        factory,
        "SELECT pickup_noshow_prompted_at FROM public.order_monitor_states WHERE order_id = :oid",
        {"oid": pickup_paused_not_due["order_id"]},
    )
    assert mon_a is not None and mon_a["pickup_noshow_prompted_at"] is None

    # Case B prompted via shop_close_time (Asia/Karachi)
    mon_b = await _fetch_one(
        factory,
        "SELECT pickup_noshow_prompted_at, pickup_admin_flagged_at FROM public.order_monitor_states WHERE order_id = :oid",
        {"oid": pickup_shop_close_due["order_id"]},
    )
    assert mon_b is not None
    assert mon_b["pickup_noshow_prompted_at"] == M8_NOW
    assert mon_b["pickup_admin_flagged_at"] is None
    notifs_b = await _fetch_all(
        factory, "SELECT * FROM public.notifications WHERE order_id = :oid", {"oid": pickup_shop_close_due["order_id"]}
    )
    assert len(notifs_b) == 1
    assert notifs_b[0]["user_id"] == pickup_shop_close_due["seller_user_id"]
    assert "FAILED_HANDOVER" in notifs_b[0]["body_en"]

    # Case C flagged for active admins only (excluding revoked & anonymized admins)
    mon_c = await _fetch_one(
        factory,
        "SELECT pickup_admin_flagged_at FROM public.order_monitor_states WHERE order_id = :oid",
        {"oid": pickup_admin_flag_due["order_id"]},
    )
    assert mon_c is not None and mon_c["pickup_admin_flagged_at"] == M8_NOW
    notifs_c = await _fetch_all(
        factory, "SELECT user_id, target_role FROM public.notifications WHERE order_id = :oid", {"oid": pickup_admin_flag_due["order_id"]}
    )
    notified_uids = {n["user_id"] for n in notifs_c}
    assert active_admin_id in notified_uids
    assert revoked_admin_id not in notified_uids
    assert anon_admin_id not in notified_uids


async def test_monitor_5_cod_discrepancy_and_escalation_paused_suppresses_all(worker_db) -> None:
    factory, tracker = worker_db
    lock_key = f"m8_mon5_{uuid.uuid4().hex}"

    async with factory() as session:
        async with session.begin():
            active_admin_id = await _seed_user(session, tracker, roles=("super_admin",))

    # Overdue COD discrepancy (>24h)
    disc_due = await _seed_order_fixture(
        factory,
        tracker,
        order_status="DELIVERED_PENDING_CONFIRM",
        payment_status="DISCREPANCY_REPORTED",
        delivery_status="HANDED_OVER",
        handed_over_at=M8_NOW - timedelta(hours=30),
    )
    # Escalation-paused orders across all 5 monitor categories must be suppressed
    paused_acc = await _seed_order_fixture(
        factory,
        tracker,
        order_status="ACCEPTED",
        accepted_at=M8_NOW - timedelta(hours=2),
        escalation_paused_at=M8_NOW - timedelta(minutes=10),
    )
    paused_prep = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PREPARING",
        preparing_started_at=M8_NOW - timedelta(hours=2),
        escalation_paused_at=M8_NOW - timedelta(minutes=10),
    )
    paused_disp = await _seed_order_fixture(
        factory,
        tracker,
        order_status="OUT_FOR_DELIVERY",
        delivery_status="DISPATCHED_BY_SELLER",
        dispatched_at=M8_NOW - timedelta(hours=4),
        escalation_paused_at=M8_NOW - timedelta(minutes=10),
    )
    paused_pickup_4a = await _seed_order_fixture(
        factory,
        tracker,
        order_status="READY_FOR_PICKUP",
        fulfilment_type="PICKUP",
        delivery_status="AWAITING_PICKUP",
        ready_for_pickup_at=M8_NOW - timedelta(hours=3),
        escalation_paused_at=M8_NOW - timedelta(minutes=10),
    )
    paused_pickup_4b = await _seed_order_fixture(
        factory,
        tracker,
        order_status="READY_FOR_PICKUP",
        fulfilment_type="PICKUP",
        delivery_status="AWAITING_PICKUP",
        ready_for_pickup_at=M8_NOW - timedelta(hours=4),
        pickup_noshow_prompted_at=M8_NOW - timedelta(minutes=65),
        escalation_paused_at=M8_NOW - timedelta(minutes=10),
    )
    paused_disc = await _seed_order_fixture(
        factory,
        tracker,
        order_status="DELIVERED_PENDING_CONFIRM",
        payment_status="DISCREPANCY_REPORTED",
        delivery_status="HANDED_OVER",
        handed_over_at=M8_NOW - timedelta(hours=30),
        escalation_paused_at=M8_NOW - timedelta(minutes=10),
    )

    async with factory() as session:
        async with session.begin():
            for fx in (disc_due, paused_disc):
                await session.execute(
                    text(
                        """
                        INSERT INTO public.cod_discrepancies (
                            order_id, reported_by, reported_by_role,
                            expected_cash_pkr, claimed_cash_pkr, description,
                            status, created_at
                        )
                        VALUES (
                            :oid, :uid, 'customer',
                            250.00, 200.00, 'Cash mismatch',
                            'DISCREPANCY_REPORTED', :created_at
                        )
                        """
                    ),
                    {
                        "oid": fx["order_id"],
                        "uid": fx["customer_id"],
                        "created_at": M8_NOW - timedelta(hours=25),
                    },
                )

    res = await run_monitor_sweep_cycle(
        factory,
        now_fn=lambda: M8_NOW,
        lock_key=lock_key,
        order_ids=[
            disc_due["order_id"],
            paused_acc["order_id"],
            paused_prep["order_id"],
            paused_disp["order_id"],
            paused_pickup_4a["order_id"],
            paused_pickup_4b["order_id"],
            paused_disc["order_id"],
        ],
        admin_user_ids=[active_admin_id],
    )
    assert res.acquired_lock is True
    assert res.accepted_warned == 0
    assert res.preparing_warned == 0
    assert res.dispatched_warned == 0
    assert res.pickup_noshow_prompted == 0
    assert res.pickup_admin_flagged == 0
    assert res.discrepancy_overdue_flagged == 1

    mon_disc = await _fetch_one(
        factory,
        "SELECT discrepancy_overdue_flagged_at FROM public.order_monitor_states WHERE order_id = :oid",
        {"oid": disc_due["order_id"]},
    )
    assert mon_disc is not None and mon_disc["discrepancy_overdue_flagged_at"] == M8_NOW
    notifs = await _fetch_all(
        factory, "SELECT user_id FROM public.notifications WHERE order_id = :oid", {"oid": disc_due["order_id"]}
    )
    assert {n["user_id"] for n in notifs} == {active_admin_id}

    # Paused orders across all 5 monitors remain unstamped with zero notifications
    for fx, col in (
        (paused_acc, "accepted_warned_at"),
        (paused_prep, "preparing_warned_at"),
        (paused_disp, "dispatched_warned_at"),
        (paused_pickup_4a, "pickup_noshow_prompted_at"),
        (paused_pickup_4b, "pickup_admin_flagged_at"),
        (paused_disc, "discrepancy_overdue_flagged_at"),
    ):
        mon = await _fetch_one(
            factory,
            f"SELECT {col} FROM public.order_monitor_states WHERE order_id = :oid",
            {"oid": fx["order_id"]},
        )
        assert mon is not None and mon[col] is None
        paused_notifs = await _fetch_all(
            factory, "SELECT id FROM public.notifications WHERE order_id = :oid", {"oid": fx["order_id"]}
        )
        assert paused_notifs == []


# ===========================================================================
# PART 2: Notification Outbox + FCM HTTP v1 Dispatcher (`outbox.py`, `fcm.py`)
# ===========================================================================


class _StubFCMSender:
    def __init__(self, handler):
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    async def send(
        self, *, fcm_token: str, title: str, body: str, data: dict[str, str]
    ) -> tuple[FCMDeliveryStatus, str | None]:
        self.calls.append({"fcm_token": fcm_token, "title": title, "body": body, "data": data})
        return await self._handler(fcm_token=fcm_token, title=title, body=body, data=data)


async def _seed_outbox_for_order(
    factory: async_sessionmaker[AsyncSession],
    tracker: _CleanupTracker,
    *,
    tokens: list[str],
    next_retry_at: datetime = M8_NOW,
) -> dict[str, Any]:
    fx = await _seed_order_fixture(factory, tracker, order_status="ACCEPTED", accepted_at=M8_NOW)
    token_ids: list[uuid.UUID] = []
    async with factory() as session:
        async with session.begin():
            for tok in tokens:
                tid = (
                    await session.execute(
                        text(
                            """
                            INSERT INTO public.user_device_tokens (user_id, fcm_token, platform, is_active)
                            VALUES (:uid, :tok, 'android', TRUE)
                            RETURNING id
                            """
                        ),
                        {"uid": fx["customer_id"], "tok": tok},
                    )
                ).scalar_one()
                token_ids.append(tid)

            notif_id = await emit_bilingual_notification(
                session,
                order_id=fx["order_id"],
                spec=NotificationSpec(
                    user_id=fx["customer_id"],
                    target_role="customer",
                    event_type="ORDER_ACCEPTED",
                    event_seq=1,
                    title_en="Order Accepted",
                    title_ur="آرڈر قبول کر لیا گیا",
                    body_en="Your order was accepted.",
                    body_ur="آپ کا آرڈر قبول کر لیا گیا ہے۔",
                    deep_link_route=f"/orders/{fx['order_id']}",
                ),
                now_utc=next_retry_at,
            )
            assert notif_id is not None
            outbox_id = (
                await session.execute(
                    text("SELECT id FROM public.notification_outbox WHERE notification_id = :nid"),
                    {"nid": notif_id},
                )
            ).scalar_one()

    return {
        **fx,
        "notification_id": notif_id,
        "outbox_id": outbox_id,
        "token_ids": token_ids,
    }


async def test_outbox_tx_a_closes_before_fcm_and_sends_dedup_keys(worker_db) -> None:
    factory, tracker = worker_db
    tok = f"fcm-valid-{uuid.uuid4().hex}"
    seeded = await _seed_outbox_for_order(factory, tracker, tokens=[tok])

    lock_probe_succeeded = False

    async def _send_and_probe_tx_a_closed(**_kwargs: Any) -> tuple[FCMDeliveryStatus, str | None]:
        nonlocal lock_probe_succeeded
        # If Tx A were still holding FOR UPDATE on notification_outbox, FOR UPDATE NOWAIT would fail!
        async with factory() as probe_session:
            async with probe_session.begin():
                probed = (
                    await probe_session.execute(
                        text(
                            "SELECT id FROM public.notification_outbox WHERE id = :oid FOR UPDATE NOWAIT"
                        ),
                        {"oid": seeded["outbox_id"]},
                    )
                ).scalar_one_or_none()
                assert probed == seeded["outbox_id"]
                lock_probe_succeeded = True
        return "SENT", None

    sender = _StubFCMSender(_send_and_probe_tx_a_closed)
    outcomes = await run_outbox_poll_cycle(
        factory,
        sender=sender,
        now_fn=lambda: M8_NOW,
        target_user_ids=[seeded["customer_id"]],
    )

    assert lock_probe_succeeded is True
    assert len(outcomes) == 1
    assert outcomes[0].status == "SENT"
    assert len(sender.calls) == 1

    # Verify client-deduplication data payload keys
    data = sender.calls[0]["data"]
    assert data["notification_id"] == str(seeded["notification_id"])
    assert data["idempotency_key"].startswith(f"order:{seeded['order_id']}:ORDER_ACCEPTED:1:")
    assert data["target_role"] == "customer"
    assert data["deep_link_route"] == f"/orders/{seeded['order_id']}"
    assert data["title_en"] == "Order Accepted"
    assert data["title_ur"] == "آرڈر قبول کر لیا گیا"

    outbox_row = await _fetch_one(
        factory,
        "SELECT status, sent_at, attempts FROM public.notification_outbox WHERE id = :id",
        {"id": seeded["outbox_id"]},
    )
    assert outbox_row is not None
    assert outbox_row["status"] == "SENT"
    assert outbox_row["sent_at"] == M8_NOW

    # Second cycle after SENT must not re-claim or duplicate FCM send
    outcomes2 = await run_outbox_poll_cycle(
        factory,
        sender=sender,
        now_fn=lambda: M8_NOW,
        target_user_ids=[seeded["customer_id"]],
    )
    assert outcomes2 == []
    assert len(sender.calls) == 1


async def test_outbox_invalid_token_deactivation_and_zero_tokens_sent(worker_db) -> None:
    factory, tracker = worker_db

    # Case 1: Mixed valid + invalid token -> SENT & only invalid token deactivated
    good_tok = f"fcm-good-{uuid.uuid4().hex}"
    bad_tok = f"fcm-bad-{uuid.uuid4().hex}"
    mixed = await _seed_outbox_for_order(factory, tracker, tokens=[good_tok, bad_tok])

    # Case 2: All tokens INVALID_TOKEN -> FAILED & token deactivated
    only_bad_tok = f"fcm-onlybad-{uuid.uuid4().hex}"
    all_bad = await _seed_outbox_for_order(factory, tracker, tokens=[only_bad_tok])

    # Case 3: 0 active tokens -> SENT without calling FCM
    no_tok = await _seed_outbox_for_order(factory, tracker, tokens=[])

    # Case 4: Mixed [INVALID_TOKEN, RETRYABLE] -> invalid token deactivated, outbox RETRIED (not FAILED)
    mix_bad_tok = f"fcm-bad-mix-{uuid.uuid4().hex}"
    mix_retry_tok = f"fcm-retry-mix-{uuid.uuid4().hex}"
    mixed_invalid_retry = await _seed_outbox_for_order(
        factory, tracker, tokens=[mix_bad_tok, mix_retry_tok]
    )

    async def _handler(*, fcm_token: str, **_kwargs: Any) -> tuple[FCMDeliveryStatus, str | None]:
        if "bad" in fcm_token:
            return "INVALID_TOKEN", "FCM HTTP 404 UNREGISTERED"
        if "retry" in fcm_token:
            return "RETRYABLE", "FCM HTTP 503 UNAVAILABLE"
        return "SENT", None

    sender = _StubFCMSender(_handler)
    outcomes = await run_outbox_poll_cycle(
        factory,
        sender=sender,
        now_fn=lambda: M8_NOW,
        target_user_ids=[
            mixed["customer_id"],
            all_bad["customer_id"],
            no_tok["customer_id"],
            mixed_invalid_retry["customer_id"],
        ],
    )
    by_id = {o.outbox_id: o for o in outcomes}

    assert by_id[mixed["outbox_id"]].status == "SENT"
    assert by_id[all_bad["outbox_id"]].status == "FAILED"
    assert by_id[all_bad["outbox_id"]].attempts == 1
    assert by_id[no_tok["outbox_id"]].status == "SENT"
    assert by_id[mixed_invalid_retry["outbox_id"]].status == "RETRIED"
    assert by_id[mixed_invalid_retry["outbox_id"]].attempts == 1
    assert by_id[mixed_invalid_retry["outbox_id"]].next_retry_at == M8_NOW + timedelta(seconds=10)

    # Verify DB token deactivation
    good_row = await _fetch_one(
        factory, "SELECT is_active FROM public.user_device_tokens WHERE id = :id", {"id": mixed["token_ids"][0]}
    )
    bad_row = await _fetch_one(
        factory, "SELECT is_active FROM public.user_device_tokens WHERE id = :id", {"id": mixed["token_ids"][1]}
    )
    only_bad_row = await _fetch_one(
        factory, "SELECT is_active FROM public.user_device_tokens WHERE id = :id", {"id": all_bad["token_ids"][0]}
    )
    mix_bad_row = await _fetch_one(
        factory,
        "SELECT is_active FROM public.user_device_tokens WHERE id = :id",
        {"id": mixed_invalid_retry["token_ids"][0]},
    )
    mix_retry_row = await _fetch_one(
        factory,
        "SELECT is_active FROM public.user_device_tokens WHERE id = :id",
        {"id": mixed_invalid_retry["token_ids"][1]},
    )
    assert good_row is not None and good_row["is_active"] is True
    assert bad_row is not None and bad_row["is_active"] is False
    assert only_bad_row is not None and only_bad_row["is_active"] is False
    assert mix_bad_row is not None and mix_bad_row["is_active"] is False
    assert mix_retry_row is not None and mix_retry_row["is_active"] is True


async def test_outbox_retry_backoff_and_failed_at_attempt_5_preserves_notifications_and_orders(
    worker_db, caplog: pytest.LogCaptureFixture
) -> None:
    factory, tracker = worker_db
    tok = f"fcm-flaky-{uuid.uuid4().hex}"
    seeded = await _seed_outbox_for_order(factory, tracker, tokens=[tok])

    async def _always_retryable(**_kwargs: Any) -> tuple[FCMDeliveryStatus, str | None]:
        return "RETRYABLE", "FCM HTTP 503 UNAVAILABLE"

    sender = _StubFCMSender(_always_retryable)
    expected_delays = [10, 30, 60, 60]
    current_now = M8_NOW

    with caplog.at_level(logging.CRITICAL, logger="app.worker.outbox"):
        # Attempts 1..4 -> RETRIED with +10s, +30s, +60s, +60s
        for idx, expected_delay in enumerate(expected_delays, start=1):
            res = await run_outbox_poll_cycle(
                factory,
                sender=sender,
                now_fn=lambda t=current_now: t,
                target_user_ids=[seeded["customer_id"]],
            )
            assert len(res) == 1
            assert res[0].status == "RETRIED"
            assert res[0].attempts == idx
            expected_next = current_now + timedelta(seconds=expected_delay)
            assert res[0].next_retry_at == expected_next

            # Polling 1s before next_retry_at must NOT claim or invoke sender
            calls_before = len(sender.calls)
            too_early = await run_outbox_poll_cycle(
                factory,
                sender=sender,
                now_fn=lambda t=expected_next - timedelta(seconds=1): t,
                target_user_ids=[seeded["customer_id"]],
            )
            assert too_early == []
            assert len(sender.calls) == calls_before

            current_now = expected_next

        # Attempt 5 -> FAILED + critical alert
        res5 = await run_outbox_poll_cycle(
            factory,
            sender=sender,
            now_fn=lambda t=current_now: t,
            target_user_ids=[seeded["customer_id"]],
        )
        assert len(res5) == 1
        assert res5[0].status == "FAILED"
        assert res5[0].attempts == 5

    assert any("CRITICAL_OUTBOX_DELIVERY_FAILED" in r.message for r in caplog.records)

    # Verify notifications and orders remain completely untouched
    notif = await _fetch_one(
        factory, "SELECT id, is_read FROM public.notifications WHERE id = :id", {"id": seeded["notification_id"]}
    )
    order = await _fetch_one(
        factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": seeded["order_id"]}
    )
    assert notif is not None and notif["is_read"] is False
    assert order is not None and order["order_status"] == "ACCEPTED"


async def test_fcm_http_v1_sender_oauth_and_classification(tmp_path: Path) -> None:
    # Unconfigured FCM -> RETRYABLE
    unconfigured = FCMHttpV1Sender(project_id=None, credentials_path=None)
    st, err = await unconfigured.send(fcm_token="t", title="hi", body="b", data={})
    assert st == "RETRYABLE"
    assert err == "FCM_NOT_CONFIGURED"

    # Response classification matrix
    assert classify_fcm_http_response(200, '{"name":"projects/p/messages/1"}')[0] == "SENT"
    assert (
        classify_fcm_http_response(
            404,
            json.dumps({"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}),
        )[0]
        == "INVALID_TOKEN"
    )
    # 404 WITHOUT UNREGISTERED (e.g. bad FCM_PROJECT_ID) must be RETRYABLE, never deactivating tokens
    assert (
        classify_fcm_http_response(
            404,
            json.dumps({"error": {"status": "NOT_FOUND", "message": "Requested entity was not found."}}),
        )[0]
        == "RETRYABLE"
    )
    assert (
        classify_fcm_http_response(
            400,
            json.dumps(
                {"error": {"status": "INVALID_ARGUMENT", "message": "The registration token is not a valid FCM registration token"}}
            ),
        )[0]
        == "INVALID_TOKEN"
    )
    assert classify_fcm_http_response(429, '{"error":{"status":"RESOURCE_EXHAUSTED"}}')[0] == "RETRYABLE"
    assert classify_fcm_http_response(503, '{"error":{"status":"UNAVAILABLE"}}')[0] == "RETRYABLE"

    # Real RS256 OAuth2 JWT + FCM HTTP v1 POST using httpx.MockTransport
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    sa_path = tmp_path / f"sa_{uuid.uuid4().hex}.json"
    sa_path.write_text(
        json.dumps(
            {
                "client_email": "fcm-test@sabziwala.iam.gserviceaccount.com",
                "private_key": pem,
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        ),
        encoding="utf-8",
    )

    seen_urls: list[str] = []

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "mock-oauth-tok", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer mock-oauth-tok"
        body = json.loads(request.content.decode("utf-8"))
        assert body["message"]["token"] == "dev-tok-1"
        assert body["message"]["data"]["idempotency_key"] == "k1"
        return httpx.Response(200, json={"name": "projects/demo/messages/123"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_mock_handler)) as client:
        sender = FCMHttpV1Sender(
            project_id="demo",
            credentials_path=str(sa_path),
            http_client=client,
        )
        status, error = await sender.send(
            fcm_token="dev-tok-1",
            title="Order Ready",
            body="Ready now",
            data={"idempotency_key": "k1"},
        )
        assert status == "SENT"
        assert error is None
        assert len(seen_urls) == 2


# ===========================================================================
# PART 3: Anonymization Reconciliation + CLI (`reconciliation.py`, `ops/`)
# ===========================================================================


def _test_settings_with_service_key() -> Settings:
    base = get_settings()
    return base.model_copy(
        update={
            "SUPABASE_URL": "https://supabase.test.local",
            "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
        }
    )


async def _seed_anonymized_accounts(
    factory: async_sessionmaker[AsyncSession],
    tracker: _CleanupTracker,
    *,
    count: int,
    with_seller_doc_indices: set[int] | None = None,
) -> list[dict[str, Any]]:
    with_seller_doc_indices = with_seller_doc_indices or set()
    seeded: list[dict[str, Any]] = []
    uids = [uuid.uuid4() for _ in range(count)]
    anon_timestamps = [
        M8_NOW - timedelta(hours=200) + timedelta(seconds=idx) for idx in range(count)
    ]
    tracker.user_ids.extend(uids)

    async with factory() as session:
        async with session.begin():
            city_id, area_id = await _get_fsd_city_and_area(session)
            await session.execute(
                text(
                    """
                    INSERT INTO public.user_profiles (
                        id, full_name, email, contact_phone, preferred_language,
                        is_banned, deleted_at, anonymized_at
                    )
                    SELECT u.uid, 'Deleted User', NULL, NULL, 'en',
                           FALSE, u.ts, u.ts
                    FROM UNNEST(CAST(:uids AS uuid[]), CAST(:timestamps AS timestamptz[])) AS u(uid, ts)
                    """
                ),
                {"uids": uids, "timestamps": anon_timestamps},
            )

            for idx, (uid, anon_ts) in enumerate(zip(uids, anon_timestamps)):
                seller_id: uuid.UUID | None = None
                storage_path: str | None = None

                if idx in with_seller_doc_indices:
                    seller_id = (
                        await session.execute(
                            text(
                                """
                                INSERT INTO public.seller_profiles (
                                    user_id, city_id, area_id,
                                    shop_name_en, shop_name_ur,
                                    verification_status, is_manually_open,
                                    deleted_at, anonymized_at
                                )
                                VALUES (
                                    :uid, :city_id, :area_id,
                                    'Deleted Shop', 'حذف شدہ دکان',
                                    'SUSPENDED', FALSE,
                                    :ts, :ts
                                )
                                RETURNING id
                                """
                            ),
                            {"uid": uid, "city_id": city_id, "area_id": area_id, "ts": anon_ts},
                        )
                    ).scalar_one()
                    tracker.seller_ids.append(seller_id)

                    req_id = (
                        await session.execute(
                            text(
                                """
                                INSERT INTO public.seller_verification_requests (
                                    seller_id, verification_tier, status
                                )
                                VALUES (:sid, 'BASIC', 'SUPERSEDED')
                                RETURNING id
                                """
                            ),
                            {"sid": seller_id},
                        )
                    ).scalar_one()

                    storage_path = f"sellers/{seller_id}/cnic_front_{idx}.jpg"
                    await session.execute(
                        text(
                            """
                            INSERT INTO public.seller_verification_documents (
                                verification_request_id, seller_id, doc_type,
                                storage_path, mime_type, file_size_bytes
                            )
                            VALUES (
                                :req_id, :sid, 'CNIC_FRONT',
                                :path, 'image/jpeg', 12345
                            )
                            """
                        ),
                        {"req_id": req_id, "sid": seller_id, "path": storage_path},
                    )

                seeded.append(
                    {
                        "user_id": uid,
                        "seller_id": seller_id,
                        "anonymized_at": anon_ts,
                        "storage_path": storage_path,
                    }
                )
    return seeded


async def test_reconciliation_50_row_keyset_pagination_and_wrap(worker_db) -> None:
    factory, tracker = worker_db
    accounts = await _seed_anonymized_accounts(
        factory, tracker, count=55, with_seller_doc_indices={0, 54}
    )
    all_uids = [a["user_id"] for a in accounts]
    settings = _test_settings_with_service_key()

    auth_deleted: list[str] = []
    storage_deleted: list[str] = []

    def _transport_handler(request: httpx.Request) -> httpx.Response:
        if "/auth/v1/admin/users/" in request.url.path:
            uid_str = request.url.path.rsplit("/", 1)[-1]
            auth_deleted.append(uid_str)
            # Treat 404 as clean idempotent success
            return httpx.Response(404 if len(auth_deleted) % 2 == 0 else 200)
        if "/storage/v1/object/verification-docs" in request.url.path:
            body = json.loads(request.content.decode("utf-8"))
            storage_deleted.extend(body["prefixes"])
            return httpx.Response(200, json=[])
        return httpx.Response(500)

    cursor = ReconciliationCursor()
    assert cursor.anonymized_at is None
    assert cursor.user_id == ZERO_UUID

    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport_handler)) as client:
        # Batch 1: 50 rows, cursor advances, wrapped=False
        b1 = await run_reconciliation_batch(
            factory, cursor=cursor, settings=settings, batch_size=50, http_client=client, user_ids=all_uids
        )
        assert b1.processed_count == 50
        assert b1.succeeded_count == 50
        assert b1.failed_count == 0
        assert b1.wrapped is False
        assert cursor.user_id == accounts[49]["user_id"]

        # Batch 2: remaining 5 rows (<50) -> wrapped=True and cursor resets to initial position
        b2 = await run_reconciliation_batch(
            factory, cursor=cursor, settings=settings, batch_size=50, http_client=client, user_ids=all_uids
        )
        assert b2.processed_count == 5
        assert b2.succeeded_count == 5
        assert b2.wrapped is True
        assert cursor.anonymized_at is None
        assert cursor.user_id == ZERO_UUID

        # Batch 3: starts cleanly from beginning again
        b3 = await run_reconciliation_batch(
            factory, cursor=cursor, settings=settings, batch_size=50, http_client=client, user_ids=all_uids
        )
        assert b3.processed_count == 50
        assert b3.results[0].user_id == accounts[0]["user_id"]

    assert accounts[0]["storage_path"] in storage_deleted
    assert accounts[54]["storage_path"] in storage_deleted


async def test_reconciliation_error_and_logger_failure_isolation_and_crash_reset(
    worker_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, tracker = worker_db
    accounts = await _seed_anonymized_accounts(factory, tracker, count=3)
    all_uids = [a["user_id"] for a in accounts]
    fail_uid = str(accounts[1]["user_id"])
    settings = _test_settings_with_service_key()

    # Make logger.error raise to prove guarded try/except never stalls cursor advancement
    def _broken_logger(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("log sink unavailable")

    monkeypatch.setattr(reconciliation_mod.logger, "error", _broken_logger)

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(fail_uid):
            return httpx.Response(500, text="upstream outage")
        return httpx.Response(200)

    cursor = ReconciliationCursor()
    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        # Use batch_size=2 so cursor advances to accounts[1] (non-wrapped) despite account[1] failing + logger failing
        b1 = await run_reconciliation_batch(
            factory, cursor=cursor, settings=settings, batch_size=2, http_client=client, user_ids=all_uids
        )
        assert b1.processed_count == 2
        assert b1.succeeded_count == 1
        assert b1.failed_count == 1
        assert b1.wrapped is False
        assert cursor.user_id == accounts[1]["user_id"]

        # Next batch processes account[2] and wraps cleanly
        b2 = await run_reconciliation_batch(
            factory, cursor=cursor, settings=settings, batch_size=2, http_client=client, user_ids=all_uids
        )
        assert b2.processed_count == 1
        assert b2.succeeded_count == 1
        assert b2.wrapped is True
        assert cursor.anonymized_at is None
        assert cursor.user_id == ZERO_UUID

    # Crash mid-batch: BaseException leaves cursor UNCHANGED; restart creates fresh cursor at (None, ZERO_UUID)
    class _SimulatedCrash(BaseException):
        pass

    calls_before_crash = 0

    def _crashing_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls_before_crash
        calls_before_crash += 1
        if calls_before_crash == 2:
            raise _SimulatedCrash("SIGKILL mid-batch")
        return httpx.Response(200)

    crash_cursor = ReconciliationCursor()
    with pytest.raises(_SimulatedCrash):
        async with httpx.AsyncClient(transport=httpx.MockTransport(_crashing_handler)) as client:
            await run_reconciliation_batch(
                factory, cursor=crash_cursor, settings=settings, batch_size=2, http_client=client, user_ids=all_uids
            )
    assert crash_cursor.anonymized_at is None
    assert crash_cursor.user_id == ZERO_UUID


async def test_reconcile_anonymization_cli_user_id_and_all(worker_db) -> None:
    factory, tracker = worker_db
    accounts = await _seed_anonymized_accounts(
        factory, tracker, count=2, with_seller_doc_indices={0}
    )
    settings = _test_settings_with_service_key()

    seen_auth_uids: set[str] = set()

    def _ok_handler(request: httpx.Request) -> httpx.Response:
        if "/auth/v1/admin/users/" in request.url.path:
            seen_auth_uids.add(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200)
        return httpx.Response(200, json=[])

    def _fail_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(str(accounts[1]["user_id"])):
            return httpx.Response(503, text="service unavailable")
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as ok_client:
        # --user-id success -> exit 0
        rc_single = await run_cli(
            ["--user-id", str(accounts[0]["user_id"])],
            session_factory=factory,
            settings=settings,
            http_client=ok_client,
        )
        assert rc_single == 0

        # --user-id missing/non-anonymized -> exit 1
        rc_missing = await run_cli(
            ["--user-id", str(uuid.uuid4())],
            session_factory=factory,
            settings=settings,
            http_client=ok_client,
        )
        assert rc_missing == 1

        # --all success -> exit 0 and processes both seeded accounts
        seen_auth_uids.clear()
        rc_all_ok = await run_cli(
            ["--all", "--batch-size", "50"],
            session_factory=factory,
            settings=settings,
            http_client=ok_client,
        )
        assert rc_all_ok == 0
        assert str(accounts[0]["user_id"]) in seen_auth_uids
        assert str(accounts[1]["user_id"]) in seen_auth_uids

    # --user-id & --all with unresolved failure -> exit 1
    async with httpx.AsyncClient(transport=httpx.MockTransport(_fail_handler)) as fail_client:
        rc_single_fail = await run_cli(
            ["--user-id", str(accounts[1]["user_id"])],
            session_factory=factory,
            settings=settings,
            http_client=fail_client,
        )
        assert rc_single_fail == 1

        rc_all_fail = await run_cli(
            ["--all", "--batch-size", "50"],
            session_factory=factory,
            settings=settings,
            http_client=fail_client,
        )
        assert rc_all_fail == 1

    # Direct reconcile_single_user returns None for unknown user
    assert (
        await reconcile_single_user(
            factory, user_id=uuid.uuid4(), settings=settings
        )
        is None
    )


async def test_run_worker_executes_sequential_subsystems_zero_sleep(
    worker_db, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Verify `run_worker` runs timers, outbox, monitors, and reconciliation sequentially under one lock."""
    factory, tracker = worker_db
    settings = _test_settings_with_service_key()
    lock_path = tmp_path / f"m8_worker_{uuid.uuid4().hex}.lock"
    worker_now = datetime(2019, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    prior_day = datetime(2018, 12, 31, 23, 0, 0, tzinfo=timezone.utc)

    # 1. Seed 1 due OP01_SELLER_RESPONSE timer job (PLACED order)
    timer_fx = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PLACED",
    )
    async with factory() as session:
        async with session.begin():
            job_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.scheduled_jobs (
                            order_id, job_type, status, run_at, next_retry_at, payload_json
                        )
                        VALUES (
                            :oid, 'OP01_SELLER_RESPONSE', 'PENDING', :run_at, :run_at, '{}'::jsonb
                        )
                        RETURNING id
                        """
                    ),
                    {"oid": timer_fx["order_id"], "run_at": prior_day + timedelta(minutes=55)},
                )
            ).scalar_one()

    # 2. Seed 1 due PENDING outbox row with active device token
    fcm_tok = f"fcm-worker-{uuid.uuid4().hex}"
    outbox_fx = await _seed_outbox_for_order(
        factory,
        tracker,
        tokens=[fcm_tok],
        next_retry_at=prior_day + timedelta(minutes=55),
    )

    # 3. Seed 1 stuck ACCEPTED order (Monitor 1 notifies only the test seller)
    monitor_fx = await _seed_order_fixture(
        factory,
        tracker,
        order_status="ACCEPTED",
        accepted_at=prior_day,
    )

    # 4. Seed 1 anonymized user for reconciliation
    async with factory() as session:
        async with session.begin():
            anon_uid = await _seed_user(session, tracker, roles=(), anonymized_at=prior_day)

    sent_tokens: list[str] = []
    sent_notif_ids: list[str] = []

    async def _ok_send(*, fcm_token: str, data: dict[str, str], **_kwargs: Any) -> tuple[FCMDeliveryStatus, str | None]:
        sent_tokens.append(fcm_token)
        sent_notif_ids.append(data.get("notification_id", ""))
        return "SENT", None

    sender = _StubFCMSender(_ok_send)

    reconciled_uids: set[str] = set()

    def _reconcile_handler(request: httpx.Request) -> httpx.Response:
        if "/auth/v1/admin/users/" in request.url.path:
            reconciled_uids.add(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json=[])

    # Mock monotonic clock advancing 100s on every call so all intervals are immediately due with zero sleep
    mono_state = {"t": 0.0}

    def _monotonic_clock() -> float:
        mono_state["t"] += 100.0
        return mono_state["t"]

    with caplog.at_level(logging.ERROR):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(_reconcile_handler)
        ) as client:
            cycles = await run_worker(
                settings=settings,
                session_factory=factory,
                lockfile_path=lock_path,
                poll_seconds=5.0,
                outbox_poll_seconds=2.0,
                monitor_poll_seconds=60.0,
                reconcile_poll_seconds=60.0,
                monitor_lock_key=f"m8_worker_test_{uuid.uuid4().hex}",
                fcm_sender=sender,
                reconcile_http_client=client,
                now_fn=lambda: worker_now,
                monotonic_fn=_monotonic_clock,
                shutdown_event=asyncio.Event(),
                max_cycles=3,
            )

    assert cycles == 3
    error_logs = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert error_logs == [], f"Unexpected ERROR/CRITICAL logs: {[r.getMessage() for r in error_logs]}"

    # Verify Timer executed
    job_row = await _fetch_one(
        factory, "SELECT status FROM public.scheduled_jobs WHERE id = :id", {"id": job_id}
    )
    assert job_row is not None and job_row["status"] == "EXECUTED"

    # Verify Outbox sent & zero duplicate FCM sends for our seeded notification across 3 cycles
    outbox_row = await _fetch_one(
        factory, "SELECT status, sent_at FROM public.notification_outbox WHERE id = :id", {"id": outbox_fx["outbox_id"]}
    )
    assert outbox_row is not None
    assert outbox_row["status"] == "SENT"
    assert outbox_row["sent_at"] == worker_now
    assert sent_tokens.count(fcm_tok) == 1
    assert sent_notif_ids.count(str(outbox_fx["notification_id"])) == 1

    # Verify Monitor 1 stamped accepted_warned_at
    mon_row = await _fetch_one(
        factory,
        "SELECT accepted_warned_at FROM public.order_monitor_states WHERE order_id = :oid",
        {"oid": monitor_fx["order_id"]},
    )
    assert mon_row is not None and mon_row["accepted_warned_at"] == worker_now

    # Verify Reconciliation called Auth DELETE for our anonymized user
    assert str(anon_uid) in reconciled_uids

    # Verify WorkerLock was cleanly released on exit
    with acquire_worker_lock(lock_path):
        pass
