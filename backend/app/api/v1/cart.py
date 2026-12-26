"""Customer single-seller cart endpoints (`06` §6, §6.1)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, assert_owner, require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, RATE_LIMIT_CART_WRITE, limiter
from app.schemas.cart import (
    CartDeliveryEligibility,
    CartItemResponse,
    CartItemUpsertRequest,
    CartMergeRequest,
    CartMergeResponse,
    CartMergeSkippedItem,
    CartMergeWarning,
    CartResponse,
    CartSellerSummary,
)
from app.services.geo import (
    DEFAULT_TIMEZONE,
    compute_closed_reason_badge_sql,
    compute_open_status_sql,
    get_local_clock,
    haversine_km_sql,
)

router = APIRouter(prefix="/cart", tags=["cart"])

_TWO_DP = Decimal("0.01")
_THREE_DP = Decimal("0.001")
_MAX_CART_QTY = Decimal("9999999.999")


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


async def _load_platform_fee(session: AsyncSession) -> Decimal:
    row = (
        await session.execute(
            text(
                """
                SELECT default_platform_fee_pkr
                FROM public.platform_settings
                WHERE singleton_key = 'default'
                """
            )
        )
    ).first()
    if row is None or row[0] is None:
        return Decimal("0.00")
    return Decimal(row[0]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


async def _lock_customer_profile(session: AsyncSession, customer_id: uuid.UUID) -> None:
    """Lock user_profiles FOR UPDATE (Rank 1) to serialize cart mutations per customer."""
    row = (
        await session.execute(
            text("SELECT id FROM public.user_profiles WHERE id = :uid FOR UPDATE"),
            {"uid": customer_id},
        )
    ).first()
    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "User profile not found.")


async def _load_and_validate_address(
    session: AsyncSession,
    *,
    address_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                """
                SELECT id, user_id, city_id, area_id, lat, lng, deleted_at
                FROM public.user_addresses
                WHERE id = :aid
                """
            ),
            {"aid": address_id},
        )
    ).mappings().first()
    if row is None or row["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Delivery address not found.")
    assert_owner(row["user_id"], customer_id, "Delivery address does not belong to you.")
    return dict(row)


async def _evaluate_delivery_eligibility(
    session: AsyncSession,
    *,
    seller_row: dict[str, Any],
    address_row: dict[str, Any],
) -> CartDeliveryEligibility:
    pickup_eligible = bool(seller_row["pickup_enabled"])
    address_id: uuid.UUID = address_row["id"]

    if seller_row["deleted_at"] is not None or seller_row["verification_status"] != "VERIFIED_ACTIVE":
        return CartDeliveryEligibility(
            address_id=address_id,
            delivery_eligible=False,
            pickup_eligible=False,
            delivery_fee_pkr=None,
            distance_km=None,
            ineligible_reason="SELLER_INACTIVE",
        )

    if not seller_row["delivery_enabled"]:
        return CartDeliveryEligibility(
            address_id=address_id,
            delivery_eligible=False,
            pickup_eligible=pickup_eligible,
            delivery_fee_pkr=None,
            distance_km=None,
            ineligible_reason="DELIVERY_DISABLED",
        )

    if address_row["city_id"] != seller_row["city_id"]:
        return CartDeliveryEligibility(
            address_id=address_id,
            delivery_eligible=False,
            pickup_eligible=pickup_eligible,
            delivery_fee_pkr=None,
            distance_km=None,
            ineligible_reason="CITY_MISMATCH",
        )

    ssa_row = (
        await session.execute(
            text(
                """
                SELECT delivery_fee_override_pkr
                FROM public.seller_service_areas
                WHERE seller_id = :sid AND area_id = :area_id
                """
            ),
            {"sid": seller_row["id"], "area_id": address_row["area_id"]},
        )
    ).mappings().first()

    if ssa_row is None:
        return CartDeliveryEligibility(
            address_id=address_id,
            delivery_eligible=False,
            pickup_eligible=pickup_eligible,
            delivery_fee_pkr=None,
            distance_km=None,
            ineligible_reason="AREA_NOT_SERVED",
        )

    dist_sql = haversine_km_sql("sp.lat", "sp.lng", "addr_lat", "addr_lng")
    dist_val = (
        await session.execute(
            text(f"SELECT ({dist_sql}) AS distance_km FROM public.seller_profiles sp WHERE sp.id = :sid"),
            {
                "sid": seller_row["id"],
                "addr_lat": address_row["lat"],
                "addr_lng": address_row["lng"],
            },
        )
    ).scalar_one_or_none()

    if dist_val is None:
        return CartDeliveryEligibility(
            address_id=address_id,
            delivery_eligible=False,
            pickup_eligible=pickup_eligible,
            delivery_fee_pkr=None,
            distance_km=None,
            ineligible_reason="SELLER_INACTIVE",
        )

    distance_km = round(float(dist_val), 2)
    max_radius = seller_row["max_delivery_radius_km"]
    if max_radius is not None and float(dist_val) > float(max_radius):
        return CartDeliveryEligibility(
            address_id=address_id,
            delivery_eligible=False,
            pickup_eligible=pickup_eligible,
            delivery_fee_pkr=None,
            distance_km=distance_km,
            ineligible_reason="OUTSIDE_DELIVERY_RADIUS",
        )

    fee = (
        ssa_row["delivery_fee_override_pkr"]
        if ssa_row["delivery_fee_override_pkr"] is not None
        else seller_row["default_delivery_fee_pkr"]
    )
    fee_dec = Decimal(fee).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    return CartDeliveryEligibility(
        address_id=address_id,
        delivery_eligible=True,
        pickup_eligible=pickup_eligible,
        delivery_fee_pkr=fee_dec,
        distance_km=distance_km,
        ineligible_reason=None,
    )


async def _hydrate_cart(
    session: AsyncSession,
    customer_id: uuid.UUID,
    *,
    now_utc: datetime,
    address_id: uuid.UUID | None = None,
) -> CartResponse:
    """Build the full CartResponse with live availability, totals, shop open status & optional delivery check."""
    address_row: dict[str, Any] | None = None
    if address_id is not None:
        address_row = await _load_and_validate_address(
            session,
            address_id=address_id,
            customer_id=customer_id,
        )

    platform_fee_pkr = await _load_platform_fee(session)

    cart_row = (
        await session.execute(
            text(
                """
                SELECT id, customer_id, seller_id, fulfilment_type
                FROM public.carts
                WHERE customer_id = :uid
                """
            ),
            {"uid": customer_id},
        )
    ).mappings().first()

    if cart_row is None:
        return CartResponse(
            cart_id=None,
            seller=None,
            fulfilment_type=None,
            items=[],
            items_subtotal_pkr=Decimal("0.00"),
            delivery_fee_pkr=None,
            platform_fee_pkr=platform_fee_pkr,
            estimated_total_pkr=Decimal("0.00"),
            min_order_amount_pkr=None,
            meets_min_order=True,
            has_unavailable_items=False,
            delivery_eligibility=None,
        )

    # Load city timezone for seller's city
    city_tz_row = (
        await session.execute(
            text(
                """
                SELECT c.timezone
                FROM public.seller_profiles sp
                JOIN public.cities c ON c.id = sp.city_id
                WHERE sp.id = :sid
                """
            ),
            {"sid": cart_row["seller_id"]},
        )
    ).first()
    tz_name = str(city_tz_row[0]) if city_tz_row and city_tz_row[0] else DEFAULT_TIMEZONE
    clock = get_local_clock(tz_name, now_utc=now_utc)

    open_sql = compute_open_status_sql("sp")
    badge_sql = compute_closed_reason_badge_sql("sp")

    seller_row = (
        await session.execute(
            text(
                f"""
                SELECT sp.id, sp.city_id, sp.shop_name_en, sp.shop_name_ur,
                       sp.verification_status, sp.deleted_at,
                       sp.pickup_enabled, sp.delivery_enabled,
                       sp.default_delivery_fee_pkr, sp.min_order_amount_pkr,
                       sp.max_delivery_radius_km,
                       {open_sql} AS is_currently_open,
                       {badge_sql} AS closed_reason_badge
                FROM public.seller_profiles sp
                WHERE sp.id = :sid
                """
            ),
            {
                "sid": cart_row["seller_id"],
                "now_utc": clock.now_utc,
                "local_date": clock.local_date,
                "local_dow": clock.local_dow,
                "local_time": clock.local_time,
            },
        )
    ).mappings().one()

    item_rows = (
        await session.execute(
            text(
                """
                SELECT ci.listing_id,
                       ci.quantity,
                       sl.title_en,
                       sl.title_ur,
                       sl.unit_type,
                       sl.custom_unit_label,
                       sl.image_path,
                       sl.price_pkr,
                       sl.stock_mode,
                       sl.stock_qty,
                       sl.seller_is_available,
                       sl.moderation_status,
                       sl.deleted_at
                FROM public.cart_items ci
                JOIN public.seller_listings sl ON sl.id = ci.listing_id
                WHERE ci.cart_id = :cart_id
                ORDER BY ci.created_at ASC, ci.id ASC
                """
            ),
            {"cart_id": cart_row["id"]},
        )
    ).mappings().all()

    seller_active = seller_row["deleted_at"] is None and seller_row["verification_status"] == "VERIFIED_ACTIVE"

    items: list[CartItemResponse] = []
    items_subtotal = Decimal("0.00")
    has_unavailable = False

    for r in item_rows:
        unit_price = Decimal(r["price_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        qty = Decimal(r["quantity"]).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
        line_total = (unit_price * qty).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        items_subtotal += line_total

        stock_mode = str(r["stock_mode"])
        stock_qty = Decimal(r["stock_qty"]).quantize(_THREE_DP, rounding=ROUND_HALF_UP) if r["stock_qty"] is not None else None

        unavailable_reason: str | None = None
        if not seller_active:
            effective_avail = False
            qty_avail = False
            unavailable_reason = "SELLER_INACTIVE"
        elif r["deleted_at"] is not None:
            effective_avail = False
            qty_avail = False
            unavailable_reason = "LISTING_DELETED"
        elif r["moderation_status"] != "ACTIVE":
            effective_avail = False
            qty_avail = False
            unavailable_reason = "LISTING_MODERATED"
        elif not r["seller_is_available"]:
            effective_avail = False
            qty_avail = False
            unavailable_reason = "LISTING_UNAVAILABLE"
        elif stock_mode == "NUMERICAL" and (stock_qty is None or stock_qty <= Decimal("0")):
            effective_avail = False
            qty_avail = False
            unavailable_reason = "OUT_OF_STOCK"
        else:
            effective_avail = True
            if stock_mode == "NUMERICAL" and (stock_qty is None or stock_qty < qty):
                qty_avail = False
                unavailable_reason = "INSUFFICIENT_STOCK"
            else:
                qty_avail = True

        if not qty_avail:
            has_unavailable = True

        items.append(
            CartItemResponse(
                listing_id=r["listing_id"],
                title_en=r["title_en"],
                title_ur=r["title_ur"],
                unit_type=r["unit_type"],
                custom_unit_label=r["custom_unit_label"],
                image_path=r["image_path"],
                unit_price_pkr=unit_price,
                quantity=qty,
                line_total_pkr=line_total,
                stock_mode=stock_mode,
                stock_qty=stock_qty,
                effective_is_available=effective_avail,
                is_quantity_available=qty_avail,
                unavailable_reason=unavailable_reason,
            )
        )

    items_subtotal = items_subtotal.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    min_order = (
        Decimal(seller_row["min_order_amount_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if seller_row["min_order_amount_pkr"] is not None
        else None
    )
    meets_min_order = min_order is None or items_subtotal >= min_order

    delivery_eligibility: CartDeliveryEligibility | None = None
    if address_row is not None:
        delivery_eligibility = await _evaluate_delivery_eligibility(
            session,
            seller_row=dict(seller_row),
            address_row=address_row,
        )

    if cart_row["fulfilment_type"] == "PICKUP":
        delivery_fee = Decimal("0.00")
    elif delivery_eligibility is not None:
        delivery_fee = delivery_eligibility.delivery_fee_pkr if delivery_eligibility.delivery_eligible else None
    elif seller_row["delivery_enabled"]:
        delivery_fee = Decimal(seller_row["default_delivery_fee_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    else:
        delivery_fee = None

    estimated_total = (items_subtotal + (delivery_fee or Decimal("0.00")) + platform_fee_pkr).quantize(
        _TWO_DP, rounding=ROUND_HALF_UP
    )

    seller_summary = CartSellerSummary(
        id=seller_row["id"],
        shop_name_en=seller_row["shop_name_en"],
        shop_name_ur=seller_row["shop_name_ur"],
        verification_status=seller_row["verification_status"],
        pickup_enabled=bool(seller_row["pickup_enabled"]),
        delivery_enabled=bool(seller_row["delivery_enabled"]),
        default_delivery_fee_pkr=Decimal(seller_row["default_delivery_fee_pkr"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP),
        min_order_amount_pkr=min_order,
        max_delivery_radius_km=seller_row["max_delivery_radius_km"],
        is_currently_open=bool(seller_row["is_currently_open"]),
        closed_reason_badge=seller_row["closed_reason_badge"],
    )

    return CartResponse(
        cart_id=cart_row["id"],
        seller=seller_summary,
        fulfilment_type=cart_row["fulfilment_type"],
        items=items,
        items_subtotal_pkr=items_subtotal,
        delivery_fee_pkr=delivery_fee,
        platform_fee_pkr=platform_fee_pkr,
        estimated_total_pkr=estimated_total,
        min_order_amount_pkr=min_order,
        meets_min_order=meets_min_order,
        has_unavailable_items=has_unavailable,
        delivery_eligibility=delivery_eligibility,
    )


# ---------------------------------------------------------------------------
# 1. GET /api/v1/cart
# ---------------------------------------------------------------------------


@router.get("", response_model=CartResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_cart(
    request: Request,
    response: Response,
    address_id: uuid.UUID | None = Query(default=None),
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CartResponse:
    """Return caller's single-seller cart, live availability, totals, and optional delivery eligibility (`06` §6)."""
    return await _hydrate_cart(session, current_user.id, now_utc=now_utc, address_id=address_id)


