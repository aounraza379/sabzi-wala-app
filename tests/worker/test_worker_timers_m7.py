"""Real-DB integration & unit tests for Milestone M7: Scheduled Timers Worker (`06` §11.1).

All DB operations execute as `sabziwala_api_role` under `READ COMMITTED` with real
committed transactions, zero real-time `sleep` (mocked clock `now_fn`), and fresh
`uuid.uuid4()` entities so tests are strictly `pytest -n 4`-safe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.core.db import create_db_engine, create_session_factory
from app.core.errors import AppError
from app.services.orders.lifecycle import accept_order
from app.worker import timers as timers_mod
from app.worker.main import (
    WorkerLockError,
    acquire_worker_lock,
    default_lockfile_path,
    run_worker,
)
from app.worker.timers import (
    CandidateJob,
    PermanentJobError,
    _classify_23505_and_resolve,
    discover_due_jobs,
    process_timer_job,
    run_timer_poll_cycle,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

BASE_NOW = datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc)
WORKER_LOOP_NOW = datetime(2020, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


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
        pytest.fail("MIGRATION_DATABASE_URL is required for worker test teardown.")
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
                conn.execute(
                    """
                    DELETE FROM public.order_change_proposal_items
                    WHERE proposal_id IN (
                        SELECT id FROM public.order_change_proposals WHERE order_id = ANY(%s)
                    )
                    """,
                    (oids,),
                )
                conn.execute("DELETE FROM public.stock_movements WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.order_item_snapshots WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.order_change_proposals WHERE order_id = ANY(%s)", (oids,))
                conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (oids,))

            if self.seller_ids:
                sids = list(self.seller_ids)
                conn.execute("DELETE FROM public.seller_listings WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_categories WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_opening_hours WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_service_areas WHERE seller_id = ANY(%s)", (sids,))
                conn.execute("DELETE FROM public.seller_profiles WHERE id = ANY(%s)", (sids,))

            if self.user_ids:
                uids = list(self.user_ids)
                conn.execute(
                    """
                    DELETE FROM public.notification_outbox
                    WHERE target_user_id = ANY(%s)
                    """,
                    (uids,),
                )
                conn.execute("DELETE FROM public.notifications WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_roles WHERE user_id = ANY(%s)", (uids,))
                conn.execute("DELETE FROM public.user_profiles WHERE id = ANY(%s)", (uids,))


@pytest.fixture
async def worker_db():
    """Provide a real `sabziwala_api_role` session factory + teardown tracker."""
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
) -> uuid.UUID:
    uid = uuid.uuid4()
    tracker.user_ids.append(uid)
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language, is_banned)
            VALUES (:uid, 'M7 Test User', :email, '+923001112233', 'en', :is_banned)
            """
        ),
        {"uid": uid, "email": f"{uid}@m7.local", "is_banned": is_banned},
    )
    for role in roles:
        revoked_at = BASE_NOW if role in revoked_roles else None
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
    order_status: str = "PLACED",
    payment_status: str = "COD_PENDING",
    delivery_status: str = "NOT_STARTED",
    fulfilment_type: str = "DELIVERY",
    missed_slot_flag_count: int = 0,
    with_reserved_stock: bool = False,
    initial_stock_qty: Decimal = Decimal("10.000"),
    order_qty: Decimal = Decimal("2.000"),
    prep_cancel_requested_at: datetime | None = None,
    completed_at: datetime | None = None,
    complaint_open: bool = False,
    with_monitor_pause: bool = False,
    unavailable_origin_state: str | None = None,
) -> dict[str, Any]:
    """Commit a complete minimal order (+ optional listing reservation & monitor row) as sabziwala_api_role."""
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
                            'M7 Sabzi Shop', 'ایم 7 سبزی دکان',
                            'M7 Owner', '+923009998877', 'Shop 1, Faisalabad',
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

            cat_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.seller_categories (seller_id, name_en, name_ur, display_order)
                        VALUES (:sid, 'Veggies', 'سبزیاں', 1)
                        RETURNING id
                        """
                    ),
                    {"sid": seller_id},
                )
            ).scalar_one()

            remaining_stock = (
                (initial_stock_qty - order_qty) if with_reserved_stock else initial_stock_qty
            )
            listing_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.seller_listings (
                            seller_id, seller_category_id,
                            title_en, title_ur, price_pkr, unit_type,
                            stock_mode, stock_qty, seller_is_available, moderation_status
                        )
                        VALUES (
                            :sid, :cat_id,
                            'Fresh Potatoes', 'تازہ آلو', 100.00, 'kg',
                            'NUMERICAL', :stock_qty, TRUE, 'ACTIVE'
                        )
                        RETURNING id
                        """
                    ),
                    {"sid": seller_id, "cat_id": cat_id, "stock_qty": remaining_stock},
                )
            ).scalar_one()

            order_number = f"M7-{uuid.uuid4().hex[:10].upper()}"
            idem_key = f"m7-idem-{uuid.uuid4().hex}"
            stock_reserved_at = BASE_NOW - timedelta(minutes=15) if with_reserved_stock else None
            line_total = (Decimal("100.00") * order_qty).quantize(Decimal("0.01"))
            delivery_fee = Decimal("50.00") if fulfilment_type == "DELIVERY" else Decimal("0.00")
            total_cod = line_total + delivery_fee

            order_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.orders (
                            order_number, customer_id, seller_id, city_id, idempotency_key,
                            order_status, payment_status, delivery_status,
                            fulfilment_type, schedule_type,
                            missed_slot_flag_count, unavailable_origin_state,
                            items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr,
                            commission_rate_bps, commission_amount_pkr, total_cod_due_pkr,
                            stock_reserved_at, prep_cancel_requested_at, completed_at, complaint_open
                        )
                        VALUES (
                            :order_number, :customer_id, :seller_id, :city_id, :idem_key,
                            :order_status, :payment_status, :delivery_status,
                            :fulfilment_type, 'IMMEDIATE',
                            :missed_slot_flag_count, :unavailable_origin_state,
                            :subtotal, :delivery_fee, 0.00,
                            0, 0.00, :total_cod,
                            :stock_reserved_at, :prep_cancel_requested_at, :completed_at, :complaint_open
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
                        "missed_slot_flag_count": missed_slot_flag_count,
                        "unavailable_origin_state": unavailable_origin_state,
                        "subtotal": line_total,
                        "delivery_fee": delivery_fee,
                        "total_cod": total_cod,
                        "stock_reserved_at": stock_reserved_at,
                        "prep_cancel_requested_at": prep_cancel_requested_at,
                        "completed_at": completed_at,
                        "complaint_open": complaint_open,
                    },
                )
            ).scalar_one()
            tracker.order_ids.append(order_id)

            snapshot_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.order_item_snapshots (
                            order_id, seller_id, listing_id,
                            snapshot_name_en, snapshot_name_ur, snapshot_unit_type,
                            snapshot_unit_price_pkr, original_quantity, original_line_total_pkr,
                            active_quantity, active_line_total_pkr, line_status
                        )
                        VALUES (
                            :order_id, :seller_id, :listing_id,
                            'Fresh Potatoes', 'تازہ آلو', 'kg',
                            100.00, :qty, :line_total,
                            :qty, :line_total, 'ACTIVE'
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "order_id": order_id,
                        "seller_id": seller_id,
                        "listing_id": listing_id,
                        "qty": order_qty,
                        "line_total": line_total,
                    },
                )
            ).scalar_one()

            reserve_movement_id: uuid.UUID | None = None
            if with_reserved_stock:
                reserve_movement_id = (
                    await session.execute(
                        text(
                            """
                            INSERT INTO public.stock_movements (
                                order_id, seller_id, listing_id, order_item_snapshot_id,
                                movement_type, operation_id, quantity_delta, reversed_movement_id
                            )
                            VALUES (
                                :order_id, :seller_id, :listing_id, :snapshot_id,
                                'RESERVE', NULL, :delta, NULL
                            )
                            RETURNING id
                            """
                        ),
                        {
                            "order_id": order_id,
                            "seller_id": seller_id,
                            "listing_id": listing_id,
                            "snapshot_id": snapshot_id,
                            "delta": -order_qty,
                        },
                    )
                ).scalar_one()

            if with_monitor_pause:
                pause_ts = prep_cancel_requested_at or BASE_NOW
                await session.execute(
                    text(
                        """
                        INSERT INTO public.order_monitor_states (order_id, escalation_paused_at, updated_at)
                        VALUES (:order_id, :ts, :ts)
                        """
                    ),
                    {"order_id": order_id, "ts": pause_ts},
                )

    return {
        "order_id": order_id,
        "order_number": order_number,
        "customer_id": customer_id,
        "seller_id": seller_id,
        "seller_user_id": seller_user_id,
        "listing_id": listing_id,
        "snapshot_id": snapshot_id,
        "reserve_movement_id": reserve_movement_id,
    }


