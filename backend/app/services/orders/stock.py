"""Atomic NUMERICAL stock reservation and 1-to-1 movement restoration (`04` §4.3, `05` #24, `06` §8).

All functions run inside the caller's existing READ COMMITTED transaction after
Rank 3 (`orders FOR UPDATE`) and Rank 4 (`scheduled_jobs FOR UPDATE`) locks have
already been acquired. This module acquires ONLY Rank 5 (`seller_listings
ORDER BY id ASC FOR UPDATE`) and triggers Rank 6 (`stock_movements FOR UPDATE`
inside `fn_validate_stock_movement_reversal`).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError

_THREE_DP = Decimal("0.001")
_ZERO_QTY = Decimal("0.000")


def _q3(value: Decimal | str | int) -> Decimal:
    return Decimal(value).quantize(_THREE_DP, rounding=ROUND_HALF_UP)


async def reserve_order_stock(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    seller_id: uuid.UUID,
    now_utc: datetime | None = None,
) -> list[uuid.UUID]:
    """Lock order listings in `id ASC` order, validate availability/stock, decrement NUMERICAL qty, and log RESERVE.

    - Locks `seller_listings` WITHOUT filtering `deleted_at IS NULL` in SQL so soft-deleted listings
      are still detected deterministically as `409 ITEM_UNAVAILABLE`.
    - For `TOGGLE` listings: validates availability/moderation/non-deleted only; inserts zero
      `stock_movements` rows and leaves `stock_qty = NULL`.
    - For `NUMERICAL` listings: decrements `stock_qty = stock_qty - active_quantity` (NEVER modifies
      `seller_is_available`) and inserts a `RESERVE` row (`quantity_delta = -active_quantity`,
      `operation_id = NULL`, `reversed_movement_id = NULL`).
    """
    ts = now_utc or datetime.now(timezone.utc)

    snapshots = (
        await session.execute(
            text(
                """
                SELECT id, listing_id, active_quantity
                FROM public.order_item_snapshots
                WHERE order_id = :order_id
                  AND line_status = 'ACTIVE'
                  AND active_quantity > 0
                ORDER BY listing_id ASC
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().all()

    if not snapshots:
        return []

    listing_ids = [snap["listing_id"] for snap in snapshots]

    locked_rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       seller_id,
                       stock_mode,
                       stock_qty,
                       seller_is_available,
                       moderation_status,
                       deleted_at
                FROM public.seller_listings
                WHERE id = ANY(:listing_ids)
                  AND seller_id = :seller_id
                ORDER BY id ASC
                FOR UPDATE
                """
            ),
            {"listing_ids": listing_ids, "seller_id": seller_id},
        )
    ).mappings().all()

    listings_by_id = {row["id"]: row for row in locked_rows}

    # Validate all lines before mutating any row
    numerical_reservations: list[tuple[uuid.UUID, uuid.UUID, Decimal, Decimal]] = []
    for snap in snapshots:
        lid: uuid.UUID = snap["listing_id"]
        listing = listings_by_id.get(lid)
        if (
            listing is None
            or listing["deleted_at"] is not None
            or listing["moderation_status"] != "ACTIVE"
            or not bool(listing["seller_is_available"])
        ):
            raise AppError(
                409,
                "ITEM_UNAVAILABLE",
                "One or more items in this order are no longer available.",
                details={"listing_id": str(lid)},
            )

        if listing["stock_mode"] == "NUMERICAL":
            req_qty = _q3(snap["active_quantity"])
            avail_qty = _q3(listing["stock_qty"]) if listing["stock_qty"] is not None else _ZERO_QTY
            if avail_qty < req_qty:
                raise AppError(
                    409,
                    "INSUFFICIENT_STOCK",
                    "Insufficient stock to accept this order.",
                    details={
                        "listing_id": str(lid),
                        "available_qty": str(avail_qty),
                        "requested_qty": str(req_qty),
                    },
                )
            new_qty = (avail_qty - req_qty).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
            numerical_reservations.append((snap["id"], lid, req_qty, new_qty))

    created_movement_ids: list[uuid.UUID] = []
    for snapshot_id, lid, req_qty, new_qty in numerical_reservations:
        await session.execute(
            text(
                """
                UPDATE public.seller_listings
                SET stock_qty = :new_qty,
                    updated_at = :updated_at
                WHERE id = :listing_id
                  AND seller_id = :seller_id
                """
            ),
            {
                "new_qty": new_qty,
                "updated_at": ts,
                "listing_id": lid,
                "seller_id": seller_id,
            },
        )

        movement_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.stock_movements (
                        order_id,
                        seller_id,
                        listing_id,
                        order_item_snapshot_id,
                        movement_type,
                        operation_id,
                        quantity_delta,
                        reversed_movement_id,
                        created_at
                    )
                    VALUES (
                        :order_id,
                        :seller_id,
                        :listing_id,
                        :order_item_snapshot_id,
                        'RESERVE',
                        NULL,
                        :quantity_delta,
                        NULL,
                        :created_at
                    )
                    RETURNING id
                    """
                ),
                {
                    "order_id": order_id,
                    "seller_id": seller_id,
                    "listing_id": lid,
                    "order_item_snapshot_id": snapshot_id,
                    "quantity_delta": -req_qty,
                    "created_at": ts,
                },
            )
        ).scalar_one()
        created_movement_ids.append(movement_id)

    return created_movement_ids


