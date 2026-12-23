"""Public guest discovery, ranking, bilingual search, price comparison & reviews (`06` §4)."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import RATE_LIMIT_GUEST_DISCOVERY, limiter
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.schemas.geography import (
    DiscoveryListingItem,
    DiscoverySearchListingItem,
    DiscoverySearchResponse,
    DiscoveryShopDetail,
    DiscoveryShopSummary,
    GlobalProductInfo,
    OpeningHourItem,
    PriceCompareItem,
    PriceCompareResponse,
    SellerCategoryPublicItem,
    ServiceAreaItem,
    ShopReviewItem,
    ShopReviewsResponse,
)
from app.services.geo import (
    DEFAULT_TIMEZONE,
    compute_avg_rating,
    compute_closed_reason_badge_sql,
    compute_open_status_sql,
    get_local_clock,
    haversine_km_sql,
)
from app.services.storage import build_public_shop_image_url

router = APIRouter(prefix="/discovery", tags=["discovery"])


_CACHE_TTL_SECONDS = 60.0
_monotonic = time.monotonic
_pickup_radii_cache: tuple[float, tuple[float, float]] | None = None
_city_timezone_cache: dict[uuid.UUID, tuple[float, str]] = {}


def invalidate_pickup_radii_cache() -> None:
    """Clear the in-memory pickup radii TTL cache."""
    global _pickup_radii_cache
    _pickup_radii_cache = None


def invalidate_city_timezone_cache(city_id: uuid.UUID | None = None) -> None:
    """Clear one city's timezone TTL cache entry, or all entries when city_id is None."""
    if city_id is None:
        _city_timezone_cache.clear()
    else:
        _city_timezone_cache.pop(city_id, None)


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


async def _load_active_city_timezone(session: AsyncSession, city_id: uuid.UUID) -> str:
    now = _monotonic()
    cached = _city_timezone_cache.get(city_id)
    if cached is not None and now < cached[0]:
        return cached[1]

    tz = (
        await session.execute(
            text("SELECT timezone FROM public.cities WHERE id = :city_id AND is_active = TRUE"),
            {"city_id": city_id},
        )
    ).scalar_one_or_none()
    if tz is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Active city not found.")
    tz_str = str(tz)
    _city_timezone_cache[city_id] = (now + _CACHE_TTL_SECONDS, tz_str)
    return tz_str


async def _load_pickup_radii(session: AsyncSession) -> tuple[float, float]:
    global _pickup_radii_cache
    now = _monotonic()
    if _pickup_radii_cache is not None and now < _pickup_radii_cache[0]:
        return _pickup_radii_cache[1]

    row = (
        await session.execute(
            text(
                """
                SELECT pickup_default_radius_km, pickup_city_cap_km
                FROM public.platform_settings
                WHERE singleton_key = 'default'
                """
            )
        )
    ).mappings().first()
    if row is None:
        result = (10.0, 25.0)
    else:
        result = (float(row["pickup_default_radius_km"]), float(row["pickup_city_cap_km"]))
    _pickup_radii_cache = (now + _CACHE_TTL_SECONDS, result)
    return result