async def _insert_scheduled_job(
    factory: async_sessionmaker[AsyncSession],
    *,
    order_id: uuid.UUID,
    job_type: str,
    run_at: datetime,
    next_retry_at: datetime | None = None,
    status: str = "PENDING",
    payload_json: Any = None,
    max_attempts: int = 5,
) -> uuid.UUID:
    async with factory() as session:
        async with session.begin():
            return (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.scheduled_jobs (
                            order_id, job_type, status, run_at, next_retry_at,
                            max_attempts, payload_json
                        )
                        VALUES (
                            :order_id, :job_type, :status, :run_at, :next_retry_at,
                            :max_attempts, CAST(:payload AS jsonb)
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "order_id": order_id,
                        "job_type": job_type,
                        "status": status,
                        "run_at": run_at,
                        "next_retry_at": next_retry_at or run_at,
                        "max_attempts": max_attempts,
                        "payload": json.dumps({} if payload_json is None else payload_json),
                    },
                )
            ).scalar_one()


async def _fetch_one(factory: async_sessionmaker[AsyncSession], sql: str, params: dict[str, Any]) -> dict[str, Any]:
    async with factory() as session:
        async with session.begin():
            row = (await session.execute(text(sql), params)).mappings().first()
            assert row is not None
            return dict(row)


async def _fetch_all(
    factory: async_sessionmaker[AsyncSession], sql: str, params: dict[str, Any]
) -> list[dict[str, Any]]:
    async with factory() as session:
        async with session.begin():
            rows = (await session.execute(text(sql), params)).mappings().all()
            return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# 1. OP01_SELLER_RESPONSE
# ---------------------------------------------------------------------------


async def test_op01_seller_response_expires_order_cancels_siblings_and_notifies(worker_db) -> None:
    factory, tracker = worker_db
    fx = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    order_id = fx["order_id"]

    job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP01_SELLER_RESPONSE", run_at=BASE_NOW - timedelta(seconds=5)
    )
    sibling_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP07_MISSED_SLOT_CHECK", run_at=BASE_NOW + timedelta(minutes=30)
    )

    due = await discover_due_jobs(factory, now_utc=BASE_NOW)
    assert any(c.id == job_id for c in due)

    outcome = await process_timer_job(
        factory,
        CandidateJob(id=job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
        now_fn=lambda: BASE_NOW,
    )
    assert outcome.outcome == "EXECUTED"

    order = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": order_id})
    assert order["order_status"] == "EXPIRED_NO_RESPONSE"
    assert order["payment_status"] == "NOT_APPLICABLE_CANCELLED"
    assert order["delivery_status"] == "NOT_FULFILLED_CANCELLED"
    assert order["cancellation_actor"] == "SYSTEM"
    assert order["cancellation_reason_code"] == "SYS_SELLER_RESPONSE_TIMEOUT"
    assert order["cancelled_at"] == BASE_NOW

    job = await _fetch_one(factory, "SELECT * FROM public.scheduled_jobs WHERE id = :id", {"id": job_id})
    assert job["status"] == "EXECUTED"
    assert job["executed_at"] == BASE_NOW

    sib = await _fetch_one(factory, "SELECT * FROM public.scheduled_jobs WHERE id = :id", {"id": sibling_id})
    assert sib["status"] == "CANCELLED"
    assert sib["cancelled_at"] == BASE_NOW

    hist = await _fetch_all(
        factory, "SELECT * FROM public.order_status_history WHERE order_id = :id", {"id": order_id}
    )
    assert len(hist) == 1
    assert hist[0]["actor_role"] == "system"
    assert hist[0]["actor_user_id"] is None
    assert hist[0]["to_order_status"] == "EXPIRED_NO_RESPONSE"
    assert hist[0]["reason_code"] == "SYS_SELLER_RESPONSE_TIMEOUT"

    notifs = await _fetch_all(
        factory, "SELECT * FROM public.notifications WHERE order_id = :id", {"id": order_id}
    )
    assert {n["target_role"] for n in notifs} == {"customer", "seller"}
    outbox = await _fetch_all(
        factory,
        """
        SELECT o.* FROM public.notification_outbox o
        JOIN public.notifications n ON n.id = o.notification_id
        WHERE n.order_id = :id
        """,
        {"id": order_id},
    )
    assert len(outbox) == 2


# ---------------------------------------------------------------------------
# 2. OP05_UNAVAILABLE_TIMEOUT (proposal expiry + 1-to-1 stock restore)
# ---------------------------------------------------------------------------


async def test_op05_unavailable_timeout_expires_proposal_restores_stock_and_keeps_monitor(worker_db) -> None:
    factory, tracker = worker_db
    fx = await _seed_order_fixture(
        factory,
        tracker,
        order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
        with_reserved_stock=True,
        initial_stock_qty=Decimal("10.000"),
        order_qty=Decimal("3.000"),
        with_monitor_pause=True,
        unavailable_origin_state="ACCEPTED",
    )
    order_id = fx["order_id"]

    async with factory() as session:
        async with session.begin():
            proposal_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.order_change_proposals (
                            order_id, seller_id, proposal_type, origin_state, initiated_by,
                            status, proposed_subtotal_pkr, expires_at
                        )
                        VALUES (
                            :order_id, :seller_id, 'UNAVAILABLE_ASK_FIRST', 'ACCEPTED', :seller_uid,
                            'PENDING', 200.00, :expires_at
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "order_id": order_id,
                        "seller_id": fx["seller_id"],
                        "seller_uid": fx["seller_user_id"],
                        "expires_at": BASE_NOW,
                    },
                )
            ).scalar_one()

    job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP05_UNAVAILABLE_TIMEOUT", run_at=BASE_NOW - timedelta(seconds=1)
    )
    sibling_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP07_MISSED_SLOT_CHECK", run_at=BASE_NOW + timedelta(minutes=20)
    )

    outcome = await process_timer_job(
        factory,
        CandidateJob(id=job_id, order_id=order_id, job_type="OP05_UNAVAILABLE_TIMEOUT"),
        now_fn=lambda: BASE_NOW,
    )
    assert outcome.outcome == "EXECUTED"

    order = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": order_id})
    assert order["order_status"] == "CANCELLED"
    assert order["unavailable_origin_state"] is None
    assert order["cancellation_actor"] == "SYSTEM"
    assert order["cancellation_reason_code"] == "CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT"
    assert order["stock_restored_at"] == BASE_NOW

    prop = await _fetch_one(
        factory, "SELECT * FROM public.order_change_proposals WHERE id = :id", {"id": proposal_id}
    )
    assert prop["status"] == "EXPIRED"
    assert prop["responded_at"] == BASE_NOW

    listing = await _fetch_one(
        factory, "SELECT stock_qty FROM public.seller_listings WHERE id = :id", {"id": fx["listing_id"]}
    )
    assert Decimal(listing["stock_qty"]) == Decimal("10.000")

    movements = await _fetch_all(
        factory, "SELECT * FROM public.stock_movements WHERE order_id = :id ORDER BY created_at ASC", {"id": order_id}
    )
    restore_rows = [m for m in movements if m["movement_type"] == "RESTORE"]
    assert len(restore_rows) == 1
    assert restore_rows[0]["reversed_movement_id"] == fx["reserve_movement_id"]
    assert Decimal(restore_rows[0]["quantity_delta"]) == Decimal("3.000")

    # Monitor state left untouched
    mon = await _fetch_one(
        factory, "SELECT escalation_paused_at FROM public.order_monitor_states WHERE order_id = :id", {"id": order_id}
    )
    assert mon["escalation_paused_at"] is not None

    sib = await _fetch_one(factory, "SELECT status FROM public.scheduled_jobs WHERE id = :id", {"id": sibling_id})
    assert sib["status"] == "CANCELLED"


