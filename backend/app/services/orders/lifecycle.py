"""Order lifecycle transitions for Milestones 5a & 5b:
accept, reject, start-preparing, ready-for-pickup, dispatch, handover,
failed-handover, customer cancel (Branch A & B), prep-cancel respond,
seller emergency-cancel, and customer confirm-received (`06` §8.1, §8.3).

Every mutation runs inside the caller's single READ COMMITTED transaction and
strictly obeys the canonical lock order `3 → 4 → 5 → 6`:
  Rank 3: `orders` (`FOR UPDATE OF o`)
  Rank 4: `scheduled_jobs` (`FOR UPDATE`, cancelling superseded pending timers)
  Rank 5: `seller_listings` (`ORDER BY id ASC FOR UPDATE`)
  Rank 6: `stock_movements` (via reversal validation trigger on `RESTORE`/`RESTORE_ADJUST`)
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, assert_owner
from app.core.errors import AppError
from app.schemas.orders import CustomerOrderDetailResponse, SellerOrderDetailResponse
from app.services.order_events import (
    NotificationSpec,
    ScheduledJobSpec,
    cancel_pending_jobs,
    emit_order_event,
)
from app.services.orders.stock import reserve_order_stock, restore_order_stock
from app.services.orders.views import get_customer_order_detail, get_seller_order_detail
from app.services.storage import is_safe_storage_path

_TWO_DP = Decimal("0.01")
_OP07_GRACE_MINUTES = 15
_ISSUE_WINDOW_HOURS = 2
_PREP_CANCEL_SELLER_MINUTES = 5
_PREP_CANCEL_ADMIN_MINUTES = 20
_PICKUP_NOSHOW_HOURS = 2

_BLOCKING_SUB_WORKFLOW_STATES: frozenset[str] = frozenset(
    {
        "MODIFICATION_REQUESTED",
        "PREP_CANCEL_REQUESTED",
        "ADMIN_ESCALATED",
    }
)

_BRANCH_A_FREE_CANCEL_STATES: frozenset[str] = frozenset(
    {
        "PLACED",
        "ACCEPTED",
        "MODIFICATION_REQUESTED",
        "AWAITING_CUSTOMER_ITEM_APPROVAL",
    }
)


def _ensure_utc(dt: datetime | None) -> datetime:
    ts = dt or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _normalize_dt_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _require_verified_active_seller(current_user: CurrentUser) -> uuid.UUID:
    if current_user.seller_id is None:
        raise AppError(403, "FORBIDDEN_ROLE", "Seller role and profile are required.")
    if current_user.seller_status != "VERIFIED_ACTIVE":
        raise AppError(
            403,
            "SELLER_NOT_VERIFIED_ACTIVE",
            "Seller account must be VERIFIED_ACTIVE to perform order actions.",
        )
    return current_user.seller_id


async def _lock_order_for_update(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> dict[str, Any]:
    """Acquire Rank 3 lock on `orders` ONLY (`FOR UPDATE OF o`) without locking `seller_profiles`."""
    row = (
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
            {"order_id": order_id},
        )
    ).mappings().first()

    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")
    return dict(row)


async def accept_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    eta_minutes: int | None,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller accepts a `PLACED` order, atomically reserving NUMERICAL stock (`06` §8.1)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    # Idempotent replay
    if order["order_status"] == "ACCEPTED" and order["stock_reserved_at"] is not None:
        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    if order["order_status"] != "PLACED":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot accept order from state {order['order_status']}.",
        )

    if (
        order["fulfilment_type"] == "DELIVERY"
        and order["schedule_type"] == "IMMEDIATE"
        and eta_minutes is None
    ):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "eta_minutes is required for immediate delivery orders.",
            details={"reason": "ETA_MINUTES_REQUIRED"},
        )

    promised_eta_at: datetime | None = None
    if order["fulfilment_type"] == "DELIVERY" and eta_minutes is not None:
        promised_eta_at = ts + timedelta(minutes=eta_minutes)

    # Rank 4 BEFORE Rank 5: cancel OP01_SELLER_RESPONSE
    await cancel_pending_jobs(
        session,
        order_id=order_id,
        job_types=("OP01_SELLER_RESPONSE",),
        now_utc=ts,
    )

    # Rank 5 -> 6: reserve NUMERICAL stock in deterministic listing_id ASC order
    await reserve_order_stock(
        session,
        order_id=order_id,
        seller_id=seller_id,
        now_utc=ts,
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'ACCEPTED',
                payment_status = 'COD_PENDING',
                delivery_status = 'NOT_STARTED',
                accepted_at = :ts,
                stock_reserved_at = :ts,
                promised_eta_at = :promised_eta_at,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "ts": ts,
            "promised_eta_at": promised_eta_at,
        },
    )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    schedule_jobs: tuple[ScheduledJobSpec, ...] = ()
    if order["fulfilment_type"] == "DELIVERY":
        deadline_base = promised_eta_at or _normalize_dt_utc(order["scheduled_slot_end"])
        if deadline_base is not None:
            schedule_jobs = (
                ScheduledJobSpec(
                    job_type="OP07_MISSED_SLOT_CHECK",
                    run_at=deadline_base + timedelta(minutes=_OP07_GRACE_MINUTES),
                    payload_json={"order_number": order_number},
                ),
            )

    # cancel_job_types=None because Rank 4 already executed before Rank 5
    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="ACCEPTED",
        from_payment_status=order["payment_status"],
        to_payment_status="COD_PENDING",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="NOT_STARTED",
        actor_user_id=current_user.id,
        actor_role="seller",
        cancel_job_types=None,
        schedule_jobs=schedule_jobs,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_ACCEPTED",
                event_seq=1,
                title_en="Order Accepted",
                title_ur="آرڈر قبول کر لیا گیا",
                body_en=f"Your order {order_number} has been accepted by {shop_en}.",
                body_ur=f"آپ کا آرڈر {order_number} دکان {shop_ur} نے قبول کر لیا ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def reject_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    reason: str,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller rejects a `PLACED` order with a required reason (`06` §8.1)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    if order["order_status"] == "REJECTED":
        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    if order["order_status"] != "PLACED":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot reject order from state {order['order_status']}.",
        )

    await cancel_pending_jobs(
        session,
        order_id=order_id,
        job_types=("OP01_SELLER_RESPONSE",),
        now_utc=ts,
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'REJECTED',
                payment_status = 'NOT_APPLICABLE_CANCELLED',
                delivery_status = 'NOT_FULFILLED_CANCELLED',
                cancellation_actor = 'SELLER',
                cancellation_reason_code = NULL,
                cancellation_note = :reason,
                cancelled_at = :ts,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "reason": reason,
            "ts": ts,
        },
    )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="REJECTED",
        from_payment_status=order["payment_status"],
        to_payment_status="NOT_APPLICABLE_CANCELLED",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="NOT_FULFILLED_CANCELLED",
        actor_user_id=current_user.id,
        actor_role="seller",
        note=reason,
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_REJECTED",
                event_seq=1,
                title_en="Order Rejected",
                title_ur="آرڈر مسترد کر دیا گیا",
                body_en=f"Your order {order_number} was rejected by {shop_en}: {reason}",
                body_ur=f"آپ کا آرڈر {order_number} دکان {shop_ur} نے مسترد کر دیا: {reason}",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def start_preparing_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller moves an `ACCEPTED` order to `PREPARING` (`06` §8.1)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    if order["order_status"] in _BLOCKING_SUB_WORKFLOW_STATES:
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Cannot start preparing while order is in {order['order_status']}.",
        )

    if order["order_status"] == "PREPARING":
        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    if order["order_status"] != "ACCEPTED":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot start preparing order from state {order['order_status']}.",
        )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'PREPARING',
                preparing_started_at = :ts,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": ts},
    )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="PREPARING",
        from_payment_status=order["payment_status"],
        to_payment_status="COD_PENDING",
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=current_user.id,
        actor_role="seller",
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_PREPARING",
                event_seq=1,
                title_en="Order Being Prepared",
                title_ur="آرڈر تیار کیا جا رہا ہے",
                body_en=f"{shop_en} has started preparing your order {order_number}.",
                body_ur=f"{shop_ur} نے آپ کا آرڈر {order_number} تیار کرنا شروع کر دیا ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def mark_ready_for_pickup(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller marks a `PICKUP` order in `PREPARING` as `READY_FOR_PICKUP` (`06` §8.1)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    if order["order_status"] in _BLOCKING_SUB_WORKFLOW_STATES:
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Cannot mark ready for pickup while order is in {order['order_status']}.",
        )

    if order["fulfilment_type"] != "PICKUP":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Only PICKUP orders can be marked ready for pickup.",
        )

    if order["order_status"] == "READY_FOR_PICKUP":
        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    if order["order_status"] != "PREPARING":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot mark ready for pickup from state {order['order_status']}.",
        )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'READY_FOR_PICKUP',
                delivery_status = 'AWAITING_PICKUP',
                ready_for_pickup_at = :ts,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": ts},
    )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="READY_FOR_PICKUP",
        from_payment_status=order["payment_status"],
        to_payment_status="COD_PENDING",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="AWAITING_PICKUP",
        actor_user_id=current_user.id,
        actor_role="seller",
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_READY_FOR_PICKUP",
                event_seq=1,
                title_en="Order Ready for Pickup",
                title_ur="آرڈر پک اپ کے لیے تیار ہے",
                body_en=f"Your order {order_number} is ready for pickup at {shop_en}.",
                body_ur=f"آپ کا آرڈر {order_number} دکان {shop_ur} پر پک اپ کے لیے تیار ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def dispatch_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    revised_eta_minutes: int | None,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller dispatches a `DELIVERY` order in `PREPARING` to `OUT_FOR_DELIVERY` (`06` §8.1)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    if order["order_status"] in _BLOCKING_SUB_WORKFLOW_STATES:
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Cannot dispatch order while order is in {order['order_status']}.",
        )

    if order["fulfilment_type"] != "DELIVERY":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Only DELIVERY orders can be dispatched.",
        )

    if (
        order["order_status"] == "OUT_FOR_DELIVERY"
        and order["delivery_status"] == "DISPATCHED_BY_SELLER"
        and revised_eta_minutes is None
    ):
        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    if order["order_status"] != "PREPARING":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot dispatch order from state {order['order_status']}.",
        )

    order_number: str = order["order_number"]
    new_revised_eta_at: datetime | None = _normalize_dt_utc(order["revised_eta_at"])
    schedule_jobs: tuple[ScheduledJobSpec, ...] = ()

    if revised_eta_minutes is not None:
        if order["delivery_status"] != "MISSED_SLOT_REVISED_ETA":
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "revised_eta_minutes is only applicable when delivery_status is MISSED_SLOT_REVISED_ETA.",
                details={"reason": "REVISED_ETA_NOT_APPLICABLE"},
            )
        if int(order["missed_slot_flag_count"]) >= 2:
            raise AppError(
                409,
                "MISSED_SLOT_MAX_FLAGS_REACHED",
                "Maximum missed-slot revisions (2) have been reached.",
            )
        new_revised_eta_at = ts + timedelta(minutes=revised_eta_minutes)
        await cancel_pending_jobs(
            session,
            order_id=order_id,
            job_types=("OP07_MISSED_SLOT_CHECK",),
            now_utc=ts,
        )
        schedule_jobs = (
            ScheduledJobSpec(
                job_type="OP07_MISSED_SLOT_CHECK",
                run_at=new_revised_eta_at + timedelta(minutes=_OP07_GRACE_MINUTES),
                payload_json={"order_number": order_number},
            ),
        )
    elif (
        order["delivery_status"] == "MISSED_SLOT_REVISED_ETA"
        and int(order["missed_slot_flag_count"]) < 2
    ):
        existing_op07 = (
            await session.execute(
                text(
                    """
                    SELECT id
                    FROM public.scheduled_jobs
                    WHERE order_id = :order_id
                      AND job_type = 'OP07_MISSED_SLOT_CHECK'
                      AND status = 'PENDING'
                    FOR UPDATE
                    """
                ),
                {"order_id": order_id},
            )
        ).scalar_one_or_none()

        if existing_op07 is None:
            base_dt = (
                _normalize_dt_utc(order["revised_eta_at"])
                or _normalize_dt_utc(order["promised_eta_at"])
                or _normalize_dt_utc(order["scheduled_slot_end"])
            )
            if base_dt is not None:
                target_run_at = base_dt + timedelta(minutes=_OP07_GRACE_MINUTES)
                if target_run_at > ts:
                    schedule_jobs = (
                        ScheduledJobSpec(
                            job_type="OP07_MISSED_SLOT_CHECK",
                            run_at=target_run_at,
                            payload_json={"order_number": order_number},
                        ),
                    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'OUT_FOR_DELIVERY',
                delivery_status = 'DISPATCHED_BY_SELLER',
                dispatched_at = :ts,
                revised_eta_at = :revised_eta_at,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "ts": ts,
            "revised_eta_at": new_revised_eta_at,
        },
    )

    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="OUT_FOR_DELIVERY",
        from_payment_status=order["payment_status"],
        to_payment_status="COD_PENDING",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="DISPATCHED_BY_SELLER",
        actor_user_id=current_user.id,
        actor_role="seller",
        cancel_job_types=None,
        schedule_jobs=schedule_jobs,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_OUT_FOR_DELIVERY",
                event_seq=1,
                title_en="Order Out for Delivery",
                title_ur="آرڈر ڈیلیوری کے لیے روانہ ہو گیا",
                body_en=f"Your order {order_number} from {shop_en} is out for delivery.",
                body_ur=f"دکان {shop_ur} سے آپ کا آرڈر {order_number} ڈیلیوری کے لیے روانہ ہو گیا ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def cancel_order_customer(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    note: str | None,
    now_utc: datetime | None = None,
) -> CustomerOrderDetailResponse:
    """Customer cancellation — Branch A (free cancel) and Branch B (prep/pickup cancel request) (`06` §8.3)."""
    ts = _ensure_utc(now_utc)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")

    # Idempotent replay for Branch A
    if order["order_status"] == "CANCELLED" and order["cancellation_actor"] == "CUSTOMER":
        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    is_missed_slot_delivery = (
        order["fulfilment_type"] == "DELIVERY"
        and order["delivery_status"] == "MISSED_SLOT_REVISED_ETA"
    )
    is_pre_prep = order["order_status"] in _BRANCH_A_FREE_CANCEL_STATES

    # Branch A — Free Cancel (checked first, including OUT_FOR_DELIVERY + MISSED_SLOT_REVISED_ETA)
    if is_pre_prep or is_missed_slot_delivery:
        reason_code = (
            "CUS_MISSED_DELIVERY_SLOT"
            if is_missed_slot_delivery
            else "CUS_CHANGED_MIND_PRE_PREP"
        )

        # Rank 4 BEFORE Rank 5: cancel all pending timers
        await cancel_pending_jobs(
            session,
            order_id=order_id,
            job_types=None,
            now_utc=ts,
        )

        # Cancel any pending proposals on this order
        await session.execute(
            text(
                """
                UPDATE public.order_change_proposals
                SET status = 'CANCELLED',
                    responded_at = :ts
                WHERE order_id = :order_id
                  AND status = 'PENDING'
                """
            ),
            {"order_id": order_id, "ts": ts},
        )

        # Rank 5 -> 6: restore reserved stock strictly 1-to-1 if reserved and not yet restored
        new_stock_restored_at = order["stock_restored_at"]
        if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
            await restore_order_stock(
                session,
                order_id=order_id,
                seller_id=order["seller_id"],
                now_utc=ts,
            )
            new_stock_restored_at = ts

        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'CANCELLED',
                    payment_status = 'NOT_APPLICABLE_CANCELLED',
                    delivery_status = 'NOT_FULFILLED_CANCELLED',
                    cancellation_actor = 'CUSTOMER',
                    cancellation_reason_code = :reason_code,
                    cancellation_note = :note,
                    cancelled_at = :ts,
                    stock_restored_at = :stock_restored_at,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "reason_code": reason_code,
                "note": note,
                "ts": ts,
                "stock_restored_at": new_stock_restored_at,
            },
        )

        order_number: str = order["order_number"]

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status=order["order_status"],
            to_order_status="CANCELLED",
            from_payment_status=order["payment_status"],
            to_payment_status="NOT_APPLICABLE_CANCELLED",
            from_delivery_status=order["delivery_status"],
            to_delivery_status="NOT_FULFILLED_CANCELLED",
            actor_user_id=customer_id,
            actor_role="customer",
            reason_code=reason_code,
            note=note,
            cancel_job_types=None,
            notifications=(
                NotificationSpec(
                    user_id=order["seller_user_id"],
                    target_role="seller",
                    event_type="ORDER_CANCELLED",
                    event_seq=1,
                    title_en="Order Cancelled by Customer",
                    title_ur="کسٹمر نے آرڈر منسوخ کر دیا",
                    body_en=f"Order {order_number} was cancelled by the customer.",
                    body_ur=f"کسٹمر نے آرڈر {order_number} منسوخ کر دیا ہے۔",
                    deep_link_route=f"/seller/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )

        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    # Active prep-cancel / admin escalation sub-workflow blocks another cancel request
    if order["order_status"] in ("PREP_CANCEL_REQUESTED", "ADMIN_ESCALATED"):
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Order already has an active cancellation workflow ({order['order_status']}).",
        )

    # Branch B — Prep / Packed-Pickup Cancel Request (PREPARING or READY_FOR_PICKUP)
    if order["order_status"] in ("PREPARING", "READY_FOR_PICKUP"):
        if bool(order["prep_cancel_used"]):
            raise AppError(
                409,
                "PREP_CANCEL_ALREADY_USED",
                "Preparation-stage cancellation can only be requested once per order.",
            )

        origin_state: str = order["order_status"]
        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'PREP_CANCEL_REQUESTED',
                    prep_cancel_used = TRUE,
                    prep_cancel_origin_state = :origin_state,
                    prep_cancel_requested_at = :ts,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "origin_state": origin_state,
                "ts": ts,
            },
        )

        # Pause 60s escalation monitor while prep-cancel is pending
        await session.execute(
            text(
                """
                INSERT INTO public.order_monitor_states (
                    order_id,
                    escalation_paused_at,
                    updated_at
                )
                VALUES (:order_id, :ts, :ts)
                ON CONFLICT (order_id) DO UPDATE
                SET escalation_paused_at = :ts,
                    updated_at = :ts
                """
            ),
            {"order_id": order_id, "ts": ts},
        )

        order_number = order["order_number"]
        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status=origin_state,
            to_order_status="PREP_CANCEL_REQUESTED",
            from_payment_status=order["payment_status"],
            to_payment_status=order["payment_status"],
            from_delivery_status=order["delivery_status"],
            to_delivery_status=order["delivery_status"],
            actor_user_id=customer_id,
            actor_role="customer",
            note=note,
            cancel_job_types=None,
            schedule_jobs=(
                ScheduledJobSpec(
                    job_type="OP03_PREP_CANCEL_SELLER",
                    run_at=ts + timedelta(minutes=_PREP_CANCEL_SELLER_MINUTES),
                    payload_json={"order_number": order_number},
                ),
            ),
            notifications=(
                NotificationSpec(
                    user_id=order["seller_user_id"],
                    target_role="seller",
                    event_type="ORDER_PREP_CANCEL_REQUESTED",
                    event_seq=1,
                    title_en="Cancellation Requested",
                    title_ur="آرڈر منسوخی کی درخواست",
                    body_en=f"Customer requested to cancel order {order_number}. Please respond within 5 minutes.",
                    body_ur=f"کسٹمر نے آرڈر {order_number} منسوخ کرنے کی درخواست کی ہے۔ براہ کرم 5 منٹ میں جواب دیں۔",
                    deep_link_route=f"/seller/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )

        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    raise AppError(
        409,
        "INVALID_STATE_TRANSITION",
        f"Order cannot be cancelled from state {order['order_status']}.",
    )


def _validate_cod_handover_payload(
    *,
    cash_received: bool,
    collected_cash_pkr: Decimal,
    total_cod_due_pkr: Decimal,
    discrepancy_note: str | None,
) -> None:
    """Enforce deterministic COD handover payload matrix (`06` §8.1)."""
    if cash_received:
        if collected_cash_pkr != total_cod_due_pkr:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "collected_cash_pkr must equal total_cod_due_pkr when cash_received is true.",
                details={
                    "reason": "COD_AMOUNT_MISMATCH",
                    "expected_cash_pkr": str(total_cod_due_pkr),
                    "collected_cash_pkr": str(collected_cash_pkr),
                },
            )
        if discrepancy_note is not None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "discrepancy_note is not allowed when cash_received is true.",
                details={"reason": "DISCREPANCY_NOTE_NOT_ALLOWED_WHEN_CASH_RECEIVED"},
            )
    else:
        if collected_cash_pkr == total_cod_due_pkr:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "collected_cash_pkr cannot equal total_cod_due_pkr when cash_received is false.",
                details={
                    "reason": "COD_DISCREPANCY_AMOUNT_CANNOT_EQUAL_DUE",
                    "expected_cash_pkr": str(total_cod_due_pkr),
                    "collected_cash_pkr": str(collected_cash_pkr),
                },
            )
        if discrepancy_note is None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "discrepancy_note is required when cash_received is false.",
                details={"reason": "DISCREPANCY_NOTE_REQUIRED"},
            )


async def handover_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    cash_received: bool,
    collected_cash_pkr: Decimal,
    discrepancy_note: str | None,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller records order handover and COD outcome (`06` §8.1)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    if order["order_status"] in _BLOCKING_SUB_WORKFLOW_STATES:
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Cannot hand over order while order is in {order['order_status']}.",
        )

    total_due = Decimal(order["total_cod_due_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    collected = collected_cash_pkr.quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    # Idempotent replay on DELIVERED_PENDING_CONFIRM
    if order["order_status"] == "DELIVERED_PENDING_CONFIRM":
        _validate_cod_handover_payload(
            cash_received=cash_received,
            collected_cash_pkr=collected,
            total_cod_due_pkr=total_due,
            discrepancy_note=discrepancy_note,
        )
        expected_payment_status = "COD_COLLECTED" if cash_received else "DISCREPANCY_REPORTED"
        existing_collected = (
            Decimal(order["collected_cash_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            if order["collected_cash_pkr"] is not None
            else None
        )
        if (
            order["payment_status"] == expected_payment_status
            and existing_collected == collected
        ):
            if cash_received:
                return await get_seller_order_detail(
                    session, order_id=order_id, seller_id=seller_id, now_utc=ts
                )
            existing_disc = (
                await session.execute(
                    text(
                        """
                        SELECT reported_by_role, claimed_cash_pkr, description
                        FROM public.cod_discrepancies
                        WHERE order_id = :order_id
                        """
                    ),
                    {"order_id": order_id},
                )
            ).mappings().first()
            if (
                existing_disc is not None
                and existing_disc["reported_by_role"] == "seller"
                and Decimal(existing_disc["claimed_cash_pkr"]).quantize(
                    _TWO_DP, rounding=ROUND_HALF_UP
                )
                == collected
                and existing_disc["description"] == discrepancy_note
            ):
                return await get_seller_order_detail(
                    session, order_id=order_id, seller_id=seller_id, now_utc=ts
                )
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Order has already been handed over with a different COD outcome.",
        )

    # Origin state check
    valid_origin = (
        (order["fulfilment_type"] == "PICKUP" and order["order_status"] == "READY_FOR_PICKUP")
        or (
            order["fulfilment_type"] == "DELIVERY"
            and order["order_status"] in ("OUT_FOR_DELIVERY", "DISPATCH_INTERCEPT_REQUESTED")
        )
    )
    if not valid_origin:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot hand over {order['fulfilment_type']} order from state {order['order_status']}.",
        )

    _validate_cod_handover_payload(
        cash_received=cash_received,
        collected_cash_pkr=collected,
        total_cod_due_pkr=total_due,
        discrepancy_note=discrepancy_note,
    )

    target_payment_status = "COD_COLLECTED" if cash_received else "DISCREPANCY_REPORTED"
    issue_window_ends_at = ts + timedelta(hours=_ISSUE_WINDOW_HOURS)

    # Rank 4: cancel superseded delivery/intercept timers
    await cancel_pending_jobs(
        session,
        order_id=order_id,
        job_types=("OP04_DISPATCH_INTERCEPT", "OP07_MISSED_SLOT_CHECK"),
        now_utc=ts,
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'DELIVERED_PENDING_CONFIRM',
                delivery_status = 'HANDED_OVER',
                payment_status = :payment_status,
                handed_over_at = :ts,
                issue_window_ends_at = :issue_window_ends_at,
                collected_cash_pkr = :collected_cash_pkr,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "payment_status": target_payment_status,
            "ts": ts,
            "issue_window_ends_at": issue_window_ends_at,
            "collected_cash_pkr": collected,
        },
    )

    if not cash_received:
        await session.execute(
            text(
                """
                INSERT INTO public.cod_discrepancies (
                    order_id,
                    reported_by,
                    reported_by_role,
                    expected_cash_pkr,
                    claimed_cash_pkr,
                    description,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (
                    :order_id,
                    :reported_by,
                    'seller',
                    :expected_cash_pkr,
                    :claimed_cash_pkr,
                    :description,
                    'DISCREPANCY_REPORTED',
                    :ts,
                    :ts
                )
                """
            ),
            {
                "order_id": order_id,
                "reported_by": current_user.id,
                "expected_cash_pkr": total_due,
                "claimed_cash_pkr": collected,
                "description": discrepancy_note,
                "ts": ts,
            },
        )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    if cash_received:
        notif = NotificationSpec(
            user_id=order["customer_id"],
            target_role="customer",
            event_type="ORDER_HANDED_OVER",
            event_seq=1,
            title_en="Order Handed Over",
            title_ur="آرڈر حوالے کر دیا گیا",
            body_en=f"Your order {order_number} from {shop_en} has been handed over. Please confirm receipt.",
            body_ur=f"دکان {shop_ur} سے آپ کا آرڈر {order_number} حوالے کر دیا گیا ہے۔ براہ کرم وصولی کی تصدیق کریں۔",
            deep_link_route=f"/orders/{order_id}",
            extra_payload={"order_number": order_number},
        )
    else:
        notif = NotificationSpec(
            user_id=order["customer_id"],
            target_role="customer",
            event_type="ORDER_HANDED_OVER_COD_DISCREPANCY",
            event_seq=1,
            title_en="Order Handed Over (COD Discrepancy Logged)",
            title_ur="آرڈر حوالے کیا گیا (رقم میں فرق درج)",
            body_en=f"Your order {order_number} from {shop_en} was handed over with a COD discrepancy reported.",
            body_ur=f"دکان {shop_ur} سے آپ کا آرڈر {order_number} رقم میں فرق کی رپورٹ کے ساتھ حوالے کیا گیا ہے۔",
            deep_link_route=f"/orders/{order_id}",
            extra_payload={"order_number": order_number},
        )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="DELIVERED_PENDING_CONFIRM",
        from_payment_status=order["payment_status"],
        to_payment_status=target_payment_status,
        from_delivery_status=order["delivery_status"],
        to_delivery_status="HANDED_OVER",
        actor_user_id=current_user.id,
        actor_role="seller",
        note=discrepancy_note,
        cancel_job_types=None,
        schedule_jobs=(
            ScheduledJobSpec(
                job_type="OP06_HANDOVER_AUTOCOMPLETE",
                run_at=issue_window_ends_at,
                payload_json={"order_number": order_number},
            ),
        ),
        notifications=(notif,),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def _enforce_pickup_noshow_window(
    session: AsyncSession,
    *,
    order: dict[str, Any],
    ts: datetime,
) -> None:
    """Verify `CUS_PICKUP_NO_SHOW` wait window using city timezone, paused seconds, and shop close."""
    ready_utc = _normalize_dt_utc(order["ready_for_pickup_at"])
    if ready_utc is None:
        raise AppError(
            409,
            "PICKUP_NOSHOW_WINDOW_NOT_MET",
            "Order has no ready_for_pickup_at timestamp.",
        )

    meta = (
        await session.execute(
            text(
                """
                SELECT COALESCE(c.timezone, 'Asia/Karachi') AS city_tz,
                       COALESCE(oms.pickup_paused_seconds, 0) AS pickup_paused_seconds
                FROM public.cities c
                LEFT JOIN public.order_monitor_states oms ON oms.order_id = :order_id
                WHERE c.id = :city_id
                """
            ),
            {"order_id": order["id"], "city_id": order["city_id"]},
        )
    ).mappings().first()

    city_tz_name = meta["city_tz"] if meta is not None else "Asia/Karachi"
    paused_seconds = int(meta["pickup_paused_seconds"]) if meta is not None else 0
    tz = ZoneInfo(city_tz_name)

    ready_local = ready_utc.astimezone(tz)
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
                "seller_id": order["seller_id"],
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

    if ts < required_deadline:
        raise AppError(
            409,
            "PICKUP_NOSHOW_WINDOW_NOT_MET",
            "Pickup no-show cannot be logged before the 2-hour wait window or shop closing time.",
            details={
                "required_at": required_deadline.isoformat(),
                "current_at": ts.isoformat(),
            },
        )


async def fail_handover_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    reason: str,
    note: str,
    evidence_image_path: str | None,
    restore_stock: bool,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller logs a failed handover attempt with optional 1-to-1 stock restore (`06` §8.1)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    if order["order_status"] in _BLOCKING_SUB_WORKFLOW_STATES:
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Cannot log failed handover while order is in {order['order_status']}.",
        )

    if reason == "CUS_PICKUP_NO_SHOW" and order["fulfilment_type"] != "PICKUP":
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "CUS_PICKUP_NO_SHOW is only valid for PICKUP orders.",
            details={"reason": "PICKUP_NO_SHOW_ONLY_FOR_PICKUP"},
        )

    if evidence_image_path is not None:
        expected_prefix = f"orders/{order_id}/"
        remainder = (
            evidence_image_path[len(expected_prefix) :]
            if evidence_image_path.startswith(expected_prefix)
            else ""
        )
        if not remainder or not is_safe_storage_path(remainder):
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "evidence_image_path must be scoped to orders/{order_id}/<filename>.",
                details={"reason": "INVALID_EVIDENCE_IMAGE_PATH"},
            )

    # Idempotent replay on exact match
    if order["order_status"] == "FAILED_HANDOVER":
        restore_matches = (
            True
            if order["stock_reserved_at"] is None
            else ((order["stock_restored_at"] is not None) == restore_stock)
        )
        if (
            order["failed_handover_reason"] == reason
            and order["failed_handover_evidence_note"] == note
            and order["failed_handover_image_path"] == evidence_image_path
            and restore_matches
        ):
            return await get_seller_order_detail(
                session, order_id=order_id, seller_id=seller_id, now_utc=ts
            )
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Order is already in FAILED_HANDOVER with different details.",
        )

    valid_origin = (
        (order["fulfilment_type"] == "PICKUP" and order["order_status"] == "READY_FOR_PICKUP")
        or (
            order["fulfilment_type"] == "DELIVERY"
            and order["order_status"] in ("OUT_FOR_DELIVERY", "DISPATCH_INTERCEPT_REQUESTED")
        )
    )
    if not valid_origin:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot log failed handover for {order['fulfilment_type']} order from state {order['order_status']}.",
        )

    if reason == "CUS_PICKUP_NO_SHOW":
        await _enforce_pickup_noshow_window(session, order=order, ts=ts)

    # Rank 4 BEFORE Rank 5: cancel all pending jobs
    await cancel_pending_jobs(
        session,
        order_id=order_id,
        job_types=None,
        now_utc=ts,
    )

    # Rank 5 -> 6: restore stock ONLY if seller opted in
    new_stock_restored_at = order["stock_restored_at"]
    if (
        restore_stock
        and order["stock_reserved_at"] is not None
        and order["stock_restored_at"] is None
    ):
        await restore_order_stock(
            session,
            order_id=order_id,
            seller_id=seller_id,
            now_utc=ts,
        )
        new_stock_restored_at = ts

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'FAILED_HANDOVER',
                payment_status = 'NOT_APPLICABLE_CANCELLED',
                delivery_status = 'FAILED_ATTEMPT',
                failed_handover_at = :ts,
                failed_handover_reason = :reason,
                failed_handover_evidence_note = :note,
                failed_handover_image_path = :evidence_image_path,
                failed_handover_admin_status = 'PENDING_REVIEW',
                stock_restored_at = :stock_restored_at,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "ts": ts,
            "reason": reason,
            "note": note,
            "evidence_image_path": evidence_image_path,
            "stock_restored_at": new_stock_restored_at,
        },
    )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="FAILED_HANDOVER",
        from_payment_status=order["payment_status"],
        to_payment_status="NOT_APPLICABLE_CANCELLED",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="FAILED_ATTEMPT",
        actor_user_id=current_user.id,
        actor_role="seller",
        reason_code=reason,
        note=note,
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_FAILED_HANDOVER",
                event_seq=1,
                title_en="Order Handover Failed",
                title_ur="آرڈر کی حوالگی ناکام ہو گئی",
                body_en=f"Handover failed for order {order_number} from {shop_en}.",
                body_ur=f"دکان {shop_ur} سے آرڈر {order_number} کی حوالگی ناکام ہو گئی ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number, "reason": reason},
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def respond_prep_cancel_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    decision: str,
    note: str | None,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller accepts or rejects a customer's prep-stage cancellation request (`06` §8.3)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    # Idempotent replay
    if (
        decision == "ACCEPT"
        and order["order_status"] == "CANCELLED"
        and order["cancellation_reason_code"] == "CUS_PREP_CANCEL_APPROVED"
        and order["cancellation_note"] == note
    ):
        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )
    if decision == "REJECT" and order["order_status"] == "ADMIN_ESCALATED":
        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    if order["order_status"] != "PREP_CANCEL_REQUESTED":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot respond to prep-cancel from state {order['order_status']}.",
        )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    if decision == "ACCEPT":
        # Rank 4 BEFORE Rank 5: cancel all pending jobs
        await cancel_pending_jobs(
            session,
            order_id=order_id,
            job_types=None,
            now_utc=ts,
        )

        # Rank 5 -> 6: restore reserved stock strictly 1-to-1
        new_stock_restored_at = order["stock_restored_at"]
        if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
            await restore_order_stock(
                session,
                order_id=order_id,
                seller_id=seller_id,
                now_utc=ts,
            )
            new_stock_restored_at = ts

        # Clear monitor pause if a row exists
        await session.execute(
            text(
                """
                UPDATE public.order_monitor_states
                SET escalation_paused_at = NULL,
                    updated_at = :ts
                WHERE order_id = :order_id
                """
            ),
            {"order_id": order_id, "ts": ts},
        )

        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'CANCELLED',
                    payment_status = 'NOT_APPLICABLE_CANCELLED',
                    delivery_status = 'NOT_FULFILLED_CANCELLED',
                    cancellation_actor = 'CUSTOMER',
                    cancellation_reason_code = 'CUS_PREP_CANCEL_APPROVED',
                    cancellation_note = :note,
                    cancelled_at = :ts,
                    stock_restored_at = :stock_restored_at,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "note": note,
                "ts": ts,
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
            actor_user_id=current_user.id,
            actor_role="seller",
            reason_code="CUS_PREP_CANCEL_APPROVED",
            note=note,
            cancel_job_types=None,
            notifications=(
                NotificationSpec(
                    user_id=order["customer_id"],
                    target_role="customer",
                    event_type="ORDER_PREP_CANCEL_ACCEPTED",
                    event_seq=1,
                    title_en="Cancellation Approved",
                    title_ur="منسوخی کی درخواست منظور ہو گئی",
                    body_en=f"{shop_en} approved your cancellation request for order {order_number}.",
                    body_ur=f"{shop_ur} نے آپ کے آرڈر {order_number} کی منسوخی کی درخواست منظور کر لی ہے۔",
                    deep_link_route=f"/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )
    else:
        # REJECT -> ADMIN_ESCALATED
        await cancel_pending_jobs(
            session,
            order_id=order_id,
            job_types=("OP03_PREP_CANCEL_SELLER",),
            now_utc=ts,
        )

        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'ADMIN_ESCALATED',
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {"order_id": order_id, "ts": ts},
        )

        req_at = _normalize_dt_utc(order["prep_cancel_requested_at"]) or ts
        admin_run_at = req_at + timedelta(minutes=_PREP_CANCEL_ADMIN_MINUTES)

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status=order["order_status"],
            to_order_status="ADMIN_ESCALATED",
            from_payment_status=order["payment_status"],
            to_payment_status=order["payment_status"],
            from_delivery_status=order["delivery_status"],
            to_delivery_status=order["delivery_status"],
            actor_user_id=current_user.id,
            actor_role="seller",
            note=note,
            cancel_job_types=None,
            schedule_jobs=(
                ScheduledJobSpec(
                    job_type="OP03_PREP_CANCEL_ADMIN",
                    run_at=admin_run_at,
                    payload_json={"order_number": order_number},
                ),
            ),
            notifications=(
                NotificationSpec(
                    user_id=order["customer_id"],
                    target_role="customer",
                    event_type="ORDER_PREP_CANCEL_ESCALATED",
                    event_seq=1,
                    title_en="Cancellation Escalated to Support",
                    title_ur="منسوخی کی درخواست ایڈمن کو بھیج دی گئی",
                    body_en=f"{shop_en} rejected your cancellation request for order {order_number}; our support team is reviewing it.",
                    body_ur=f"{shop_ur} نے آرڈر {order_number} کی منسوخی کی درخواست مسترد کر دی ہے؛ ہماری سپورٹ ٹیم اس کا جائزہ لے رہی ہے۔",
                    deep_link_route=f"/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def emergency_cancel_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    reason_code: str,
    note: str,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller emergency cancellation from ACCEPTED or PREPARING with 1-to-1 stock restore (`06` §8.3)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    if order["order_status"] in _BLOCKING_SUB_WORKFLOW_STATES:
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Cannot emergency-cancel order while order is in {order['order_status']}.",
        )

    # Idempotent replay on exact match
    if order["order_status"] == "CANCELLED" and order["cancellation_actor"] == "SELLER":
        if (
            order["cancellation_reason_code"] == reason_code
            and order["cancellation_note"] == note
        ):
            return await get_seller_order_detail(
                session, order_id=order_id, seller_id=seller_id, now_utc=ts
            )
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Order is already cancelled with different details.",
        )

    if order["order_status"] not in ("ACCEPTED", "PREPARING"):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot emergency-cancel order from state {order['order_status']}.",
        )

    # Rank 4 BEFORE Rank 5: cancel all pending jobs
    await cancel_pending_jobs(
        session,
        order_id=order_id,
        job_types=None,
        now_utc=ts,
    )

    # Cancel any pending proposals
    await session.execute(
        text(
            """
            UPDATE public.order_change_proposals
            SET status = 'CANCELLED',
                responded_at = :ts
            WHERE order_id = :order_id
              AND status = 'PENDING'
            """
        ),
        {"order_id": order_id, "ts": ts},
    )

    # Rank 5 -> 6: restore reserved stock strictly 1-to-1
    new_stock_restored_at = order["stock_restored_at"]
    if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
        await restore_order_stock(
            session,
            order_id=order_id,
            seller_id=seller_id,
            now_utc=ts,
        )
        new_stock_restored_at = ts

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'CANCELLED',
                payment_status = 'NOT_APPLICABLE_CANCELLED',
                delivery_status = 'NOT_FULFILLED_CANCELLED',
                cancellation_actor = 'SELLER',
                cancellation_reason_code = :reason_code,
                cancellation_note = :note,
                cancelled_at = :ts,
                stock_restored_at = :stock_restored_at,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "reason_code": reason_code,
            "note": note,
            "ts": ts,
            "stock_restored_at": new_stock_restored_at,
        },
    )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="CANCELLED",
        from_payment_status=order["payment_status"],
        to_payment_status="NOT_APPLICABLE_CANCELLED",
        from_delivery_status=order["delivery_status"],
        to_delivery_status="NOT_FULFILLED_CANCELLED",
        actor_user_id=current_user.id,
        actor_role="seller",
        reason_code=reason_code,
        note=note,
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_EMERGENCY_CANCELLED",
                event_seq=1,
                title_en="Order Cancelled by Seller",
                title_ur="دکاندار نے آرڈر منسوخ کر دیا",
                body_en=f"Your order {order_number} was cancelled by {shop_en}: {note}",
                body_ur=f"آپ کا آرڈر {order_number} دکان {shop_ur} نے منسوخ کر دیا: {note}",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number, "reason_code": reason_code},
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def confirm_order_received(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    now_utc: datetime | None = None,
) -> CustomerOrderDetailResponse:
    """Customer confirms order receipt (`DELIVERED_PENDING_CONFIRM -> COMPLETED`), preserving issue window (`06` §8.3)."""
    ts = _ensure_utc(now_utc)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")

    # Idempotent replay
    if order["order_status"] == "COMPLETED":
        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    if order["order_status"] != "DELIVERED_PENDING_CONFIRM":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot confirm receipt from state {order['order_status']}.",
        )

    # Keep issue_window_ends_at, payment_status, delivery_status, and OP06_HANDOVER_AUTOCOMPLETE untouched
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
        {"order_id": order_id, "ts": ts},
    )

    order_number: str = order["order_number"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status="COMPLETED",
        from_payment_status=order["payment_status"],
        to_payment_status=order["payment_status"],
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=customer_id,
        actor_role="customer",
        cancel_job_types=None,
        schedule_jobs=(),
        notifications=(
            NotificationSpec(
                user_id=order["seller_user_id"],
                target_role="seller",
                event_type="ORDER_COMPLETED",
                event_seq=1,
                title_en="Order Confirmed by Customer",
                title_ur="کسٹمر نے آرڈر کی وصولی کی تصدیق کر دی",
                body_en=f"Customer confirmed receipt of order {order_number}.",
                body_ur=f"کسٹمر نے آرڈر {order_number} کی وصولی کی تصدیق کر دی ہے۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=ts,
    )

    return await get_customer_order_detail(
        session, order_id=order_id, customer_id=customer_id, now_utc=ts
    )
