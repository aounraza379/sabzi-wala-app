"""OP-05 Unavailable Items handling & customer approval workflow (`06` §8.2).

Every mutation runs inside the caller's single READ COMMITTED transaction and
strictly obeys the canonical lock order `3 -> 4 -> 5 -> 6`:
  Rank 3: `orders` (`FOR UPDATE OF o`)
  Rank 4: `scheduled_jobs` (`ORDER BY id ASC FOR UPDATE`)
  Rank 5: `seller_listings` (`ORDER BY id ASC FOR UPDATE` / `FOR SHARE`)
  Rank 6: `stock_movements` (via reversal validation trigger on `RESTORE`/`RESTORE_ADJUST`)
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, assert_owner
from app.core.errors import AppError
from app.schemas.orders import (
    CustomerOrderDetailResponse,
    OrderUnavailableItemsRequest,
    SellerOrderDetailResponse,
    UnavailableProposalDecision,
)
from app.services.order_events import (
    NotificationSpec,
    ScheduledJobSpec,
    cancel_pending_jobs,
    emit_order_event,
)
from app.services.orders.lifecycle import (
    _ensure_utc,
    _lock_order_for_update,
    _normalize_dt_utc,
    _require_verified_active_seller,
)
from app.services.orders.stock import (
    adjust_locked_order_stock,
    fetch_unreversed_order_reservations,
    lock_seller_listings_for_update,
    reserve_locked_order_stock,
    reserve_order_stock,
    restore_order_stock,
)
from app.services.orders.views import get_customer_order_detail, get_seller_order_detail

_TWO_DP = Decimal("0.01")
_THREE_DP = Decimal("0.001")
_ZERO_PKR = Decimal("0.00")
_ZERO_QTY = Decimal("0.000")
_MAX_MONEY = Decimal("99999999.99")

_OP05_PROPOSAL_TTL_MINUTES = 10
_OP05_DEFAULT_ETA_MINUTES = 45
_OP07_GRACE_MINUTES = 15

_OP05_ALLOWED_ORIGINS: frozenset[str] = frozenset({"PLACED", "ACCEPTED", "PREPARING"})
_OP05_BLOCKING_SUB_WORKFLOWS: frozenset[str] = frozenset(
    {
        "MODIFICATION_REQUESTED",
        "PREP_CANCEL_REQUESTED",
        "ADMIN_ESCALATED",
        "DISPATCH_INTERCEPT_REQUESTED",
    }
)


def _d2(value: Decimal | str | int) -> Decimal:
    return Decimal(value).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _d3(value: Decimal | str | int) -> Decimal:
    return Decimal(value).quantize(_THREE_DP, rounding=ROUND_HALF_UP)


def _assert_money_within_bounds(amount: Decimal) -> Decimal:
    if amount > _MAX_MONEY:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Computed order amount exceeds maximum allowed value.",
            details={"reason": "AMOUNT_OVERFLOW"},
        )
    return amount


def _compute_line_total(unit_price_pkr: Decimal, qty: Decimal) -> Decimal:
    total = (unit_price_pkr * qty).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    return _assert_money_within_bounds(total)


def _recalculate_cod_totals(
    *,
    items_subtotal_pkr: Decimal,
    delivery_fee_pkr: Decimal,
    platform_fee_pkr: Decimal,
    commission_rate_bps: int,
) -> tuple[Decimal, Decimal, Decimal]:
    subtotal = _assert_money_within_bounds(_d2(items_subtotal_pkr))
    commission = _assert_money_within_bounds(
        (subtotal * Decimal(commission_rate_bps) / Decimal(10000)).quantize(
            _TWO_DP, rounding=ROUND_HALF_UP
        )
    )
    total_cod = _assert_money_within_bounds(
        (subtotal + _d2(delivery_fee_pkr) + _d2(platform_fee_pkr)).quantize(
            _TWO_DP, rounding=ROUND_HALF_UP
        )
    )
    return subtotal, commission, total_cod


async def _next_event_seq(session: AsyncSession, order_id: uuid.UUID) -> int:
    """Monotonic per-order sequence so multi-round OP-05 notifications never collide."""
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


async def _load_order_snapshots(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       order_id,
                       seller_id,
                       listing_id,
                       global_product_id,
                       snapshot_name_en,
                       snapshot_name_ur,
                       snapshot_unit_type,
                       snapshot_custom_unit,
                       snapshot_unit_price_pkr,
                       original_quantity,
                       original_line_total_pkr,
                       added_via_proposal_id,
                       active_quantity,
                       active_line_total_pkr,
                       line_status
                FROM public.order_item_snapshots
                WHERE order_id = :order_id
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def _lock_all_pending_jobs(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> list[dict[str, Any]]:
    """Acquire Rank 4 lock on all PENDING scheduled_jobs for `order_id`."""
    rows = (
        await session.execute(
            text(
                """
                SELECT id, job_type
                FROM public.scheduled_jobs
                WHERE order_id = :order_id
                  AND status = 'PENDING'
                ORDER BY id ASC
                FOR UPDATE
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def _cancel_locked_job_ids(
    session: AsyncSession,
    *,
    job_ids: Sequence[uuid.UUID],
    now_utc: datetime,
) -> None:
    """Cancel already-locked Rank 4 scheduled_jobs rows without acquiring new locks."""
    if not job_ids:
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
        {"job_ids": list(job_ids), "ts": now_utc},
    )


async def _update_snapshot_line(
    session: AsyncSession,
    *,
    snapshot_id: uuid.UUID,
    active_quantity: Decimal,
    active_line_total_pkr: Decimal,
    line_status: str,
    now_utc: datetime,
) -> None:
    """Update ONLY the 4 columns granted to `sabziwala_api_role` on `order_item_snapshots`."""
    await session.execute(
        text(
            """
            UPDATE public.order_item_snapshots
            SET active_quantity = :active_quantity,
                active_line_total_pkr = :active_line_total_pkr,
                line_status = :line_status,
                updated_at = :updated_at
            WHERE id = :snapshot_id
            """
        ),
        {
            "snapshot_id": snapshot_id,
            "active_quantity": _d3(active_quantity),
            "active_line_total_pkr": _d2(active_line_total_pkr),
            "line_status": line_status,
            "updated_at": now_utc,
        },
    )


async def _insert_substitute_snapshot(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    seller_id: uuid.UUID,
    listing: dict[str, Any],
    unit_price_pkr: Decimal,
    new_quantity: Decimal,
    proposal_id: uuid.UUID,
    now_utc: datetime,
) -> uuid.UUID:
    """Insert a new `order_item_snapshots` row for an approved SUBSTITUTE target."""
    qty = _d3(new_quantity)
    price = _d2(unit_price_pkr)
    line_total = _compute_line_total(price, qty)
    snapshot_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.order_item_snapshots (
                    order_id,
                    seller_id,
                    listing_id,
                    global_product_id,
                    snapshot_name_en,
                    snapshot_name_ur,
                    snapshot_unit_type,
                    snapshot_custom_unit,
                    snapshot_unit_price_pkr,
                    original_quantity,
                    original_line_total_pkr,
                    added_via_proposal_id,
                    active_quantity,
                    active_line_total_pkr,
                    line_status,
                    created_at,
                    updated_at
                )
                VALUES (
                    :order_id,
                    :seller_id,
                    :listing_id,
                    :global_product_id,
                    :snapshot_name_en,
                    :snapshot_name_ur,
                    :snapshot_unit_type,
                    :snapshot_custom_unit,
                    :snapshot_unit_price_pkr,
                    0.000,
                    0.00,
                    :added_via_proposal_id,
                    :active_quantity,
                    :active_line_total_pkr,
                    'ACTIVE',
                    :created_at,
                    :updated_at
                )
                RETURNING id
                """
            ),
            {
                "order_id": order_id,
                "seller_id": seller_id,
                "listing_id": listing["id"],
                "global_product_id": listing["global_product_id"],
                "snapshot_name_en": listing["title_en"],
                "snapshot_name_ur": listing["title_ur"],
                "snapshot_unit_type": listing["unit_type"],
                "snapshot_custom_unit": listing["custom_unit_label"],
                "snapshot_unit_price_pkr": price,
                "added_via_proposal_id": proposal_id,
                "active_quantity": qty,
                "active_line_total_pkr": line_total,
                "created_at": now_utc,
                "updated_at": now_utc,
            },
        )
    ).scalar_one()
    return snapshot_id


def _is_listing_available_and_in_stock(
    listing: dict[str, Any] | None,
    required_qty: Decimal,
    *,
    restored_qty: Decimal = _ZERO_QTY,
) -> bool:
    if (
        listing is None
        or listing["deleted_at"] is not None
        or listing["moderation_status"] != "ACTIVE"
        or not bool(listing["seller_is_available"])
    ):
        return False
    if listing["stock_mode"] == "NUMERICAL":
        current_qty = _d3(listing["stock_qty"]) if listing["stock_qty"] is not None else _ZERO_QTY
        effective_avail = (current_qty + _d3(restored_qty)).quantize(
            _THREE_DP, rounding=ROUND_HALF_UP
        )
        return effective_avail >= _d3(required_qty)
    return True


def _build_op07_schedule(
    *,
    fulfilment_type: str,
    promised_eta_at: datetime | None,
    scheduled_slot_end: datetime | None,
    order_number: str,
) -> tuple[ScheduledJobSpec, ...]:
    if fulfilment_type != "DELIVERY":
        return ()
    deadline_base = promised_eta_at or _normalize_dt_utc(scheduled_slot_end)
    if deadline_base is None:
        return ()
    return (
        ScheduledJobSpec(
            job_type="OP07_MISSED_SLOT_CHECK",
            run_at=deadline_base + timedelta(minutes=_OP07_GRACE_MINUTES),
            payload_json={"order_number": order_number},
        ),
    )


async def flag_unavailable_items(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    current_user: CurrentUser,
    payload: OrderUnavailableItemsRequest,
    now_utc: datetime | None = None,
) -> SellerOrderDetailResponse:
    """Seller flags unavailable items on a PLACED, ACCEPTED, or PREPARING order (`06` §8.2, OP-05)."""
    ts = _ensure_utc(now_utc)
    seller_id = _require_verified_active_seller(current_user)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Order does not belong to your shop.")

    origin_state: str = order["order_status"]
    if origin_state in _OP05_BLOCKING_SUB_WORKFLOWS:
        raise AppError(
            409,
            "BLOCKED_BY_ACTIVE_SUB_WORKFLOW",
            f"Cannot flag unavailable items while order is in {origin_state}.",
        )
    if origin_state not in _OP05_ALLOWED_ORIGINS:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot flag unavailable items from state {origin_state}.",
        )

    snapshots = await _load_order_snapshots(session, order_id)
    snapshots_by_listing = {s["listing_id"]: s for s in snapshots}

    # Validate all requested unavailable_items against order snapshots
    seen_targets: set[uuid.UUID] = set()
    for item in payload.unavailable_items:
        snap = snapshots_by_listing.get(item.listing_id)
        if snap is None:
            raise AppError(
                404,
                "RESOURCE_NOT_FOUND",
                "Listing is not part of this order.",
                details={"listing_id": str(item.listing_id)},
            )
        active_qty = _d3(snap["active_quantity"])
        if snap["line_status"] != "ACTIVE" or active_qty <= _ZERO_QTY:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Cannot flag an item that is already removed or inactive.",
                details={"listing_id": str(item.listing_id)},
            )
        if item.action == "SET_QTY" and item.new_quantity >= active_qty:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "SET_QTY new_quantity must be strictly less than current active_quantity.",
                details={
                    "listing_id": str(item.listing_id),
                    "active_quantity": str(active_qty),
                    "new_quantity": str(item.new_quantity),
                },
            )
        if item.action == "SUBSTITUTE":
            assert item.target_listing_id is not None
            if item.target_listing_id in seen_targets:
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "Duplicate target_listing_id in unavailable_items.",
                    details={"target_listing_id": str(item.target_listing_id)},
                )
            seen_targets.add(item.target_listing_id)
            if item.target_listing_id in snapshots_by_listing:
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "Substitute target_listing_id already exists in this order.",
                    details={"target_listing_id": str(item.target_listing_id)},
                )

    pref: str = order["unavailable_pref"]
    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_seq = await _next_event_seq(session, order_id)

    # -------------------------------------------------------------------------
    # Branch 1: CANCEL_ENTIRE_ORDER
    # -------------------------------------------------------------------------
    if pref == "CANCEL_ENTIRE_ORDER":
        # Rank 4 BEFORE Rank 5: cancel all pending jobs
        await cancel_pending_jobs(session, order_id=order_id, job_types=None, now_utc=ts)

        # Rank 5 -> 6: restore reserved stock 1-to-1 if already reserved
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
                    cancellation_reason_code = 'SEL_OUT_OF_STOCK',
                    cancellation_note = :note,
                    cancelled_at = :ts,
                    stock_restored_at = :stock_restored_at,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "note": payload.reason_note,
                "ts": ts,
                "stock_restored_at": new_stock_restored_at,
            },
        )

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status=origin_state,
            to_order_status="CANCELLED",
            from_payment_status=order["payment_status"],
            to_payment_status="NOT_APPLICABLE_CANCELLED",
            from_delivery_status=order["delivery_status"],
            to_delivery_status="NOT_FULFILLED_CANCELLED",
            actor_user_id=current_user.id,
            actor_role="seller",
            reason_code="SEL_OUT_OF_STOCK",
            note=payload.reason_note,
            cancel_job_types=None,
            notifications=(
                NotificationSpec(
                    user_id=order["customer_id"],
                    target_role="customer",
                    event_type="ORDER_CANCELLED_UNAVAILABLE",
                    event_seq=event_seq,
                    title_en="Order Cancelled — Item Unavailable",
                    title_ur="آرڈر منسوخ — آئٹم دستیاب نہیں",
                    body_en=(
                        f"Your order {order_number} from {shop_en} was cancelled because "
                        "an item became unavailable (per your preference)."
                    ),
                    body_ur=(
                        f"دکان {shop_ur} سے آپ کا آرڈر {order_number} ایک آئٹم دستیاب نہ "
                        "ہونے پر آپ کی ترجیح کے مطابق منسوخ کر دیا گیا ہے۔"
                    ),
                    deep_link_route=f"/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )

        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    # -------------------------------------------------------------------------
    # Branch 2: REMOVE_AND_DELIVER_REST
    # -------------------------------------------------------------------------
    if pref == "REMOVE_AND_DELIVER_REST":
        for item in payload.unavailable_items:
            if item.action != "REMOVE":
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "REMOVE_AND_DELIVER_REST only allows REMOVE actions.",
                    details={"listing_id": str(item.listing_id), "action": item.action},
                )

        removed_ids = [item.listing_id for item in payload.unavailable_items]
        removed_set = set(removed_ids)
        remaining_active = [
            s
            for s in snapshots
            if s["line_status"] == "ACTIVE"
            and _d3(s["active_quantity"]) > _ZERO_QTY
            and s["listing_id"] not in removed_set
        ]

        # If 0 active items remain -> CANCELLED (SEL_OUT_OF_STOCK)
        if not remaining_active:
            # Rank 4 BEFORE Rank 5
            await cancel_pending_jobs(session, order_id=order_id, job_types=None, now_utc=ts)

            for lid in removed_ids:
                await _update_snapshot_line(
                    session,
                    snapshot_id=snapshots_by_listing[lid]["id"],
                    active_quantity=_ZERO_QTY,
                    active_line_total_pkr=_ZERO_PKR,
                    line_status="REMOVED_UNAVAILABLE",
                    now_utc=ts,
                )

            new_stock_restored_at = order["stock_restored_at"]
            if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
                await restore_order_stock(
                    session,
                    order_id=order_id,
                    seller_id=seller_id,
                    now_utc=ts,
                )
                new_stock_restored_at = ts

            subtotal, commission, total_cod = _recalculate_cod_totals(
                items_subtotal_pkr=_ZERO_PKR,
                delivery_fee_pkr=_d2(order["delivery_fee_pkr"]),
                platform_fee_pkr=_d2(order["platform_fee_pkr"]),
                commission_rate_bps=int(order["commission_rate_bps"]),
            )

            await session.execute(
                text(
                    """
                    UPDATE public.orders
                    SET order_status = 'CANCELLED',
                        payment_status = 'NOT_APPLICABLE_CANCELLED',
                        delivery_status = 'NOT_FULFILLED_CANCELLED',
                        cancellation_actor = 'SELLER',
                        cancellation_reason_code = 'SEL_OUT_OF_STOCK',
                        cancellation_note = :note,
                        cancelled_at = :ts,
                        stock_restored_at = :stock_restored_at,
                        items_subtotal_pkr = :subtotal,
                        commission_amount_pkr = :commission,
                        total_cod_due_pkr = :total_cod,
                        updated_at = :ts
                    WHERE id = :order_id
                    """
                ),
                {
                    "order_id": order_id,
                    "note": payload.reason_note,
                    "ts": ts,
                    "stock_restored_at": new_stock_restored_at,
                    "subtotal": subtotal,
                    "commission": commission,
                    "total_cod": total_cod,
                },
            )

            await emit_order_event(
                session,
                order_id=order_id,
                from_order_status=origin_state,
                to_order_status="CANCELLED",
                from_payment_status=order["payment_status"],
                to_payment_status="NOT_APPLICABLE_CANCELLED",
                from_delivery_status=order["delivery_status"],
                to_delivery_status="NOT_FULFILLED_CANCELLED",
                actor_user_id=current_user.id,
                actor_role="seller",
                reason_code="SEL_OUT_OF_STOCK",
                note=payload.reason_note,
                cancel_job_types=None,
                notifications=(
                    NotificationSpec(
                        user_id=order["customer_id"],
                        target_role="customer",
                        event_type="ORDER_CANCELLED_UNAVAILABLE",
                        event_seq=event_seq,
                        title_en="Order Cancelled — All Items Unavailable",
                        title_ur="آرڈر منسوخ — تمام آئٹمز دستیاب نہیں",
                        body_en=(
                            f"Your order {order_number} from {shop_en} was cancelled because "
                            "all items became unavailable."
                        ),
                        body_ur=(
                            f"دکان {shop_ur} سے آپ کا آرڈر {order_number} تمام آئٹمز دستیاب "
                            "نہ ہونے کی وجہ سے منسوخ کر دیا گیا ہے۔"
                        ),
                        deep_link_route=f"/orders/{order_id}",
                        extra_payload={"order_number": order_number},
                    ),
                ),
                now_utc=ts,
            )

            return await get_seller_order_detail(
                session, order_id=order_id, seller_id=seller_id, now_utc=ts
            )

        # At least 1 active item remains
        new_subtotal_raw = sum(
            (_d2(s["active_line_total_pkr"]) for s in remaining_active),
            _ZERO_PKR,
        )
        subtotal, commission, total_cod = _recalculate_cod_totals(
            items_subtotal_pkr=new_subtotal_raw,
            delivery_fee_pkr=_d2(order["delivery_fee_pkr"]),
            platform_fee_pkr=_d2(order["platform_fee_pkr"]),
            commission_rate_bps=int(order["commission_rate_bps"]),
        )

        if origin_state == "PLACED":
            if not payload.accept_remaining_if_placed:
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "accept_remaining_if_placed must be true when removing items from a PLACED order.",
                    details={"reason": "ACCEPT_REMAINING_REQUIRED"},
                )
            if (
                order["fulfilment_type"] == "DELIVERY"
                and order["schedule_type"] == "IMMEDIATE"
                and payload.eta_minutes is None
            ):
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "eta_minutes is required for immediate delivery orders.",
                    details={"reason": "ETA_MINUTES_REQUIRED"},
                )

            promised_eta_at: datetime | None = None
            if order["fulfilment_type"] == "DELIVERY" and payload.eta_minutes is not None:
                promised_eta_at = ts + timedelta(minutes=payload.eta_minutes)

            # Rank 4 BEFORE Rank 5: cancel OP01_SELLER_RESPONSE
            await cancel_pending_jobs(
                session,
                order_id=order_id,
                job_types=("OP01_SELLER_RESPONSE",),
                now_utc=ts,
            )

            for lid in removed_ids:
                await _update_snapshot_line(
                    session,
                    snapshot_id=snapshots_by_listing[lid]["id"],
                    active_quantity=_ZERO_QTY,
                    active_line_total_pkr=_ZERO_PKR,
                    line_status="REMOVED_UNAVAILABLE",
                    now_utc=ts,
                )

            # Rank 5 -> 6: reserve remaining active items in listing_id ASC order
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
                        accepted_at = :ts,
                        stock_reserved_at = :ts,
                        promised_eta_at = :promised_eta_at,
                        items_subtotal_pkr = :subtotal,
                        commission_amount_pkr = :commission,
                        total_cod_due_pkr = :total_cod,
                        updated_at = :ts
                    WHERE id = :order_id
                    """
                ),
                {
                    "order_id": order_id,
                    "ts": ts,
                    "promised_eta_at": promised_eta_at,
                    "subtotal": subtotal,
                    "commission": commission,
                    "total_cod": total_cod,
                },
            )

            schedule_jobs = _build_op07_schedule(
                fulfilment_type=order["fulfilment_type"],
                promised_eta_at=promised_eta_at,
                scheduled_slot_end=order["scheduled_slot_end"],
                order_number=order_number,
            )

            await emit_order_event(
                session,
                order_id=order_id,
                from_order_status="PLACED",
                to_order_status="ACCEPTED",
                from_payment_status=order["payment_status"],
                to_payment_status="COD_PENDING",
                from_delivery_status=order["delivery_status"],
                to_delivery_status="NOT_STARTED",
                actor_user_id=current_user.id,
                actor_role="seller",
                note=payload.reason_note,
                cancel_job_types=None,
                schedule_jobs=schedule_jobs,
                notifications=(
                    NotificationSpec(
                        user_id=order["customer_id"],
                        target_role="customer",
                        event_type="ORDER_ITEMS_REMOVED_AND_ACCEPTED",
                        event_seq=event_seq,
                        title_en="Order Accepted (Unavailable Items Removed)",
                        title_ur="آرڈر قبول (غیر دستیاب آئٹمز ہٹا دیے گئے)",
                        body_en=(
                            f"{shop_en} removed unavailable item(s) and accepted your order "
                            f"{order_number}. Updated COD total: PKR {total_cod}."
                        ),
                        body_ur=(
                            f"{shop_ur} نے غیر دستیاب آئٹمز ہٹا کر آپ کا آرڈر {order_number} "
                            f"قبول کر لیا ہے۔ نیا کل: PKR {total_cod}۔"
                        ),
                        deep_link_route=f"/orders/{order_id}",
                        extra_payload={"order_number": order_number},
                    ),
                ),
                now_utc=ts,
            )

            return await get_seller_order_detail(
                session, order_id=order_id, seller_id=seller_id, now_utc=ts
            )

        # origin_state IN ('ACCEPTED', 'PREPARING'): restore ONLY removed lines 1-to-1
        for lid in removed_ids:
            await _update_snapshot_line(
                session,
                snapshot_id=snapshots_by_listing[lid]["id"],
                active_quantity=_ZERO_QTY,
                active_line_total_pkr=_ZERO_PKR,
                line_status="REMOVED_UNAVAILABLE",
                now_utc=ts,
            )

        if order["stock_reserved_at"] is not None:
            await restore_order_stock(
                session,
                order_id=order_id,
                seller_id=seller_id,
                listing_ids=removed_ids,
                now_utc=ts,
            )

        await session.execute(
            text(
                """
                UPDATE public.orders
                SET items_subtotal_pkr = :subtotal,
                    commission_amount_pkr = :commission,
                    total_cod_due_pkr = :total_cod,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "subtotal": subtotal,
                "commission": commission,
                "total_cod": total_cod,
                "ts": ts,
            },
        )

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status=origin_state,
            to_order_status=origin_state,
            from_payment_status=order["payment_status"],
            to_payment_status=order["payment_status"],
            from_delivery_status=order["delivery_status"],
            to_delivery_status=order["delivery_status"],
            actor_user_id=current_user.id,
            actor_role="seller",
            note=payload.reason_note,
            cancel_job_types=None,
            notifications=(
                NotificationSpec(
                    user_id=order["customer_id"],
                    target_role="customer",
                    event_type="ORDER_ITEMS_REMOVED",
                    event_seq=event_seq,
                    title_en="Unavailable Items Removed from Order",
                    title_ur="آرڈر سے غیر دستیاب آئٹمز ہٹا دیے گئے",
                    body_en=(
                        f"{shop_en} removed unavailable item(s) from order {order_number}. "
                        f"Updated COD total: PKR {total_cod}."
                    ),
                    body_ur=(
                        f"{shop_ur} نے آرڈر {order_number} سے غیر دستیاب آئٹمز ہٹا دیے ہیں۔ "
                        f"نیا کل: PKR {total_cod}۔"
                    ),
                    deep_link_route=f"/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )

        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    # -------------------------------------------------------------------------
    # Branch 3: ASK_ME_FIRST
    # -------------------------------------------------------------------------
    action_by_listing = {item.listing_id: item for item in payload.unavailable_items}

    # Determine if 0 active items would remain after applying proposed actions
    surviving_active_count = 0
    for s in snapshots:
        if s["line_status"] != "ACTIVE" or _d3(s["active_quantity"]) <= _ZERO_QTY:
            continue
        item = action_by_listing.get(s["listing_id"])
        if item is None:
            surviving_active_count += 1
        elif item.action in ("SET_QTY", "SUBSTITUTE"):
            surviving_active_count += 1

    if surviving_active_count == 0:
        # Rank 4 BEFORE Rank 5: cancel all pending jobs
        await cancel_pending_jobs(session, order_id=order_id, job_types=None, now_utc=ts)

        for item in payload.unavailable_items:
            await _update_snapshot_line(
                session,
                snapshot_id=snapshots_by_listing[item.listing_id]["id"],
                active_quantity=_ZERO_QTY,
                active_line_total_pkr=_ZERO_PKR,
                line_status="REMOVED_UNAVAILABLE",
                now_utc=ts,
            )

        new_stock_restored_at = order["stock_restored_at"]
        if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
            await restore_order_stock(
                session,
                order_id=order_id,
                seller_id=seller_id,
                now_utc=ts,
            )
            new_stock_restored_at = ts

        subtotal, commission, total_cod = _recalculate_cod_totals(
            items_subtotal_pkr=_ZERO_PKR,
            delivery_fee_pkr=_d2(order["delivery_fee_pkr"]),
            platform_fee_pkr=_d2(order["platform_fee_pkr"]),
            commission_rate_bps=int(order["commission_rate_bps"]),
        )

        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'CANCELLED',
                    payment_status = 'NOT_APPLICABLE_CANCELLED',
                    delivery_status = 'NOT_FULFILLED_CANCELLED',
                    cancellation_actor = 'SELLER',
                    cancellation_reason_code = 'SEL_OUT_OF_STOCK',
                    cancellation_note = :note,
                    cancelled_at = :ts,
                    stock_restored_at = :stock_restored_at,
                    items_subtotal_pkr = :subtotal,
                    commission_amount_pkr = :commission,
                    total_cod_due_pkr = :total_cod,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "note": payload.reason_note,
                "ts": ts,
                "stock_restored_at": new_stock_restored_at,
                "subtotal": subtotal,
                "commission": commission,
                "total_cod": total_cod,
            },
        )

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status=origin_state,
            to_order_status="CANCELLED",
            from_payment_status=order["payment_status"],
            to_payment_status="NOT_APPLICABLE_CANCELLED",
            from_delivery_status=order["delivery_status"],
            to_delivery_status="NOT_FULFILLED_CANCELLED",
            actor_user_id=current_user.id,
            actor_role="seller",
            reason_code="SEL_OUT_OF_STOCK",
            note=payload.reason_note,
            cancel_job_types=None,
            notifications=(
                NotificationSpec(
                    user_id=order["customer_id"],
                    target_role="customer",
                    event_type="ORDER_CANCELLED_UNAVAILABLE",
                    event_seq=event_seq,
                    title_en="Order Cancelled — All Items Unavailable",
                    title_ur="آرڈر منسوخ — تمام آئٹمز دستیاب نہیں",
                    body_en=(
                        f"Your order {order_number} from {shop_en} was cancelled because "
                        "all items became unavailable."
                    ),
                    body_ur=(
                        f"دکان {shop_ur} سے آپ کا آرڈر {order_number} تمام آئٹمز دستیاب "
                        "نہ ہونے کی وجہ سے منسوخ کر دیا گیا ہے۔"
                    ),
                    deep_link_route=f"/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )

        return await get_seller_order_detail(
            session, order_id=order_id, seller_id=seller_id, now_utc=ts
        )

    # Rank 4 BEFORE Rank 5: if PLACED, cancel OP01_SELLER_RESPONSE
    if origin_state == "PLACED":
        await cancel_pending_jobs(
            session,
            order_id=order_id,
            job_types=("OP01_SELLER_RESPONSE",),
            now_utc=ts,
        )

    # Rank 5 FOR SHARE lock on ALL involved source + substitute target listings in deterministic
    # id ASC order BEFORE validating targets or inserting proposal items (prevents FK lock inversion)
    involved_listing_ids: set[uuid.UUID] = {item.listing_id for item in payload.unavailable_items}
    for item in payload.unavailable_items:
        if item.action == "SUBSTITUTE" and item.target_listing_id is not None:
            involved_listing_ids.add(item.target_listing_id)

    involved_rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       seller_id,
                       price_pkr,
                       stock_mode,
                       stock_qty,
                       seller_is_available,
                       moderation_status,
                       deleted_at
                FROM public.seller_listings
                WHERE id = ANY(:listing_ids)
                  AND seller_id = :seller_id
                ORDER BY id ASC
                FOR SHARE
                """
            ),
            {"listing_ids": sorted(involved_listing_ids), "seller_id": seller_id},
        )
    ).mappings().all()
    sub_listings_by_id: dict[uuid.UUID, dict[str, Any]] = {r["id"]: dict(r) for r in involved_rows}

    for item in payload.unavailable_items:
        if item.action != "SUBSTITUTE":
            continue
        assert item.target_listing_id is not None
        target = sub_listings_by_id.get(item.target_listing_id)
        if target is None or target["deleted_at"] is not None:
            raise AppError(
                404,
                "RESOURCE_NOT_FOUND",
                "Substitute listing not found for this seller.",
                details={"target_listing_id": str(item.target_listing_id)},
            )
        if target["moderation_status"] != "ACTIVE" or not bool(target["seller_is_available"]):
            raise AppError(
                409,
                "ITEM_UNAVAILABLE",
                "Substitute listing is currently unavailable.",
                details={"target_listing_id": str(item.target_listing_id)},
            )
        if target["stock_mode"] == "NUMERICAL":
            avail = (
                _d3(target["stock_qty"])
                if target["stock_qty"] is not None
                else _ZERO_QTY
            )
            if avail < item.new_quantity:
                raise AppError(
                    409,
                    "INSUFFICIENT_STOCK",
                    "Substitute listing has insufficient stock for the proposed quantity.",
                    details={
                        "target_listing_id": str(item.target_listing_id),
                        "available_qty": str(avail),
                        "requested_qty": str(item.new_quantity),
                    },
                )

    # Compute proposed_subtotal_pkr and enforce NUMERIC(10,2) overflow bounds
    proposed_subtotal = _ZERO_PKR
    for s in snapshots:
        if s["line_status"] != "ACTIVE" or _d3(s["active_quantity"]) <= _ZERO_QTY:
            continue
        item = action_by_listing.get(s["listing_id"])
        if item is None:
            proposed_subtotal += _d2(s["active_line_total_pkr"])
        elif item.action == "REMOVE":
            continue
        elif item.action == "SET_QTY":
            proposed_subtotal += _compute_line_total(
                _d2(s["snapshot_unit_price_pkr"]), item.new_quantity
            )
        elif item.action == "SUBSTITUTE":
            assert item.target_listing_id is not None
            target_price = _d2(sub_listings_by_id[item.target_listing_id]["price_pkr"])
            proposed_subtotal += _compute_line_total(target_price, item.new_quantity)
    proposed_subtotal, _, _ = _recalculate_cod_totals(
        items_subtotal_pkr=proposed_subtotal,
        delivery_fee_pkr=_d2(order["delivery_fee_pkr"]),
        platform_fee_pkr=_d2(order["platform_fee_pkr"]),
        commission_rate_bps=int(order["commission_rate_bps"]),
    )

    # Compute proposal promised_eta_at (for PLACED + DELIVERY)
    proposal_promised_eta_at: datetime | None = None
    if origin_state == "PLACED" and order["fulfilment_type"] == "DELIVERY":
        if order["schedule_type"] == "IMMEDIATE":
            eta_mins = (
                payload.eta_minutes
                if payload.eta_minutes is not None
                else _OP05_DEFAULT_ETA_MINUTES
            )
            proposal_promised_eta_at = ts + timedelta(minutes=eta_mins)
        elif payload.eta_minutes is not None:
            proposal_promised_eta_at = ts + timedelta(minutes=payload.eta_minutes)

    expires_at = ts + timedelta(minutes=_OP05_PROPOSAL_TTL_MINUTES)

    proposal_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.order_change_proposals (
                    order_id,
                    seller_id,
                    proposal_type,
                    origin_state,
                    initiated_by,
                    status,
                    proposed_subtotal_pkr,
                    promised_eta_at,
                    reason_note,
                    expires_at,
                    created_at
                )
                VALUES (
                    :order_id,
                    :seller_id,
                    'UNAVAILABLE_ASK_FIRST',
                    :origin_state,
                    :initiated_by,
                    'PENDING',
                    :proposed_subtotal_pkr,
                    :promised_eta_at,
                    :reason_note,
                    :expires_at,
                    :created_at
                )
                RETURNING id
                """
            ),
            {
                "order_id": order_id,
                "seller_id": seller_id,
                "origin_state": origin_state,
                "initiated_by": current_user.id,
                "proposed_subtotal_pkr": proposed_subtotal,
                "promised_eta_at": proposal_promised_eta_at,
                "reason_note": payload.reason_note,
                "expires_at": expires_at,
                "created_at": ts,
            },
        )
    ).scalar_one()

    for item in sorted(payload.unavailable_items, key=lambda x: x.listing_id):
        snap = snapshots_by_listing[item.listing_id]
        old_qty = _d3(snap["active_quantity"])
        if item.action == "REMOVE":
            target_lid: uuid.UUID | None = None
            target_unit_price: Decimal | None = None
        elif item.action == "SET_QTY":
            target_lid = item.listing_id
            target_unit_price = _d2(snap["snapshot_unit_price_pkr"])
        else:
            assert item.target_listing_id is not None
            target_lid = item.target_listing_id
            target_unit_price = _d2(sub_listings_by_id[item.target_listing_id]["price_pkr"])

        await session.execute(
            text(
                """
                INSERT INTO public.order_change_proposal_items (
                    proposal_id,
                    seller_id,
                    action,
                    source_listing_id,
                    target_listing_id,
                    old_quantity,
                    new_quantity,
                    target_unit_price_pkr
                )
                VALUES (
                    :proposal_id,
                    :seller_id,
                    :action,
                    :source_listing_id,
                    :target_listing_id,
                    :old_quantity,
                    :new_quantity,
                    :target_unit_price_pkr
                )
                """
            ),
            {
                "proposal_id": proposal_id,
                "seller_id": seller_id,
                "action": item.action,
                "source_listing_id": item.listing_id,
                "target_listing_id": target_lid,
                "old_quantity": old_qty,
                "new_quantity": item.new_quantity,
                "target_unit_price_pkr": target_unit_price,
            },
        )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = 'AWAITING_CUSTOMER_ITEM_APPROVAL',
                unavailable_origin_state = :origin_state,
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

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=origin_state,
        to_order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
        from_payment_status=order["payment_status"],
        to_payment_status=order["payment_status"],
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=current_user.id,
        actor_role="seller",
        note=payload.reason_note,
        cancel_job_types=None,
        schedule_jobs=(
            ScheduledJobSpec(
                job_type="OP05_UNAVAILABLE_TIMEOUT",
                run_at=expires_at,
                payload_json={
                    "order_number": order_number,
                    "proposal_id": str(proposal_id),
                },
            ),
        ),
        notifications=(
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ORDER_UNAVAILABLE_PROPOSAL_CREATED",
                event_seq=event_seq,
                title_en="Action Needed: Item Unavailable in Your Order",
                title_ur="توجہ درکار: آپ کے آرڈر میں آئٹم دستیاب نہیں",
                body_en=(
                    f"{shop_en} proposed changes for unavailable item(s) in order "
                    f"{order_number}. Please approve or reject within 10 minutes."
                ),
                body_ur=(
                    f"{shop_ur} نے آرڈر {order_number} میں غیر دستیاب آئٹمز کے لیے "
                    "تبدیلی کی تجویز دی ہے۔ براہ کرم 10 منٹ میں منظور یا مسترد کریں۔"
                ),
                deep_link_route=f"/orders/{order_id}",
                extra_payload={
                    "order_number": order_number,
                    "proposal_id": str(proposal_id),
                },
            ),
        ),
        now_utc=ts,
    )

    return await get_seller_order_detail(
        session, order_id=order_id, seller_id=seller_id, now_utc=ts
    )


async def respond_unavailable_proposal(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    decision: UnavailableProposalDecision,
    note: str | None = None,
    now_utc: datetime | None = None,
) -> CustomerOrderDetailResponse:
    """Customer approves or rejects a pending `UNAVAILABLE_ASK_FIRST` proposal (`06` §8.2, OP-05)."""
    ts = _ensure_utc(now_utc)

    # Rank 3 lock
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")

    latest_proposal = (
        await session.execute(
            text(
                """
                SELECT id,
                       order_id,
                       seller_id,
                       proposal_type,
                       origin_state,
                       status,
                       proposed_subtotal_pkr,
                       promised_eta_at,
                       reason_note,
                       expires_at,
                       responded_at,
                       created_at
                FROM public.order_change_proposals
                WHERE order_id = :order_id
                  AND proposal_type = 'UNAVAILABLE_ASK_FIRST'
                ORDER BY
                    CASE WHEN status = 'PENDING' THEN 0 ELSE 1 END,
                    COALESCE(responded_at, created_at) DESC,
                    created_at DESC,
                    id DESC
                LIMIT 1
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    # Idempotent replay if order already left AWAITING_CUSTOMER_ITEM_APPROVAL with matching decision
    if order["order_status"] != "AWAITING_CUSTOMER_ITEM_APPROVAL":
        if latest_proposal is not None:
            if decision == "APPROVE" and latest_proposal["status"] == "APPROVED":
                return await get_customer_order_detail(
                    session, order_id=order_id, customer_id=customer_id, now_utc=ts
                )
            if decision == "REJECT" and latest_proposal["status"] == "REJECTED":
                return await get_customer_order_detail(
                    session, order_id=order_id, customer_id=customer_id, now_utc=ts
                )
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot respond to unavailable-item proposal from state {order['order_status']}.",
        )

    if latest_proposal is None or latest_proposal["status"] != "PENDING":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "No pending unavailable-item proposal exists for this order.",
        )

    expires_at = _normalize_dt_utc(latest_proposal["expires_at"])
    if expires_at is not None and expires_at <= ts:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Unavailable-item proposal has expired.",
        )

    proposal_id: uuid.UUID = latest_proposal["id"]
    seller_id: uuid.UUID = order["seller_id"]
    origin_state: str = latest_proposal["origin_state"]
    order_number: str = order["order_number"]
    event_seq = await _next_event_seq(session, order_id)

    # Rank 4 lock on ALL pending scheduled_jobs BEFORE any Rank 5 seller_listings lock
    locked_jobs = await _lock_all_pending_jobs(session, order_id)
    op05_job_ids = [j["id"] for j in locked_jobs if j["job_type"] == "OP05_UNAVAILABLE_TIMEOUT"]
    all_job_ids = [j["id"] for j in locked_jobs]

    # -------------------------------------------------------------------------
    # Decision: REJECT
    # -------------------------------------------------------------------------
    if decision == "REJECT":
        await _cancel_locked_job_ids(session, job_ids=all_job_ids, now_utc=ts)

        await session.execute(
            text(
                """
                UPDATE public.order_change_proposals
                SET status = 'REJECTED',
                    responded_at = :ts
                WHERE id = :proposal_id
                """
            ),
            {"proposal_id": proposal_id, "ts": ts},
        )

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
                    unavailable_origin_state = NULL,
                    cancellation_actor = 'CUSTOMER',
                    cancellation_reason_code = 'CUS_REJECTED_UNAVAILABLE_CHANGE',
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
            from_order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
            to_order_status="CANCELLED",
            from_payment_status=order["payment_status"],
            to_payment_status="NOT_APPLICABLE_CANCELLED",
            from_delivery_status=order["delivery_status"],
            to_delivery_status="NOT_FULFILLED_CANCELLED",
            actor_user_id=customer_id,
            actor_role="customer",
            reason_code="CUS_REJECTED_UNAVAILABLE_CHANGE",
            note=note,
            cancel_job_types=None,
            notifications=(
                NotificationSpec(
                    user_id=order["seller_user_id"],
                    target_role="seller",
                    event_type="ORDER_UNAVAILABLE_PROPOSAL_REJECTED",
                    event_seq=event_seq,
                    title_en="Unavailable-Item Proposal Rejected",
                    title_ur="تبدیلی کی تجویز مسترد کر دی گئی",
                    body_en=(
                        f"Customer rejected the unavailable-item proposal for order "
                        f"{order_number}. The order has been cancelled."
                    ),
                    body_ur=(
                        f"کسٹمر نے آرڈر {order_number} کی تبدیلی کی تجویز مسترد کر دی ہے۔ "
                        "آرڈر منسوخ کر دیا گیا ہے۔"
                    ),
                    deep_link_route=f"/seller/orders/{order_id}",
                    extra_payload={
                        "order_number": order_number,
                        "proposal_id": str(proposal_id),
                    },
                ),
            ),
            now_utc=ts,
        )

        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    # -------------------------------------------------------------------------
    # Decision: APPROVE
    # -------------------------------------------------------------------------
    await _cancel_locked_job_ids(session, job_ids=op05_job_ids, now_utc=ts)

    await session.execute(
        text(
            """
            UPDATE public.order_change_proposals
            SET status = 'APPROVED',
                responded_at = :ts
            WHERE id = :proposal_id
            """
        ),
        {"proposal_id": proposal_id, "ts": ts},
    )

    proposal_items = (
        await session.execute(
            text(
                """
                SELECT id,
                       action,
                       source_listing_id,
                       target_listing_id,
                       old_quantity,
                       new_quantity,
                       target_unit_price_pkr
                FROM public.order_change_proposal_items
                WHERE proposal_id = :proposal_id
                ORDER BY id ASC
                """
            ),
            {"proposal_id": proposal_id},
        )
    ).mappings().all()

    snapshots = await _load_order_snapshots(session, order_id)
    snapshots_by_listing = {s["listing_id"]: s for s in snapshots}
    prop_by_source = {pi["source_listing_id"]: dict(pi) for pi in proposal_items}

    # -------------------------------------------------------------------------
    # Case A: origin_state == 'PLACED'
    # -------------------------------------------------------------------------
    if origin_state == "PLACED":
        # Determine all final active listing requirements: (listing_id, final_qty)
        required_items: list[tuple[uuid.UUID, Decimal]] = []
        for s in snapshots:
            if s["line_status"] != "ACTIVE" or _d3(s["active_quantity"]) <= _ZERO_QTY:
                continue
            pi = prop_by_source.get(s["listing_id"])
            if pi is None:
                required_items.append((s["listing_id"], _d3(s["active_quantity"])))
            elif pi["action"] == "SET_QTY":
                required_items.append((s["listing_id"], _d3(pi["new_quantity"])))
            elif pi["action"] == "SUBSTITUTE":
                required_items.append((pi["target_listing_id"], _d3(pi["new_quantity"])))

        # Rank 5 lock on ALL required listings in deterministic id ASC order
        locked_listings = await lock_seller_listings_for_update(
            session,
            seller_id=seller_id,
            listing_ids=[lid for lid, _ in required_items],
        )

        stock_ok = all(
            _is_listing_available_and_in_stock(locked_listings.get(lid), qty)
            for lid, qty in required_items
        )

        if not stock_ok:
            # Late approval shortage -> cleanly CANCELLED (SEL_OUT_OF_STOCK), zero stock movements
            remaining_job_ids = [jid for jid in all_job_ids if jid not in set(op05_job_ids)]
            await _cancel_locked_job_ids(session, job_ids=remaining_job_ids, now_utc=ts)
            cancel_note = note or "Stock became insufficient at proposal approval."

            await session.execute(
                text(
                    """
                    UPDATE public.orders
                    SET order_status = 'CANCELLED',
                        payment_status = 'NOT_APPLICABLE_CANCELLED',
                        delivery_status = 'NOT_FULFILLED_CANCELLED',
                        unavailable_origin_state = NULL,
                        cancellation_actor = 'SELLER',
                        cancellation_reason_code = 'SEL_OUT_OF_STOCK',
                        cancellation_note = :note,
                        cancelled_at = :ts,
                        updated_at = :ts
                    WHERE id = :order_id
                    """
                ),
                {
                    "order_id": order_id,
                    "note": cancel_note,
                    "ts": ts,
                },
            )

            await emit_order_event(
                session,
                order_id=order_id,
                from_order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
                to_order_status="CANCELLED",
                from_payment_status=order["payment_status"],
                to_payment_status="NOT_APPLICABLE_CANCELLED",
                from_delivery_status=order["delivery_status"],
                to_delivery_status="NOT_FULFILLED_CANCELLED",
                actor_user_id=customer_id,
                actor_role="customer",
                reason_code="SEL_OUT_OF_STOCK",
                note=cancel_note,
                cancel_job_types=None,
                notifications=(
                    NotificationSpec(
                        user_id=order["customer_id"],
                        target_role="customer",
                        event_type="ORDER_CANCELLED_OUT_OF_STOCK_AT_APPROVAL",
                        event_seq=event_seq,
                        title_en="Order Cancelled — Out of Stock",
                        title_ur="آرڈر منسوخ — اسٹاک ختم ہو گیا",
                        body_en=(
                            f"Order {order_number} could not be confirmed because one or more "
                            "items ran out of stock before approval."
                        ),
                        body_ur=(
                            f"آرڈر {order_number} کی تصدیق نہ ہو سکی کیونکہ منظوری سے پہلے "
                            "ایک یا زیادہ آئٹمز کا اسٹاک ختم ہو گیا۔"
                        ),
                        deep_link_route=f"/orders/{order_id}",
                        extra_payload={"order_number": order_number},
                    ),
                    NotificationSpec(
                        user_id=order["seller_user_id"],
                        target_role="seller",
                        event_type="ORDER_CANCELLED_OUT_OF_STOCK_AT_APPROVAL",
                        event_seq=event_seq,
                        title_en="Order Cancelled — Out of Stock at Approval",
                        title_ur="آرڈر منسوخ — منظوری پر اسٹاک کم تھا",
                        body_en=(
                            f"Order {order_number} was automatically cancelled because stock "
                            "was insufficient when the customer approved."
                        ),
                        body_ur=(
                            f"آرڈر {order_number} خودکار طور پر منسوخ ہو گیا کیونکہ کسٹمر "
                            "کی منظوری کے وقت اسٹاک ناکافی تھا۔"
                        ),
                        deep_link_route=f"/seller/orders/{order_id}",
                        extra_payload={"order_number": order_number},
                    ),
                ),
                now_utc=ts,
            )

            return await get_customer_order_detail(
                session, order_id=order_id, customer_id=customer_id, now_utc=ts
            )

        # Apply snapshot updates & inserts, collect active (snapshot_id, listing_id, qty) for RESERVE
        active_to_reserve: list[tuple[uuid.UUID, uuid.UUID, Decimal]] = []
        new_subtotal_raw = _ZERO_PKR

        for s in snapshots:
            if s["line_status"] != "ACTIVE" or _d3(s["active_quantity"]) <= _ZERO_QTY:
                continue
            lid: uuid.UUID = s["listing_id"]
            pi = prop_by_source.get(lid)
            if pi is None:
                qty = _d3(s["active_quantity"])
                active_to_reserve.append((s["id"], lid, qty))
                new_subtotal_raw += _d2(s["active_line_total_pkr"])
            elif pi["action"] == "REMOVE":
                await _update_snapshot_line(
                    session,
                    snapshot_id=s["id"],
                    active_quantity=_ZERO_QTY,
                    active_line_total_pkr=_ZERO_PKR,
                    line_status="REMOVED_UNAVAILABLE",
                    now_utc=ts,
                )
            elif pi["action"] == "SET_QTY":
                new_qty = _d3(pi["new_quantity"])
                line_total = _compute_line_total(_d2(s["snapshot_unit_price_pkr"]), new_qty)
                await _update_snapshot_line(
                    session,
                    snapshot_id=s["id"],
                    active_quantity=new_qty,
                    active_line_total_pkr=line_total,
                    line_status="ACTIVE",
                    now_utc=ts,
                )
                active_to_reserve.append((s["id"], lid, new_qty))
                new_subtotal_raw += line_total
            elif pi["action"] == "SUBSTITUTE":
                await _update_snapshot_line(
                    session,
                    snapshot_id=s["id"],
                    active_quantity=_ZERO_QTY,
                    active_line_total_pkr=_ZERO_PKR,
                    line_status="REMOVED_UNAVAILABLE",
                    now_utc=ts,
                )
                target_lid: uuid.UUID = pi["target_listing_id"]
                target_listing = locked_listings[target_lid]
                target_price = _d2(pi["target_unit_price_pkr"])
                new_qty = _d3(pi["new_quantity"])
                new_snap_id = await _insert_substitute_snapshot(
                    session,
                    order_id=order_id,
                    seller_id=seller_id,
                    listing=target_listing,
                    unit_price_pkr=target_price,
                    new_quantity=new_qty,
                    proposal_id=proposal_id,
                    now_utc=ts,
                )
                active_to_reserve.append((new_snap_id, target_lid, new_qty))
                new_subtotal_raw += _compute_line_total(target_price, new_qty)

        # Decrement NUMERICAL stock & insert RESERVE (operation_id=NULL)
        await reserve_locked_order_stock(
            session,
            order_id=order_id,
            seller_id=seller_id,
            items=active_to_reserve,
            locked_listings=locked_listings,
            now_utc=ts,
        )

        subtotal, commission, total_cod = _recalculate_cod_totals(
            items_subtotal_pkr=new_subtotal_raw,
            delivery_fee_pkr=_d2(order["delivery_fee_pkr"]),
            platform_fee_pkr=_d2(order["platform_fee_pkr"]),
            commission_rate_bps=int(order["commission_rate_bps"]),
        )
        promised_eta_at = _normalize_dt_utc(latest_proposal["promised_eta_at"])

        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = 'ACCEPTED',
                    unavailable_origin_state = NULL,
                    accepted_at = :ts,
                    stock_reserved_at = :ts,
                    promised_eta_at = :promised_eta_at,
                    items_subtotal_pkr = :subtotal,
                    commission_amount_pkr = :commission,
                    total_cod_due_pkr = :total_cod,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "ts": ts,
                "promised_eta_at": promised_eta_at,
                "subtotal": subtotal,
                "commission": commission,
                "total_cod": total_cod,
            },
        )

        schedule_jobs = _build_op07_schedule(
            fulfilment_type=order["fulfilment_type"],
            promised_eta_at=promised_eta_at,
            scheduled_slot_end=order["scheduled_slot_end"],
            order_number=order_number,
        )

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
            to_order_status="ACCEPTED",
            from_payment_status=order["payment_status"],
            to_payment_status="COD_PENDING",
            from_delivery_status=order["delivery_status"],
            to_delivery_status=order["delivery_status"],
            actor_user_id=customer_id,
            actor_role="customer",
            note=note,
            cancel_job_types=None,
            schedule_jobs=schedule_jobs,
            notifications=(
                NotificationSpec(
                    user_id=order["seller_user_id"],
                    target_role="seller",
                    event_type="ORDER_UNAVAILABLE_PROPOSAL_APPROVED",
                    event_seq=event_seq,
                    title_en="Unavailable-Item Proposal Approved",
                    title_ur="تبدیلی کی تجویز منظور کر لی گئی",
                    body_en=(
                        f"Customer approved your unavailable-item changes for order "
                        f"{order_number}. The order is now ACCEPTED."
                    ),
                    body_ur=(
                        f"کسٹمر نے آرڈر {order_number} کی تبدیلیاں منظور کر لی ہیں۔ "
                        "آرڈر اب قبول شدہ حالت میں ہے۔"
                    ),
                    deep_link_route=f"/seller/orders/{order_id}",
                    extra_payload={
                        "order_number": order_number,
                        "proposal_id": str(proposal_id),
                    },
                ),
            ),
            now_utc=ts,
        )

        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    # -------------------------------------------------------------------------
    # Case B: origin_state IN ('ACCEPTED', 'PREPARING')
    # -------------------------------------------------------------------------
    all_unreversed = await fetch_unreversed_order_reservations(
        session,
        order_id=order_id,
        seller_id=seller_id,
    )

    # Lock ALL listings on the order (unreversed reservations + proposal sources & targets)
    # in ONE deterministic ORDER BY id ASC FOR UPDATE query so both success & fallback cancel
    # strictly obey Rank 5 lock order without ever re-locking out of order.
    all_lock_listing_ids: set[uuid.UUID] = {m["listing_id"] for m in all_unreversed}
    for pi in proposal_items:
        if pi["source_listing_id"] is not None:
            all_lock_listing_ids.add(pi["source_listing_id"])
        if pi["target_listing_id"] is not None:
            all_lock_listing_ids.add(pi["target_listing_id"])

    locked_listings = await lock_seller_listings_for_update(
        session,
        seller_id=seller_id,
        listing_ids=sorted(all_lock_listing_ids),
    )

    # Compute unreversed reserved qty per listing for effective SET_QTY stock check
    reserved_by_listing: dict[uuid.UUID, Decimal] = {}
    for m in all_unreversed:
        lid = m["listing_id"]
        reserved_by_listing[lid] = (
            reserved_by_listing.get(lid, _ZERO_QTY) + abs(_d3(m["quantity_delta"]))
        ).quantize(_THREE_DP, rounding=ROUND_HALF_UP)

    # Validate availability & stock for SET_QTY and SUBSTITUTE targets
    # Note: SET_QTY in ACCEPTED/PREPARING reduces an already-reserved item, so it does NOT require
    # seller_is_available = TRUE or deleted_at IS NULL; it only requires effective stock >= new_qty.
    stock_ok = True
    for pi in proposal_items:
        if pi["action"] == "SET_QTY":
            lid = pi["source_listing_id"]
            listing = locked_listings.get(lid)
            if listing is None:
                stock_ok = False
                break
            if listing["stock_mode"] == "NUMERICAL":
                current_qty = (
                    _d3(listing["stock_qty"])
                    if listing["stock_qty"] is not None
                    else _ZERO_QTY
                )
                effective_avail = (
                    current_qty + reserved_by_listing.get(lid, _ZERO_QTY)
                ).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
                if effective_avail < _d3(pi["new_quantity"]):
                    stock_ok = False
                    break
        elif pi["action"] == "SUBSTITUTE":
            target_lid = pi["target_listing_id"]
            if not _is_listing_available_and_in_stock(
                locked_listings.get(target_lid),
                _d3(pi["new_quantity"]),
            ):
                stock_ok = False
                break

    if not stock_ok:
        # Late approval shortage on ACCEPTED/PREPARING -> CANCELLED (SEL_OUT_OF_STOCK)
        # + cancel all remaining pending jobs + 1-to-1 restore ALL unreversed reservations
        remaining_job_ids = [jid for jid in all_job_ids if jid not in set(op05_job_ids)]
        await _cancel_locked_job_ids(session, job_ids=remaining_job_ids, now_utc=ts)
        cancel_note = note or "Stock became insufficient at proposal approval."

        new_stock_restored_at = order["stock_restored_at"]
        if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
            await restore_order_stock(
                session,
                order_id=order_id,
                seller_id=seller_id,
                locked_listings=locked_listings,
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
                    unavailable_origin_state = NULL,
                    cancellation_actor = 'SELLER',
                    cancellation_reason_code = 'SEL_OUT_OF_STOCK',
                    cancellation_note = :note,
                    cancelled_at = :ts,
                    stock_restored_at = :stock_restored_at,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_id": order_id,
                "note": cancel_note,
                "ts": ts,
                "stock_restored_at": new_stock_restored_at,
            },
        )

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
            to_order_status="CANCELLED",
            from_payment_status=order["payment_status"],
            to_payment_status="NOT_APPLICABLE_CANCELLED",
            from_delivery_status=order["delivery_status"],
            to_delivery_status="NOT_FULFILLED_CANCELLED",
            actor_user_id=customer_id,
            actor_role="customer",
            reason_code="SEL_OUT_OF_STOCK",
            note=cancel_note,
            cancel_job_types=None,
            notifications=(
                NotificationSpec(
                    user_id=order["customer_id"],
                    target_role="customer",
                    event_type="ORDER_CANCELLED_OUT_OF_STOCK_AT_APPROVAL",
                    event_seq=event_seq,
                    title_en="Order Cancelled — Out of Stock",
                    title_ur="آرڈر منسوخ — اسٹاک ختم ہو گیا",
                    body_en=(
                        f"Order {order_number} could not be resumed because a replacement "
                        "or adjusted item ran out of stock before approval."
                    ),
                    body_ur=(
                        f"آرڈر {order_number} جاری نہ رکھا جا سکا کیونکہ منظوری سے پہلے "
                        "متبادل آئٹم کا اسٹاک ختم ہو گیا۔"
                    ),
                    deep_link_route=f"/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
                NotificationSpec(
                    user_id=order["seller_user_id"],
                    target_role="seller",
                    event_type="ORDER_CANCELLED_OUT_OF_STOCK_AT_APPROVAL",
                    event_seq=event_seq,
                    title_en="Order Cancelled — Out of Stock at Approval",
                    title_ur="آرڈر منسوخ — منظوری پر اسٹاک کم تھا",
                    body_en=(
                        f"Order {order_number} was automatically cancelled and reserved stock "
                        "was restored because replacement stock was insufficient at approval."
                    ),
                    body_ur=(
                        f"آرڈر {order_number} خودکار طور پر منسوخ ہو گیا اور ریزرو اسٹاک "
                        "بحال کر دیا گیا کیونکہ منظوری پر اسٹاک ناکافی تھا۔"
                    ),
                    deep_link_route=f"/seller/orders/{order_id}",
                    extra_payload={"order_number": order_number},
                ),
            ),
            now_utc=ts,
        )

        return await get_customer_order_detail(
            session, order_id=order_id, customer_id=customer_id, now_utc=ts
        )

    # Apply snapshot updates & inserts, collect affected listings for 1-to-1 reversal + RESERVE_ADJUST
    affected_source_listings: set[uuid.UUID] = set()
    new_reserves: list[tuple[uuid.UUID, uuid.UUID, Decimal]] = []
    new_subtotal_raw = _ZERO_PKR

    for s in snapshots:
        if s["line_status"] != "ACTIVE" or _d3(s["active_quantity"]) <= _ZERO_QTY:
            continue
        lid = s["listing_id"]
        pi = prop_by_source.get(lid)
        if pi is None:
            new_subtotal_raw += _d2(s["active_line_total_pkr"])
        elif pi["action"] == "REMOVE":
            affected_source_listings.add(lid)
            await _update_snapshot_line(
                session,
                snapshot_id=s["id"],
                active_quantity=_ZERO_QTY,
                active_line_total_pkr=_ZERO_PKR,
                line_status="REMOVED_UNAVAILABLE",
                now_utc=ts,
            )
        elif pi["action"] == "SET_QTY":
            affected_source_listings.add(lid)
            new_qty = _d3(pi["new_quantity"])
            line_total = _compute_line_total(_d2(s["snapshot_unit_price_pkr"]), new_qty)
            await _update_snapshot_line(
                session,
                snapshot_id=s["id"],
                active_quantity=new_qty,
                active_line_total_pkr=line_total,
                line_status="ACTIVE",
                now_utc=ts,
            )
            new_reserves.append((s["id"], lid, new_qty))
            new_subtotal_raw += line_total
        elif pi["action"] == "SUBSTITUTE":
            affected_source_listings.add(lid)
            await _update_snapshot_line(
                session,
                snapshot_id=s["id"],
                active_quantity=_ZERO_QTY,
                active_line_total_pkr=_ZERO_PKR,
                line_status="REMOVED_UNAVAILABLE",
                now_utc=ts,
            )
            target_lid = pi["target_listing_id"]
            target_listing = locked_listings[target_lid]
            target_price = _d2(pi["target_unit_price_pkr"])
            new_qty = _d3(pi["new_quantity"])
            new_snap_id = await _insert_substitute_snapshot(
                session,
                order_id=order_id,
                seller_id=seller_id,
                listing=target_listing,
                unit_price_pkr=target_price,
                new_quantity=new_qty,
                proposal_id=proposal_id,
                now_utc=ts,
            )
            new_reserves.append((new_snap_id, target_lid, new_qty))
            new_subtotal_raw += _compute_line_total(target_price, new_qty)

    unreversed_to_reverse = [
        m for m in all_unreversed if m["listing_id"] in affected_source_listings
    ]

    await adjust_locked_order_stock(
        session,
        order_id=order_id,
        seller_id=seller_id,
        operation_id=proposal_id,
        unreversed_to_reverse=unreversed_to_reverse,
        new_reserves=new_reserves,
        locked_listings=locked_listings,
        now_utc=ts,
    )

    subtotal, commission, total_cod = _recalculate_cod_totals(
        items_subtotal_pkr=new_subtotal_raw,
        delivery_fee_pkr=_d2(order["delivery_fee_pkr"]),
        platform_fee_pkr=_d2(order["platform_fee_pkr"]),
        commission_rate_bps=int(order["commission_rate_bps"]),
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = :origin_state,
                unavailable_origin_state = NULL,
                items_subtotal_pkr = :subtotal,
                commission_amount_pkr = :commission,
                total_cod_due_pkr = :total_cod,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_id": order_id,
            "origin_state": origin_state,
            "subtotal": subtotal,
            "commission": commission,
            "total_cod": total_cod,
            "ts": ts,
        },
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status="AWAITING_CUSTOMER_ITEM_APPROVAL",
        to_order_status=origin_state,
        from_payment_status=order["payment_status"],
        to_payment_status=order["payment_status"],
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=customer_id,
        actor_role="customer",
        note=note,
        cancel_job_types=None,
        notifications=(
            NotificationSpec(
                user_id=order["seller_user_id"],
                target_role="seller",
                event_type="ORDER_UNAVAILABLE_PROPOSAL_APPROVED",
                event_seq=event_seq,
                title_en="Unavailable-Item Proposal Approved",
                title_ur="تبدیلی کی تجویز منظور کر لی گئی",
                body_en=(
                    f"Customer approved your unavailable-item changes for order "
                    f"{order_number}. The order has resumed {origin_state}."
                ),
                body_ur=(
                    f"کسٹمر نے آرڈر {order_number} کی تبدیلیاں منظور کر لی ہیں۔ "
                    f"آرڈر دوبارہ {origin_state} حالت میں ہے۔"
                ),
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={
                    "order_number": order_number,
                    "proposal_id": str(proposal_id),
                },
            ),
        ),
        now_utc=ts,
    )

    return await get_customer_order_detail(
        session, order_id=order_id, customer_id=customer_id, now_utc=ts
    )
