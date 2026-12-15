"""Scheduled timer worker (`scheduled_jobs`) implementing `docs/06_API_SPECIFICATIONS.md` §11.1.

Enforces `ADR-TIMER-LOCK-01` Option A strictly across all paths:
  - `Tx 0` (Unlocked Candidate Discovery): plain SELECT with ZERO row locks.
  - `Tx 1` (Canonical Execution, READ COMMITTED):
      Rank 3 `orders FOR UPDATE OF o`
      -> Rank 4 `scheduled_jobs ORDER BY id ASC FOR UPDATE`
      -> Post-lock revalidation
      -> Handler (Rank 5 `seller_listings ORDER BY id ASC FOR UPDATE` -> Rank 6 `stock_movements`)
      -> `order_status_history` + bilingual `notifications` + `notification_outbox`
      -> `scheduled_jobs.status = 'EXECUTED'` -> Commit.
  - Ordinary failures (Non-`23505`): Rollback `Tx 1` -> Single-table `Tx 2` (`scheduled_jobs FOR UPDATE` ONLY).
  - `23505` (`unique_violation`): Rollback `Tx 1` -> Separate canonical classification tx
    (`orders FOR UPDATE` -> `scheduled_jobs FOR UPDATE`) -> resolve cleanly, mark permanent `FAILED`,
    or rollback and delegate to single-table `Tx 2`.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DisconnectionError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.order_events import (
    NotificationSpec,
    ScheduledJobSpec,
    emit_bilingual_notification,
    emit_order_event,
)
from app.services.orders.stock import restore_order_stock

logger = logging.getLogger(__name__)

# Retry delays after attempts 1, 2, 3, 4 (5 total attempts: 1 initial + 4 retries)
RETRY_BACKOFF_SECONDS: tuple[int, ...] = (10, 30, 60, 120)
LAST_ERROR_MAX_LEN = 500
_PREP_CANCEL_ADMIN_MINUTES = 20

VALID_JOB_TYPES: frozenset[str] = frozenset(
    {
        "OP01_SELLER_RESPONSE",
        "OP05_UNAVAILABLE_TIMEOUT",
        "OP03_PREP_CANCEL_SELLER",
        "OP03_PREP_CANCEL_ADMIN",
        "OP06_HANDOVER_AUTOCOMPLETE",
        "OP07_MISSED_SLOT_CHECK",
        "D20_MODIFICATION_TIMEOUT",
        "OP04_DISPATCH_INTERCEPT",
    }
)

RETRYABLE_SQLSTATES: frozenset[str] = frozenset(
    {
        "40001",  # serialization_failure
        "40P01",  # deadlock_detected
        "55P03",  # lock_not_available
        "57014",  # query_canceled / statement_timeout
        "53300",  # too_many_connections
        "57P01",  # admin_shutdown
        "57P02",  # crash_shutdown
        "57P03",  # cannot_connect_now
    }
)

PERMANENT_SQLSTATES: frozenset[str] = frozenset(
    {
        "23514",  # check_violation
        "23502",  # not_null_violation
        "23503",  # foreign_key_violation
        "P0001",  # raise_exception (domain triggers)
    }
)

UNIQUE_VIOLATION_SQLSTATE = "23505"

_IDEMPOTENT_23505_CONSTRAINTS: frozenset[str] = frozenset(
    {
        "notifications_idempotency_key_key",
        "uq_notifications_outbox_composite",
        "notification_outbox_idempotency_key_key",
        "notification_outbox_notification_id_key",
        "uq_scheduled_jobs_active_order_type",
        "uq_stock_movements_reversed_id",
        "uq_stock_movements_initial",
    }
)


class PermanentJobError(Exception):
    """Non-retryable timer job error (unknown job_type, corrupt payload_json, etc.)."""


@dataclass(frozen=True, slots=True)
class CandidateJob:
    """Unlocked candidate row returned by `Tx 0` discovery."""

    id: uuid.UUID
    order_id: uuid.UUID
    job_type: str


@dataclass(frozen=True, slots=True)
class TimerJobOutcome:
    """Result of processing one candidate scheduled job."""

    job_id: uuid.UUID
    order_id: uuid.UUID
    job_type: str
    outcome: str  # EXECUTED | CANCELLED_STALE | NOOP | RETRIED | FAILED
    sqlstate: str | None = None


TimerHandler = Callable[
    [AsyncSession, dict[str, Any], dict[str, Any], list[uuid.UUID], datetime],
    Awaitable[None],
]


def _utc_now(now_fn: Callable[[], datetime] | None = None) -> datetime:
    dt = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_dt_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _truncate_error(exc: BaseException) -> str:
    msg = f"{type(exc).__name__}: {exc}".replace("\x00", "").strip()
    if len(msg) > LAST_ERROR_MAX_LEN:
        return msg[: LAST_ERROR_MAX_LEN - 3] + "..."
    return msg


def _extract_sqlstate(exc: BaseException) -> str | None:
    """Extract 5-char PostgreSQL SQLSTATE from SQLAlchemy or psycopg exceptions."""
    visited: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        for attr in ("sqlstate", "pgcode"):
            val = getattr(cur, attr, None)
            if isinstance(val, str) and val:
                return val
        orig = getattr(cur, "orig", None)
        if isinstance(orig, BaseException):
            cur = orig
            continue
        cur = cur.__cause__ or cur.__context__
    return None


def _extract_constraint_name(exc: BaseException) -> str | None:
    """Extract PostgreSQL constraint name from psycopg Diagnostic or error text."""
    visited: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        diag = getattr(cur, "diag", None)
        if diag is not None:
            cname = getattr(diag, "constraint_name", None)
            if isinstance(cname, str) and cname:
                return cname
        cname_direct = getattr(cur, "constraint_name", None)
        if isinstance(cname_direct, str) and cname_direct:
            return cname_direct
        orig = getattr(cur, "orig", None)
        if isinstance(orig, BaseException):
            cur = orig
            continue
        cur = cur.__cause__ or cur.__context__

    # Fallback: scan message for known constraint names
    text_repr = str(exc)
    for known in _IDEMPOTENT_23505_CONSTRAINTS:
        if known in text_repr:
            return known
    return None


def _is_retryable_exception(exc: BaseException, sqlstate: str | None) -> bool:
    """Classify non-23505 exceptions as retryable vs permanent (`06` §11.1)."""
    if isinstance(exc, PermanentJobError):
        return False
    if sqlstate:
        if sqlstate in RETRYABLE_SQLSTATES or sqlstate.startswith("08"):
            return True
        if sqlstate in PERMANENT_SQLSTATES:
            return False
    if isinstance(
        exc,
        (
            OperationalError,
            DisconnectionError,
            TimeoutError,
            asyncio.TimeoutError,
            OSError,
            ConnectionError,
        ),
    ):
        return True

    # Check psycopg transient driver exceptions by class name without hard-importing private APIs
    visited: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        mod = type(cur).__module__ or ""
        name = type(cur).__name__
        if mod.startswith("psycopg") and name in {"OperationalError", "InterfaceError"}:
            return True
        orig = getattr(cur, "orig", None)
        if isinstance(orig, BaseException):
            cur = orig
            continue
        cur = cur.__cause__ or cur.__context__

    return False


async def _next_event_seq(session: AsyncSession, order_id: uuid.UUID) -> int:
    count = (
        await session.execute(
            text(
                """
                SELECT COUNT(*)
                FROM public.order_status_history
                WHERE order_id = :order_id
                """
            ),
            {"order_id": order_id},
        )
    ).scalar_one()
    return int(count) + 1


async def _cancel_locked_sibling_jobs(
    session: AsyncSession,
    *,
    sibling_job_ids: Sequence[uuid.UUID],
    now_utc: datetime,
) -> None:
    """Cancel already-locked Rank 4 sibling PENDING jobs before acquiring Rank 5."""
    if not sibling_job_ids:
        return
    await session.execute(
        text(
            """
            UPDATE public.scheduled_jobs
            SET status = 'CANCELLED',
                cancelled_at = :ts
            WHERE id = ANY(:job_ids)
            """
        ),
        {"job_ids": list(sibling_job_ids), "ts": now_utc},
    )


async def _fetch_active_admin_recipients(session: AsyncSession) -> list[tuple[uuid.UUID, str]]:
    """Return active non-banned/non-deleted/non-anonymized operational_admin & super_admin users."""
    rows = (
        await session.execute(
            text(
                """
                SELECT ur.user_id, ur.role
                FROM public.user_roles ur
                JOIN public.user_profiles up ON up.id = ur.user_id
                WHERE ur.role IN ('operational_admin', 'super_admin')
                  AND ur.revoked_at IS NULL
                  AND up.is_banned = FALSE
                  AND up.deleted_at IS NULL
                  AND up.anonymized_at IS NULL
                ORDER BY ur.user_id ASC, ur.role ASC
                """
            )
        )
    ).mappings().all()
    return [(row["user_id"], row["role"]) for row in rows]


# ---------------------------------------------------------------------------
# Origin condition checks
# ---------------------------------------------------------------------------


def _matches_origin_condition(job_type: str, order: dict[str, Any]) -> bool:
    status: str = order["order_status"]
    if job_type == "OP01_SELLER_RESPONSE":
        return status == "PLACED"
    if job_type == "OP05_UNAVAILABLE_TIMEOUT":
        return status == "AWAITING_CUSTOMER_ITEM_APPROVAL"
    if job_type == "OP03_PREP_CANCEL_SELLER":
        return status == "PREP_CANCEL_REQUESTED"
    if job_type == "OP03_PREP_CANCEL_ADMIN":
        return status == "ADMIN_ESCALATED"
    if job_type == "OP06_HANDOVER_AUTOCOMPLETE":
        return status in ("DELIVERED_PENDING_CONFIRM", "COMPLETED")
    if job_type == "OP07_MISSED_SLOT_CHECK":
        return (
            order["fulfilment_type"] == "DELIVERY"
            and status in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY")
            and int(order["missed_slot_flag_count"]) < 2
        )
    if job_type == "D20_MODIFICATION_TIMEOUT":
        return status == "MODIFICATION_REQUESTED"
    if job_type == "OP04_DISPATCH_INTERCEPT":
        return status == "DISPATCH_INTERCEPT_REQUESTED"
    return False


# ---------------------------------------------------------------------------
# Timer Handlers (5 Mandatory MVP + 3 FYP Stretch)
# ---------------------------------------------------------------------------


async def _handle_op01_seller_response(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_seq = await _next_event_seq(session, order_id)

    await _cancel_locked_sibling_jobs(session, sibling_job_ids=sibling_job_ids, now_utc=now_utc)

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'EXPIRED_NO_RESPONSE',
                payment_status = 'NOT_APPLICABLE_CANCELLED',
                delivery_status = 'NOT_FULFILLED_CANCELLED',
                cancellation_actor = 'SYSTEM',
                cancellation_reason_code = 'SYS_SELLER_RESPONSE_TIMEOUT',
                cancelled_at = :ts,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="EXPIRED_NO_RESPONSE",
        from_payment_status=order["payment_status"],
        to_payment_status="NOT_APPLICABLE_CANCELLED",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="NOT_FULFILLED_CANCELLED",
        actor_user_id=None,
        actor_role="system",
        reason_code="SYS_SELLER_RESPONSE_TIMEOUT",
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_EXPIRED_NO_RESPONSE",
                event_seq=event_seq,
                title_en="Order Expired — No Seller Response",
                title_ur="آرڈر کی مدت ختم — دکاندار نے جواب نہیں دیا",
                body_en=f"Order {order_number} from {shop_en} expired because the shop did not respond in time.",
                body_ur=f"دکان {shop_ur} کی طرف سے وقت پر جواب نہ ملنے کی وجہ سے آپ کا آرڈر {order_number} ختم ہو گیا ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            NotificationSpec(
                user_id=order["seller_user_id"],
                target_role="seller",
                event_type="ORDER_EXPIRED_NO_RESPONSE",
                event_seq=event_seq,
                title_en="Order Expired (Missed Response SLA)",
                title_ur="آرڈر ختم ہو گیا (جواب کی مدت گزر گئی)",
                body_en=f"Order {order_number} expired automatically because it was not accepted in time.",
                body_ur=f"آرڈر {order_number} وقت پر قبول نہ کرنے کی وجہ سے خودکار طور پر ختم ہو گیا ہے۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=now_utc,
    )


async def _handle_op05_unavailable_timeout(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    seller_id: uuid.UUID = order["seller_id"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_seq = await _next_event_seq(session, order_id)

    # Cancel sibling jobs (Rank 4 already held) BEFORE Rank 5 stock restore
    await _cancel_locked_sibling_jobs(session, sibling_job_ids=sibling_job_ids, now_utc=now_utc)

    # Expire pending UNAVAILABLE_ASK_FIRST proposal
    await session.execute(
        text(
            """
            UPDATE public.order_change_proposals
            SET status = 'EXPIRED',
                responded_at = :ts
            WHERE order_id = :order_id
              AND proposal_type = 'UNAVAILABLE_ASK_FIRST'
              AND status = 'PENDING'
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    # Rank 5 -> 6: 1-to-1 stock restore if stock was reserved
    new_stock_restored_at = order["stock_restored_at"]
    if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
        await restore_order_stock(
            session,
            order_id=order_id,
            seller_id=seller_id,
            now_utc=now_utc,
        )
        new_stock_restored_at = now_utc

    # Leave order_monitor_states untouched per spec
    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'CANCELLED',
                payment_status = 'NOT_APPLICABLE_CANCELLED',
                delivery_status = 'NOT_FULFILLED_CANCELLED',
                unavailable_origin_state = NULL,
                cancellation_actor = 'SYSTEM',
                cancellation_reason_code = 'CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT',
                cancelled_at = :ts,
                stock_restored_at = :stock_restored_at,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "ts": now_utc,
            "stock_restored_at": new_stock_restored_at,
        },
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="CANCELLED",
        from_payment_status=order["payment_status"],
        to_payment_status="NOT_APPLICABLE_CANCELLED",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="NOT_FULFILLED_CANCELLED",
        actor_user_id=None,
        actor_role="system",
        reason_code="CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT",
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_CANCELLED_UNAVAILABLE_TIMEOUT",
                event_seq=event_seq,
                title_en="Order Cancelled — Approval Timed Out",
                title_ur="آرڈر منسوخ — منظوری کا وقت ختم ہو گیا",
                body_en=f"Order {order_number} from {shop_en} was cancelled because the item change proposal expired.",
                body_ur=f"دکان {shop_ur} سے آرڈر {order_number} تبدیلی کی تجویز کا وقت ختم ہونے پر منسوخ کر دیا گیا ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            NotificationSpec(
                user_id=order["seller_user_id"],
                target_role="seller",
                event_type="ORDER_CANCELLED_UNAVAILABLE_TIMEOUT",
                event_seq=event_seq,
                title_en="Order Cancelled — Customer Did Not Respond",
                title_ur="آرڈر منسوخ — کسٹمر نے جواب نہیں دیا",
                body_en=f"Order {order_number} was automatically cancelled after the customer did not respond to the item change proposal.",
                body_ur=f"کسٹمر کی طرف سے تبدیلی کی تجویز پر جواب نہ ملنے کی وجہ سے آرڈر {order_number} خودکار طور پر منسوخ ہو گیا ہے۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=now_utc,
    )