# ---------------------------------------------------------------------------
# 2. PUT /api/v1/cart/items
# ---------------------------------------------------------------------------


@router.put("/items", response_model=CartResponse)
@limiter.limit(RATE_LIMIT_CART_WRITE)
async def upsert_cart_item(
    request: Request,
    response: Response,
    payload: CartItemUpsertRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CartResponse:
    """Add or update an item in the customer's single-seller cart (`06` §6, §6.1)."""
    # Lock Rank 1: user_profiles FOR UPDATE
    await _lock_customer_profile(session, current_user.id)

    # Unlocked lookup of seller_id for listing_id
    listing_seller = (
        await session.execute(
            text("SELECT seller_id FROM public.seller_listings WHERE id = :lid"),
            {"lid": payload.listing_id},
        )
    ).first()
    if listing_seller is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Listing not found.")
    target_seller_id: uuid.UUID = listing_seller[0]

    # Lock Rank 2: seller_profiles FOR SHARE
    seller_row = (
        await session.execute(
            text(
                """
                SELECT id, shop_name_en, verification_status, deleted_at
                FROM public.seller_profiles
                WHERE id = :sid
                FOR SHARE
                """
            ),
            {"sid": target_seller_id},
        )
    ).mappings().first()
    if seller_row is None or seller_row["deleted_at"] is not None or seller_row["verification_status"] != "VERIFIED_ACTIVE":
        raise AppError(409, "ITEM_UNAVAILABLE", "This shop is currently unavailable.")

    # Lock Rank 5: seller_listings FOR SHARE
    listing_row = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, stock_mode, stock_qty,
                       seller_is_available, moderation_status, deleted_at
                FROM public.seller_listings
                WHERE id = :lid
                FOR SHARE
                """
            ),
            {"lid": payload.listing_id},
        )
    ).mappings().first()
    if (
        listing_row is None
        or listing_row["deleted_at"] is not None
        or listing_row["moderation_status"] != "ACTIVE"
        or not listing_row["seller_is_available"]
    ):
        raise AppError(409, "ITEM_UNAVAILABLE", "This listing is currently unavailable.")

    if listing_row["stock_mode"] == "NUMERICAL":
        stock_qty = Decimal(listing_row["stock_qty"]) if listing_row["stock_qty"] is not None else Decimal("0")
        if stock_qty <= Decimal("0"):
            raise AppError(409, "ITEM_UNAVAILABLE", "This listing is currently out of stock.")
        if payload.quantity > stock_qty:
            raise AppError(
                409,
                "INSUFFICIENT_STOCK",
                "Requested quantity exceeds available stock.",
                details={
                    "listing_id": str(payload.listing_id),
                    "available_stock_qty": str(stock_qty),
                    "requested_quantity": str(payload.quantity),
                },
            )

    existing_cart = (
        await session.execute(
            text("SELECT id, seller_id FROM public.carts WHERE customer_id = :uid"),
            {"uid": current_user.id},
        )
    ).mappings().first()

    cart_id: uuid.UUID
    if existing_cart is not None and existing_cart["seller_id"] != target_seller_id:
        if not payload.confirm_seller_switch:
            current_shop_name = (
                await session.execute(
                    text("SELECT shop_name_en FROM public.seller_profiles WHERE id = :sid"),
                    {"sid": existing_cart["seller_id"]},
                )
            ).scalar_one_or_none() or ""
            raise AppError(
                409,
                "CART_SELLER_CONFLICT",
                "Your cart already contains items from another shop. Confirm seller switch to replace it.",
                details={
                    "current_seller_id": str(existing_cart["seller_id"]),
                    "current_shop_name_en": current_shop_name,
                    "incoming_seller_id": str(target_seller_id),
                },
            )
        await session.execute(
            text("DELETE FROM public.carts WHERE id = :cid"),
            {"cid": existing_cart["id"]},
        )
        cart_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.carts (customer_id, seller_id, fulfilment_type)
                    VALUES (:uid, :sid, :ft)
                    RETURNING id
                    """
                ),
                {"uid": current_user.id, "sid": target_seller_id, "ft": payload.fulfilment_type},
            )
        ).scalar_one()
    elif existing_cart is None:
        cart_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.carts (customer_id, seller_id, fulfilment_type)
                    VALUES (:uid, :sid, :ft)
                    RETURNING id
                    """
                ),
                {"uid": current_user.id, "sid": target_seller_id, "ft": payload.fulfilment_type},
            )
        ).scalar_one()
    else:
        cart_id = existing_cart["id"]
        if payload.fulfilment_type is not None:
            await session.execute(
                text(
                    """
                    UPDATE public.carts
                    SET fulfilment_type = :ft, updated_at = NOW()
                    WHERE id = :cid
                    """
                ),
                {"cid": cart_id, "ft": payload.fulfilment_type},
            )
        else:
            await session.execute(
                text("UPDATE public.carts SET updated_at = NOW() WHERE id = :cid"),
                {"cid": cart_id},
            )

    await session.execute(
        text(
            """
            INSERT INTO public.cart_items (cart_id, seller_id, listing_id, quantity)
            VALUES (:cart_id, :seller_id, :listing_id, :quantity)
            ON CONFLICT (cart_id, listing_id)
            DO UPDATE SET quantity = EXCLUDED.quantity, updated_at = NOW()
            """
        ),
        {
            "cart_id": cart_id,
            "seller_id": target_seller_id,
            "listing_id": payload.listing_id,
            "quantity": payload.quantity,
        },
    )

    return await _hydrate_cart(session, current_user.id, now_utc=now_utc)


# ---------------------------------------------------------------------------
# 3. DELETE /api/v1/cart/items/{listing_id}
# ---------------------------------------------------------------------------


@router.delete("/items/{listing_id}", response_model=CartResponse)
@limiter.limit(RATE_LIMIT_CART_WRITE)
async def remove_cart_item(
    request: Request,
    response: Response,
    listing_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CartResponse:
    """Remove an item from the cart, deleting the cart header if 0 items remain (`06` §6)."""
    await _lock_customer_profile(session, current_user.id)

    cart_row = (
        await session.execute(
            text("SELECT id FROM public.carts WHERE customer_id = :uid"),
            {"uid": current_user.id},
        )
    ).mappings().first()
    if cart_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Cart item not found.")

    deleted = (
        await session.execute(
            text(
                """
                DELETE FROM public.cart_items
                WHERE cart_id = :cid AND listing_id = :lid
                RETURNING id
                """
            ),
            {"cid": cart_row["id"], "lid": listing_id},
        )
    ).first()
    if deleted is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Cart item not found.")

    remaining = int(
        (
            await session.execute(
                text("SELECT COUNT(*) FROM public.cart_items WHERE cart_id = :cid"),
                {"cid": cart_row["id"]},
            )
        ).scalar_one()
    )
    if remaining == 0:
        await session.execute(
            text("DELETE FROM public.carts WHERE id = :cid"),
            {"cid": cart_row["id"]},
        )
    else:
        await session.execute(
            text("UPDATE public.carts SET updated_at = NOW() WHERE id = :cid"),
            {"cid": cart_row["id"]},
        )

    return await _hydrate_cart(session, current_user.id, now_utc=now_utc)


# ---------------------------------------------------------------------------
# 4. DELETE /api/v1/cart
# ---------------------------------------------------------------------------


@router.delete("", response_model=CartResponse)
@limiter.limit(RATE_LIMIT_CART_WRITE)
async def clear_cart(
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CartResponse:
    """Clear the caller's active cart (idempotent 200) (`06` §6)."""
    await _lock_customer_profile(session, current_user.id)
    await session.execute(
        text("DELETE FROM public.carts WHERE customer_id = :uid"),
        {"uid": current_user.id},
    )
    return await _hydrate_cart(session, current_user.id, now_utc=now_utc)