async def test_op05_unavailable_timeout_placed_no_stock_and_reserve_adjust_restore(worker_db) -> None:
    factory, tracker = worker_db

    # Subcase (i): origin_state = 'PLACED' (stock_reserved_at IS NULL) -> no stock movements
    fx_placed = await _seed_order_fixture(
        factory,
        tracker,
        order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
        with_reserved_stock=False,
        initial_stock_qty=Decimal("10.000"),
        order_qty=Decimal("2.000"),
        unavailable_origin_state="PLACED",
    )
    async with factory() as session:
        async with session.begin():
            prop_placed = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.order_change_proposals (
                            order_id, seller_id, proposal_type, origin_state, initiated_by,
                            status, proposed_subtotal_pkr, expires_at
                        )
                        VALUES (
                            :order_id, :seller_id, 'UNAVAILABLE_ASK_FIRST', 'PLACED', :seller_uid,
                            'PENDING', 100.00, :expires_at
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "order_id": fx_placed["order_id"],
                        "seller_id": fx_placed["seller_id"],
                        "seller_uid": fx_placed["seller_user_id"],
                        "expires_at": BASE_NOW,
                    },
                )
            ).scalar_one()
    job_placed = await _insert_scheduled_job(
        factory, order_id=fx_placed["order_id"], job_type="OP05_UNAVAILABLE_TIMEOUT", run_at=BASE_NOW
    )
    out_placed = await process_timer_job(
        factory,
        CandidateJob(id=job_placed, order_id=fx_placed["order_id"], job_type="OP05_UNAVAILABLE_TIMEOUT"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_placed.outcome == "EXECUTED"
    ord_placed = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": fx_placed["order_id"]})
    assert ord_placed["order_status"] == "CANCELLED"
    assert ord_placed["cancellation_reason_code"] == "CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT"
    assert ord_placed["unavailable_origin_state"] is None
    assert ord_placed["stock_restored_at"] is None
    mvs_placed = await _fetch_all(
        factory, "SELECT * FROM public.stock_movements WHERE order_id = :id", {"id": fx_placed["order_id"]}
    )
    assert len(mvs_placed) == 0
    pr_placed = await _fetch_one(
        factory, "SELECT status FROM public.order_change_proposals WHERE id = :id", {"id": prop_placed}
    )
    assert pr_placed["status"] == "EXPIRED"

    # Subcase (ii): Post-OP-05 RESERVE (-5.000) + RESERVE_ADJUST (-2.000, op_adj) -> 1-to-1 restore to 10.000
    fx_adj = await _seed_order_fixture(
        factory,
        tracker,
        order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
        with_reserved_stock=True,
        initial_stock_qty=Decimal("10.000"),
        order_qty=Decimal("5.000"),
        unavailable_origin_state="PREPARING",
    )
    op_adj = uuid.uuid4()
    async with factory() as session:
        async with session.begin():
            # Decrement listing by additional 2.000 (from 5.000 -> 3.000) and insert RESERVE_ADJUST
            await session.execute(
                text("UPDATE public.seller_listings SET stock_qty = 3.000 WHERE id = :id"),
                {"id": fx_adj["listing_id"]},
            )
            adj_movement_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.stock_movements (
                            order_id, seller_id, listing_id, order_item_snapshot_id,
                            movement_type, operation_id, quantity_delta, reversed_movement_id
                        )
                        VALUES (
                            :order_id, :seller_id, :listing_id, :snapshot_id,
                            'RESERVE_ADJUST', :op_id, -2.000, NULL
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "order_id": fx_adj["order_id"],
                        "seller_id": fx_adj["seller_id"],
                        "listing_id": fx_adj["listing_id"],
                        "snapshot_id": fx_adj["snapshot_id"],
                        "op_id": op_adj,
                    },
                )
            ).scalar_one()
            await session.execute(
                text(
                    """
                    INSERT INTO public.order_change_proposals (
                        order_id, seller_id, proposal_type, origin_state, initiated_by,
                        status, proposed_subtotal_pkr, expires_at
                    )
                    VALUES (
                        :order_id, :seller_id, 'UNAVAILABLE_ASK_FIRST', 'PREPARING', :seller_uid,
                        'PENDING', 400.00, :expires_at
                    )
                    """
                ),
                {
                    "order_id": fx_adj["order_id"],
                    "seller_id": fx_adj["seller_id"],
                    "seller_uid": fx_adj["seller_user_id"],
                    "expires_at": BASE_NOW,
                },
            )

    job_adj = await _insert_scheduled_job(
        factory, order_id=fx_adj["order_id"], job_type="OP05_UNAVAILABLE_TIMEOUT", run_at=BASE_NOW
    )
    out_adj = await process_timer_job(
        factory,
        CandidateJob(id=job_adj, order_id=fx_adj["order_id"], job_type="OP05_UNAVAILABLE_TIMEOUT"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_adj.outcome == "EXECUTED"

    ord_adj = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": fx_adj["order_id"]})
    assert ord_adj["order_status"] == "CANCELLED"
    assert ord_adj["unavailable_origin_state"] is None
    assert ord_adj["stock_restored_at"] == BASE_NOW

    listing_adj = await _fetch_one(
        factory, "SELECT stock_qty FROM public.seller_listings WHERE id = :id", {"id": fx_adj["listing_id"]}
    )
    assert Decimal(listing_adj["stock_qty"]) == Decimal("10.000")

    mvs_adj = await _fetch_all(
        factory, "SELECT * FROM public.stock_movements WHERE order_id = :id", {"id": fx_adj["order_id"]}
    )
    restores = [m for m in mvs_adj if m["movement_type"] == "RESTORE"]
    restore_adjusts = [m for m in mvs_adj if m["movement_type"] == "RESTORE_ADJUST"]
    assert len(restores) == 1
    assert restores[0]["reversed_movement_id"] == fx_adj["reserve_movement_id"]
    assert Decimal(restores[0]["quantity_delta"]) == Decimal("5.000")
    assert len(restore_adjusts) == 1
    assert restore_adjusts[0]["reversed_movement_id"] == adj_movement_id
    assert restore_adjusts[0]["operation_id"] == op_adj
    assert Decimal(restore_adjusts[0]["quantity_delta"]) == Decimal("2.000")


# ---------------------------------------------------------------------------
# 3. OP03_PREP_CANCEL_SELLER -> OP03_PREP_CANCEL_ADMIN (2-stage + SLA breach)
# ---------------------------------------------------------------------------


async def test_op03_prep_cancel_seller_to_admin_escalation_and_timeout_sla_breach(
    worker_db, caplog: pytest.LogCaptureFixture
) -> None:
    factory, tracker = worker_db
    req_at = BASE_NOW - timedelta(minutes=5)
    fx = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PREP_CANCEL_REQUESTED",
        with_reserved_stock=True,
        initial_stock_qty=Decimal("8.000"),
        order_qty=Decimal("2.000"),
        prep_cancel_requested_at=req_at,
        with_monitor_pause=True,
    )
    order_id = fx["order_id"]

    # Seed active operational_admin, active super_admin, plus banned & revoked admins
    async with factory() as session:
        async with session.begin():
            active_op_admin = await _seed_user(session, tracker, roles=("operational_admin",))
            active_super_admin = await _seed_user(session, tracker, roles=("super_admin",))
            banned_admin = await _seed_user(session, tracker, roles=("operational_admin",), is_banned=True)
            revoked_admin = await _seed_user(
                session, tracker, roles=("operational_admin",), revoked_roles=("operational_admin",)
            )

    seller_job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP03_PREP_CANCEL_SELLER", run_at=BASE_NOW
    )

    # Stage 1: OP03_PREP_CANCEL_SELLER fires at T0 + 5m (BASE_NOW)
    out1 = await process_timer_job(
        factory,
        CandidateJob(id=seller_job_id, order_id=order_id, job_type="OP03_PREP_CANCEL_SELLER"),
        now_fn=lambda: BASE_NOW,
    )
    assert out1.outcome == "EXECUTED"

    order = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": order_id})
    assert order["order_status"] == "ADMIN_ESCALATED"

    # Monitor remains paused
    mon = await _fetch_one(
        factory, "SELECT escalation_paused_at FROM public.order_monitor_states WHERE order_id = :id", {"id": order_id}
    )
    assert mon["escalation_paused_at"] == req_at

    # OP03_PREP_CANCEL_ADMIN scheduled at prep_cancel_requested_at + 20m
    admin_jobs = await _fetch_all(
        factory,
        "SELECT * FROM public.scheduled_jobs WHERE order_id = :id AND job_type = 'OP03_PREP_CANCEL_ADMIN'",
        {"id": order_id},
    )
    assert len(admin_jobs) == 1
    admin_job = admin_jobs[0]
    expected_admin_run_at = req_at + timedelta(minutes=20)
    assert admin_job["status"] == "PENDING"
    assert admin_job["run_at"] == expected_admin_run_at
    assert admin_job["next_retry_at"] == expected_admin_run_at

    # Active admins notified; banned/revoked admins excluded
    notifs = await _fetch_all(
        factory, "SELECT user_id, target_role FROM public.notifications WHERE order_id = :id", {"id": order_id}
    )
    notified_uids = {n["user_id"] for n in notifs}
    assert active_op_admin in notified_uids
    assert active_super_admin in notified_uids
    assert banned_admin not in notified_uids
    assert revoked_admin not in notified_uids

    # Stage 2: Advance mocked clock past expected_admin_run_at
    t_admin_fire = expected_admin_run_at + timedelta(seconds=1)
    with caplog.at_level(logging.WARNING, logger="app.worker.timers"):
        out2 = await process_timer_job(
            factory,
            CandidateJob(id=admin_job["id"], order_id=order_id, job_type="OP03_PREP_CANCEL_ADMIN"),
            now_fn=lambda: t_admin_fire,
        )
    assert out2.outcome == "EXECUTED"
    assert any("ADMIN_SLA_BREACH" in rec.getMessage() for rec in caplog.records)

    order2 = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": order_id})
    assert order2["order_status"] == "CANCELLED"
    assert order2["cancellation_actor"] == "SYSTEM"
    assert order2["cancellation_reason_code"] == "CUS_PREP_CANCEL_TIMEOUT"
    assert order2["stock_restored_at"] == t_admin_fire

    # Stock restored 1-to-1
    listing = await _fetch_one(
        factory, "SELECT stock_qty FROM public.seller_listings WHERE id = :id", {"id": fx["listing_id"]}
    )
    assert Decimal(listing["stock_qty"]) == Decimal("8.000")

    # Monitor escalation pause cleared
    mon2 = await _fetch_one(
        factory, "SELECT escalation_paused_at FROM public.order_monitor_states WHERE order_id = :id", {"id": order_id}
    )
    assert mon2["escalation_paused_at"] is None

    # History note records ADMIN_SLA_BREACH
    hist = await _fetch_all(
        factory,
        "SELECT * FROM public.order_status_history WHERE order_id = :id ORDER BY created_at DESC",
        {"id": order_id},
    )
    assert "ADMIN_SLA_BREACH" in (hist[0]["note"] or "")