async def _handle_op03_prep_cancel_seller(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    order_number: str = order["order_number"]
    event_seq = await _next_event_seq(session, order_id)

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'ADMIN_ESCALATED',
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    # Keep order_monitor_states.escalation_paused_at paused; schedule OP03_PREP_CANCEL_ADMIN
    req_at = _normalize_dt_utc(order["prep_cancel_requested_at"]) or now_utc
    admin_run_at = req_at + timedelta(minutes=_PREP_CANCEL_ADMIN_MINUTES)

    admin_recipients = await _fetch_active_admin_recipients(session)
    admin_notifications = tuple(
        NotificationSpec(
            user_id=admin_uid,
            target_role=admin_role,
            event_type="ORDER_PREP_CANCEL_ADMIN_ESCALATED",
            event_seq=event_seq,
            title_en="Prep-Cancel Escalated to Admin",
            title_ur="منسوخی کی درخواست ایڈمن کو منتقل ہو گئی",
            body_en=f"Order {order_number} escalated to Admin after seller did not respond to prep-cancel request.",
            body_ur=f"دکاندار کی طرف سے جواب نہ ملنے پر آرڈر {order_number} کی منسوخی کی درخواست ایڈمن کو منتقل کر دی گئی ہے۔",
            deep_link_route=f"/admin/orders/{order_id}",
            extra_payload={"order_number": order_number},
        )
        for admin_uid, admin_role in admin_recipients
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="ADMIN_ESCALATED",
        from_payment_status=order["payment_status"],
        to_payment_status=order["payment_status"],
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=None,
        actor_role="system",
        cancel_job_types=None,
        schedule_jobs=(
            ScheduledJobSpec(
                job_type="OP03_PREP_CANCEL_ADMIN",
                run_at=admin_run_at,
                payload_json={"order_number": order_number},
            ),
        ),
        notifications=admin_notifications,
        now_utc=now_utc,
    )


async def _handle_op03_prep_cancel_admin(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    seller_id: uuid.UUID = order["seller_id"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_seq = await _next_event_seq(session, order_id)

    # Cancel sibling PENDING jobs BEFORE Rank 5 stock restore
    await _cancel_locked_sibling_jobs(session, sibling_job_ids=sibling_job_ids, now_utc=now_utc)

    # Rank 5 -> 6: 1-to-1 stock restore if stock was reserved
    new_stock_restored_at = order["stock_restored_at"]
    if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
        await restore_order_stock(
            session,
            order_id=order_id,
            seller_id=seller_id,
            now_utc=now_utc,
        )
        new_stock_restored_at = now_utc

    # Clear escalation pause in order_monitor_states (same pattern as lifecycle.py)
    await session.execute(
        text(
            """
            UPDATE public.order_monitor_states
            SET escalation_paused_at = NULL,
                updated_at = :ts
            WHERE order_id = :order_id
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'CANCELLED',
                payment_status = 'NOT_APPLICABLE_CANCELLED',
                delivery_status = 'NOT_FULFILLED_CANCELLED',
                cancellation_actor = 'SYSTEM',
                cancellation_reason_code = 'CUS_PREP_CANCEL_TIMEOUT',
                cancelled_at = :ts,
                stock_restored_at = :stock_restored_at,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "ts": now_utc,
            "stock_restored_at": new_stock_restored_at,
        },
    )

    sla_note = "ADMIN_SLA_BREACH: Admin did not resolve prep-cancel escalation within 20m SLA."
    logger.warning(
        "ADMIN_SLA_BREACH",
        extra={
            "event": "ADMIN_SLA_BREACH",
            "job_id": str(job["id"]),
            "order_id": str(order_id),
            "order_number": order_number,
        },
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="CANCELLED",
        from_payment_status=order["payment_status"],
        to_payment_status="NOT_APPLICABLE_CANCELLED",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="NOT_FULFILLED_CANCELLED",
        actor_user_id=None,
        actor_role="system",
        reason_code="CUS_PREP_CANCEL_TIMEOUT",
        note=sla_note,
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_CANCELLED_PREP_ADMIN_TIMEOUT",
                event_seq=event_seq,
                title_en="Order Cancelled — Escalation Timed Out",
                title_ur="آرڈر منسوخ — سپورٹ کا وقت ختم ہو گیا",
                body_en=f"Your cancellation request for order {order_number} from {shop_en} was automatically approved.",
                body_ur=f"دکان {shop_ur} سے آپ کے آرڈر {order_number} کی منسوخی کی درخواست خودکار طور پر منظور کر لی گئی ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            NotificationSpec(
                user_id=order["seller_user_id"],
                target_role="seller",
                event_type="ORDER_CANCELLED_PREP_ADMIN_TIMEOUT",
                event_seq=event_seq,
                title_en="Order Cancelled — Admin Escalation Timed Out",
                title_ur="آرڈر منسوخ — ایڈمن کا وقت ختم ہو گیا",
                body_en=f"Order {order_number} was automatically cancelled after the admin review window expired.",
                body_ur=f"ایڈمن جائزے کی مدت ختم ہونے پر آرڈر {order_number} خودکار طور پر منسوخ کر دیا گیا ہے۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=now_utc,
    )


async def _handle_op06_handover_autocomplete(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    complaint_open = bool(order["complaint_open"])
    event_seq = await _next_event_seq(session, order_id)

    if order["order_status"] == "DELIVERED_PENDING_CONFIRM":
        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'COMPLETED',
                    completed_at = :ts,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {"order_id": order_id, "ts": now_utc},
        )

        customer_notif = (
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_AUTO_COMPLETED_REVIEW_UNLOCKED",
                event_seq=event_seq,
                title_en="Order Completed — Leave a Review",
                title_ur="آرڈر مکمل ہو گیا — اپنا ریویو دیں",
                body_en=f"Order {order_number} from {shop_en} is now completed. You can now rate your experience.",
                body_ur=f"دکان {shop_ur} سے آپ کا آرڈر {order_number} مکمل ہو گیا ہے۔ اب آپ اپنا ریویو دے سکتے ہیں۔",
                deep_link_route=f"/orders/{order_id}/review",
                extra_payload={"order_number": order_number, "review_unlocked": True},
            )
            if not complaint_open
            else NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_AUTO_COMPLETED",
                event_seq=event_seq,
                title_en="Order Completed",
                title_ur="آرڈر مکمل ہو گیا",
                body_en=f"Order {order_number} from {shop_en} has been marked completed while your reported issue is handled.",
                body_ur=f"دکان {shop_ur} سے آپ کا آرڈر {order_number} مکمل قرار دے دیا گیا ہے؛ آپ کی شکایت زیرِ جائزہ ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number, "review_unlocked": False},
            )
        )

        seller_notif = NotificationSpec(
            user_id=order["seller_user_id"],
            target_role="seller",
            event_type="ORDER_AUTO_COMPLETED",
            event_seq=event_seq,
            title_en="Order Auto-Completed",
            title_ur="آرڈر خودکار طور پر مکمل ہو گیا",
            body_en=f"Order {order_number} was automatically completed after the 2-hour confirmation window closed.",
            body_ur=f"2 گھنٹے کی تصدیقی مدت ختم ہونے کے بعد آرڈر {order_number} خودکار طور پر مکمل ہو گیا ہے۔",
            deep_link_route=f"/seller/orders/{order_id}",
            extra_payload={"order_number": order_number},
        )

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status="DELIVERED_PENDING_CONFIRM",
            to_order_status="COMPLETED",
            from_payment_status=order["payment_status"],
            to_payment_status=order["payment_status"],
            from_delivery_status=order["delivery_status"],
            to_delivery_status=order["delivery_status"],
            actor_user_id=None,
            actor_role="system",
            cancel_job_types=None,
            notifications=(customer_notif, seller_notif),
            now_utc=now_utc,
        )
    else:
        # Already COMPLETED (early customer confirmation): preserve completed_at
        if not complaint_open:
            await emit_bilingual_notification(
                session,
                order_id=order_id,
                spec=NotificationSpec(
                    user_id=order["customer_id"],
                    target_role="customer",
                    event_type="ORDER_REVIEW_UNLOCKED",
                    event_seq=event_seq,
                    title_en="Issue Window Closed — Leave a Review",
                    title_ur="شکایت کا وقت ختم — اپنا ریویو دیں",
                    body_en=f"The issue window for order {order_number} from {shop_en} has closed. You can now leave a review.",
                    body_ur=f"دکان {shop_ur} سے آرڈر {order_number} کی شکایت کی مدت ختم ہو گئی ہے۔ اب آپ اپنا ریویو دے سکتے ہیں۔",
                    deep_link_route=f"/orders/{order_id}/review",
                    extra_payload={"order_number": order_number, "review_unlocked": True},
                ),
                now_utc=now_utc,
            )


async def _handle_op07_missed_slot_check(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_seq = await _next_event_seq(session, order_id)

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET delivery_status = 'MISSED_SLOT_REVISED_ETA',
                missed_slot_flag_count = missed_slot_flag_count + 1,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status=order["order_status"],
        from_payment_status=order["payment_status"],
        to_payment_status=order["payment_status"],
        from_delivery_status=order["delivery_status"],
        to_delivery_status="MISSED_SLOT_REVISED_ETA",
        actor_user_id=None,
        actor_role="system",
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["seller_user_id"],
                target_role="seller",
                event_type="ORDER_MISSED_SLOT_REVISED_ETA",
                event_seq=event_seq,
                title_en="Delivery Slot Missed — Provide Revised ETA",
                title_ur="ڈیلیوری کا وقت گزر گیا — نیا وقت بتائیں",
                body_en=f"Order {order_number} passed its promised delivery time. Please send a revised ETA.",
                body_ur=f"آرڈر {order_number} کا مقررہ ڈیلیوری وقت گزر گیا ہے۔ براہ کرم نیا اندازاً وقت بھیجیں۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_MISSED_SLOT_REVISED_ETA",
                event_seq=event_seq,
                title_en="Delivery Delayed — Free Cancellation Unlocked",
                title_ur="ڈیلیوری میں تاخیر — مفت منسوخی دستیاب",
                body_en=f"Order {order_number} from {shop_en} missed its delivery window. You may now cancel free of charge or wait for a revised ETA.",
                body_ur=f"دکان {shop_ur} سے آرڈر {order_number} کی ڈیلیوری میں تاخیر ہوئی ہے۔ آپ مفت منسوخ کر سکتے ہیں یا نئے وقت کا انتظار کریں۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=now_utc,
    )


async def _handle_d20_modification_timeout(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_seq = await _next_event_seq(session, order_id)

    await session.execute(
        text(
            """
            UPDATE public.order_change_proposals
            SET status = 'EXPIRED',
                responded_at = :ts
            WHERE order_id = :order_id
              AND proposal_type = 'CUSTOMER_MODIFICATION'
              AND status = 'PENDING'
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'ACCEPTED',
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="ACCEPTED",
        from_payment_status=order["payment_status"],
        to_payment_status=order["payment_status"],
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=None,
        actor_role="system",
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_MODIFICATION_EXPIRED",
                event_seq=event_seq,
                title_en="Modification Request Expired",
                title_ur="آرڈر تبدیلی کی درخواست ختم ہو گئی",
                body_en=f"Your modification request for order {order_number} from {shop_en} expired; the original order continues.",
                body_ur=f"دکان {shop_ur} سے آرڈر {order_number} میں تبدیلی کی درخواست ختم ہو گئی؛ اصل آرڈر جاری رہے گا۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=now_utc,
    )


async def _handle_op04_dispatch_intercept(
    session: AsyncSession,
    order: dict[str, Any],
    job: dict[str, Any],
    sibling_job_ids: list[uuid.UUID],
    now_utc: datetime,
) -> None:
    order_id: uuid.UUID = order["id"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_seq = await _next_event_seq(session, order_id)

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'OUT_FOR_DELIVERY',
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": now_utc},
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="OUT_FOR_DELIVERY",
        from_payment_status=order["payment_status"],
        to_payment_status=order["payment_status"],
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=None,
        actor_role="system",
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_DISPATCH_INTERCEPT_EXPIRED",
                event_seq=event_seq,
                title_en="Order Remains Out for Delivery",
                title_ur="آرڈر ڈیلیوری کے لیے روانہ ہے",
                body_en=f"Your cancel request for in-transit order {order_number} from {shop_en} expired; delivery continues.",
                body_ur=f"دکان {shop_ur} سے راستے میں موجود آرڈر {order_number} کی منسوخی کی درخواست ختم ہو گئی؛ ڈیلیوری جاری ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=now_utc,
    )


_JOB_HANDLERS: dict[str, TimerHandler] = {
    "OP01_SELLER_RESPONSE": _handle_op01_seller_response,
    "OP05_UNAVAILABLE_TIMEOUT": _handle_op05_unavailable_timeout,
    "OP03_PREP_CANCEL_SELLER": _handle_op03_prep_cancel_seller,
    "OP03_PREP_CANCEL_ADMIN": _handle_op03_prep_cancel_admin,
    "OP06_HANDOVER_AUTOCOMPLETE": _handle_op06_handover_autocomplete,
    "OP07_MISSED_SLOT_CHECK": _handle_op07_missed_slot_check,
    "D20_MODIFICATION_TIMEOUT": _handle_d20_modification_timeout,
    "OP04_DISPATCH_INTERCEPT": _handle_op04_dispatch_intercept,
}


# ---------------------------------------------------------------------------
# Tx 0: Unlocked Candidate Discovery
# ---------------------------------------------------------------------------


async def discover_due_jobs(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    limit: int = 50,
    now_utc: datetime | None = None,
) -> list[CandidateJob]:
    """`Tx 0`: Read-only unlocked candidate discovery (STRICTLY NO `FOR UPDATE` / `SKIP LOCKED`)."""
    ts = _utc_now() if now_utc is None else _normalize_dt_utc(now_utc)
    assert ts is not None
    async with session_factory() as session:
        async with session.begin():
            rows = (
                await session.execute(
                    text(
                        """
                        SELECT id, order_id, job_type
                        FROM public.scheduled_jobs
                        WHERE status = 'PENDING'
                          AND next_retry_at <= :now_utc
                        ORDER BY next_retry_at ASC, id ASC
                        LIMIT :limit
                        """
                    ),
                    {"now_utc": ts, "limit": limit},
                )
            ).mappings().all()
    return [
        CandidateJob(id=row["id"], order_id=row["order_id"], job_type=row["job_type"])
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Failure Recording (Tx 2) & Separate 23505 Classification Transaction
# ---------------------------------------------------------------------------


def _emit_critical_failed_alert(
    *,
    job_id: uuid.UUID,
    order_id: uuid.UUID,
    job_type: str,
    attempts: int,
    sqlstate: str | None,
    last_error: str,
) -> None:
    logger.critical(
        "CRITICAL_TIMER_JOB_FAILED",
        extra={
            "event": "CRITICAL_TIMER_JOB_FAILED",
            "job_id": str(job_id),
            "order_id": str(order_id),
            "job_type": job_type,
            "attempts": attempts,
            "sqlstate": sqlstate,
            "last_error": last_error,
        },
    )


async def _record_failure_tx2(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    job_id: uuid.UUID,
    order_id: uuid.UUID,
    job_type: str,
    now_utc: datetime,
    sqlstate: str | None,
    error_text: str,
    force_permanent: bool,
) -> TimerJobOutcome:
    """`Tx 2`: Single-table lock on `scheduled_jobs` ONLY (NEVER locks `orders`)."""
    async with session_factory() as session:
        async with session.begin():
            row = (
                await session.execute(
                    text(
                        """
                        SELECT id, order_id, job_type, status, run_at, next_retry_at, attempts, max_attempts
                        FROM public.scheduled_jobs
                        WHERE id = :job_id
                        FOR UPDATE
                        """
                    ),
                    {"job_id": job_id},
                )
            ).mappings().first()

            if row is None or row["status"] != "PENDING":
                return TimerJobOutcome(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    outcome="NOOP",
                    sqlstate=sqlstate,
                )

            attempts_next = int(row["attempts"]) + 1
            max_attempts = int(row["max_attempts"])

            if force_permanent or attempts_next >= max_attempts:
                await session.execute(
                    text(
                        """
                        UPDATE public.scheduled_jobs
                        SET status = 'FAILED',
                            attempts = :attempts_next,
                            last_error = :last_error
                        WHERE id = :job_id
                        """
                    ),
                    {
                        "job_id": job_id,
                        "attempts_next": attempts_next,
                        "last_error": error_text,
                    },
                )
                _emit_critical_failed_alert(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    attempts=attempts_next,
                    sqlstate=sqlstate,
                    last_error=error_text,
                )
                return TimerJobOutcome(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    outcome="FAILED",
                    sqlstate=sqlstate,
                )

            backoff_idx = min(attempts_next - 1, len(RETRY_BACKOFF_SECONDS) - 1)
            delay_seconds = RETRY_BACKOFF_SECONDS[backoff_idx]
            next_retry_at = now_utc + timedelta(seconds=delay_seconds)

            await session.execute(
                text(
                    """
                    UPDATE public.scheduled_jobs
                    SET attempts = :attempts_next,
                        next_retry_at = :next_retry_at,
                        last_error = :last_error
                    WHERE id = :job_id
                    """
                ),
                {
                    "job_id": job_id,
                    "attempts_next": attempts_next,
                    "next_retry_at": next_retry_at,
                    "last_error": error_text,
                },
            )
            return TimerJobOutcome(
                job_id=job_id,
                order_id=order_id,
                job_type=job_type,
                outcome="RETRIED",
                sqlstate=sqlstate,
            )


async def _is_23505_domain_outcome_satisfied(
    session: AsyncSession,
    *,
    job_type: str,
    order: dict[str, Any],
    constraint_name: str | None,
) -> str | None:
    """Return `'EXECUTED'` or `'CANCELLED'` if the domain outcome is already satisfied, else `None`."""
    order_id: uuid.UUID = order["id"]
    status: str = order["order_status"]

    if job_type == "OP01_SELLER_RESPONSE":
        if status == "EXPIRED_NO_RESPONSE":
            return "EXECUTED"
        if status != "PLACED":
            return "CANCELLED"
        return None

    if job_type == "OP05_UNAVAILABLE_TIMEOUT":
        if status == "CANCELLED" and order["cancellation_reason_code"] == "CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT":
            return "EXECUTED"
        if status != "AWAITING_CUSTOMER_ITEM_APPROVAL":
            return "CANCELLED"
        return None

    if job_type == "OP03_PREP_CANCEL_SELLER":
        if status == "ADMIN_ESCALATED":
            existing_admin_job = (
                await session.execute(
                    text(
                        """
                        SELECT 1
                        FROM public.scheduled_jobs
                        WHERE order_id = :order_id
                          AND job_type = 'OP03_PREP_CANCEL_ADMIN'
                          AND status = 'PENDING'
                        """
                    ),
                    {"order_id": order_id},
                )
            ).scalar_one_or_none()
            if existing_admin_job is not None:
                return "EXECUTED"
        elif status != "PREP_CANCEL_REQUESTED":
            return "CANCELLED"
        return None

    if job_type == "OP03_PREP_CANCEL_ADMIN":
        if status == "CANCELLED" and order["cancellation_reason_code"] == "CUS_PREP_CANCEL_TIMEOUT":
            return "EXECUTED"
        if status != "ADMIN_ESCALATED":
            return "CANCELLED"
        return None

    if job_type == "OP06_HANDOVER_AUTOCOMPLETE":
        if status == "COMPLETED" and constraint_name in {
            "notifications_idempotency_key_key",
            "uq_notifications_outbox_composite",
            "notification_outbox_idempotency_key_key",
            "notification_outbox_notification_id_key",
        }:
            return "EXECUTED"
        if status not in ("DELIVERED_PENDING_CONFIRM", "COMPLETED"):
            return "CANCELLED"
        return None

    if job_type == "OP07_MISSED_SLOT_CHECK":
        if not _matches_origin_condition(job_type, order):
            return "CANCELLED"
        if order["delivery_status"] == "MISSED_SLOT_REVISED_ETA" and constraint_name in {
            "notifications_idempotency_key_key",
            "uq_notifications_outbox_composite",
            "notification_outbox_idempotency_key_key",
            "notification_outbox_notification_id_key",
        }:
            return "EXECUTED"
        return None

    if job_type == "D20_MODIFICATION_TIMEOUT":
        if status == "ACCEPTED":
            return "EXECUTED"
        if status != "MODIFICATION_REQUESTED":
            return "CANCELLED"
        return None

    if job_type == "OP04_DISPATCH_INTERCEPT":
        if status == "OUT_FOR_DELIVERY":
            return "EXECUTED"
        if status != "DISPATCH_INTERCEPT_REQUESTED":
            return "CANCELLED"
        return None

    return None


async def _classify_23505_and_resolve(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    job_id: uuid.UUID,
    order_id: uuid.UUID,
    job_type: str,
    now_utc: datetime,
    exc: BaseException,
    error_text: str,
) -> TimerJobOutcome:
    """Separate post-rollback `23505` classification tx in canonical `orders -> scheduled_jobs` order."""
    constraint_name = _extract_constraint_name(exc)
    delegate_to_tx2 = False

    async with session_factory() as session:
        async with session.begin():
            # Rank 3: orders FOR UPDATE
            order_row = (
                await session.execute(
                    text(
                        """
                        SELECT o.*
                        FROM public.orders o
                        WHERE o.id = :order_id
                        FOR UPDATE OF o
                        """
                    ),
                    {"order_id": order_id},
                )
            ).mappings().first()

            # Rank 4: scheduled_jobs FOR UPDATE
            job_row = (
                await session.execute(
                    text(
                        """
                        SELECT id, order_id, job_type, status, run_at, next_retry_at, attempts, max_attempts
                        FROM public.scheduled_jobs
                        WHERE id = :job_id
                        FOR UPDATE
                        """
                    ),
                    {"job_id": job_id},
                )
            ).mappings().first()

            if job_row is None or job_row["status"] != "PENDING":
                return TimerJobOutcome(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    outcome="NOOP",
                    sqlstate=UNIQUE_VIOLATION_SQLSTATE,
                )

            resolved_status: str | None = None
            if order_row is not None:
                resolved_status = await _is_23505_domain_outcome_satisfied(
                    session,
                    job_type=job_type,
                    order=dict(order_row),
                    constraint_name=constraint_name,
                )

            if resolved_status == "EXECUTED":
                await session.execute(
                    text(
                        """
                        UPDATE public.scheduled_jobs
                        SET status = 'EXECUTED',
                            executed_at = :ts
                        WHERE id = :job_id
                        """
                    ),
                    {"job_id": job_id, "ts": now_utc},
                )
                return TimerJobOutcome(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    outcome="EXECUTED",
                    sqlstate=UNIQUE_VIOLATION_SQLSTATE,
                )

            if resolved_status == "CANCELLED":
                await session.execute(
                    text(
                        """
                        UPDATE public.scheduled_jobs
                        SET status = 'CANCELLED',
                            cancelled_at = :ts
                        WHERE id = :job_id
                        """
                    ),
                    {"job_id": job_id, "ts": now_utc},
                )
                return TimerJobOutcome(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    outcome="CANCELLED_STALE",
                    sqlstate=UNIQUE_VIOLATION_SQLSTATE,
                )

            # If a transient/retryable 23505 flag is set on the exception (or transient race),
            # rollback this classification tx and delegate to single-table Tx 2.
            if getattr(exc, "retryable_23505", False):
                delegate_to_tx2 = True
                await session.rollback()
            else:
                # Permanent unresolvable 23505: mark FAILED inside this classification tx
                attempts_next = int(job_row["attempts"]) + 1
                await session.execute(
                    text(
                        """
                        UPDATE public.scheduled_jobs
                        SET status = 'FAILED',
                            attempts = :attempts_next,
                            last_error = :last_error
                        WHERE id = :job_id
                        """
                    ),
                    {
                        "job_id": job_id,
                        "attempts_next": attempts_next,
                        "last_error": error_text,
                    },
                )
                _emit_critical_failed_alert(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    attempts=attempts_next,
                    sqlstate=UNIQUE_VIOLATION_SQLSTATE,
                    last_error=error_text,
                )
                return TimerJobOutcome(
                    job_id=job_id,
                    order_id=order_id,
                    job_type=job_type,
                    outcome="FAILED",
                    sqlstate=UNIQUE_VIOLATION_SQLSTATE,
                )

    if delegate_to_tx2:
        return await _record_failure_tx2(
            session_factory,
            job_id=job_id,
            order_id=order_id,
            job_type=job_type,
            now_utc=now_utc,
            sqlstate=UNIQUE_VIOLATION_SQLSTATE,
            error_text=error_text,
            force_permanent=False,
        )

    # Unreachable, defensive fallback
    return TimerJobOutcome(
        job_id=job_id,
        order_id=order_id,
        job_type=job_type,
        outcome="FAILED",
        sqlstate=UNIQUE_VIOLATION_SQLSTATE,
    )


# ---------------------------------------------------------------------------
# Tx 1: Canonical Execution per Candidate Job
# ---------------------------------------------------------------------------


async def process_timer_job(
    session_factory: async_sessionmaker[AsyncSession],
    candidate: CandidateJob,
    *,
    now_fn: Callable[[], datetime] | None = None,
    handler_overrides: Mapping[str, TimerHandler] | None = None,
) -> TimerJobOutcome:
    """Execute one candidate job in `Tx 1` (`orders -> scheduled_jobs -> [listings -> stock]`)."""
    ts = _utc_now(now_fn)

    try:
        async with session_factory() as session:
            async with session.begin():
                # 1. Rank 3: Lock `orders` FIRST
                order_row = (
                    await session.execute(
                        text(
                            """
                            SELECT o.*,
                                   sp.user_id AS seller_user_id,
                                   sp.shop_name_en,
                                   sp.shop_name_ur
                            FROM public.orders o
                            JOIN public.seller_profiles sp ON sp.id = o.seller_id
                            WHERE o.id = :order_id
                            FOR UPDATE OF o
                            """
                        ),
                        {"order_id": candidate.order_id},
                    )
                ).mappings().first()

                # 2. Rank 4: Lock target + pending `scheduled_jobs` SECOND in deterministic id ASC order
                locked_jobs = (
                    await session.execute(
                        text(
                            """
                            SELECT id,
                                   order_id,
                                   job_type,
                                   status,
                                   run_at,
                                   next_retry_at,
                                   attempts,
                                   max_attempts,
                                   payload_json
                            FROM public.scheduled_jobs
                            WHERE order_id = :order_id
                              AND (id = :job_id OR status = 'PENDING')
                            ORDER BY id ASC
                            FOR UPDATE
                            """
                        ),
                        {"order_id": candidate.order_id, "job_id": candidate.id},
                    )
                ).mappings().all()

                target_job = next((dict(r) for r in locked_jobs if r["id"] == candidate.id), None)
                if target_job is None:
                    return TimerJobOutcome(
                        job_id=candidate.id,
                        order_id=candidate.order_id,
                        job_type=candidate.job_type,
                        outcome="NOOP",
                    )

                # 3. Post-lock revalidation
                next_retry_utc = _normalize_dt_utc(target_job["next_retry_at"])
                if target_job["status"] != "PENDING" or (next_retry_utc is not None and next_retry_utc > ts):
                    return TimerJobOutcome(
                        job_id=candidate.id,
                        order_id=candidate.order_id,
                        job_type=target_job["job_type"],
                        outcome="NOOP",
                    )

                job_type: str = target_job["job_type"]
                if job_type not in VALID_JOB_TYPES:
                    raise PermanentJobError(f"Unknown scheduled job_type: {job_type!r}")

                payload = target_job["payload_json"]
                if not isinstance(payload, dict):
                    raise PermanentJobError(f"Corrupt payload_json for job {candidate.id}: expected JSON object.")

                if order_row is None:
                    raise PermanentJobError(f"Order {candidate.order_id} not found for job {candidate.id}.")

                order = dict(order_row)

                # Check origin condition; if order moved manually, cancel stale job cleanly
                if not _matches_origin_condition(job_type, order):
                    await session.execute(
                        text(
                            """
                            UPDATE public.scheduled_jobs
                            SET status = 'CANCELLED',
                                cancelled_at = :ts
                            WHERE id = :job_id
                            """
                        ),
                        {"job_id": candidate.id, "ts": ts},
                    )
                    return TimerJobOutcome(
                        job_id=candidate.id,
                        order_id=candidate.order_id,
                        job_type=job_type,
                        outcome="CANCELLED_STALE",
                    )

                sibling_job_ids = [
                    r["id"]
                    for r in locked_jobs
                    if r["id"] != candidate.id and r["status"] == "PENDING"
                ]

                handler = (
                    handler_overrides.get(job_type)
                    if handler_overrides and job_type in handler_overrides
                    else _JOB_HANDLERS[job_type]
                )

                await handler(session, order, target_job, sibling_job_ids, ts)

                await session.execute(
                    text(
                        """
                        UPDATE public.scheduled_jobs
                        SET status = 'EXECUTED',
                            executed_at = :ts
                        WHERE id = :job_id
                        """
                    ),
                    {"job_id": candidate.id, "ts": ts},
                )

                return TimerJobOutcome(
                    job_id=candidate.id,
                    order_id=candidate.order_id,
                    job_type=job_type,
                    outcome="EXECUTED",
                )
    except Exception as exc:
        # Tx 1 has been rolled back by `async with session.begin():`
        sqlstate = _extract_sqlstate(exc)
        error_text = _truncate_error(exc)

        if sqlstate == UNIQUE_VIOLATION_SQLSTATE:
            return await _classify_23505_and_resolve(
                session_factory,
                job_id=candidate.id,
                order_id=candidate.order_id,
                job_type=candidate.job_type,
                now_utc=ts,
                exc=exc,
                error_text=error_text,
            )

        is_permanent = not _is_retryable_exception(exc, sqlstate)
        return await _record_failure_tx2(
            session_factory,
            job_id=candidate.id,
            order_id=candidate.order_id,
            job_type=candidate.job_type,
            now_utc=ts,
            sqlstate=sqlstate,
            error_text=error_text,
            force_permanent=is_permanent,
        )


async def run_timer_poll_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    batch_size: int = 50,
    now_fn: Callable[[], datetime] | None = None,
    handler_overrides: Mapping[str, TimerHandler] | None = None,
) -> list[TimerJobOutcome]:
    """Run one full `Tx 0` discovery + per-candidate `Tx 1` execution cycle."""
    ts = _utc_now(now_fn)
    candidates = await discover_due_jobs(session_factory, limit=batch_size, now_utc=ts)
    outcomes: list[TimerJobOutcome] = []
    for candidate in candidates:
        outcome = await process_timer_job(
            session_factory,
            candidate,
            now_fn=now_fn if now_fn is not None else (lambda _ts=ts: _ts),
            handler_overrides=handler_overrides,
        )
        outcomes.append(outcome)
    return outcomes