async def restore_order_stock(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    seller_id: uuid.UUID,
    listing_ids: Sequence[uuid.UUID] | None = None,
    locked_listings: dict[uuid.UUID, dict[str, Any]] | None = None,
    now_utc: datetime | None = None,
) -> list[uuid.UUID]:
    """Restore unreversed RESERVE / RESERVE_ADJUST movements for `order_id` strictly 1-to-1.

    - Optionally filters to `listing_ids` (e.g. partial removal on ACCEPTED/PREPARING).
    - Acquires Rank 5 locks on `seller_listings` in `id ASC` order WITHOUT filtering `deleted_at IS NULL`
      (unless caller already holds `locked_listings` from an earlier Rank 5 lock).
    - NEVER modifies `seller_is_available`.
    - For `RESERVE` -> inserts `RESTORE` (`operation_id = NULL`, `reversed_movement_id = m.id`).
    - For `RESERVE_ADJUST` -> inserts `RESTORE_ADJUST` (`operation_id = m.operation_id`,
      `reversed_movement_id = m.id`).
    - Each insert fires `trg_stock_movements_validate_reversal` (Rank 6 lock on `m.id`).
    """
    ts = now_utc or datetime.now(timezone.utc)

    unreversed = await fetch_unreversed_order_reservations(
        session,
        order_id=order_id,
        seller_id=seller_id,
        listing_ids=listing_ids,
    )

    if not unreversed:
        return []

    distinct_listing_ids = sorted({row["listing_id"] for row in unreversed})

    if locked_listings is not None:
        listings_by_id = locked_listings
    else:
        # Rank 5 lock BEFORE any Rank 6 trigger lock on stock_movements
        listings_by_id = await lock_seller_listings_for_update(
            session,
            seller_id=seller_id,
            listing_ids=distinct_listing_ids,
        )

    restore_totals: dict[uuid.UUID, Decimal] = {}
    reversal_rows: list[dict[str, object]] = []

    for m in unreversed:
        lid: uuid.UUID = m["listing_id"]
        restore_qty = abs(_q3(m["quantity_delta"]))
        if m["movement_type"] == "RESERVE":
            rev_type = "RESTORE"
            rev_op_id = None
        else:
            rev_type = "RESTORE_ADJUST"
            rev_op_id = m["operation_id"]

        restore_totals[lid] = (restore_totals.get(lid, _ZERO_QTY) + restore_qty).quantize(
            _THREE_DP, rounding=ROUND_HALF_UP
        )
        reversal_rows.append(
            {
                "order_id": order_id,
                "seller_id": seller_id,
                "listing_id": lid,
                "order_item_snapshot_id": m["order_item_snapshot_id"],
                "movement_type": rev_type,
                "operation_id": rev_op_id,
                "quantity_delta": restore_qty,
                "reversed_movement_id": m["id"],
                "created_at": ts,
            }
        )

    # Update seller_listings.stock_qty (Rank 5 already held; never touch seller_is_available)
    for lid in distinct_listing_ids:
        listing = listings_by_id.get(lid)
        if listing is not None and listing["stock_mode"] == "NUMERICAL":
            current_qty = _q3(listing["stock_qty"]) if listing["stock_qty"] is not None else _ZERO_QTY
            new_qty = (current_qty + restore_totals[lid]).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
            await session.execute(
                text(
                    """
                    UPDATE public.seller_listings
                    SET stock_qty = :new_qty,
                        updated_at = :updated_at
                    WHERE id = :listing_id
                      AND seller_id = :seller_id
                    """
                ),
                {
                    "new_qty": new_qty,
                    "updated_at": ts,
                    "listing_id": lid,
                    "seller_id": seller_id,
                },
            )

    # Insert 1-to-1 reversal rows (fires Rank 6 BEFORE INSERT trigger)
    created_reversal_ids: list[uuid.UUID] = []
    for params in reversal_rows:
        rev_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.stock_movements (
                        order_id,
                        seller_id,
                        listing_id,
                        order_item_snapshot_id,
                        movement_type,
                        operation_id,
                        quantity_delta,
                        reversed_movement_id,
                        created_at
                    )
                    VALUES (
                        :order_id,
                        :seller_id,
                        :listing_id,
                        :order_item_snapshot_id,
                        :movement_type,
                        :operation_id,
                        :quantity_delta,
                        :reversed_movement_id,
                        :created_at
                    )
                    RETURNING id
                    """
                ),
                params,
            )
        ).scalar_one()
        created_reversal_ids.append(rev_id)

    return created_reversal_ids


async def lock_seller_listings_for_update(
    session: AsyncSession,
    *,
    seller_id: uuid.UUID,
    listing_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, dict[str, Any]]:
    """Acquire Rank 5 locks on `seller_listings` in deterministic `id ASC` order (no `deleted_at` filter)."""
    unique_ids = sorted(set(listing_ids))
    if not unique_ids:
        return {}

    rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       seller_id,
                       global_product_id,
                       title_en,
                       title_ur,
                       price_pkr,
                       unit_type,
                       custom_unit_label,
                       stock_mode,
                       stock_qty,
                       seller_is_available,
                       moderation_status,
                       deleted_at
                FROM public.seller_listings
                WHERE id = ANY(:listing_ids)
                  AND seller_id = :seller_id
                ORDER BY id ASC
                FOR UPDATE
                """
            ),
            {"listing_ids": unique_ids, "seller_id": seller_id},
        )
    ).mappings().all()

    return {row["id"]: dict(row) for row in rows}