# ---------------------------------------------------------------------------
# 4. OP06_HANDOVER_AUTOCOMPLETE (pending confirm, early completed, complaint_open)
# ---------------------------------------------------------------------------


async def test_op06_handover_autocomplete_transitions_and_preserves_early_completed_at(worker_db) -> None:
    factory, tracker = worker_db

    # Case A: DELIVERED_PENDING_CONFIRM, complaint_open=False -> COMPLETED + review unlocked
    fx_a = await _seed_order_fixture(
        factory,
        tracker,
        order_status="DELIVERED_PENDING_CONFIRM",
        payment_status="COD_COLLECTED",
        delivery_status="HANDED_OVER",
        complaint_open=False,
    )
    job_a = await _insert_scheduled_job(
        factory, order_id=fx_a["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE", run_at=BASE_NOW
    )
    out_a = await process_timer_job(
        factory,
        CandidateJob(id=job_a, order_id=fx_a["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_a.outcome == "EXECUTED"
    ord_a = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": fx_a["order_id"]})
    assert ord_a["order_status"] == "COMPLETED"
    assert ord_a["completed_at"] == BASE_NOW
    notifs_a = await _fetch_all(
        factory, "SELECT * FROM public.notifications WHERE order_id = :id", {"id": fx_a["order_id"]}
    )
    assert {n["target_role"] for n in notifs_a} == {"customer", "seller"}

    # Case B: Already COMPLETED (early customer confirm), complaint_open=False -> preserve completed_at
    early_ts = BASE_NOW - timedelta(hours=1)
    fx_b = await _seed_order_fixture(
        factory,
        tracker,
        order_status="COMPLETED",
        payment_status="COD_COLLECTED",
        delivery_status="HANDED_OVER",
        completed_at=early_ts,
        complaint_open=False,
    )
    job_b = await _insert_scheduled_job(
        factory, order_id=fx_b["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE", run_at=BASE_NOW
    )
    out_b = await process_timer_job(
        factory,
        CandidateJob(id=job_b, order_id=fx_b["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_b.outcome == "EXECUTED"
    ord_b = await _fetch_one(factory, "SELECT completed_at FROM public.orders WHERE id = :id", {"id": fx_b["order_id"]})
    assert ord_b["completed_at"] == early_ts
    notifs_b = await _fetch_all(
        factory, "SELECT * FROM public.notifications WHERE order_id = :id", {"id": fx_b["order_id"]}
    )
    assert len(notifs_b) == 1
    assert notifs_b[0]["target_role"] == "customer"

    # Case C: Already COMPLETED with complaint_open=True -> no review-unlock notification
    fx_c = await _seed_order_fixture(
        factory,
        tracker,
        order_status="COMPLETED",
        payment_status="DISCREPANCY_REPORTED",
        delivery_status="HANDED_OVER",
        completed_at=early_ts,
        complaint_open=True,
    )
    job_c = await _insert_scheduled_job(
        factory, order_id=fx_c["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE", run_at=BASE_NOW
    )
    out_c = await process_timer_job(
        factory,
        CandidateJob(id=job_c, order_id=fx_c["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_c.outcome == "EXECUTED"
    notifs_c = await _fetch_all(
        factory, "SELECT * FROM public.notifications WHERE order_id = :id", {"id": fx_c["order_id"]}
    )
    assert len(notifs_c) == 0


# ---------------------------------------------------------------------------
# 5. FYP Stretch Timers: OP07, D20, OP04
# ---------------------------------------------------------------------------


async def test_stretch_timers_op07_d20_and_op04(worker_db) -> None:
    factory, tracker = worker_db

    # OP07_MISSED_SLOT_CHECK
    fx_op07 = await _seed_order_fixture(
        factory, tracker, order_status="PREPARING", delivery_status="NOT_STARTED", fulfilment_type="DELIVERY"
    )
    job_op07 = await _insert_scheduled_job(
        factory, order_id=fx_op07["order_id"], job_type="OP07_MISSED_SLOT_CHECK", run_at=BASE_NOW
    )
    out_op07 = await process_timer_job(
        factory,
        CandidateJob(id=job_op07, order_id=fx_op07["order_id"], job_type="OP07_MISSED_SLOT_CHECK"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_op07.outcome == "EXECUTED"
    ord_op07 = await _fetch_one(factory, "SELECT * FROM public.orders WHERE id = :id", {"id": fx_op07["order_id"]})
    assert ord_op07["delivery_status"] == "MISSED_SLOT_REVISED_ETA"
    assert ord_op07["missed_slot_flag_count"] == 1

    # OP07 when missed_slot_flag_count == 2 -> cancelled stale
    fx_op07_max = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PREPARING",
        delivery_status="MISSED_SLOT_REVISED_ETA",
        fulfilment_type="DELIVERY",
        missed_slot_flag_count=2,
    )
    job_op07_max = await _insert_scheduled_job(
        factory, order_id=fx_op07_max["order_id"], job_type="OP07_MISSED_SLOT_CHECK", run_at=BASE_NOW
    )
    out_max = await process_timer_job(
        factory,
        CandidateJob(id=job_op07_max, order_id=fx_op07_max["order_id"], job_type="OP07_MISSED_SLOT_CHECK"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_max.outcome == "CANCELLED_STALE"

    # D20_MODIFICATION_TIMEOUT
    fx_d20 = await _seed_order_fixture(factory, tracker, order_status="MODIFICATION_REQUESTED")
    async with factory() as session:
        async with session.begin():
            mod_prop_id = (
                await session.execute(
                    text(
                        """
                        INSERT INTO public.order_change_proposals (
                            order_id, seller_id, proposal_type, origin_state, initiated_by,
                            status, proposed_subtotal_pkr, expires_at
                        )
                        VALUES (
                            :order_id, :seller_id, 'CUSTOMER_MODIFICATION', 'ACCEPTED', :customer_id,
                            'PENDING', 200.00, :expires_at
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "order_id": fx_d20["order_id"],
                        "seller_id": fx_d20["seller_id"],
                        "customer_id": fx_d20["customer_id"],
                        "expires_at": BASE_NOW,
                    },
                )
            ).scalar_one()
    job_d20 = await _insert_scheduled_job(
        factory, order_id=fx_d20["order_id"], job_type="D20_MODIFICATION_TIMEOUT", run_at=BASE_NOW
    )
    out_d20 = await process_timer_job(
        factory,
        CandidateJob(id=job_d20, order_id=fx_d20["order_id"], job_type="D20_MODIFICATION_TIMEOUT"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_d20.outcome == "EXECUTED"
    ord_d20 = await _fetch_one(factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": fx_d20["order_id"]})
    assert ord_d20["order_status"] == "ACCEPTED"
    prop_d20 = await _fetch_one(
        factory, "SELECT status FROM public.order_change_proposals WHERE id = :id", {"id": mod_prop_id}
    )
    assert prop_d20["status"] == "EXPIRED"

    # OP04_DISPATCH_INTERCEPT
    fx_op04 = await _seed_order_fixture(
        factory,
        tracker,
        order_status="DISPATCH_INTERCEPT_REQUESTED",
        delivery_status="DISPATCHED_BY_SELLER",
        fulfilment_type="DELIVERY",
    )
    job_op04 = await _insert_scheduled_job(
        factory, order_id=fx_op04["order_id"], job_type="OP04_DISPATCH_INTERCEPT", run_at=BASE_NOW
    )
    out_op04 = await process_timer_job(
        factory,
        CandidateJob(id=job_op04, order_id=fx_op04["order_id"], job_type="OP04_DISPATCH_INTERCEPT"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_op04.outcome == "EXECUTED"
    ord_op04 = await _fetch_one(
        factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": fx_op04["order_id"]}
    )
    assert ord_op04["order_status"] == "OUT_FOR_DELIVERY"


# ---------------------------------------------------------------------------
# 6. Post-lock revalidation (manual transition & already-cancelled no-op)
# ---------------------------------------------------------------------------


async def test_post_lock_revalidation_cancels_stale_and_noops_already_moved_job(worker_db) -> None:
    factory, tracker = worker_db
    fx = await _seed_order_fixture(factory, tracker, order_status="ACCEPTED")
    order_id = fx["order_id"]

    stale_job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP01_SELLER_RESPONSE", run_at=BASE_NOW - timedelta(seconds=10)
    )
    out_stale = await process_timer_job(
        factory,
        CandidateJob(id=stale_job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
        now_fn=lambda: BASE_NOW,
    )
    assert out_stale.outcome == "CANCELLED_STALE"

    job_row = await _fetch_one(factory, "SELECT status, cancelled_at FROM public.scheduled_jobs WHERE id = :id", {"id": stale_job_id})
    assert job_row["status"] == "CANCELLED"
    assert job_row["cancelled_at"] == BASE_NOW

    # Re-running on already CANCELLED job -> NOOP
    out_noop = await process_timer_job(
        factory,
        CandidateJob(id=stale_job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
        now_fn=lambda: BASE_NOW + timedelta(seconds=5),
    )
    assert out_noop.outcome == "NOOP"


# ---------------------------------------------------------------------------
# 7. Retryable failure backoff (10s -> 30s -> 60s -> 120s -> FAILED) & immutable run_at
# ---------------------------------------------------------------------------


class _FakeSQLStateError(Exception):
    def __init__(
        self,
        sqlstate: str,
        message: str = "simulated db error",
        *,
        constraint_name: str | None = None,
        retryable_23505: bool = False,
    ) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate
        self.constraint_name = constraint_name
        self.retryable_23505 = retryable_23505


async def test_retryable_failure_exact_backoff_schedule_and_immutable_run_at(
    worker_db, caplog: pytest.LogCaptureFixture
) -> None:
    factory, tracker = worker_db
    fx = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    order_id = fx["order_id"]
    original_run_at = BASE_NOW - timedelta(minutes=1)
    job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP01_SELLER_RESPONSE", run_at=original_run_at
    )

    async def _raise_deadlock(*_args: Any) -> None:
        raise _FakeSQLStateError("40P01", "deadlock detected during Tx 1")

    expected_delays = [10, 30, 60, 120]
    current_t = BASE_NOW
    for attempt_idx, delay in enumerate(expected_delays, start=1):
        out = await process_timer_job(
            factory,
            CandidateJob(id=job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
            now_fn=lambda _t=current_t: _t,
            handler_overrides={"OP01_SELLER_RESPONSE": _raise_deadlock},
        )
        assert out.outcome == "RETRIED"
        assert out.sqlstate == "40P01"

        row = await _fetch_one(factory, "SELECT * FROM public.scheduled_jobs WHERE id = :id", {"id": job_id})
        assert row["status"] == "PENDING"
        assert row["attempts"] == attempt_idx
        assert row["run_at"] == original_run_at  # strictly immutable!
        assert row["next_retry_at"] == current_t + timedelta(seconds=delay)
        assert "deadlock detected" in (row["last_error"] or "")

        # Advance mocked clock to next_retry_at
        current_t = row["next_retry_at"]

    # Attempt 5 -> terminal FAILED + CRITICAL_TIMER_JOB_FAILED
    with caplog.at_level(logging.CRITICAL, logger="app.worker.timers"):
        out5 = await process_timer_job(
            factory,
            CandidateJob(id=job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
            now_fn=lambda: current_t,
            handler_overrides={"OP01_SELLER_RESPONSE": _raise_deadlock},
        )
    assert out5.outcome == "FAILED"
    assert any("CRITICAL_TIMER_JOB_FAILED" in rec.getMessage() for rec in caplog.records)

    row5 = await _fetch_one(factory, "SELECT * FROM public.scheduled_jobs WHERE id = :id", {"id": job_id})
    assert row5["status"] == "FAILED"
    assert row5["attempts"] == 5
    assert row5["run_at"] == original_run_at

    # Order remains uncorrupted in PLACED
    ord_row = await _fetch_one(factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": order_id})
    assert ord_row["order_status"] == "PLACED"


# ---------------------------------------------------------------------------
# 8. Permanent failures: 23514 check violation & corrupt payload_json
# ---------------------------------------------------------------------------


async def test_permanent_failure_23514_and_corrupt_payload_mark_failed_immediately(
    worker_db, caplog: pytest.LogCaptureFixture
) -> None:
    factory, tracker = worker_db

    # 8a. Real PostgreSQL 23514 (chk_orders_state_matrix violation) inside Tx 1
    fx1 = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    orig_run_at = BASE_NOW - timedelta(seconds=30)
    job1 = await _insert_scheduled_job(
        factory, order_id=fx1["order_id"], job_type="OP01_SELLER_RESPONSE", run_at=orig_run_at
    )

    async def _violate_state_matrix(session: AsyncSession, order: dict[str, Any], *_args: Any) -> None:
        # Invalid combination: PLACED with HANDED_OVER violates chk_orders_state_matrix (23514)
        await session.execute(
            text("UPDATE public.orders SET delivery_status = 'HANDED_OVER' WHERE id = :id"),
            {"id": order["id"]},
        )

    with caplog.at_level(logging.CRITICAL, logger="app.worker.timers"):
        out1 = await process_timer_job(
            factory,
            CandidateJob(id=job1, order_id=fx1["order_id"], job_type="OP01_SELLER_RESPONSE"),
            now_fn=lambda: BASE_NOW,
            handler_overrides={"OP01_SELLER_RESPONSE": _violate_state_matrix},
        )
    assert out1.outcome == "FAILED"
    assert out1.sqlstate == "23514"
    assert any("CRITICAL_TIMER_JOB_FAILED" in rec.getMessage() for rec in caplog.records)

    j1 = await _fetch_one(factory, "SELECT * FROM public.scheduled_jobs WHERE id = :id", {"id": job1})
    assert j1["status"] == "FAILED"
    assert j1["attempts"] == 1
    assert j1["run_at"] == orig_run_at

    # Order rolled back cleanly
    o1 = await _fetch_one(factory, "SELECT delivery_status FROM public.orders WHERE id = :id", {"id": fx1["order_id"]})
    assert o1["delivery_status"] == "NOT_STARTED"

    # 8b. Corrupt payload_json (JSON array instead of object)
    fx2 = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    job2 = await _insert_scheduled_job(
        factory,
        order_id=fx2["order_id"],
        job_type="OP01_SELLER_RESPONSE",
        run_at=orig_run_at,
        payload_json=["not", "an", "object"],
    )
    out2 = await process_timer_job(
        factory,
        CandidateJob(id=job2, order_id=fx2["order_id"], job_type="OP01_SELLER_RESPONSE"),
        now_fn=lambda: BASE_NOW,
    )
    assert out2.outcome == "FAILED"
    j2 = await _fetch_one(factory, "SELECT status, attempts, last_error FROM public.scheduled_jobs WHERE id = :id", {"id": job2})
    assert j2["status"] == "FAILED"
    assert j2["attempts"] == 1
    assert "Corrupt payload_json" in (j2["last_error"] or "")


# ---------------------------------------------------------------------------
# 9. Separate 23505 classification transaction (satisfied / permanent / retryable)
# ---------------------------------------------------------------------------


async def test_23505_classification_tx_satisfied_permanent_and_retryable(
    worker_db, caplog: pytest.LogCaptureFixture
) -> None:
    factory, tracker = worker_db

    # 9a. REAL PostgreSQL 23505 (notifications_idempotency_key_key) with satisfied domain outcome -> EXECUTED
    early_ts = BASE_NOW - timedelta(hours=1)
    fx_sat = await _seed_order_fixture(
        factory,
        tracker,
        order_status="COMPLETED",
        payment_status="COD_COLLECTED",
        delivery_status="HANDED_OVER",
        completed_at=early_ts,
        complaint_open=False,
    )
    job_sat = await _insert_scheduled_job(
        factory, order_id=fx_sat["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE", run_at=BASE_NOW
    )
    dup_key = f"order:{fx_sat['order_id']}:ORDER_REVIEW_UNLOCKED:1:user:{fx_sat['customer_id']}:customer"
    async with factory() as session:
        async with session.begin():
            await session.execute(
                text(
                    """
                    INSERT INTO public.notifications (
                        user_id, target_role, order_id, idempotency_key,
                        title_en, title_ur, body_en, body_ur, deep_link_route
                    )
                    VALUES (
                        :uid, 'customer', :oid, :key,
                        'Review', 'ریویو', 'Body', 'باڈی', '/orders/1'
                    )
                    """
                ),
                {"uid": fx_sat["customer_id"], "oid": fx_sat["order_id"], "key": dup_key},
            )

    async def _raise_real_notif_23505(session: AsyncSession, order: dict[str, Any], *_args: Any) -> None:
        # Raw INSERT without ON CONFLICT forces PostgreSQL itself to raise real 23505
        await session.execute(
            text(
                """
                INSERT INTO public.notifications (
                    user_id, target_role, order_id, idempotency_key,
                    title_en, title_ur, body_en, body_ur, deep_link_route
                )
                VALUES (
                    :uid, 'customer', :oid, :key,
                    'Review', 'ریویو', 'Body', 'باڈی', '/orders/1'
                )
                """
            ),
            {"uid": order["customer_id"], "oid": order["id"], "key": dup_key},
        )

    out_sat = await process_timer_job(
        factory,
        CandidateJob(id=job_sat, order_id=fx_sat["order_id"], job_type="OP06_HANDOVER_AUTOCOMPLETE"),
        now_fn=lambda: BASE_NOW,
        handler_overrides={"OP06_HANDOVER_AUTOCOMPLETE": _raise_real_notif_23505},
    )
    assert out_sat.outcome == "EXECUTED"
    assert out_sat.sqlstate == "23505"
    j_sat = await _fetch_one(
        factory, "SELECT status, executed_at FROM public.scheduled_jobs WHERE id = :id", {"id": job_sat}
    )
    assert j_sat["status"] == "EXECUTED"
    assert j_sat["executed_at"] == BASE_NOW

    # 9b. REAL PostgreSQL 23505 inside Tx 1 (uq_scheduled_jobs_active_order_type, unresolvable -> FAILED)
    # Order is still PREP_CANCEL_REQUESTED, but a PENDING OP03_PREP_CANCEL_ADMIN already exists.
    # Running the real OP03_PREP_CANCEL_SELLER handler causes PostgreSQL itself to raise UniqueViolation (23505).
    fx_perm = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PREP_CANCEL_REQUESTED",
        prep_cancel_requested_at=BASE_NOW - timedelta(minutes=5),
    )
    orig_run_at = BASE_NOW - timedelta(seconds=10)
    job_perm = await _insert_scheduled_job(
        factory, order_id=fx_perm["order_id"], job_type="OP03_PREP_CANCEL_SELLER", run_at=orig_run_at
    )
    await _insert_scheduled_job(
        factory,
        order_id=fx_perm["order_id"],
        job_type="OP03_PREP_CANCEL_ADMIN",
        run_at=BASE_NOW + timedelta(minutes=15),
    )
    with caplog.at_level(logging.CRITICAL, logger="app.worker.timers"):
        out_perm = await process_timer_job(
            factory,
            CandidateJob(id=job_perm, order_id=fx_perm["order_id"], job_type="OP03_PREP_CANCEL_SELLER"),
            now_fn=lambda: BASE_NOW,
        )
    assert out_perm.outcome == "FAILED"
    assert out_perm.sqlstate == "23505"
    assert any("CRITICAL_TIMER_JOB_FAILED" in rec.getMessage() for rec in caplog.records)
    j_perm = await _fetch_one(
        factory, "SELECT status, attempts, run_at FROM public.scheduled_jobs WHERE id = :id", {"id": job_perm}
    )
    assert j_perm["status"] == "FAILED"
    assert j_perm["attempts"] == 1
    assert j_perm["run_at"] == orig_run_at
    # Tx 1 rolled back so order remains PREP_CANCEL_REQUESTED
    o_perm = await _fetch_one(factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": fx_perm["order_id"]})
    assert o_perm["order_status"] == "PREP_CANCEL_REQUESTED"

    # 9c. Retryable 23505 -> classification tx rolls back and delegates to Tx 2
    fx_ret = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    job_ret = await _insert_scheduled_job(
        factory, order_id=fx_ret["order_id"], job_type="OP01_SELLER_RESPONSE", run_at=orig_run_at
    )

    async def _raise_retryable_23505(*_args: Any) -> None:
        raise _FakeSQLStateError("23505", "transient unique race", retryable_23505=True)

    out_ret = await process_timer_job(
        factory,
        CandidateJob(id=job_ret, order_id=fx_ret["order_id"], job_type="OP01_SELLER_RESPONSE"),
        now_fn=lambda: BASE_NOW,
        handler_overrides={"OP01_SELLER_RESPONSE": _raise_retryable_23505},
    )
    assert out_ret.outcome == "RETRIED"
    j_ret = await _fetch_one(
        factory, "SELECT status, attempts, run_at, next_retry_at FROM public.scheduled_jobs WHERE id = :id", {"id": job_ret}
    )
    assert j_ret["status"] == "PENDING"
    assert j_ret["attempts"] == 1
    assert j_ret["run_at"] == orig_run_at
    assert j_ret["next_retry_at"] == BASE_NOW + timedelta(seconds=10)


# ---------------------------------------------------------------------------
# 10. Single-worker lockfile guard & run_worker zero-sleep loop
# ---------------------------------------------------------------------------


def test_single_worker_lockfile_exclusivity_and_release(tmp_path: Path) -> None:
    lock_path = tmp_path / f"sabziwala_{uuid.uuid4().hex}.lock"

    # Default path helper sanity check
    default_path = default_lockfile_path()
    assert default_path.name == "sabziwala_worker.lock"

    lock1 = acquire_worker_lock(lock_path)
    try:
        with pytest.raises(WorkerLockError):
            acquire_worker_lock(lock_path)
    finally:
        lock1.release()

    # Re-acquiring succeeds after release
    with acquire_worker_lock(lock_path) as lock2:
        assert lock2.path == lock_path


async def test_run_worker_executes_cycle_and_releases_lock_zero_sleep(worker_db, tmp_path: Path) -> None:
    """Isolated on WORKER_LOOP_NOW (2020-01-01) so unscoped discovery never steals parallel -n 4 jobs."""
    factory, tracker = worker_db
    fx = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    job_id = await _insert_scheduled_job(
        factory,
        order_id=fx["order_id"],
        job_type="OP01_SELLER_RESPONSE",
        run_at=WORKER_LOOP_NOW - timedelta(seconds=1),
    )

    lock_path = tmp_path / f"worker_{uuid.uuid4().hex}.lock"
    shutdown_event = asyncio.Event()

    cycles = await run_worker(
        session_factory=factory,
        lockfile_path=lock_path,
        poll_seconds=0,
        batch_size=50,
        enable_outbox=False,
        enable_monitors=False,
        enable_reconciliation=False,
        now_fn=lambda: WORKER_LOOP_NOW,
        shutdown_event=shutdown_event,
        max_cycles=1,
    )
    assert cycles == 1

    # Job was executed
    job = await _fetch_one(factory, "SELECT status FROM public.scheduled_jobs WHERE id = :id", {"id": job_id})
    assert job["status"] == "EXECUTED"

    # Lockfile was released on exit
    with acquire_worker_lock(lock_path):
        pass


# ---------------------------------------------------------------------------
# 11. Abrupt Crash Recovery (Tx 1 rollback -> rediscovery -> clean execution)
# ---------------------------------------------------------------------------


class _SimulatedWorkerCrash(BaseException):
    """Simulates SIGKILL/OOM mid-Tx 1, bypassing `except Exception:` and `Tx 2`."""


async def test_abrupt_crash_rolls_back_tx1_leaves_job_pending_and_recovers_on_next_poll(worker_db) -> None:
    factory, tracker = worker_db
    fx = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    order_id = fx["order_id"]
    job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP01_SELLER_RESPONSE", run_at=BASE_NOW - timedelta(seconds=5)
    )

    async def _crash_mid_tx1(session: AsyncSession, order: dict[str, Any], *_args: Any) -> None:
        # Perform an uncommitted order mutation inside Tx 1, then crash abruptly
        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'EXPIRED_NO_RESPONSE',
                    payment_status = 'NOT_APPLICABLE_CANCELLED',
                    delivery_status = 'NOT_FULFILLED_CANCELLED',
                    updated_at = :ts
                WHERE id = :id
                """
            ),
            {"id": order["id"], "ts": BASE_NOW},
        )
        raise _SimulatedWorkerCrash("simulated abrupt worker death")

    with pytest.raises(_SimulatedWorkerCrash):
        await process_timer_job(
            factory,
            CandidateJob(id=job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
            now_fn=lambda: BASE_NOW,
            handler_overrides={"OP01_SELLER_RESPONSE": _crash_mid_tx1},
        )

    # Fresh session proves Tx 1 rolled back completely and Tx 2 did not run
    ord_after_crash = await _fetch_one(
        factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": order_id}
    )
    assert ord_after_crash["order_status"] == "PLACED"

    job_after_crash = await _fetch_one(
        factory,
        "SELECT status, attempts, last_error, next_retry_at FROM public.scheduled_jobs WHERE id = :id",
        {"id": job_id},
    )
    assert job_after_crash["status"] == "PENDING"
    assert job_after_crash["attempts"] == 0
    assert job_after_crash["last_error"] is None
    assert job_after_crash["next_retry_at"] <= BASE_NOW

    # Next poll rediscovers the job and executes it cleanly
    due = await discover_due_jobs(factory, now_utc=BASE_NOW)
    assert any(c.id == job_id for c in due)

    recovered = await process_timer_job(
        factory,
        CandidateJob(id=job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
        now_fn=lambda: BASE_NOW,
    )
    assert recovered.outcome == "EXECUTED"

    ord_recovered = await _fetch_one(
        factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": order_id}
    )
    assert ord_recovered["order_status"] == "EXPIRED_NO_RESPONSE"
    job_recovered = await _fetch_one(
        factory, "SELECT status FROM public.scheduled_jobs WHERE id = :id", {"id": job_id}
    )
    assert job_recovered["status"] == "EXECUTED"


# ---------------------------------------------------------------------------
# 12. Real-DB Concurrent Races (OP01 vs accept_order, Tx 2 vs manual cancel)
# ---------------------------------------------------------------------------


async def test_concurrent_race_op01_worker_vs_accept_order(worker_db) -> None:
    factory, tracker = worker_db
    fx = await _seed_order_fixture(
        factory,
        tracker,
        order_status="PLACED",
        with_reserved_stock=False,
        initial_stock_qty=Decimal("10.000"),
        order_qty=Decimal("2.000"),
    )
    order_id = fx["order_id"]
    job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP01_SELLER_RESPONSE", run_at=BASE_NOW - timedelta(seconds=1)
    )

    seller_caller = CurrentUser(
        id=fx["seller_user_id"],
        email=f"{fx['seller_user_id']}@m7.local",
        roles=frozenset({"customer", "seller"}),
        seller_id=fx["seller_id"],
        seller_status="VERIFIED_ACTIVE",
    )

    async def _run_accept() -> Any:
        async with factory() as session:
            async with session.begin():
                return await accept_order(
                    session,
                    order_id=order_id,
                    current_user=seller_caller,
                    eta_minutes=30,
                    now_utc=BASE_NOW,
                )

    async def _run_worker_job() -> Any:
        return await process_timer_job(
            factory,
            CandidateJob(id=job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
            now_fn=lambda: BASE_NOW,
        )

    accept_res, worker_res = await asyncio.gather(
        _run_accept(),
        _run_worker_job(),
        return_exceptions=True,
    )

    # Zero deadlocks or unexpected exceptions from worker
    assert not isinstance(worker_res, BaseException), f"Worker raised unexpectedly: {worker_res!r}"

    order = await _fetch_one(factory, "SELECT order_status FROM public.orders WHERE id = :id", {"id": order_id})
    job = await _fetch_one(factory, "SELECT status FROM public.scheduled_jobs WHERE id = :id", {"id": job_id})
    listing = await _fetch_one(
        factory, "SELECT stock_qty FROM public.seller_listings WHERE id = :id", {"id": fx["listing_id"]}
    )
    movements = await _fetch_all(
        factory, "SELECT movement_type, quantity_delta FROM public.stock_movements WHERE order_id = :id", {"id": order_id}
    )

    if order["order_status"] == "ACCEPTED":
        # accept_order won
        assert not isinstance(accept_res, BaseException)
        assert job["status"] == "CANCELLED"
        assert worker_res.outcome in {"NOOP", "CANCELLED_STALE"}
        assert Decimal(listing["stock_qty"]) == Decimal("8.000")
        assert len(movements) == 1
        assert movements[0]["movement_type"] == "RESERVE"
    else:
        # worker OP01 won
        assert order["order_status"] == "EXPIRED_NO_RESPONSE"
        assert job["status"] == "EXECUTED"
        assert worker_res.outcome == "EXECUTED"
        assert isinstance(accept_res, AppError)
        assert accept_res.status_code == 409
        assert Decimal(listing["stock_qty"]) == Decimal("10.000")
        assert len(movements) == 0


async def test_concurrent_race_tx2_preserves_manual_cancellation(
    worker_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, tracker = worker_db
    fx = await _seed_order_fixture(factory, tracker, order_status="PLACED")
    order_id = fx["order_id"]
    job_id = await _insert_scheduled_job(
        factory, order_id=order_id, job_type="OP01_SELLER_RESPONSE", run_at=BASE_NOW - timedelta(seconds=1)
    )

    real_record_failure_tx2 = timers_mod._record_failure_tx2

    async def _cancel_then_run_tx2(*args: Any, **kwargs: Any) -> Any:
        # Between Tx 1 rollback and Tx 2 lock acquisition, a second real connection commits CANCELLED
        async with factory() as other_session:
            async with other_session.begin():
                await other_session.execute(
                    text(
                        """
                        UPDATE public.scheduled_jobs
                        SET status = 'CANCELLED',
                            cancelled_at = :ts
                        WHERE id = :job_id
                        """
                    ),
                    {"job_id": job_id, "ts": BASE_NOW},
                )
        return await real_record_failure_tx2(*args, **kwargs)

    monkeypatch.setattr(timers_mod, "_record_failure_tx2", _cancel_then_run_tx2)

    async def _raise_retryable_40p01(*_args: Any) -> None:
        raise _FakeSQLStateError("40P01", "simulated deadlock before Tx 2")

    outcome = await process_timer_job(
        factory,
        CandidateJob(id=job_id, order_id=order_id, job_type="OP01_SELLER_RESPONSE"),
        now_fn=lambda: BASE_NOW,
        handler_overrides={"OP01_SELLER_RESPONSE": _raise_retryable_40p01},
    )
    assert outcome.outcome == "NOOP"

    job = await _fetch_one(
        factory,
        "SELECT status, attempts, last_error, cancelled_at FROM public.scheduled_jobs WHERE id = :id",
        {"id": job_id},
    )
    assert job["status"] == "CANCELLED"
    assert job["attempts"] == 0
    assert job["last_error"] is None
    assert job["cancelled_at"] == BASE_NOW