# ---------------------------------------------------------------------------
# 5. POST /api/v1/cart/merge
# ---------------------------------------------------------------------------


@router.post("/merge", response_model=CartMergeResponse)
@limiter.limit(RATE_LIMIT_CART_WRITE)
async def merge_guest_cart(
    request: Request,
    response: Response,
    payload: CartMergeRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CartMergeResponse:
    """Merge a guest local cart array into the authenticated DB cart (`06` §6, AC-1.1)."""
    # Lock Rank 1: user_profiles FOR UPDATE
    await _lock_customer_profile(session, current_user.id)

    if not payload.items:
        cart = await _hydrate_cart(session, current_user.id, now_utc=now_utc)
        return CartMergeResponse(cart=cart, skipped_items=[], warnings=[])

    # Deduplicate & sum duplicate listing_ids preserving order
    aggregated: dict[uuid.UUID, Decimal] = {}
    for item in payload.items:
        prev = aggregated.get(item.listing_id, Decimal("0.000"))
        summed = (prev + item.quantity).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
        if summed > _MAX_CART_QTY:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Combined item quantity exceeds maximum allowed quantity (9999999.999).",
                details={"listing_id": str(item.listing_id), "quantity": str(summed)},
            )
        aggregated[item.listing_id] = summed

    distinct_ids = list(aggregated.keys())

    # Unlocked lookup of listings to verify existence and single seller
    lookup_rows = (
        await session.execute(
            text("SELECT id, seller_id FROM public.seller_listings WHERE id = ANY(:lids)"),
            {"lids": distinct_ids},
        )
    ).mappings().all()

    found_map = {r["id"]: r["seller_id"] for r in lookup_rows}
    missing_ids = [str(lid) for lid in distinct_ids if lid not in found_map]
    if missing_ids:
        raise AppError(
            404,
            "RESOURCE_NOT_FOUND",
            "One or more listings in cart merge were not found.",
            details={"missing_listing_ids": missing_ids},
        )

    seller_ids = set(found_map.values())
    if len(seller_ids) > 1:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "All items in a cart merge must belong to a single seller.",
            details={"seller_ids": sorted(str(s) for s in seller_ids)},
        )

    target_seller_id = next(iter(seller_ids))

    # Lock Rank 2: seller_profiles FOR SHARE
    seller_row = (
        await session.execute(
            text(
                """
                SELECT id, shop_name_en, verification_status, deleted_at
                FROM public.seller_profiles
                WHERE id = :sid
                FOR SHARE
                """
            ),
            {"sid": target_seller_id},
        )
    ).mappings().first()
    if seller_row is None or seller_row["deleted_at"] is not None or seller_row["verification_status"] != "VERIFIED_ACTIVE":
        raise AppError(409, "ITEM_UNAVAILABLE", "This shop is currently unavailable.")

    # Lock Rank 5: seller_listings ORDER BY id ASC FOR SHARE
    locked_listings = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, stock_mode, stock_qty,
                       seller_is_available, moderation_status, deleted_at
                FROM public.seller_listings
                WHERE id = ANY(:lids)
                ORDER BY id ASC
                FOR SHARE
                """
            ),
            {"lids": distinct_ids},
        )
    ).mappings().all()
    listing_by_id = {r["id"]: r for r in locked_listings}

    # Check existing cart conflict
    existing_cart = (
        await session.execute(
            text("SELECT id, seller_id FROM public.carts WHERE customer_id = :uid"),
            {"uid": current_user.id},
        )
    ).mappings().first()

    if existing_cart is not None and existing_cart["seller_id"] != target_seller_id:
        if not payload.confirm_seller_switch:
            current_shop_name = (
                await session.execute(
                    text("SELECT shop_name_en FROM public.seller_profiles WHERE id = :sid"),
                    {"sid": existing_cart["seller_id"]},
                )
            ).scalar_one_or_none() or ""
            raise AppError(
                409,
                "CART_SELLER_CONFLICT",
                "Your cart already contains items from another shop. Confirm seller switch to replace it.",
                details={
                    "current_seller_id": str(existing_cart["seller_id"]),
                    "current_shop_name_en": current_shop_name,
                    "incoming_seller_id": str(target_seller_id),
                },
            )

    skipped_items: list[CartMergeSkippedItem] = []
    valid_items: list[tuple[uuid.UUID, Decimal]] = []

    for lid in distinct_ids:
        lr = listing_by_id[lid]
        if lr["deleted_at"] is not None:
            skipped_items.append(CartMergeSkippedItem(listing_id=lid, reason="LISTING_DELETED"))
            continue
        if lr["moderation_status"] != "ACTIVE":
            skipped_items.append(CartMergeSkippedItem(listing_id=lid, reason="LISTING_MODERATED"))
            continue
        if not lr["seller_is_available"]:
            skipped_items.append(CartMergeSkippedItem(listing_id=lid, reason="LISTING_UNAVAILABLE"))
            continue
        if lr["stock_mode"] == "NUMERICAL" and (lr["stock_qty"] is None or Decimal(lr["stock_qty"]) <= Decimal("0")):
            skipped_items.append(CartMergeSkippedItem(listing_id=lid, reason="OUT_OF_STOCK"))
            continue
        valid_items.append((lid, aggregated[lid]))

    if not valid_items:
        cart = await _hydrate_cart(session, current_user.id, now_utc=now_utc)
        return CartMergeResponse(cart=cart, skipped_items=skipped_items, warnings=[])

    existing_qty_map: dict[uuid.UUID, Decimal] = {}
    cart_id: uuid.UUID

    if existing_cart is not None and existing_cart["seller_id"] != target_seller_id:
        # confirm_seller_switch is guaranteed True here
        await session.execute(
            text("DELETE FROM public.carts WHERE id = :cid"),
            {"cid": existing_cart["id"]},
        )
        cart_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.carts (customer_id, seller_id, fulfilment_type)
                    VALUES (:uid, :sid, :ft)
                    RETURNING id
                    """
                ),
                {"uid": current_user.id, "sid": target_seller_id, "ft": payload.fulfilment_type},
            )
        ).scalar_one()
    elif existing_cart is None:
        cart_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.carts (customer_id, seller_id, fulfilment_type)
                    VALUES (:uid, :sid, :ft)
                    RETURNING id
                    """
                ),
                {"uid": current_user.id, "sid": target_seller_id, "ft": payload.fulfilment_type},
            )
        ).scalar_one()
    else:
        cart_id = existing_cart["id"]
        existing_rows = (
            await session.execute(
                text("SELECT listing_id, quantity FROM public.cart_items WHERE cart_id = :cid"),
                {"cid": cart_id},
            )
        ).mappings().all()
        existing_qty_map = {r["listing_id"]: Decimal(r["quantity"]) for r in existing_rows}
        if payload.fulfilment_type is not None:
            await session.execute(
                text("UPDATE public.carts SET fulfilment_type = :ft, updated_at = NOW() WHERE id = :cid"),
                {"cid": cart_id, "ft": payload.fulfilment_type},
            )
        else:
            await session.execute(
                text("UPDATE public.carts SET updated_at = NOW() WHERE id = :cid"),
                {"cid": cart_id},
            )

    warnings: list[CartMergeWarning] = []
    for lid, incoming_qty in valid_items:
        lr = listing_by_id[lid]
        existing_qty = existing_qty_map.get(lid, Decimal("0.000"))
        merged_qty = (existing_qty + incoming_qty).quantize(_THREE_DP, rounding=ROUND_HALF_UP)

        if lr["stock_mode"] == "NUMERICAL":
            stock_qty = Decimal(lr["stock_qty"]).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
            if merged_qty > stock_qty:
                warnings.append(
                    CartMergeWarning(
                        code="QUANTITY_CLAMPED_TO_STOCK",
                        listing_id=lid,
                        requested_quantity=merged_qty,
                        applied_quantity=stock_qty,
                        message="Merged quantity exceeded available stock and was clamped to available stock.",
                    )
                )
                merged_qty = stock_qty
        elif merged_qty > _MAX_CART_QTY:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Merged item quantity exceeds maximum allowed quantity (9999999.999).",
                details={"listing_id": str(lid), "quantity": str(merged_qty)},
            )

        await session.execute(
            text(
                """
                INSERT INTO public.cart_items (cart_id, seller_id, listing_id, quantity)
                VALUES (:cart_id, :seller_id, :listing_id, :quantity)
                ON CONFLICT (cart_id, listing_id)
                DO UPDATE SET quantity = EXCLUDED.quantity, updated_at = NOW()
                """
            ),
            {
                "cart_id": cart_id,
                "seller_id": target_seller_id,
                "listing_id": lid,
                "quantity": merged_qty,
            },
        )

    cart = await _hydrate_cart(session, current_user.id, now_utc=now_utc)
    return CartMergeResponse(cart=cart, skipped_items=skipped_items, warnings=warnings)
