"""60-second periodic flag monitors (`order_monitor_states`) implementing `06` §11.2.

Runs inside a single short `READ COMMITTED` transaction guarded by a transaction-scoped
PostgreSQL advisory lock (`pg_try_advisory_xact_lock(hashtext('sabziwala_60s_sweep'))`),
safe with Supavisor `:6543` transaction pooling.

All 5 monitors:
  - Enforce `oms.escalation_paused_at IS NULL`.
  - Acquire `FOR SHARE OF o SKIP LOCKED` on candidate `orders` ordered by `o.id ASC`
    before upserting `order_monitor_states` and emitting idempotent bilingual notifications.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.order_events import NotificationSpec, emit_bilingual_notification

logger = logging.getLogger(__name__)

MONITOR_ADVISORY_LOCK_KEY = "sabziwala_60s_sweep"
_PICKUP_NOSHOW_HOURS = 2

_ALLOWED_MONITOR_STAMP_COLUMNS: frozenset[str] = frozenset(
    {
        "accepted_warned_at",
        "preparing_warned_at",
        "dispatched_warned_at",
        "pickup_noshow_prompted_at",
        "pickup_admin_flagged_at",
        "discrepancy_overdue_flagged_at",
    }
)


@dataclass(frozen=True, slots=True)
class MonitorSweepResult:
    """Summary counters returned by one 60-second monitor sweep cycle."""

    acquired_lock: bool
    accepted_warned: int = 0
    preparing_warned: int = 0
    dispatched_warned: int = 0
    pickup_noshow_prompted: int = 0
    pickup_admin_flagged: int = 0
    discrepancy_overdue_flagged: int = 0


def _utc_now(now_fn: Callable[[], datetime] | None = None) -> datetime:
    dt = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_dt_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def _upsert_monitor_stamp(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    column_name: str,
    ts: datetime,
) -> None:
    """Idempotently upsert one whitelisted timestamp column on `order_monitor_states`."""
    if column_name not in _ALLOWED_MONITOR_STAMP_COLUMNS:
        raise ValueError(f"Unsupported monitor stamp column: {column_name}")

    await session.execute(
        text(
            f"""
            INSERT INTO public.order_monitor_states (order_id, {column_name}, updated_at)
            VALUES (:order_id, :ts, :ts)
            ON CONFLICT (order_id) DO UPDATE
            SET {column_name} = COALESCE(public.order_monitor_states.{column_name}, EXCLUDED.{column_name}),
                updated_at = EXCLUDED.updated_at
            """
        ),
        {"order_id": order_id, "ts": ts},
    )


async def _fetch_active_admin_recipients(
    session: AsyncSession,
    *,
    admin_user_ids: Sequence[uuid.UUID] | None = None,
) -> list[tuple[uuid.UUID, str]]:
    """Return active non-banned/non-deleted/non-anonymized operational_admin & super_admin users."""
    if admin_user_ids is not None and len(admin_user_ids) == 0:
        return []

    params: dict[str, object] = {}
    extra_clause = ""
    if admin_user_ids is not None:
        extra_clause = "AND ur.user_id = ANY(CAST(:admin_user_ids AS uuid[]))"
        params["admin_user_ids"] = list(admin_user_ids)

    rows = (
        await session.execute(
            text(
                f"""
                SELECT ur.user_id, ur.role
                FROM public.user_roles ur
                JOIN public.user_profiles up ON up.id = ur.user_id
                WHERE ur.role IN ('operational_admin', 'super_admin')
                  AND ur.revoked_at IS NULL
                  AND up.is_banned = FALSE
                  AND up.deleted_at IS NULL
                  AND up.anonymized_at IS NULL
                  {extra_clause}
                ORDER BY ur.user_id ASC, ur.role ASC
                """
            ),
            params,
        )
    ).mappings().all()
    return [(row["user_id"], row["role"]) for row in rows]


async def _sweep_stuck_accepted(
    session: AsyncSession,
    ts: datetime,
    *,
    order_ids: Sequence[uuid.UUID] | None = None,
) -> int:
    """Monitor 1: `ACCEPTED` past `COALESCE(scheduled_slot_start, accepted_at) + 30m`."""
    if order_ids is not None and len(order_ids) == 0:
        return 0

    params: dict[str, object] = {"now_utc": ts}
    extra_clause = ""
    if order_ids is not None:
        extra_clause = "AND o.id = ANY(CAST(:order_ids AS uuid[]))"
        params["order_ids"] = list(order_ids)

    rows = (
        await session.execute(
            text(
                f"""
                SELECT o.id AS order_id,
                       o.order_number,
                       sp.user_id AS seller_user_id
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                LEFT JOIN public.order_monitor_states oms ON oms.order_id = o.id
                WHERE o.order_status = 'ACCEPTED'
                  AND COALESCE(o.scheduled_slot_start, o.accepted_at) IS NOT NULL
                  AND COALESCE(o.scheduled_slot_start, o.accepted_at) + INTERVAL '30 minutes' <= :now_utc
                  AND oms.escalation_paused_at IS NULL
                  AND oms.accepted_warned_at IS NULL
                  {extra_clause}
                ORDER BY o.id ASC
                FOR SHARE OF o SKIP LOCKED
                """
            ),
            params,
        )
    ).mappings().all()

    for row in rows:
        order_id: uuid.UUID = row["order_id"]
        order_number: str = row["order_number"]
        await _upsert_monitor_stamp(
            session, order_id=order_id, column_name="accepted_warned_at", ts=ts
        )
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=NotificationSpec(
                user_id=row["seller_user_id"],
                target_role="seller",
                event_type="MONITOR_STUCK_ACCEPTED",
                event_seq=1,
                title_en="Reminder: Start Preparing Order",
                title_ur="یاددہانی: آرڈر تیار کرنا شروع کریں",
                body_en=f"Order {order_number} has been accepted for over 30 minutes. Please begin preparation.",
                body_ur=f"آرڈر {order_number} کو قبول کیے 30 منٹ سے زیادہ ہو چکے ہیں۔ براہِ کرم تیاری شروع کریں۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            now_utc=ts,
        )

    return len(rows)


async def _sweep_stuck_preparing(
    session: AsyncSession,
    ts: datetime,
    *,
    order_ids: Sequence[uuid.UUID] | None = None,
) -> int:
    """Monitor 2: `PREPARING` past `preparing_started_at + 60m + preparing_paused_seconds`."""
    if order_ids is not None and len(order_ids) == 0:
        return 0

    params: dict[str, object] = {"now_utc": ts}
    extra_clause = ""
    if order_ids is not None:
        extra_clause = "AND o.id = ANY(CAST(:order_ids AS uuid[]))"
        params["order_ids"] = list(order_ids)

    rows = (
        await session.execute(
            text(
                f"""
                SELECT o.id AS order_id,
                       o.order_number,
                       sp.user_id AS seller_user_id
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                LEFT JOIN public.order_monitor_states oms ON oms.order_id = o.id
                WHERE o.order_status = 'PREPARING'
                  AND o.preparing_started_at IS NOT NULL
                  AND o.preparing_started_at
                      + INTERVAL '60 minutes'
                      + (COALESCE(oms.preparing_paused_seconds, 0) * INTERVAL '1 second') <= :now_utc
                  AND oms.escalation_paused_at IS NULL
                  AND oms.preparing_warned_at IS NULL
                  {extra_clause}
                ORDER BY o.id ASC
                FOR SHARE OF o SKIP LOCKED
                """
            ),
            params,
        )
    ).mappings().all()

    for row in rows:
        order_id: uuid.UUID = row["order_id"]
        order_number: str = row["order_number"]
        await _upsert_monitor_stamp(
            session, order_id=order_id, column_name="preparing_warned_at", ts=ts
        )
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=NotificationSpec(
                user_id=row["seller_user_id"],
                target_role="seller",
                event_type="MONITOR_STUCK_PREPARING",
                event_seq=1,
                title_en="Reminder: Order Preparation Overdue",
                title_ur="یاددہانی: آرڈر کی تیاری میں تاخیر",
                body_en=f"Order {order_number} has been in preparation for over 60 minutes. Please dispatch or mark ready.",
                body_ur=f"آرڈر {order_number} 60 منٹ سے زیادہ وقت سے تیاری کے مرحلے میں ہے۔ براہِ کرم روانہ کریں یا تیار قرار دیں۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            now_utc=ts,
        )

    return len(rows)


async def _sweep_stuck_dispatched(
    session: AsyncSession,
    ts: datetime,
    *,
    order_ids: Sequence[uuid.UUID] | None = None,
) -> int:
    """Monitor 3: `OUT_FOR_DELIVERY` past `dispatched_at + 3h`."""
    if order_ids is not None and len(order_ids) == 0:
        return 0

    params: dict[str, object] = {"now_utc": ts}
    extra_clause = ""
    if order_ids is not None:
        extra_clause = "AND o.id = ANY(CAST(:order_ids AS uuid[]))"
        params["order_ids"] = list(order_ids)

    rows = (
        await session.execute(
            text(
                f"""
                SELECT o.id AS order_id,
                       o.order_number,
                       sp.user_id AS seller_user_id
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                LEFT JOIN public.order_monitor_states oms ON oms.order_id = o.id
                WHERE o.order_status = 'OUT_FOR_DELIVERY'
                  AND o.dispatched_at IS NOT NULL
                  AND o.dispatched_at + INTERVAL '3 hours' <= :now_utc
                  AND oms.escalation_paused_at IS NULL
                  AND oms.dispatched_warned_at IS NULL
                  {extra_clause}
                ORDER BY o.id ASC
                FOR SHARE OF o SKIP LOCKED
                """
            ),
            params,
        )
    ).mappings().all()

    for row in rows:
        order_id: uuid.UUID = row["order_id"]
        order_number: str = row["order_number"]
        await _upsert_monitor_stamp(
            session, order_id=order_id, column_name="dispatched_warned_at", ts=ts
        )
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=NotificationSpec(
                user_id=row["seller_user_id"],
                target_role="seller",
                event_type="MONITOR_STUCK_DISPATCHED",
                event_seq=1,
                title_en="Reminder: Update Delivery Handover",
                title_ur="یاددہانی: ڈیلیوری حوالگی اپ ڈیٹ کریں",
                body_en=f"Order {order_number} has been out for delivery for over 3 hours. Please log handover or failed handover.",
                body_ur=f"آرڈر {order_number} 3 گھنٹے سے زیادہ وقت سے ڈیلیوری کے لیے روانہ ہے۔ براہِ کرم حوالگی یا ناکام حوالگی درج کریں۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            now_utc=ts,
        )

    return len(rows)


async def _sweep_pickup_noshow(
    session: AsyncSession,
    ts: datetime,
    admin_recipients_cache: list[tuple[uuid.UUID, str]] | None,
    *,
    order_ids: Sequence[uuid.UUID] | None = None,
    admin_user_ids: Sequence[uuid.UUID] | None = None,
) -> tuple[int, int, list[tuple[uuid.UUID, str]] | None]:
    """Monitor 4: `READY_FOR_PICKUP` no-show prompt (2h+paused or shop close) and +60m admin flag."""
    if order_ids is not None and len(order_ids) == 0:
        return 0, 0, admin_recipients_cache

    extra_clause = ""
    prompt_params: dict[str, object] = {}
    if order_ids is not None:
        extra_clause = "AND o.id = ANY(CAST(:order_ids AS uuid[]))"
        prompt_params["order_ids"] = list(order_ids)

    # Phase 4a: Prompt seller when MIN(ready_for_pickup_at + 2h + pickup_paused_seconds, shop_close_utc) reached
    prompt_candidates = (
        await session.execute(
            text(
                f"""
                SELECT o.id AS order_id,
                       o.order_number,
                       o.seller_id,
                       o.ready_for_pickup_at,
                       sp.user_id AS seller_user_id,
                       COALESCE(c.timezone, 'Asia/Karachi') AS city_tz,
                       COALESCE(oms.pickup_paused_seconds, 0) AS pickup_paused_seconds
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                JOIN public.cities c ON c.id = o.city_id
                LEFT JOIN public.order_monitor_states oms ON oms.order_id = o.id
                WHERE o.order_status = 'READY_FOR_PICKUP'
                  AND o.fulfilment_type = 'PICKUP'
                  AND o.ready_for_pickup_at IS NOT NULL
                  AND oms.escalation_paused_at IS NULL
                  AND oms.pickup_noshow_prompted_at IS NULL
                  {extra_clause}
                ORDER BY o.id ASC
                FOR SHARE OF o SKIP LOCKED
                """
            ),
            prompt_params,
        )
    ).mappings().all()

    prompted_count = 0
    for row in prompt_candidates:
        ready_utc = _normalize_dt_utc(row["ready_for_pickup_at"])
        try:
            tz = ZoneInfo(row["city_tz"] or "Asia/Karachi")
        except Exception:
            tz = ZoneInfo("Asia/Karachi")
        ready_local = ready_utc.astimezone(tz)
        paused_seconds = int(row["pickup_paused_seconds"] or 0)
        two_hour_deadline = ready_utc + timedelta(
            hours=_PICKUP_NOSHOW_HOURS, seconds=paused_seconds
        )

        max_close_time = (
            await session.execute(
                text(
                    """
                    SELECT MAX(close_time)
                    FROM public.seller_opening_hours
                    WHERE seller_id = :seller_id
                      AND day_of_week = :dow
                    """
                ),
                {
                    "seller_id": row["seller_id"],
                    "dow": ready_local.weekday(),
                },
            )
        ).scalar_one_or_none()

        if max_close_time is not None and max_close_time > ready_local.time():
            shop_close_local = datetime.combine(
                ready_local.date(), max_close_time, tzinfo=tz
            )
            shop_close_utc = shop_close_local.astimezone(timezone.utc)
            required_deadline = min(two_hour_deadline, shop_close_utc)
        else:
            required_deadline = two_hour_deadline

        if ts >= required_deadline:
            order_id: uuid.UUID = row["order_id"]
            order_number: str = row["order_number"]
            await _upsert_monitor_stamp(
                session,
                order_id=order_id,
                column_name="pickup_noshow_prompted_at",
                ts=ts,
            )
            await emit_bilingual_notification(
                session,
                order_id=order_id,
                spec=NotificationSpec(
                    user_id=row["seller_user_id"],
                    target_role="seller",
                    event_type="MONITOR_PICKUP_NOSHOW_PROMPT",
                    event_seq=1,
                    title_en="Pickup Window Elapsed — Action Required",
                    title_ur="پک اپ کا وقت گزر گیا — کارروائی درکار ہے",
                    body_en=(
                        f"Order {order_number} has passed the pickup wait window. "
                        "If the customer has not arrived, please log FAILED_HANDOVER (CUS_PICKUP_NO_SHOW)."
                    ),
                    body_ur=(
                        f"آرڈر {order_number} کا پک اپ انتظار کا وقت گزر چکا ہے۔ "
                        "اگر کسٹمر نہیں آیا تو براہِ کرم ناکام حوالگی (FAILED_HANDOVER) درج کریں۔"
                    ),
                    deep_link_route=f"/seller/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
                now_utc=ts,
            )
            prompted_count += 1

    # Phase 4b: +60m after pickup_noshow_prompted_at -> flag active admins
    flag_params: dict[str, object] = {"now_utc": ts}
    if order_ids is not None:
        flag_params["order_ids"] = list(order_ids)

    admin_flag_candidates = (
        await session.execute(
            text(
                f"""
                SELECT o.id AS order_id,
                       o.order_number
                FROM public.orders o
                JOIN public.order_monitor_states oms ON oms.order_id = o.id
                WHERE o.order_status = 'READY_FOR_PICKUP'
                  AND o.fulfilment_type = 'PICKUP'
                  AND oms.escalation_paused_at IS NULL
                  AND oms.pickup_noshow_prompted_at IS NOT NULL
                  AND oms.pickup_admin_flagged_at IS NULL
                  AND oms.pickup_noshow_prompted_at + INTERVAL '60 minutes' <= :now_utc
                  {extra_clause}
                ORDER BY o.id ASC
                FOR SHARE OF o SKIP LOCKED
                """
            ),
            flag_params,
        )
    ).mappings().all()

    flagged_count = 0
    if admin_flag_candidates:
        if admin_recipients_cache is None:
            admin_recipients_cache = await _fetch_active_admin_recipients(
                session, admin_user_ids=admin_user_ids
            )
        for row in admin_flag_candidates:
            order_id = row["order_id"]
            order_number = row["order_number"]
            await _upsert_monitor_stamp(
                session,
                order_id=order_id,
                column_name="pickup_admin_flagged_at",
                ts=ts,
            )
            for admin_uid, admin_role in admin_recipients_cache:
                await emit_bilingual_notification(
                    session,
                    order_id=order_id,
                    spec=NotificationSpec(
                        user_id=admin_uid,
                        target_role=admin_role,
                        event_type="MONITOR_PICKUP_NOSHOW_ADMIN_FLAG",
                        event_seq=1,
                        title_en="Pickup No-Show Unresolved (+60m)",
                        title_ur="پک اپ نو-شو حل نہیں ہوا (+60 منٹ)",
                        body_en=(
                            f"Pickup order {order_number} remains READY_FOR_PICKUP 60 minutes "
                            "after the seller no-show prompt."
                        ),
                        body_ur=(
                            f"پک اپ آرڈر {order_number} دکاندار کو اطلاع کے 60 منٹ بعد بھی "
                            "READY_FOR_PICKUP حالت میں ہے۔"
                        ),
                        deep_link_route=f"/admin/orders/{order_id}",
                        extra_payload={"order_number": order_number},
                    ),
                    now_utc=ts,
                )
            flagged_count += 1

    return prompted_count, flagged_count, admin_recipients_cache


async def _sweep_overdue_cod_discrepancies(
    session: AsyncSession,
    ts: datetime,
    admin_recipients_cache: list[tuple[uuid.UUID, str]] | None,
    *,
    order_ids: Sequence[uuid.UUID] | None = None,
    admin_user_ids: Sequence[uuid.UUID] | None = None,
) -> tuple[int, list[tuple[uuid.UUID, str]] | None]:
    """Monitor 5: `cod_discrepancies.status = 'DISCREPANCY_REPORTED'` past `created_at + 24h`."""
    if order_ids is not None and len(order_ids) == 0:
        return 0, admin_recipients_cache

    params: dict[str, object] = {"now_utc": ts}
    extra_clause = ""
    if order_ids is not None:
        extra_clause = "AND o.id = ANY(CAST(:order_ids AS uuid[]))"
        params["order_ids"] = list(order_ids)

    rows = (
        await session.execute(
            text(
                f"""
                SELECT cd.id AS discrepancy_id,
                       o.id AS order_id,
                       o.order_number
                FROM public.cod_discrepancies cd
                JOIN public.orders o ON o.id = cd.order_id
                LEFT JOIN public.order_monitor_states oms ON oms.order_id = o.id
                WHERE cd.status = 'DISCREPANCY_REPORTED'
                  AND cd.created_at + INTERVAL '24 hours' <= :now_utc
                  AND oms.escalation_paused_at IS NULL
                  AND oms.discrepancy_overdue_flagged_at IS NULL
                  {extra_clause}
                ORDER BY o.id ASC
                FOR SHARE OF o SKIP LOCKED
                """
            ),
            params,
        )
    ).mappings().all()

    if not rows:
        return 0, admin_recipients_cache

    if admin_recipients_cache is None:
        admin_recipients_cache = await _fetch_active_admin_recipients(
            session, admin_user_ids=admin_user_ids
        )

    for row in rows:
        order_id: uuid.UUID = row["order_id"]
        discrepancy_id: uuid.UUID = row["discrepancy_id"]
        order_number: str = row["order_number"]
        await _upsert_monitor_stamp(
            session,
            order_id=order_id,
            column_name="discrepancy_overdue_flagged_at",
            ts=ts,
        )
        for admin_uid, admin_role in admin_recipients_cache:
            await emit_bilingual_notification(
                session,
                order_id=order_id,
                spec=NotificationSpec(
                    user_id=admin_uid,
                    target_role=admin_role,
                    event_type="MONITOR_COD_DISCREPANCY_OVERDUE",
                    event_seq=1,
                    title_en="Overdue COD Discrepancy (>24h)",
                    title_ur="کیش آن ڈیلیوری فرق کی تاخیر (>24 گھنٹے)",
                    body_en=(
                        f"COD discrepancy for order {order_number} has remained in "
                        "DISCREPANCY_REPORTED status for over 24 hours."
                    ),
                    body_ur=(
                        f"آرڈر {order_number} کا کیش آن ڈیلیوری فرق 24 گھنٹے سے زیادہ وقت سے "
                        "زیرِ التواء ہے۔"
                    ),
                    deep_link_route=f"/admin/cod-discrepancies/{discrepancy_id}",
                    extra_payload={
                        "order_number": order_number,
                        "discrepancy_id": str(discrepancy_id),
                    },
                ),
                now_utc=ts,
            )

    return len(rows), admin_recipients_cache


async def run_monitor_sweep_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    now_fn: Callable[[], datetime] | None = None,
    lock_key: str = MONITOR_ADVISORY_LOCK_KEY,
    order_ids: Sequence[uuid.UUID] | None = None,
    admin_user_ids: Sequence[uuid.UUID] | None = None,
) -> MonitorSweepResult:
    """Execute all 5 flag monitors in one short advisory-locked `READ COMMITTED` transaction."""
    ts = _utc_now(now_fn)

    async with session_factory() as session:
        async with session.begin():
            acquired = bool(
                (
                    await session.execute(
                        text(
                            "SELECT pg_catalog.pg_try_advisory_xact_lock("
                            "pg_catalog.hashtext(:lock_key))"
                        ),
                        {"lock_key": lock_key},
                    )
                ).scalar_one()
            )
            if not acquired:
                logger.info("60s monitor sweep skipped: advisory lock held by another transaction.")
                return MonitorSweepResult(acquired_lock=False)

            admin_cache: list[tuple[uuid.UUID, str]] | None = None

            accepted_warned = await _sweep_stuck_accepted(session, ts, order_ids=order_ids)
            preparing_warned = await _sweep_stuck_preparing(session, ts, order_ids=order_ids)
            dispatched_warned = await _sweep_stuck_dispatched(session, ts, order_ids=order_ids)
            pickup_prompted, pickup_flagged, admin_cache = await _sweep_pickup_noshow(
                session,
                ts,
                admin_cache,
                order_ids=order_ids,
                admin_user_ids=admin_user_ids,
            )
            discrepancy_flagged, admin_cache = await _sweep_overdue_cod_discrepancies(
                session,
                ts,
                admin_cache,
                order_ids=order_ids,
                admin_user_ids=admin_user_ids,
            )

    return MonitorSweepResult(
        acquired_lock=True,
        accepted_warned=accepted_warned,
        preparing_warned=preparing_warned,
        dispatched_warned=dispatched_warned,
        pickup_noshow_prompted=pickup_prompted,
        pickup_admin_flagged=pickup_flagged,
        discrepancy_overdue_flagged=discrepancy_flagged,
    )