async def fetch_unreversed_order_reservations(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    seller_id: uuid.UUID,
    listing_ids: Sequence[uuid.UUID] | None = None,
) -> list[dict[str, Any]]:
    """Return unreversed RESERVE / RESERVE_ADJUST movements for `order_id`."""
    if listing_ids is not None:
        unique_ids = sorted(set(listing_ids))
        if not unique_ids:
            return []
        rows = (
            await session.execute(
                text(
                    """
                    SELECT m.id,
                           m.listing_id,
                           m.order_item_snapshot_id,
                           m.movement_type,
                           m.operation_id,
                           m.quantity_delta
                    FROM public.stock_movements m
                    WHERE m.order_id = :order_id
                      AND m.seller_id = :seller_id
                      AND m.listing_id = ANY(:listing_ids)
                      AND m.movement_type IN ('RESERVE', 'RESERVE_ADJUST')
                      AND NOT EXISTS (
                          SELECT 1
                          FROM public.stock_movements r
                          WHERE r.reversed_movement_id = m.id
                      )
                    ORDER BY m.listing_id ASC, m.created_at ASC, m.id ASC
                    """
                ),
                {
                    "order_id": order_id,
                    "seller_id": seller_id,
                    "listing_ids": unique_ids,
                },
            )
        ).mappings().all()
    else:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT m.id,
                           m.listing_id,
                           m.order_item_snapshot_id,
                           m.movement_type,
                           m.operation_id,
                           m.quantity_delta
                    FROM public.stock_movements m
                    WHERE m.order_id = :order_id
                      AND m.seller_id = :seller_id
                      AND m.movement_type IN ('RESERVE', 'RESERVE_ADJUST')
                      AND NOT EXISTS (
                          SELECT 1
                          FROM public.stock_movements r
                          WHERE r.reversed_movement_id = m.id
                      )
                    ORDER BY m.listing_id ASC, m.created_at ASC, m.id ASC
                    """
                ),
                {"order_id": order_id, "seller_id": seller_id},
            )
        ).mappings().all()

    return [dict(r) for r in rows]


async def reserve_locked_order_stock(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    seller_id: uuid.UUID,
    items: Sequence[tuple[uuid.UUID, uuid.UUID, Decimal]],
    locked_listings: dict[uuid.UUID, dict[str, Any]],
    now_utc: datetime | None = None,
) -> list[uuid.UUID]:
    """Decrement NUMERICAL `stock_qty` and insert `RESERVE` (`operation_id=NULL`) using already-locked listings.

    Caller must have already acquired Rank 5 `ORDER BY id ASC FOR UPDATE` locks via
    `lock_seller_listings_for_update` and verified availability & stock sufficiency.
    `items` is a sequence of `(snapshot_id, listing_id, active_quantity)`.
    """
    ts = now_utc or datetime.now(timezone.utc)
    created_ids: list[uuid.UUID] = []

    for snapshot_id, lid, req_qty in sorted(items, key=lambda x: x[1]):
        listing = locked_listings.get(lid)
        if listing is None or listing["stock_mode"] != "NUMERICAL":
            continue

        qty = _q3(req_qty)
        avail_qty = _q3(listing["stock_qty"]) if listing["stock_qty"] is not None else _ZERO_QTY
        new_qty = (avail_qty - qty).quantize(_THREE_DP, rounding=ROUND_HALF_UP)

        await session.execute(
            text(
                """
                UPDATE public.seller_listings
                SET stock_qty = :new_qty,
                    updated_at = :updated_at
                WHERE id = :listing_id
                  AND seller_id = :seller_id
                """
            ),
            {
                "new_qty": new_qty,
                "updated_at": ts,
                "listing_id": lid,
                "seller_id": seller_id,
            },
        )
        listing["stock_qty"] = new_qty

        movement_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.stock_movements (
                        order_id,
                        seller_id,
                        listing_id,
                        order_item_snapshot_id,
                        movement_type,
                        operation_id,
                        quantity_delta,
                        reversed_movement_id,
                        created_at
                    )
                    VALUES (
                        :order_id,
                        :seller_id,
                        :listing_id,
                        :order_item_snapshot_id,
                        'RESERVE',
                        NULL,
                        :quantity_delta,
                        NULL,
                        :created_at
                    )
                    RETURNING id
                    """
                ),
                {
                    "order_id": order_id,
                    "seller_id": seller_id,
                    "listing_id": lid,
                    "order_item_snapshot_id": snapshot_id,
                    "quantity_delta": -qty,
                    "created_at": ts,
                },
            )
        ).scalar_one()
        created_ids.append(movement_id)

    return created_ids


