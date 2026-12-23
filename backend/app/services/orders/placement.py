"""Lock-first atomic COD order placement service (`06` §7.1, `04` §4.4).

Canonical lock order strictly ascending:
  Rank 1: user_profiles (FOR UPDATE)
  Rank 2: seller_profiles (FOR SHARE)
  Rank 5: seller_listings (ORDER BY id ASC FOR SHARE)

Checkout performs pre-validation ONLY: it NEVER updates `seller_listings.stock_qty`
and NEVER inserts `stock_movements` rows.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_owner
from app.core.errors import AppError
from app.schemas.orders import CustomerOrderDetailResponse, OrderCreateRequest
from app.services.cod_trust import compute_customer_cod_trust
from app.services.geo import (
    DEFAULT_TIMEZONE,
    compute_closed_reason_badge_sql,
    compute_open_status_sql,
    get_local_clock,
    haversine_km_sql,
)
from app.services.order_events import (
    NotificationSpec,
    ScheduledJobSpec,
    emit_order_event,
)
from app.services.orders.views import get_customer_order_detail

_TWO_DP = Decimal("0.01")
_THREE_DP = Decimal("0.001")
_MAX_QTY = Decimal("9999999.999")
_MAX_MONEY = Decimal("99999999.99")
_MAX_OPEN_PLACED_ORDERS = 3
_OP01_TIMEOUT_MINUTES = 15
_MAX_IDEMPOTENCY_KEY_LEN = 128


@dataclass(frozen=True, slots=True)
class OrderPlacementResult:
    """Outcome of `place_order` indicating fresh creation (`201`) vs idempotent replay (`200`)."""

    order: CustomerOrderDetailResponse
    is_replay: bool


def validate_idempotency_key(raw_key: str | None) -> str:
    """Validate required `Idempotency-Key` header (non-blank printable ASCII <= 128 chars)."""
    if raw_key is None:
        raise AppError(400, "INVALID_IDEMPOTENCY_KEY", "Idempotency-Key header is required.")
    key = raw_key.strip()
    if not key or len(key) > _MAX_IDEMPOTENCY_KEY_LEN:
        raise AppError(
            400,
            "INVALID_IDEMPOTENCY_KEY",
            "Idempotency-Key must be a non-empty printable ASCII string up to 128 characters.",
        )
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in key):
        raise AppError(
            400,
            "INVALID_IDEMPOTENCY_KEY",
            "Idempotency-Key must contain only printable ASCII characters.",
        )
    return key


def _aggregate_items(payload: OrderCreateRequest) -> list[tuple[uuid.UUID, Decimal]]:
    """Aggregate duplicate `listing_id` entries summing quantities (3dp ROUND_HALF_UP), sorted by id ASC."""
    totals: dict[uuid.UUID, Decimal] = {}
    for item in payload.items:
        prev = totals.get(item.listing_id, Decimal("0.000"))
        summed = (prev + item.quantity).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
        if summed <= Decimal("0.000") or summed > _MAX_QTY:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Aggregated item quantity must be between 0.001 and 9999999.999.",
                details={"reason": "INVALID_ITEM_QUANTITY", "listing_id": str(item.listing_id)},
            )
        totals[item.listing_id] = summed
    return sorted(totals.items(), key=lambda pair: pair[0])


def _normalize_dt_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _check_idempotency_parity(
    *,
    payload: OrderCreateRequest,
    sorted_items: list[tuple[uuid.UUID, Decimal]],
    existing_order: dict[str, Any],
    existing_snapshots: list[dict[str, Any]],
) -> bool:
    """Verify exact parity on all request parameters and original items (`06` §7.1 Step 3)."""
    if payload.seller_id != existing_order["seller_id"]:
        return False
    if payload.fulfilment_type != existing_order["fulfilment_type"]:
        return False
    if payload.schedule_type != existing_order["schedule_type"]:
        return False
    if _normalize_dt_utc(payload.scheduled_slot_start) != _normalize_dt_utc(existing_order["scheduled_slot_start"]):
        return False
    if _normalize_dt_utc(payload.scheduled_slot_end) != _normalize_dt_utc(existing_order["scheduled_slot_end"]):
        return False
    if payload.contact_phone != existing_order["customer_contact_phone"]:
        return False
    if payload.unavailable_pref != existing_order["unavailable_pref"]:
        return False

    if payload.fulfilment_type == "PICKUP":
        if (
            payload.delivery_address_id is not None
            or existing_order["delivery_area_id"] is not None
            or existing_order["delivery_address_snapshot"] is not None
        ):
            return False
    else:
        snap = existing_order["delivery_address_snapshot"]
        if (
            payload.delivery_address_id is None
            or not isinstance(snap, dict)
            or str(payload.delivery_address_id) != str(snap.get("address_id", ""))
        ):
            return False

    existing_items = [
        (r["listing_id"], Decimal(r["original_quantity"]).quantize(_THREE_DP, rounding=ROUND_HALF_UP))
        for r in existing_snapshots
    ]
    return sorted_items == existing_items


async def place_order(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    idempotency_key_raw: str | None,
    payload: OrderCreateRequest,
    now_utc: datetime | None = None,
) -> OrderPlacementResult:
    """Execute lock-first atomic COD order placement inside the caller's READ COMMITTED transaction."""
    ts = now_utc or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    # 1. Pre-lock input validation
    idempotency_key = validate_idempotency_key(idempotency_key_raw)
    sorted_items = _aggregate_items(payload)

    # 2. Rank 1 Lock: user_profiles FOR UPDATE
    user_row = (
        await session.execute(
            text(
                """
                SELECT id, is_banned, is_restricted, restriction_until, anonymized_at
                FROM public.user_profiles
                WHERE id = :customer_id
                FOR UPDATE
                """
            ),
            {"customer_id": customer_id},
        )
    ).mappings().first()

    if user_row is None:
        raise AppError(401, "UNAUTHENTICATED", "User profile not initialized.")
    if user_row["anonymized_at"] is not None:
        raise AppError(403, "ACCOUNT_ANONYMIZED", "This account has been anonymized.")
    if user_row["is_banned"]:
        raise AppError(403, "ACCOUNT_BANNED", "This account has been banned.")
    restriction_until: datetime | None = user_row["restriction_until"]
    if user_row["is_restricted"] and (restriction_until is None or restriction_until > ts):
        details = (
            {"restriction_until": restriction_until.isoformat()}
            if restriction_until is not None
            else {}
        )
        raise AppError(403, "ACCOUNT_RESTRICTED", "This account is currently restricted.", details=details)

    # 3. Idempotency lookup & full request parity check (never touches user_addresses)
    existing_order = (
        await session.execute(
            text(
                """
                SELECT id,
                       seller_id,
                       fulfilment_type,
                       schedule_type,
                       scheduled_slot_start,
                       scheduled_slot_end,
                       customer_contact_phone,
                       unavailable_pref,
                       delivery_area_id,
                       delivery_address_snapshot
                FROM public.orders
                WHERE customer_id = :customer_id
                  AND idempotency_key = :idempotency_key
                """
            ),
            {"customer_id": customer_id, "idempotency_key": idempotency_key},
        )
    ).mappings().first()

    if existing_order is not None:
        existing_snaps = (
            await session.execute(
                text(
                    """
                    SELECT listing_id, original_quantity
                    FROM public.order_item_snapshots
                    WHERE order_id = :order_id
                      AND added_via_proposal_id IS NULL
                    ORDER BY listing_id ASC
                    """
                ),
                {"order_id": existing_order["id"]},
            )
        ).mappings().all()

        if _check_idempotency_parity(
            payload=payload,
            sorted_items=sorted_items,
            existing_order=dict(existing_order),
            existing_snapshots=[dict(r) for r in existing_snaps],
        ):
            replayed = await get_customer_order_detail(
                session,
                order_id=existing_order["id"],
                customer_id=customer_id,
                now_utc=ts,
            )
            return OrderPlacementResult(order=replayed, is_replay=True)

        raise AppError(
            409,
            "IDEMPOTENCY_CONFLICT",
            "Idempotency-Key was already used with a different order payload.",
        )

    # Reject FYP Stretch SCHEDULED orders cleanly with canonical 422 VALIDATION_ERROR
    if payload.schedule_type == "SCHEDULED":
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Scheduled orders are not supported in the current MVP release.",
            details={"reason": "SCHEDULED_NOT_SUPPORTED"},
        )
    if payload.scheduled_slot_start is not None or payload.scheduled_slot_end is not None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Immediate orders must not specify scheduled_slot_start or scheduled_slot_end.",
            details={"reason": "IMMEDIATE_ORDER_CANNOT_HAVE_SLOTS"},
        )

    # 3b. Smart COD Trust & Strike check (under Rank 1 user_profiles FOR UPDATE, after idempotency replay)
    customer_trust = await compute_customer_cod_trust(session, customer_id, now=ts)
    if customer_trust.tier == "PICKUP_ONLY" and payload.fulfilment_type == "DELIVERY":
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Delivery is temporarily disabled for your account due to recent failed handovers. Please place a pickup order instead.",
            details={
                "reason": "COD_DELIVERY_RESTRICTED_PICKUP_ONLY",
                "tier": customer_trust.tier,
                "verified_refusals_30d": customer_trust.verified_refusals_30d,
            },
        )

    # 4. Max-3 PLACED orders check
    active_placed_count = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.orders
                    WHERE customer_id = :customer_id
                      AND order_status = 'PLACED'
                    """
                ),
                {"customer_id": customer_id},
            )
        ).scalar_one()
    )
    if active_placed_count >= _MAX_OPEN_PLACED_ORDERS:
        raise AppError(
            409,
            "MAX_OPEN_ORDERS_REACHED",
            "You already have 3 open placed orders awaiting seller response.",
            details={
                "active_placed_count": active_placed_count,
                "max_allowed": _MAX_OPEN_PLACED_ORDERS,
            },
        )

    # 5. Rank 2 Lock: seller_profiles FOR SHARE joined with cities.timezone
    seller_row = (
        await session.execute(
            text(
                """
                SELECT sp.id,
                       sp.user_id,
                       sp.verification_status,
                       sp.deleted_at,
                       sp.city_id,
                       sp.shop_name_en,
                       sp.shop_name_ur,
                       sp.is_manually_open,
                       sp.temp_closed_until,
                       sp.vacation_start_date,
                       sp.vacation_end_date,
                       sp.pickup_enabled,
                       sp.delivery_enabled,
                       sp.max_delivery_radius_km,
                       sp.default_delivery_fee_pkr,
                       sp.min_order_amount_pkr,
                       sp.lat,
                       sp.lng,
                       c.timezone AS city_timezone
                FROM public.seller_profiles sp
                JOIN public.cities c ON c.id = sp.city_id
                WHERE sp.id = :seller_id
                FOR SHARE OF sp
                """
            ),
            {"seller_id": payload.seller_id},
        )
    ).mappings().first()

    if seller_row is None or seller_row["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller shop not found.")
    if seller_row["verification_status"] != "VERIFIED_ACTIVE":
        raise AppError(
            403,
            "SELLER_NOT_VERIFIED_ACTIVE",
            "This shop is not currently verified and active.",
        )

    # Validate IMMEDIATE shop open status in cities.timezone (Asia/Karachi)
    tz_name = str(seller_row["city_timezone"]) if seller_row["city_timezone"] else DEFAULT_TIMEZONE
    clock = get_local_clock(tz_name, now_utc=ts)
    open_sql = compute_open_status_sql("sp")
    badge_sql = compute_closed_reason_badge_sql("sp")
    open_check = (
        await session.execute(
            text(
                f"""
                SELECT ({open_sql}) AS is_currently_open,
                       ({badge_sql}) AS closed_reason_badge
                FROM public.seller_profiles sp
                WHERE sp.id = :seller_id
                """
            ),
            {
                "seller_id": seller_row["id"],
                "now_utc": clock.now_utc,
                "local_date": clock.local_date,
                "local_dow": clock.local_dow,
                "local_time": clock.local_time,
            },
        )
    ).mappings().one()

    if not bool(open_check["is_currently_open"]):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "This shop is currently closed for immediate orders.",
            details={
                "reason": "SHOP_CLOSED",
                "closed_reason_badge": open_check["closed_reason_badge"],
            },
        )

    # Validate PICKUP vs DELIVERY and compute delivery fee & address snapshot
    delivery_area_id: uuid.UUID | None = None
    delivery_address_snapshot: dict[str, Any] | None = None
    delivery_fee_pkr = Decimal("0.00")

    if payload.fulfilment_type == "PICKUP":
        if not bool(seller_row["pickup_enabled"]):
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "This shop does not currently support pickup orders.",
                details={"reason": "PICKUP_DISABLED"},
            )
        if payload.delivery_address_id is not None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Pickup orders must not include delivery_address_id.",
                details={"reason": "PICKUP_ADDRESS_NOT_ALLOWED"},
            )
    else:
        if not bool(seller_row["delivery_enabled"]):
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "This shop does not currently support delivery orders.",
                details={"reason": "DELIVERY_DISABLED"},
            )
        if payload.delivery_address_id is None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Delivery orders require a delivery_address_id.",
                details={"reason": "DELIVERY_ADDRESS_REQUIRED"},
            )

        addr_row = (
            await session.execute(
                text(
                    """
                    SELECT id, user_id, city_id, area_id, label,
                           street_address, landmark, lat, lng, deleted_at
                    FROM public.user_addresses
                    WHERE id = :address_id
                    """
                ),
                {"address_id": payload.delivery_address_id},
            )
        ).mappings().first()

        if addr_row is None or addr_row["deleted_at"] is not None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Delivery address not found.")
        assert_owner(addr_row["user_id"], customer_id, "Delivery address does not belong to you.")

        if addr_row["city_id"] != seller_row["city_id"]:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Delivery address is outside the shop's delivery area.",
                details={"reason": "OUTSIDE_DELIVERY_AREA"},
            )

        ssa_row = (
            await session.execute(
                text(
                    """
                    SELECT delivery_fee_override_pkr
                    FROM public.seller_service_areas
                    WHERE seller_id = :seller_id
                      AND area_id = :area_id
                    """
                ),
                {"seller_id": seller_row["id"], "area_id": addr_row["area_id"]},
            )
        ).mappings().first()

        if ssa_row is None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Delivery address is outside the shop's delivery area.",
                details={"reason": "OUTSIDE_DELIVERY_AREA"},
            )

        max_radius = seller_row["max_delivery_radius_km"]
        if max_radius is not None:
            dist_sql = haversine_km_sql("sp.lat", "sp.lng", "addr_lat", "addr_lng")
            dist_val = (
                await session.execute(
                    text(
                        f"SELECT ({dist_sql}) AS distance_km "
                        "FROM public.seller_profiles sp WHERE sp.id = :seller_id"
                    ),
                    {
                        "seller_id": seller_row["id"],
                        "addr_lat": addr_row["lat"],
                        "addr_lng": addr_row["lng"],
                    },
                )
            ).scalar_one_or_none()
            if dist_val is None or float(dist_val) > float(max_radius):
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "Delivery address exceeds the shop's maximum delivery radius.",
                    details={"reason": "OUTSIDE_DELIVERY_AREA"},
                )

        raw_fee = (
            ssa_row["delivery_fee_override_pkr"]
            if ssa_row["delivery_fee_override_pkr"] is not None
            else seller_row["default_delivery_fee_pkr"]
        )
        delivery_fee_pkr = Decimal(raw_fee).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        delivery_area_id = addr_row["area_id"]
        delivery_address_snapshot = {
            "address_id": str(addr_row["id"]),
            "area_id": str(addr_row["area_id"]),
            "label": addr_row["label"],
            "street_address": addr_row["street_address"],
            "landmark": addr_row["landmark"],
            "lat": float(addr_row["lat"]) if addr_row["lat"] is not None else None,
            "lng": float(addr_row["lng"]) if addr_row["lng"] is not None else None,
        }

    # 6. Rank 5 Lock: seller_listings ORDER BY id ASC FOR SHARE (ZERO stock mutation!)
    requested_ids = [lid for lid, _ in sorted_items]
    listing_rows = (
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
                       normalized_base_unit,
                       stock_mode,
                       stock_qty,
                       seller_is_available,
                       moderation_status,
                       deleted_at
                FROM public.seller_listings
                WHERE id = ANY(:requested_listing_ids)
                  AND seller_id = :seller_id
                ORDER BY id ASC
                FOR SHARE
                """
            ),
            {
                "requested_listing_ids": requested_ids,
                "seller_id": seller_row["id"],
            },
        )
    ).mappings().all()

    listings_by_id = {r["id"]: dict(r) for r in listing_rows}
    missing_ids = [str(lid) for lid in requested_ids if lid not in listings_by_id]
    if missing_ids:
        raise AppError(
            404,
            "RESOURCE_NOT_FOUND",
            "One or more listings were not found for this seller.",
            details={"missing_listing_ids": missing_ids},
        )

    # Validate availability & stock pre-check, compute line totals
    snapshot_rows_to_insert: list[dict[str, Any]] = []
    items_subtotal_pkr = Decimal("0.00")

    for lid, agg_qty in sorted_items:
        lr = listings_by_id[lid]
        if (
            lr["deleted_at"] is not None
            or lr["moderation_status"] != "ACTIVE"
            or not bool(lr["seller_is_available"])
        ):
            raise AppError(
                409,
                "ITEM_UNAVAILABLE",
                "One or more items in your order are currently unavailable.",
                details={"listing_id": str(lid)},
            )

        if lr["stock_mode"] == "NUMERICAL":
            stock_qty = (
                Decimal(lr["stock_qty"]).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
                if lr["stock_qty"] is not None
                else Decimal("0.000")
            )
            if stock_qty <= Decimal("0.000"):
                raise AppError(
                    409,
                    "ITEM_UNAVAILABLE",
                    "One or more items in your order are currently out of stock.",
                    details={"listing_id": str(lid)},
                )
            if stock_qty < agg_qty:
                raise AppError(
                    409,
                    "INSUFFICIENT_STOCK",
                    "Requested quantity exceeds available stock.",
                    details={
                        "listing_id": str(lid),
                        "available_stock_qty": str(stock_qty),
                        "requested_quantity": str(agg_qty),
                    },
                )

        unit_price = Decimal(lr["price_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        line_total = (unit_price * agg_qty).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if line_total > _MAX_MONEY:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Computed line total exceeds maximum allowed amount.",
                details={"reason": "AMOUNT_OVERFLOW", "listing_id": str(lid)},
            )
        items_subtotal_pkr += line_total
        snapshot_rows_to_insert.append(
            {
                "listing_id": lid,
                "global_product_id": lr["global_product_id"],
                "snapshot_name_en": lr["title_en"],
                "snapshot_name_ur": lr["title_ur"],
                "snapshot_unit_type": lr["unit_type"],
                "snapshot_custom_unit": lr["custom_unit_label"],
                "snapshot_unit_price_pkr": unit_price,
                "quantity": agg_qty,
                "line_total_pkr": line_total,
            }
        )

    items_subtotal_pkr = items_subtotal_pkr.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    if items_subtotal_pkr > _MAX_MONEY:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Order subtotal exceeds maximum allowed amount.",
            details={"reason": "AMOUNT_OVERFLOW"},
        )

    # 7. Enforce minimum order amount & read platform_settings
    if seller_row["min_order_amount_pkr"] is not None:
        min_order = Decimal(seller_row["min_order_amount_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if items_subtotal_pkr < min_order:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Order subtotal is below the seller's minimum order amount.",
                details={
                    "reason": "BELOW_MINIMUM_ORDER_AMOUNT",
                    "min_order_amount_pkr": str(min_order),
                    "items_subtotal_pkr": str(items_subtotal_pkr),
                },
            )

    ps_row = (
        await session.execute(
            text(
                """
                SELECT default_platform_fee_pkr, default_commission_rate_bps
                FROM public.platform_settings
                WHERE singleton_key = 'default'
                """
            )
        )
    ).mappings().first()

    platform_fee_pkr = (
        Decimal(ps_row["default_platform_fee_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if ps_row is not None and ps_row["default_platform_fee_pkr"] is not None
        else Decimal("0.00")
    )
    commission_rate_bps = (
        int(ps_row["default_commission_rate_bps"])
        if ps_row is not None and ps_row["default_commission_rate_bps"] is not None
        else 0
    )
    commission_amount_pkr = (
        items_subtotal_pkr * Decimal(commission_rate_bps) / Decimal("10000")
    ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    total_cod_due_pkr = (items_subtotal_pkr + delivery_fee_pkr + platform_fee_pkr).quantize(
        _TWO_DP, rounding=ROUND_HALF_UP
    )
    if total_cod_due_pkr > _MAX_MONEY:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Order total exceeds maximum allowed amount.",
            details={"reason": "AMOUNT_OVERFLOW"},
        )

    if total_cod_due_pkr > customer_trust.max_cod_pkr:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Order total exceeds your current COD order cap.",
            details={
                "reason": "COD_ORDER_CAP_EXCEEDED",
                "max_cod_pkr": str(customer_trust.max_cod_pkr),
                "total_pkr": str(total_cod_due_pkr),
                "tier": customer_trust.tier,
            },
        )

    # 8. Atomic inserts: orders, order_item_snapshots, history, OP01 job, notifications/outbox, clear cart
    order_id = uuid.uuid4()
    order_number = f"SW-{clock.local_date:%Y%m%d}-{order_id.hex[:8].upper()}"

    await session.execute(
        text(
            """
            INSERT INTO public.orders (
                id,
                order_number,
                customer_id,
                seller_id,
                city_id,
                idempotency_key,
                order_status,
                payment_status,
                delivery_status,
                fulfilment_type,
                schedule_type,
                scheduled_slot_start,
                scheduled_slot_end,
                unavailable_pref,
                customer_contact_phone,
                delivery_area_id,
                delivery_address_snapshot,
                items_subtotal_pkr,
                delivery_fee_pkr,
                platform_fee_pkr,
                commission_rate_bps,
                commission_amount_pkr,
                total_cod_due_pkr,
                created_at,
                updated_at
            )
            VALUES (
                :id,
                :order_number,
                :customer_id,
                :seller_id,
                :city_id,
                :idempotency_key,
                'PLACED',
                'COD_PENDING',
                'NOT_STARTED',
                :fulfilment_type,
                :schedule_type,
                :scheduled_slot_start,
                :scheduled_slot_end,
                :unavailable_pref,
                :customer_contact_phone,
                :delivery_area_id,
                CAST(:delivery_address_snapshot AS jsonb),
                :items_subtotal_pkr,
                :delivery_fee_pkr,
                :platform_fee_pkr,
                :commission_rate_bps,
                :commission_amount_pkr,
                :total_cod_due_pkr,
                :created_at,
                :updated_at
            )
            """
        ),
        {
            "id": order_id,
            "order_number": order_number,
            "customer_id": customer_id,
            "seller_id": seller_row["id"],
            "city_id": seller_row["city_id"],
            "idempotency_key": idempotency_key,
            "fulfilment_type": payload.fulfilment_type,
            "schedule_type": payload.schedule_type,
            "scheduled_slot_start": payload.scheduled_slot_start,
            "scheduled_slot_end": payload.scheduled_slot_end,
            "unavailable_pref": payload.unavailable_pref,
            "customer_contact_phone": payload.contact_phone,
            "delivery_area_id": delivery_area_id,
            "delivery_address_snapshot": (
                json.dumps(delivery_address_snapshot) if delivery_address_snapshot is not None else None
            ),
            "items_subtotal_pkr": items_subtotal_pkr,
            "delivery_fee_pkr": delivery_fee_pkr,
            "platform_fee_pkr": platform_fee_pkr,
            "commission_rate_bps": commission_rate_bps,
            "commission_amount_pkr": commission_amount_pkr,
            "total_cod_due_pkr": total_cod_due_pkr,
            "created_at": ts,
            "updated_at": ts,
        },
    )

    for snap in snapshot_rows_to_insert:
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
                    :original_quantity,
                    :original_line_total_pkr,
                    :active_quantity,
                    :active_line_total_pkr,
                    'ACTIVE',
                    :created_at,
                    :updated_at
                )
                """
            ),
            {
                "order_id": order_id,
                "seller_id": seller_row["id"],
                "listing_id": snap["listing_id"],
                "global_product_id": snap["global_product_id"],
                "snapshot_name_en": snap["snapshot_name_en"],
                "snapshot_name_ur": snap["snapshot_name_ur"],
                "snapshot_unit_type": snap["snapshot_unit_type"],
                "snapshot_custom_unit": snap["snapshot_custom_unit"],
                "snapshot_unit_price_pkr": snap["snapshot_unit_price_pkr"],
                "original_quantity": snap["quantity"],
                "original_line_total_pkr": snap["line_total_pkr"],
                "active_quantity": snap["quantity"],
                "active_line_total_pkr": snap["line_total_pkr"],
                "created_at": ts,
                "updated_at": ts,
            },
        )

    op01_deadline = ts + timedelta(minutes=_OP01_TIMEOUT_MINUTES)
    shop_en = seller_row["shop_name_en"]
    shop_ur = seller_row["shop_name_ur"]

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=None,
        to_order_status="PLACED",
        from_payment_status=None,
        to_payment_status="COD_PENDING",
        from_delivery_status=None,
        to_delivery_status="NOT_STARTED",
        actor_user_id=customer_id,
        actor_role="customer",
        schedule_jobs=(
            ScheduledJobSpec(
                job_type="OP01_SELLER_RESPONSE",
                run_at=op01_deadline,
                payload_json={"order_number": order_number},
            ),
        ),
        notifications=(
            NotificationSpec(
                user_id=customer_id,
                target_role="customer",
                event_type="ORDER_PLACED",
                event_seq=1,
                title_en="Order Placed",
                title_ur="آرڈر موصول ہو گیا",
                body_en=f"Your order {order_number} has been placed with {shop_en}. Waiting for seller response.",
                body_ur=f"آپ کا آرڈر {order_number} دکان {shop_ur} کو بھیج دیا گیا ہے۔ دکاندار کے جواب کا انتظار ہے۔",
                deep_link_route=f"/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
            NotificationSpec(
                user_id=seller_row["user_id"],
                target_role="seller",
                event_type="ORDER_PLACED",
                event_seq=1,
                title_en="New Order Received",
                title_ur="نیا آرڈر موصول ہوا",
                body_en=f"New order {order_number} (PKR {total_cod_due_pkr}) requires your response within 15 minutes.",
                body_ur=f"نیا آرڈر {order_number} (روپے {total_cod_due_pkr}) موصول ہوا ہے۔ براہ کرم 15 منٹ میں جواب دیں۔",
                deep_link_route=f"/seller/orders/{order_id}",
                extra_payload={"order_number": order_number},
            ),
        ),
        now_utc=ts,
    )

    await session.execute(
        text("DELETE FROM public.carts WHERE customer_id = :customer_id"),
        {"customer_id": customer_id},
    )

    created = await get_customer_order_detail(
        session,
        order_id=order_id,
        customer_id=customer_id,
        now_utc=ts,
    )
    return OrderPlacementResult(order=created, is_replay=False)