def _build_coverage_cte_sql(
    *,
    fulfilment_type: Literal["DELIVERY", "PICKUP"],
    city_wide: bool,
    pickup_default_km: float,
    pickup_cap_km: float,
    category_id: uuid.UUID | None = None,
) -> tuple[str, dict[str, object]]:
    """Build the shared `covered_shops` CTE SQL and extra bound params for discovery queries."""
    dist_sql = haversine_km_sql("sp.lat", "sp.lng")
    open_sql = compute_open_status_sql("sp")
    badge_sql = compute_closed_reason_badge_sql("sp")
    extra_params: dict[str, object] = {}

    if fulfilment_type == "DELIVERY":
        coverage_join = (
            "JOIN public.seller_service_areas ssa "
            "ON ssa.seller_id = sp.id AND ssa.area_id = :area_id"
        )
        fulfilment_where = (
            "AND sp.delivery_enabled = TRUE "
            f"AND (sp.max_delivery_radius_km IS NULL OR ({dist_sql}) <= sp.max_delivery_radius_km)"
        )
        fee_expr = "COALESCE(ssa.delivery_fee_override_pkr, sp.default_delivery_fee_pkr)"
    else:
        pickup_radius_km = pickup_cap_km if city_wide else pickup_default_km
        extra_params["pickup_radius_km"] = pickup_radius_km
        coverage_join = ""
        fulfilment_where = (
            f"AND sp.pickup_enabled = TRUE AND ({dist_sql}) <= :pickup_radius_km"
        )
        fee_expr = "0.00::numeric(10,2)"

    category_where = ""
    if category_id is not None:
        extra_params["category_id"] = category_id
        category_where = """
            AND EXISTS (
                SELECT 1
                FROM public.seller_listings sl_cat
                LEFT JOIN public.global_products gp_cat ON gp_cat.id = sl_cat.global_product_id
                WHERE sl_cat.seller_id = sp.id
                  AND sl_cat.deleted_at IS NULL
                  AND sl_cat.moderation_status = 'ACTIVE'
                  AND COALESCE(sl_cat.marketplace_category_id, gp_cat.marketplace_category_id) = :category_id
            )
        """

    cte_sql = f"""
        covered_shops AS (
            SELECT
                sp.id AS seller_id,
                sp.city_id,
                sp.area_id,
                sp.shop_name_en,
                sp.shop_name_ur,
                sp.shop_address,
                sp.shop_image_path,
                sp.lat,
                sp.lng,
                {dist_sql} AS distance_km,
                {open_sql} AS is_currently_open,
                {badge_sql} AS closed_reason_badge,
                sp.pickup_enabled,
                sp.delivery_enabled,
                {fee_expr} AS delivery_fee_pkr,
                sp.min_order_amount_pkr,
                sp.rating_count,
                sp.rating_sum
            FROM public.seller_profiles sp
            {coverage_join}
            WHERE sp.city_id = :city_id
              AND sp.verification_status = 'VERIFIED_ACTIVE'
              AND sp.deleted_at IS NULL
              {fulfilment_where}
              {category_where}
        )
    """
    return cte_sql, extra_params


def _row_to_shop_summary(row: dict, settings: Settings | None = None) -> DiscoveryShopSummary:
    return DiscoveryShopSummary(
        seller_id=row["seller_id"],
        city_id=row["city_id"],
        area_id=row["area_id"],
        shop_name_en=row["shop_name_en"],
        shop_name_ur=row["shop_name_ur"],
        shop_address=row["shop_address"],
        shop_image_url=build_public_shop_image_url(
            row.get("shop_image_path"),
            settings=settings,
        ),
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        distance_km=round(float(row["distance_km"]), 3),
        is_currently_open=bool(row["is_currently_open"]),
        closed_reason_badge=row["closed_reason_badge"],
        pickup_enabled=bool(row["pickup_enabled"]),
        delivery_enabled=bool(row["delivery_enabled"]),
        delivery_fee_pkr=Decimal(str(row["delivery_fee_pkr"])),
        min_order_amount_pkr=(
            Decimal(str(row["min_order_amount_pkr"]))
            if row["min_order_amount_pkr"] is not None
            else None
        ),
        rating_count=int(row["rating_count"]),
        avg_rating=compute_avg_rating(int(row["rating_sum"]), int(row["rating_count"])),
    )


def _validate_fulfilment_area(
    fulfilment_type: Literal["DELIVERY", "PICKUP"],
    area_id: uuid.UUID | None,
) -> None:
    if fulfilment_type == "DELIVERY" and area_id is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "area_id is required when fulfilment_type is DELIVERY.",
            details={"field": "area_id"},
        )