async def adjust_locked_order_stock(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    seller_id: uuid.UUID,
    operation_id: uuid.UUID,
    unreversed_to_reverse: Sequence[dict[str, Any]],
    new_reserves: Sequence[tuple[uuid.UUID, uuid.UUID, Decimal]],
    locked_listings: dict[uuid.UUID, dict[str, Any]],
    now_utc: datetime | None = None,
) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Atomically reverse affected reservations 1-to-1 and insert `RESERVE_ADJUST` rows for OP-05 approval.

    Caller must have already acquired Rank 5 `ORDER BY id ASC FOR UPDATE` locks via
    `lock_seller_listings_for_update` and verified availability & stock sufficiency.
    - Updates `seller_listings.stock_qty` by net delta (`+ restored - reserved`), never touching `seller_is_available`.
    - Inserts 1-to-1 `RESTORE` (`operation_id=NULL`) or `RESTORE_ADJUST` (`operation_id=m.operation_id`).
    - Inserts `RESERVE_ADJUST` (`operation_id=operation_id`, `quantity_delta=-new_qty`) for NUMERICAL items.
    """
    ts = now_utc or datetime.now(timezone.utc)

    net_deltas: dict[uuid.UUID, Decimal] = {}
    reversal_rows: list[dict[str, Any]] = []

    for m in unreversed_to_reverse:
        lid: uuid.UUID = m["listing_id"]
        restore_qty = abs(_q3(m["quantity_delta"]))
        if m["movement_type"] == "RESERVE":
            rev_type = "RESTORE"
            rev_op_id = None
        else:
            rev_type = "RESTORE_ADJUST"
            rev_op_id = m["operation_id"]

        net_deltas[lid] = (net_deltas.get(lid, _ZERO_QTY) + restore_qty).quantize(
            _THREE_DP, rounding=ROUND_HALF_UP
        )
        reversal_rows.append(
            {
                "order_id": order_id,
                "seller_id": seller_id,
                "listing_id": lid,
                "order_item_snapshot_id": m["order_item_snapshot_id"],
                "movement_type": rev_type,
                "operation_id": rev_op_id,
                "quantity_delta": restore_qty,
                "reversed_movement_id": m["id"],
                "created_at": ts,
            }
        )

    numerical_new_reserves: list[tuple[uuid.UUID, uuid.UUID, Decimal]] = []
    for snapshot_id, lid, new_qty in sorted(new_reserves, key=lambda x: x[1]):
        listing = locked_listings.get(lid)
        if listing is None or listing["stock_mode"] != "NUMERICAL":
            continue
        qty = _q3(new_qty)
        net_deltas[lid] = (net_deltas.get(lid, _ZERO_QTY) - qty).quantize(
            _THREE_DP, rounding=ROUND_HALF_UP
        )
        numerical_new_reserves.append((snapshot_id, lid, qty))

    # Update seller_listings.stock_qty in deterministic id ASC order (Rank 5 already held)
    for lid in sorted(net_deltas.keys()):
        listing = locked_listings.get(lid)
        if listing is None or listing["stock_mode"] != "NUMERICAL":
            continue
        delta = net_deltas[lid]
        if delta == _ZERO_QTY:
            continue
        current_qty = _q3(listing["stock_qty"]) if listing["stock_qty"] is not None else _ZERO_QTY
        new_qty = (current_qty + delta).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
        await session.execute(
            text(
                """
                UPDATE public.seller_listings
                SET stock_qty = :new_qty,
                    updated_at = :updated_at
                WHERE id = :listing_id
                  AND seller_id = :seller_id
                """
            ),
            {
                "new_qty": new_qty,
                "updated_at": ts,
                "listing_id": lid,
                "seller_id": seller_id,
            },
        )
        listing["stock_qty"] = new_qty

    # Insert 1-to-1 reversal rows (fires Rank 6 BEFORE INSERT trigger)
    created_reversal_ids: list[uuid.UUID] = []
    for params in reversal_rows:
        rev_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.stock_movements (
                        order_id,
                        seller_id,
                        listing_id,
                        order_item_snapshot_id,
                        movement_type,
                        operation_id,
                        quantity_delta,
                        reversed_movement_id,
                        created_at
                    )
                    VALUES (
                        :order_id,
                        :seller_id,
                        :listing_id,
                        :order_item_snapshot_id,
                        :movement_type,
                        :operation_id,
                        :quantity_delta,
                        :reversed_movement_id,
                        :created_at
                    )
                    RETURNING id
                    """
                ),
                params,
            )
        ).scalar_one()
        created_reversal_ids.append(rev_id)

    # Insert new RESERVE_ADJUST rows
    created_reserve_ids: list[uuid.UUID] = []
    for snapshot_id, lid, qty in numerical_new_reserves:
        res_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.stock_movements (
                        order_id,
                        seller_id,
                        listing_id,
                        order_item_snapshot_id,
                        movement_type,
                        operation_id,
                        quantity_delta,
                        reversed_movement_id,
                        created_at
                    )
                    VALUES (
                        :order_id,
                        :seller_id,
                        :listing_id,
                        :order_item_snapshot_id,
                        'RESERVE_ADJUST',
                        :operation_id,
                        :quantity_delta,
                        NULL,
                        :created_at
                    )
                    RETURNING id
                    """
                ),
                {
                    "order_id": order_id,
                    "seller_id": seller_id,
                    "listing_id": lid,
                    "order_item_snapshot_id": snapshot_id,
                    "operation_id": operation_id,
                    "quantity_delta": -qty,
                    "created_at": ts,
                },
            )
        ).scalar_one()
        created_reserve_ids.append(res_id)

    return created_reversal_ids, created_reserve_ids
