"""Order lifecycle transitions for Milestone 5a: accept, reject, start-preparing,
ready-for-pickup, dispatch, and customer free cancel (`06` §8.1, §8.3).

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
from typing import Any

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

_OP07_GRACE_MINUTES = 15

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
    """Customer free cancellation (Branch A) with atomic 1-to-1 stock restoration (`06` §8.3)."""
    ts = _ensure_utc(now_utc)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")

    # Idempotent replay
    if order["order_status"] == "CANCELLED" and order["cancellation_actor"] == "CUSTOMER":
        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    is_missed_slot_delivery = (
        order["fulfilment_type"] == "DELIVERY"
        and order["delivery_status"] == "MISSED_SLOT_REVISED_ETA"
    )
    is_pre_prep = order["order_status"] in _BRANCH_A_FREE_CANCEL_STATES

    if not (is_pre_prep or is_missed_slot_delivery):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Order cannot be freely cancelled from state {order['order_status']}.",
        )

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