@router.get("/shops", response_model=PaginatedResponse[DiscoveryShopSummary])
@limiter.limit(RATE_LIMIT_GUEST_DISCOVERY)
async def discover_shops(
    request: Request,
    response: Response,
    city_id: uuid.UUID = Query(...),
    fulfilment_type: Literal["DELIVERY", "PICKUP"] = Query(...),
    area_id: uuid.UUID | None = Query(default=None),
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    city_wide: bool = Query(default=False),
    category_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=20),
    offset: int = Query(default=0, ge=0),
    now_utc: datetime = Depends(get_utc_now),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[DiscoveryShopSummary]:
    """2-tier open-first, nearest-first shop discovery (`06` §4.1)."""
    _validate_fulfilment_area(fulfilment_type, area_id)
    tz_name = await _load_active_city_timezone(session, city_id)
    pickup_default_km, pickup_cap_km = await _load_pickup_radii(session)
    clock = get_local_clock(tz_name, now_utc=now_utc)

    cte_sql, extra_params = _build_coverage_cte_sql(
        fulfilment_type=fulfilment_type,
        city_wide=city_wide,
        pickup_default_km=pickup_default_km,
        pickup_cap_km=pickup_cap_km,
        category_id=category_id,
    )
    params: dict[str, object] = {
        "city_id": city_id,
        "area_id": area_id,
        "lat": lat,
        "lng": lng,
        "now_utc": clock.now_utc,
        "local_date": clock.local_date,
        "local_dow": clock.local_dow,
        "local_time": clock.local_time,
        "limit": limit,
        "offset": offset,
        **extra_params,
    }

    total = int(
        (
            await session.execute(
                text(f"WITH {cte_sql} SELECT COUNT(*) FROM covered_shops"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                WITH {cte_sql}
                SELECT *
                FROM covered_shops
                ORDER BY is_currently_open DESC, distance_km ASC, seller_id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    return build_paginated_response(
        items=[_row_to_shop_summary(dict(r), settings=settings) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/shops/{seller_id}", response_model=DiscoveryShopDetail)
@limiter.limit(RATE_LIMIT_GUEST_DISCOVERY)
async def get_shop_detail(
    request: Request,
    response: Response,
    seller_id: uuid.UUID,
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    area_id: uuid.UUID | None = Query(default=None),
    now_utc: datetime = Depends(get_utc_now),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_db),
) -> DiscoveryShopDetail:
    """Public detail for a single VERIFIED_ACTIVE shop (`06` §4)."""
    city_tz_row = (
        await session.execute(
            text(
                """
                SELECT c.timezone
                FROM public.seller_profiles sp
                JOIN public.cities c ON c.id = sp.city_id
                WHERE sp.id = :seller_id
                  AND sp.verification_status = 'VERIFIED_ACTIVE'
                  AND sp.deleted_at IS NULL
                """
            ),
            {"seller_id": seller_id},
        )
    ).scalar_one_or_none()
    if city_tz_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Verified shop not found.")

    clock = get_local_clock(str(city_tz_row or DEFAULT_TIMEZONE), now_utc=now_utc)
    open_sql = compute_open_status_sql("sp")
    badge_sql = compute_closed_reason_badge_sql("sp")
    has_coords = lat is not None and lng is not None
    dist_expr = haversine_km_sql("sp.lat", "sp.lng") if has_coords else "NULL::double precision"

    params: dict[str, object] = {
        "seller_id": seller_id,
        "now_utc": clock.now_utc,
        "local_date": clock.local_date,
        "local_dow": clock.local_dow,
        "local_time": clock.local_time,
    }
    if has_coords:
        params["lat"] = lat
        params["lng"] = lng

    shop_row = (
        await session.execute(
            text(
                f"""
                SELECT
                    sp.id AS seller_id,
                    sp.city_id,
                    sp.area_id,
                    sp.shop_name_en,
                    sp.shop_name_ur,
                    sp.shop_address,
                    sp.shop_image_path,
                    sp.lat,
                    sp.lng,
                    {dist_expr} AS distance_km,
                    {open_sql} AS is_currently_open,
                    {badge_sql} AS closed_reason_badge,
                    sp.pickup_enabled,
                    sp.delivery_enabled,
                    sp.max_delivery_radius_km,
                    sp.default_delivery_fee_pkr,
                    sp.min_order_amount_pkr,
                    sp.rating_count,
                    sp.rating_sum
                FROM public.seller_profiles sp
                WHERE sp.id = :seller_id
                  AND sp.verification_status = 'VERIFIED_ACTIVE'
                  AND sp.deleted_at IS NULL
                """
            ),
            params,
        )
    ).mappings().first()
    if shop_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Verified shop not found.")

    hours_rows = (
        await session.execute(
            text(
                """
                SELECT day_of_week, open_time, close_time
                FROM public.seller_opening_hours
                WHERE seller_id = :seller_id
                ORDER BY day_of_week ASC, open_time ASC
                """
            ),
            {"seller_id": seller_id},
        )
    ).mappings().all()

    area_rows = (
        await session.execute(
            text(
                """
                SELECT ssa.area_id, a.name_en, a.name_ur, ssa.delivery_fee_override_pkr
                FROM public.seller_service_areas ssa
                JOIN public.faisalabad_areas a ON a.id = ssa.area_id
                WHERE ssa.seller_id = :seller_id AND a.is_active = TRUE
                ORDER BY a.name_en ASC
                """
            ),
            {"seller_id": seller_id},
        )
    ).mappings().all()

    cat_rows = (
        await session.execute(
            text(
                """
                SELECT id, name_en, name_ur, display_order
                FROM public.seller_categories
                WHERE seller_id = :seller_id
                  AND is_active = TRUE
                  AND deleted_at IS NULL
                ORDER BY display_order ASC, name_en ASC
                """
            ),
            {"seller_id": seller_id},
        )
    ).mappings().all()

    default_fee = Decimal(str(shop_row["default_delivery_fee_pkr"]))
    effective_fee = default_fee
    if area_id is not None:
        for ar in area_rows:
            if ar["area_id"] == area_id and ar["delivery_fee_override_pkr"] is not None:
                effective_fee = Decimal(str(ar["delivery_fee_override_pkr"]))
                break

    return DiscoveryShopDetail(
        seller_id=shop_row["seller_id"],
        city_id=shop_row["city_id"],
        area_id=shop_row["area_id"],
        shop_name_en=shop_row["shop_name_en"],
        shop_name_ur=shop_row["shop_name_ur"],
        shop_address=shop_row["shop_address"],
        shop_image_url=build_public_shop_image_url(
            shop_row["shop_image_path"],
            settings=settings,
        ),
        lat=float(shop_row["lat"]),
        lng=float(shop_row["lng"]),
        distance_km=(
            round(float(shop_row["distance_km"]), 3)
            if shop_row["distance_km"] is not None
            else None
        ),
        is_currently_open=bool(shop_row["is_currently_open"]),
        closed_reason_badge=shop_row["closed_reason_badge"],
        pickup_enabled=bool(shop_row["pickup_enabled"]),
        delivery_enabled=bool(shop_row["delivery_enabled"]),
        max_delivery_radius_km=(
            Decimal(str(shop_row["max_delivery_radius_km"]))
            if shop_row["max_delivery_radius_km"] is not None
            else None
        ),
        default_delivery_fee_pkr=default_fee,
        effective_delivery_fee_pkr=effective_fee,
        min_order_amount_pkr=(
            Decimal(str(shop_row["min_order_amount_pkr"]))
            if shop_row["min_order_amount_pkr"] is not None
            else None
        ),
        rating_count=int(shop_row["rating_count"]),
        avg_rating=compute_avg_rating(int(shop_row["rating_sum"]), int(shop_row["rating_count"])),
        opening_hours=[
            OpeningHourItem(
                day_of_week=int(h["day_of_week"]),
                open_time=h["open_time"],
                close_time=h["close_time"],
            )
            for h in hours_rows
        ],
        service_areas=[
            ServiceAreaItem(
                area_id=a["area_id"],
                name_en=a["name_en"],
                name_ur=a["name_ur"],
                delivery_fee_override_pkr=(
                    Decimal(str(a["delivery_fee_override_pkr"]))
                    if a["delivery_fee_override_pkr"] is not None
                    else None
                ),
            )
            for a in area_rows
        ],
        seller_categories=[
            SellerCategoryPublicItem(
                id=c["id"],
                name_en=c["name_en"],
                name_ur=c["name_ur"],
                display_order=int(c["display_order"]),
            )
            for c in cat_rows
        ],
    )


@router.get(
    "/shops/{seller_id}/listings",
    response_model=PaginatedResponse[DiscoveryListingItem],
)
@limiter.limit(RATE_LIMIT_GUEST_DISCOVERY)
async def list_shop_listings(
    request: Request,
    response: Response,
    seller_id: uuid.UUID,
    seller_category_id: uuid.UUID | None = Query(default=None),
    marketplace_category_id: uuid.UUID | None = Query(default=None),
    available_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[DiscoveryListingItem]:
    """Paginated (<= 30) active storefront listings with computed `effective_is_available`."""
    seller_ok = (
        await session.execute(
            text(
                """
                SELECT 1
                FROM public.seller_profiles
                WHERE id = :seller_id
                  AND verification_status = 'VERIFIED_ACTIVE'
                  AND deleted_at IS NULL
                """
            ),
            {"seller_id": seller_id},
        )
    ).scalar_one_or_none()
    if seller_ok is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Verified shop not found.")

    where_clauses = [
        "sl.seller_id = :seller_id",
        "sl.deleted_at IS NULL",
        "sl.moderation_status = 'ACTIVE'",
    ]
    params: dict[str, object] = {
        "seller_id": seller_id,
        "limit": limit,
        "offset": offset,
    }
    if seller_category_id is not None:
        where_clauses.append("sl.seller_category_id = :seller_category_id")
        params["seller_category_id"] = seller_category_id
    if marketplace_category_id is not None:
        where_clauses.append(
            "COALESCE(sl.marketplace_category_id, gp.marketplace_category_id) = :marketplace_category_id"
        )
        params["marketplace_category_id"] = marketplace_category_id
    if available_only:
        where_clauses.append(
            "sl.seller_is_available = TRUE AND (sl.stock_mode = 'TOGGLE' OR sl.stock_qty > 0)"
        )

    where_sql = " AND ".join(where_clauses)
    total = int(
        (
            await session.execute(
                text(
                    f"""
                    SELECT COUNT(*)
                    FROM public.seller_listings sl
                    LEFT JOIN public.global_products gp ON gp.id = sl.global_product_id
                    WHERE {where_sql}
                    """
                ),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT
                    sl.id,
                    sl.seller_id,
                    sl.global_product_id,
                    sl.seller_category_id,
                    COALESCE(sl.marketplace_category_id, gp.marketplace_category_id) AS marketplace_category_id,
                    sl.title_en,
                    sl.title_ur,
                    sl.description_en,
                    sl.description_ur,
                    sl.image_path,
                    sl.price_pkr,
                    sl.unit_type,
                    sl.custom_unit_label,
                    sl.normalized_base_unit,
                    sl.normalized_unit_price_pkr,
                    sl.stock_mode,
                    sl.stock_qty,
                    sl.seller_is_available,
                    (sl.seller_is_available = TRUE AND (sl.stock_mode = 'TOGGLE' OR sl.stock_qty > 0))
                        AS effective_is_available
                FROM public.seller_listings sl
                LEFT JOIN public.global_products gp ON gp.id = sl.global_product_id
                WHERE {where_sql}
                ORDER BY effective_is_available DESC, sl.title_en ASC, sl.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items = [
        DiscoveryListingItem(
            id=r["id"],
            seller_id=r["seller_id"],
            global_product_id=r["global_product_id"],
            seller_category_id=r["seller_category_id"],
            marketplace_category_id=r["marketplace_category_id"],
            title_en=r["title_en"],
            title_ur=r["title_ur"],
            description_en=r["description_en"],
            description_ur=r["description_ur"],
            image_path=r["image_path"],
            price_pkr=Decimal(str(r["price_pkr"])),
            unit_type=r["unit_type"],
            custom_unit_label=r["custom_unit_label"],
            normalized_base_unit=r["normalized_base_unit"],
            normalized_unit_price_pkr=(
                Decimal(str(r["normalized_unit_price_pkr"]))
                if r["normalized_unit_price_pkr"] is not None
                else None
            ),
            stock_mode=r["stock_mode"],
            stock_qty=Decimal(str(r["stock_qty"])) if r["stock_qty"] is not None else None,
            seller_is_available=bool(r["seller_is_available"]),
            effective_is_available=bool(r["effective_is_available"]),
        )
        for r in rows
    ]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


@router.get("/search", response_model=DiscoverySearchResponse)
@limiter.limit(RATE_LIMIT_GUEST_DISCOVERY)
async def search_discovery(
    request: Request,
    response: Response,
    q: str = Query(..., min_length=1, max_length=100),
    city_id: uuid.UUID = Query(...),
    fulfilment_type: Literal["DELIVERY", "PICKUP"] = Query(...),
    area_id: uuid.UUID | None = Query(default=None),
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    city_wide: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    now_utc: datetime = Depends(get_utc_now),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_db),
) -> DiscoverySearchResponse:
    """Bilingual search across English, Urdu, and Roman Urdu aliases for shops & listings in coverage."""
    _validate_fulfilment_area(fulfilment_type, area_id)
    cleaned_q = q.strip()
    if not cleaned_q:
        raise AppError(422, "VALIDATION_ERROR", "Search query 'q' must not be blank.")

    tz_name = await _load_active_city_timezone(session, city_id)
    pickup_default_km, pickup_cap_km = await _load_pickup_radii(session)
    clock = get_local_clock(tz_name, now_utc=now_utc)

    cte_sql, extra_params = _build_coverage_cte_sql(
        fulfilment_type=fulfilment_type,
        city_wide=city_wide,
        pickup_default_km=pickup_default_km,
        pickup_cap_km=pickup_cap_km,
    )
    like_pattern = f"%{cleaned_q}%"
    params: dict[str, object] = {
        "city_id": city_id,
        "area_id": area_id,
        "lat": lat,
        "lng": lng,
        "now_utc": clock.now_utc,
        "local_date": clock.local_date,
        "local_dow": clock.local_dow,
        "local_time": clock.local_time,
        "q_raw": cleaned_q,
        "q_like": like_pattern,
        "limit": limit,
        "offset": offset,
        **extra_params,
    }

    shop_rows = (
        await session.execute(
            text(
                f"""
                WITH {cte_sql}
                SELECT *
                FROM covered_shops cs
                WHERE cs.shop_name_en ILIKE :q_like
                   OR cs.shop_name_ur ILIKE :q_like
                   OR (cs.shop_name_en || ' ' || cs.shop_name_ur) % :q_raw
                ORDER BY cs.is_currently_open DESC, cs.distance_km ASC, cs.seller_id ASC
                LIMIT 20
                """
            ),
            params,
        )
    ).mappings().all()

    listing_match_where = """
        sl.deleted_at IS NULL
        AND sl.moderation_status = 'ACTIVE'
        AND (
            sl.title_en ILIKE :q_like
            OR sl.title_ur ILIKE :q_like
            OR (sl.title_en || ' ' || sl.title_ur) % :q_raw
            OR (
                gp.id IS NOT NULL AND (
                    gp.canonical_name_en ILIKE :q_like
                    OR gp.canonical_name_ur ILIKE :q_like
                    OR gp.roman_urdu_aliases ILIKE :q_like
                    OR (gp.canonical_name_en || ' ' || gp.canonical_name_ur || ' ' || gp.roman_urdu_aliases) % :q_raw
                )
            )
        )
    """

    total_listings = int(
        (
            await session.execute(
                text(
                    f"""
                    WITH {cte_sql}
                    SELECT COUNT(*)
                    FROM public.seller_listings sl
                    JOIN covered_shops cs ON cs.seller_id = sl.seller_id
                    LEFT JOIN public.global_products gp ON gp.id = sl.global_product_id
                    WHERE {listing_match_where}
                    """
                ),
                params,
            )
        ).scalar_one()
    )

    listing_rows = (
        await session.execute(
            text(
                f"""
                WITH {cte_sql}
                SELECT
                    sl.id,
                    sl.seller_id,
                    sl.global_product_id,
                    sl.seller_category_id,
                    COALESCE(sl.marketplace_category_id, gp.marketplace_category_id) AS marketplace_category_id,
                    sl.title_en,
                    sl.title_ur,
                    sl.description_en,
                    sl.description_ur,
                    sl.image_path,
                    sl.price_pkr,
                    sl.unit_type,
                    sl.custom_unit_label,
                    sl.normalized_base_unit,
                    sl.normalized_unit_price_pkr,
                    sl.stock_mode,
                    sl.stock_qty,
                    sl.seller_is_available,
                    (sl.seller_is_available = TRUE AND (sl.stock_mode = 'TOGGLE' OR sl.stock_qty > 0))
                        AS effective_is_available,
                    cs.shop_name_en,
                    cs.shop_name_ur,
                    cs.distance_km,
                    cs.is_currently_open
                FROM public.seller_listings sl
                JOIN covered_shops cs ON cs.seller_id = sl.seller_id
                LEFT JOIN public.global_products gp ON gp.id = sl.global_product_id
                WHERE {listing_match_where}
                ORDER BY cs.is_currently_open DESC, effective_is_available DESC, cs.distance_km ASC, sl.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    listing_items = [
        DiscoverySearchListingItem(
            id=r["id"],
            seller_id=r["seller_id"],
            global_product_id=r["global_product_id"],
            seller_category_id=r["seller_category_id"],
            marketplace_category_id=r["marketplace_category_id"],
            title_en=r["title_en"],
            title_ur=r["title_ur"],
            description_en=r["description_en"],
            description_ur=r["description_ur"],
            image_path=r["image_path"],
            price_pkr=Decimal(str(r["price_pkr"])),
            unit_type=r["unit_type"],
            custom_unit_label=r["custom_unit_label"],
            normalized_base_unit=r["normalized_base_unit"],
            normalized_unit_price_pkr=(
                Decimal(str(r["normalized_unit_price_pkr"]))
                if r["normalized_unit_price_pkr"] is not None
                else None
            ),
            stock_mode=r["stock_mode"],
            stock_qty=Decimal(str(r["stock_qty"])) if r["stock_qty"] is not None else None,
            seller_is_available=bool(r["seller_is_available"]),
            effective_is_available=bool(r["effective_is_available"]),
            shop_name_en=r["shop_name_en"],
            shop_name_ur=r["shop_name_ur"],
            distance_km=round(float(r["distance_km"]), 3),
            is_currently_open=bool(r["is_currently_open"]),
        )
        for r in listing_rows
    ]

    return DiscoverySearchResponse(
        query=cleaned_q,
        shops=[_row_to_shop_summary(dict(r), settings=settings) for r in shop_rows],
        listings=build_paginated_response(
            items=listing_items,
            total=total_listings,
            limit=limit,
            offset=offset,
        ),
    )


@router.get(
    "/global-products/{global_product_id}/compare",
    response_model=PriceCompareResponse,
)
@limiter.limit(RATE_LIMIT_GUEST_DISCOVERY)
async def compare_global_product_prices(
    request: Request,
    response: Response,
    global_product_id: uuid.UUID,
    city_id: uuid.UUID = Query(...),
    fulfilment_type: Literal["DELIVERY", "PICKUP"] = Query(...),
    area_id: uuid.UUID | None = Query(default=None),
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    city_wide: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    now_utc: datetime = Depends(get_utc_now),
    session: AsyncSession = Depends(get_db),
) -> PriceCompareResponse:
    """Cross-seller price comparison sorted by `normalized_unit_price_pkr ASC, distance_km ASC`."""
    _validate_fulfilment_area(fulfilment_type, area_id)

    gp_row = (
        await session.execute(
            text(
                """
                SELECT id, marketplace_category_id, canonical_name_en, canonical_name_ur,
                       roman_urdu_aliases, default_unit_type, reference_image_path
                FROM public.global_products
                WHERE id = :global_product_id AND is_active = TRUE
                """
            ),
            {"global_product_id": global_product_id},
        )
    ).mappings().first()
    if gp_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Active global product not found.")

    tz_name = await _load_active_city_timezone(session, city_id)
    pickup_default_km, pickup_cap_km = await _load_pickup_radii(session)
    clock = get_local_clock(tz_name, now_utc=now_utc)

    cte_sql, extra_params = _build_coverage_cte_sql(
        fulfilment_type=fulfilment_type,
        city_wide=city_wide,
        pickup_default_km=pickup_default_km,
        pickup_cap_km=pickup_cap_km,
    )
    params: dict[str, object] = {
        "global_product_id": global_product_id,
        "city_id": city_id,
        "area_id": area_id,
        "lat": lat,
        "lng": lng,
        "now_utc": clock.now_utc,
        "local_date": clock.local_date,
        "local_dow": clock.local_dow,
        "local_time": clock.local_time,
        "limit": limit,
        "offset": offset,
        **extra_params,
    }

    compare_where = """
        sl.global_product_id = :global_product_id
        AND sl.normalized_base_unit IS NOT NULL
        AND sl.deleted_at IS NULL
        AND sl.moderation_status = 'ACTIVE'
        AND sl.seller_is_available = TRUE
        AND (sl.stock_mode = 'TOGGLE' OR sl.stock_qty > 0)
    """

    total = int(
        (
            await session.execute(
                text(
                    f"""
                    WITH {cte_sql}
                    SELECT COUNT(*)
                    FROM public.seller_listings sl
                    JOIN covered_shops cs ON cs.seller_id = sl.seller_id
                    WHERE {compare_where}
                    """
                ),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                WITH {cte_sql}
                SELECT
                    sl.id AS listing_id,
                    sl.seller_id,
                    cs.shop_name_en,
                    cs.shop_name_ur,
                    sl.title_en,
                    sl.title_ur,
                    sl.price_pkr,
                    sl.unit_type,
                    sl.normalized_base_unit,
                    sl.normalized_unit_price_pkr,
                    sl.stock_mode,
                    sl.stock_qty,
                    cs.distance_km,
                    cs.is_currently_open,
                    cs.delivery_fee_pkr
                FROM public.seller_listings sl
                JOIN covered_shops cs ON cs.seller_id = sl.seller_id
                WHERE {compare_where}
                ORDER BY sl.normalized_unit_price_pkr ASC, cs.distance_km ASC, sl.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items = [
        PriceCompareItem(
            listing_id=r["listing_id"],
            seller_id=r["seller_id"],
            shop_name_en=r["shop_name_en"],
            shop_name_ur=r["shop_name_ur"],
            title_en=r["title_en"],
            title_ur=r["title_ur"],
            price_pkr=Decimal(str(r["price_pkr"])),
            unit_type=r["unit_type"],
            normalized_base_unit=r["normalized_base_unit"],
            normalized_unit_price_pkr=Decimal(str(r["normalized_unit_price_pkr"])),
            stock_mode=r["stock_mode"],
            stock_qty=Decimal(str(r["stock_qty"])) if r["stock_qty"] is not None else None,
            distance_km=round(float(r["distance_km"]), 3),
            is_currently_open=bool(r["is_currently_open"]),
            delivery_fee_pkr=Decimal(str(r["delivery_fee_pkr"])),
        )
        for r in rows
    ]

    return PriceCompareResponse(
        global_product=GlobalProductInfo(
            id=gp_row["id"],
            marketplace_category_id=gp_row["marketplace_category_id"],
            canonical_name_en=gp_row["canonical_name_en"],
            canonical_name_ur=gp_row["canonical_name_ur"],
            roman_urdu_aliases=gp_row["roman_urdu_aliases"],
            default_unit_type=gp_row["default_unit_type"],
            reference_image_path=gp_row["reference_image_path"],
        ),
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


@router.get("/shops/{seller_id}/reviews", response_model=ShopReviewsResponse)
@limiter.limit(RATE_LIMIT_GUEST_DISCOVERY)
async def list_shop_reviews(
    request: Request,
    response: Response,
    seller_id: uuid.UUID,
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db),
) -> ShopReviewsResponse:
    """Paginated (<= 30) PUBLISHED verified reviews + rating summary (`06` §4)."""
    seller_row = (
        await session.execute(
            text(
                """
                SELECT id, rating_count, rating_sum
                FROM public.seller_profiles
                WHERE id = :seller_id
                  AND verification_status = 'VERIFIED_ACTIVE'
                  AND deleted_at IS NULL
                """
            ),
            {"seller_id": seller_id},
        )
    ).mappings().first()
    if seller_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Verified shop not found.")

    total = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.reviews
                    WHERE seller_id = :seller_id
                      AND moderation_status = 'PUBLISHED'
                    """
                ),
                {"seller_id": seller_id},
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                """
                SELECT
                    r.id,
                    r.rating,
                    r.comment_text,
                    r.image_paths,
                    up.full_name AS reviewer_display_name,
                    r.created_at
                FROM public.reviews r
                LEFT JOIN public.user_profiles up ON up.id = r.customer_id
                WHERE r.seller_id = :seller_id
                  AND r.moderation_status = 'PUBLISHED'
                ORDER BY r.created_at DESC, r.id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"seller_id": seller_id, "limit": limit, "offset": offset},
        )
    ).mappings().all()

    items = [
        ShopReviewItem(
            id=r["id"],
            rating=int(r["rating"]),
            comment_text=r["comment_text"],
            image_paths=list(r["image_paths"] or []),
            reviewer_display_name=r["reviewer_display_name"],
            created_at=r["created_at"],
        )
        for r in rows
    ]

    rating_count = int(seller_row["rating_count"])
    rating_sum = int(seller_row["rating_sum"])
    return ShopReviewsResponse(
        seller_id=seller_id,
        rating_count=rating_count,
        avg_rating=compute_avg_rating(rating_sum, rating_count),
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )
