"""Seller catalogue & dual-stock listing endpoints (`06` §5, §5.1)."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, assert_owner, require_seller
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, limiter
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.schemas.seller_listings import (
    AcknowledgeGlobalVersionRequest,
    AcknowledgeGlobalVersionResponse,
    ListingWarning,
    SellerListingCreateRequest,
    SellerListingCreateResponse,
    SellerListingDeleteResponse,
    SellerListingItem,
    SellerListingUpdateRequest,
    StockMode,
    max_price_for_unit,
)

router = APIRouter(prefix="/seller/listings", tags=["seller-listings"])


_LISTING_SELECT_COLUMNS = """
    sl.id,
    sl.seller_id,
    sl.global_product_id,
    sl.acknowledged_global_version,
    gp.current_version AS global_current_version,
    (
        gp.id IS NOT NULL
        AND gp.current_version > COALESCE(sl.acknowledged_global_version, 0)
    ) AS has_newer_global_version,
    sl.seller_category_id,
    sl.marketplace_category_id,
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
    (
        sl.deleted_at IS NULL
        AND sl.moderation_status = 'ACTIVE'
        AND sl.seller_is_available = TRUE
        AND (sl.stock_mode = 'TOGGLE' OR sl.stock_qty > 0)
    ) AS effective_is_available,
    sl.moderation_status,
    sl.moderation_reason,
    sl.created_at,
    sl.updated_at
"""


def _row_to_listing_item(row: Any) -> SellerListingItem:
    return SellerListingItem(
        id=row["id"],
        seller_id=row["seller_id"],
        global_product_id=row["global_product_id"],
        acknowledged_global_version=row["acknowledged_global_version"],
        global_current_version=row["global_current_version"],
        has_newer_global_version=bool(row["has_newer_global_version"]),
        seller_category_id=row["seller_category_id"],
        marketplace_category_id=row["marketplace_category_id"],
        title_en=row["title_en"],
        title_ur=row["title_ur"],
        description_en=row["description_en"],
        description_ur=row["description_ur"],
        image_path=row["image_path"],
        price_pkr=row["price_pkr"],
        unit_type=row["unit_type"],
        custom_unit_label=row["custom_unit_label"],
        normalized_base_unit=row["normalized_base_unit"],
        normalized_unit_price_pkr=row["normalized_unit_price_pkr"],
        stock_mode=row["stock_mode"],
        stock_qty=row["stock_qty"],
        seller_is_available=bool(row["seller_is_available"]),
        effective_is_available=bool(row["effective_is_available"]),
        moderation_status=row["moderation_status"],
        moderation_reason=row["moderation_reason"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


async def _fetch_listing_item(session: AsyncSession, listing_id: uuid.UUID) -> SellerListingItem:
    row = (
        await session.execute(
            text(
                f"""
                SELECT {_LISTING_SELECT_COLUMNS}
                FROM public.seller_listings sl
                LEFT JOIN public.global_products gp ON gp.id = sl.global_product_id
                WHERE sl.id = :listing_id
                """
            ),
            {"listing_id": listing_id},
        )
    ).mappings().one()
    return _row_to_listing_item(row)


async def _lock_seller_profile(
    session: AsyncSession,
    *,
    current_user: CurrentUser,
    allow_suspended: bool = False,
) -> dict[str, Any]:
    """Lock seller_profiles FOR UPDATE (Rank 2), verify ownership and non-suspended status."""
    assert current_user.seller_id is not None
    row = (
        await session.execute(
            text(
                """
                SELECT id, user_id, verification_status, deleted_at
                FROM public.seller_profiles
                WHERE id = :sid
                FOR UPDATE
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().first()
    if row is None or row["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller profile not found.")
    assert_owner(row["user_id"], current_user.id)
    if not allow_suspended and row["verification_status"] == "SUSPENDED":
        raise AppError(
            403,
            "SELLER_NOT_VERIFIED_ACTIVE",
            "Suspended seller accounts cannot modify listings.",
            details={"verification_status": "SUSPENDED"},
        )
    return dict(row)


async def _validate_seller_category(
    session: AsyncSession,
    *,
    seller_category_id: uuid.UUID,
    seller_id: uuid.UUID,
) -> None:
    row = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, deleted_at
                FROM public.seller_categories
                WHERE id = :cid
                """
            ),
            {"cid": seller_category_id},
        )
    ).mappings().first()
    if row is None or row["deleted_at"] is not None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Seller category not found or deleted.",
            details={"seller_category_id": str(seller_category_id)},
        )
    assert_owner(row["seller_id"], seller_id, "Seller category does not belong to this shop.")


async def _validate_active_global_product(
    session: AsyncSession,
    global_product_id: uuid.UUID,
) -> int:
    row = (
        await session.execute(
            text(
                """
                SELECT id, current_version, is_active
                FROM public.global_products
                WHERE id = :gpid
                """
            ),
            {"gpid": global_product_id},
        )
    ).mappings().first()
    if row is None or not row["is_active"]:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Global product not found or inactive.",
            details={"global_product_id": str(global_product_id)},
        )
    return int(row["current_version"])


async def _validate_active_marketplace_category(
    session: AsyncSession,
    marketplace_category_id: uuid.UUID,
) -> None:
    row = (
        await session.execute(
            text(
                """
                SELECT 1
                FROM public.marketplace_categories
                WHERE id = :mcid AND is_active = TRUE
                """
            ),
            {"mcid": marketplace_category_id},
        )
    ).first()
    if row is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Marketplace category not found or inactive.",
            details={"marketplace_category_id": str(marketplace_category_id)},
        )


# ---------------------------------------------------------------------------
# 1. GET /api/v1/seller/listings
# ---------------------------------------------------------------------------


@router.get("", response_model=PaginatedResponse[SellerListingItem])
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def list_seller_listings(
    request: Request,
    response: Response,
    seller_category_id: uuid.UUID | None = Query(default=None),
    stock_mode: StockMode | None = Query(default=None),
    available_only: bool = Query(default=False),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[SellerListingItem]:
    """Return paginated seller catalogue with effective availability and global-version badge (`06` §5)."""
    assert current_user.seller_id is not None
    sp_row = (
        await session.execute(
            text("SELECT id, user_id, deleted_at FROM public.seller_profiles WHERE id = :sid"),
            {"sid": current_user.seller_id},
        )
    ).mappings().first()
    if sp_row is None or sp_row["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller profile not found.")
    assert_owner(sp_row["user_id"], current_user.id)

    where_clauses = ["sl.seller_id = :sid", "sl.deleted_at IS NULL"]
    params: dict[str, Any] = {"sid": current_user.seller_id, "limit": limit, "offset": offset}

    if seller_category_id is not None:
        where_clauses.append("sl.seller_category_id = :seller_category_id")
        params["seller_category_id"] = seller_category_id
    if stock_mode is not None:
        where_clauses.append("sl.stock_mode = :stock_mode")
        params["stock_mode"] = stock_mode
    if available_only:
        where_clauses.append(
            "sl.moderation_status = 'ACTIVE' AND sl.seller_is_available = TRUE "
            "AND (sl.stock_mode = 'TOGGLE' OR sl.stock_qty > 0)"
        )
    if q is not None and q.strip():
        where_clauses.append("(sl.title_en ILIKE :q_like OR sl.title_ur ILIKE :q_like)")
        params["q_like"] = f"%{q.strip()}%"

    where_sql = " AND ".join(where_clauses)

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.seller_listings sl WHERE {where_sql}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT {_LISTING_SELECT_COLUMNS}
                FROM public.seller_listings sl
                LEFT JOIN public.global_products gp ON gp.id = sl.global_product_id
                WHERE {where_sql}
                ORDER BY sl.created_at DESC, sl.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    return build_paginated_response(
        items=[_row_to_listing_item(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


# ---------------------------------------------------------------------------
# 2. POST /api/v1/seller/listings
# ---------------------------------------------------------------------------


@router.post("", response_model=SellerListingCreateResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def create_seller_listing(
    request: Request,
    response: Response,
    payload: SellerListingCreateRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerListingCreateResponse:
    """Create a seller listing (or draft if PENDING_VERIFICATION) with duplicate-title warnings (`06` §5)."""
    seller_row = await _lock_seller_profile(session, current_user=current_user, allow_suspended=False)
    seller_id: uuid.UUID = seller_row["id"]

    await _validate_seller_category(
        session,
        seller_category_id=payload.seller_category_id,
        seller_id=seller_id,
    )

    acknowledged_version: int | None = None
    if payload.global_product_id is not None:
        acknowledged_version = await _validate_active_global_product(session, payload.global_product_id)

    if payload.marketplace_category_id is not None:
        await _validate_active_marketplace_category(session, payload.marketplace_category_id)

    # Check non-blocking duplicate titles on existing non-deleted listings of this seller.
    dup_rows = (
        await session.execute(
            text(
                """
                SELECT id, title_en, title_ur
                FROM public.seller_listings
                WHERE seller_id = :sid
                  AND deleted_at IS NULL
                  AND (
                      LOWER(TRIM(title_en)) = LOWER(TRIM(:title_en))
                      OR TRIM(title_ur) = TRIM(:title_ur)
                  )
                ORDER BY created_at ASC
                LIMIT 5
                """
            ),
            {"sid": seller_id, "title_en": payload.title_en, "title_ur": payload.title_ur},
        )
    ).mappings().all()

    warnings = [
        ListingWarning(
            code="DUPLICATE_LISTING_TITLE",
            message="Another active listing in your shop has the same English or Urdu title.",
            existing_listing_id=d["id"],
            existing_title_en=d["title_en"],
            existing_title_ur=d["title_ur"],
        )
        for d in dup_rows
    ]

    inserted_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id,
                    global_product_id,
                    acknowledged_global_version,
                    seller_category_id,
                    marketplace_category_id,
                    title_en,
                    title_ur,
                    description_en,
                    description_ur,
                    image_path,
                    price_pkr,
                    unit_type,
                    custom_unit_label,
                    stock_mode,
                    stock_qty,
                    seller_is_available
                )
                VALUES (
                    :seller_id,
                    :global_product_id,
                    :acknowledged_global_version,
                    :seller_category_id,
                    :marketplace_category_id,
                    :title_en,
                    :title_ur,
                    :description_en,
                    :description_ur,
                    :image_path,
                    :price_pkr,
                    :unit_type,
                    :custom_unit_label,
                    :stock_mode,
                    :stock_qty,
                    :seller_is_available
                )
                RETURNING id
                """
            ),
            {
                "seller_id": seller_id,
                "global_product_id": payload.global_product_id,
                "acknowledged_global_version": acknowledged_version,
                "seller_category_id": payload.seller_category_id,
                "marketplace_category_id": payload.marketplace_category_id,
                "title_en": payload.title_en,
                "title_ur": payload.title_ur,
                "description_en": payload.description_en,
                "description_ur": payload.description_ur,
                "image_path": payload.image_path,
                "price_pkr": payload.price_pkr,
                "unit_type": payload.unit_type,
                "custom_unit_label": payload.custom_unit_label,
                "stock_mode": payload.stock_mode,
                "stock_qty": payload.stock_qty,
                "seller_is_available": payload.seller_is_available,
            },
        )
    ).scalar_one()

    listing = await _fetch_listing_item(session, inserted_id)
    return SellerListingCreateResponse(listing=listing, warnings=warnings)


# ---------------------------------------------------------------------------
# 3. PATCH /api/v1/seller/listings/{listing_id} (HIGH RISK — stock_mode lock)
# ---------------------------------------------------------------------------


@router.patch("/{listing_id}", response_model=SellerListingItem)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def update_seller_listing(
    request: Request,
    response: Response,
    listing_id: uuid.UUID,
    payload: SellerListingUpdateRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerListingItem:
    """Update a seller listing, enforcing the unresolved-reservation lock on stock_mode changes (`06` §5.1)."""
    # Lock Rank 2: seller_profiles FOR UPDATE
    seller_row = await _lock_seller_profile(session, current_user=current_user, allow_suspended=False)
    seller_id: uuid.UUID = seller_row["id"]

    # Lock Rank 5: seller_listings FOR UPDATE (without seller_id filter so cross-seller gets 403)
    existing = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, global_product_id, acknowledged_global_version,
                       seller_category_id, marketplace_category_id,
                       price_pkr, unit_type, custom_unit_label,
                       stock_mode, stock_qty,
                       deleted_at
                FROM public.seller_listings
                WHERE id = :listing_id
                FOR UPDATE
                """
            ),
            {"listing_id": listing_id},
        )
    ).mappings().first()

    if existing is None or existing["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Listing not found.")
    assert_owner(existing["seller_id"], seller_id, "Listing does not belong to this shop.")

    fields_set = payload.model_fields_set
    updates: dict[str, Any] = {}

    # 1. Validate category & product references if supplied
    if "seller_category_id" in fields_set:
        assert payload.seller_category_id is not None
        await _validate_seller_category(
            session,
            seller_category_id=payload.seller_category_id,
            seller_id=seller_id,
        )
        updates["seller_category_id"] = payload.seller_category_id

    if "marketplace_category_id" in fields_set:
        if payload.marketplace_category_id is not None:
            await _validate_active_marketplace_category(session, payload.marketplace_category_id)
        updates["marketplace_category_id"] = payload.marketplace_category_id

    if "global_product_id" in fields_set:
        if payload.global_product_id != existing["global_product_id"]:
            if payload.global_product_id is None:
                updates["global_product_id"] = None
                updates["acknowledged_global_version"] = None
            else:
                gp_version = await _validate_active_global_product(session, payload.global_product_id)
                updates["global_product_id"] = payload.global_product_id
                updates["acknowledged_global_version"] = gp_version

    # 2. Simple scalar fields
    for col in ("title_en", "title_ur", "description_en", "description_ur", "image_path", "price_pkr", "seller_is_available"):
        if col in fields_set:
            updates[col] = getattr(payload, col)

    # 3. Unit & normalized-price invariants
    effective_unit_type = payload.unit_type if "unit_type" in fields_set else existing["unit_type"]
    effective_price_pkr = (
        payload.price_pkr if "price_pkr" in fields_set and payload.price_pkr is not None else Decimal(existing["price_pkr"])
    )
    max_price = max_price_for_unit(str(effective_unit_type))
    if effective_price_pkr > max_price:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            f"price_pkr exceeds maximum allowed ({max_price}) for unit_type '{effective_unit_type}'.",
            details={"unit_type": str(effective_unit_type), "max_price_pkr": str(max_price)},
        )

    if "unit_type" in fields_set:
        updates["unit_type"] = payload.unit_type

    if effective_unit_type == "custom":
        effective_custom_label = (
            payload.custom_unit_label if "custom_unit_label" in fields_set else existing["custom_unit_label"]
        )
        if effective_custom_label is None or not str(effective_custom_label).strip():
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "custom_unit_label is required when unit_type is 'custom'.",
            )
        if "custom_unit_label" in fields_set:
            updates["custom_unit_label"] = effective_custom_label
    else:
        if "custom_unit_label" in fields_set and payload.custom_unit_label is not None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "custom_unit_label must be null unless unit_type is 'custom'.",
            )
        if existing["custom_unit_label"] is not None or "custom_unit_label" in fields_set:
            updates["custom_unit_label"] = None

    # 4. Stock mode & quantity invariants + HIGH-RISK unresolved reservation lock (`06` §5.1)
    effective_stock_mode = payload.stock_mode if "stock_mode" in fields_set else existing["stock_mode"]
    if effective_stock_mode != existing["stock_mode"]:
        unresolved = (
            await session.execute(
                text(
                    """
                    SELECT 1
                    FROM public.stock_movements sm
                    JOIN public.orders o ON o.id = sm.order_id
                    WHERE sm.listing_id = :listing_id
                      AND sm.movement_type IN ('RESERVE', 'RESERVE_ADJUST')
                      AND o.stock_reserved_at IS NOT NULL
                      AND o.stock_restored_at IS NULL
                      AND o.order_status NOT IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')
                      AND NOT EXISTS (
                          SELECT 1 FROM public.stock_movements r
                          WHERE r.reversed_movement_id = sm.id
                      )
                    LIMIT 1
                    """
                ),
                {"listing_id": listing_id},
            )
        ).first()
        if unresolved is not None:
            raise AppError(
                409,
                "UNRESOLVED_RESERVATIONS_EXIST",
                "Cannot change stock_mode while unresolved order reservations exist. "
                "You can set seller_is_available = false to pause this listing until open orders finish.",
                details={"listing_id": str(listing_id)},
            )
        updates["stock_mode"] = effective_stock_mode

    if effective_stock_mode == "TOGGLE":
        if "stock_qty" in fields_set and payload.stock_qty is not None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "stock_qty must be null when stock_mode is 'TOGGLE'.",
            )
        if existing["stock_qty"] is not None or "stock_qty" in fields_set or "stock_mode" in updates:
            updates["stock_qty"] = None
    else:
        effective_stock_qty = payload.stock_qty if "stock_qty" in fields_set else existing["stock_qty"]
        if effective_stock_qty is None or effective_stock_qty < Decimal("0"):
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "stock_qty is required and must be >= 0 when stock_mode is 'NUMERICAL'.",
            )
        if "stock_qty" in fields_set:
            updates["stock_qty"] = effective_stock_qty

    # Whitelisted column SET clause
    allowed_cols = frozenset(
        {
            "seller_category_id",
            "global_product_id",
            "acknowledged_global_version",
            "marketplace_category_id",
            "title_en",
            "title_ur",
            "description_en",
            "description_ur",
            "image_path",
            "price_pkr",
            "unit_type",
            "custom_unit_label",
            "stock_mode",
            "stock_qty",
            "seller_is_available",
        }
    )
    set_parts = [f"{col} = :{col}" for col in updates if col in allowed_cols]
    set_parts.append("updated_at = NOW()")

    params = {col: updates[col] for col in updates if col in allowed_cols}
    params["listing_id"] = listing_id

    await session.execute(
        text(f"UPDATE public.seller_listings SET {', '.join(set_parts)} WHERE id = :listing_id"),
        params,
    )

    return await _fetch_listing_item(session, listing_id)


# ---------------------------------------------------------------------------
# 4. DELETE /api/v1/seller/listings/{listing_id} (soft delete ONLY)
# ---------------------------------------------------------------------------


@router.delete("/{listing_id}", response_model=SellerListingDeleteResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def soft_delete_seller_listing(
    request: Request,
    response: Response,
    listing_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerListingDeleteResponse:
    """Soft-delete a seller listing (never hard-deletes) (`06` §5)."""
    seller_row = await _lock_seller_profile(session, current_user=current_user, allow_suspended=True)
    seller_id: uuid.UUID = seller_row["id"]

    existing = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, deleted_at
                FROM public.seller_listings
                WHERE id = :listing_id
                FOR UPDATE
                """
            ),
            {"listing_id": listing_id},
        )
    ).mappings().first()

    if existing is None or existing["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Listing not found.")
    assert_owner(existing["seller_id"], seller_id, "Listing does not belong to this shop.")

    row = (
        await session.execute(
            text(
                """
                UPDATE public.seller_listings
                SET deleted_at = NOW(),
                    seller_is_available = FALSE,
                    updated_at = NOW()
                WHERE id = :listing_id
                RETURNING id, deleted_at, seller_is_available
                """
            ),
            {"listing_id": listing_id},
        )
    ).mappings().one()

    return SellerListingDeleteResponse(
        id=row["id"],
        deleted_at=row["deleted_at"],
        seller_is_available=bool(row["seller_is_available"]),
    )


# ---------------------------------------------------------------------------
# 5. POST /api/v1/seller/listings/{listing_id}/acknowledge-global-version
# ---------------------------------------------------------------------------


@router.post("/{listing_id}/acknowledge-global-version", response_model=AcknowledgeGlobalVersionResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def acknowledge_global_version(
    request: Request,
    response: Response,
    listing_id: uuid.UUID,
    payload: AcknowledgeGlobalVersionRequest | None = None,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> AcknowledgeGlobalVersionResponse:
    """Acknowledge the latest global product version and optionally apply requested metadata fields (`06` §5)."""
    opts = payload or AcknowledgeGlobalVersionRequest()
    seller_row = await _lock_seller_profile(session, current_user=current_user, allow_suspended=True)
    seller_id: uuid.UUID = seller_row["id"]

    existing = (
        await session.execute(
            text(
                """
                SELECT sl.id, sl.seller_id, sl.global_product_id, sl.price_pkr, sl.deleted_at,
                       gp.current_version AS gp_current_version,
                       gp.canonical_name_en AS gp_name_en,
                       gp.canonical_name_ur AS gp_name_ur,
                       gp.default_unit_type AS gp_default_unit_type,
                       gp.reference_image_path AS gp_reference_image_path
                FROM public.seller_listings sl
                LEFT JOIN public.global_products gp ON gp.id = sl.global_product_id
                WHERE sl.id = :listing_id
                FOR UPDATE OF sl
                """
            ),
            {"listing_id": listing_id},
        )
    ).mappings().first()

    if existing is None or existing["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Listing not found.")
    assert_owner(existing["seller_id"], seller_id, "Listing does not belong to this shop.")

    if existing["global_product_id"] is None or existing["gp_current_version"] is None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Listing is not linked to a global product.",
        )

    set_parts = ["acknowledged_global_version = :gp_ver", "updated_at = NOW()"]
    params: dict[str, Any] = {
        "listing_id": listing_id,
        "gp_ver": int(existing["gp_current_version"]),
    }
    applied_fields: list[str] = []

    if opts.apply_title_en:
        set_parts.append("title_en = :title_en")
        params["title_en"] = existing["gp_name_en"]
        applied_fields.append("title_en")
    if opts.apply_title_ur:
        set_parts.append("title_ur = :title_ur")
        params["title_ur"] = existing["gp_name_ur"]
        applied_fields.append("title_ur")
    if opts.apply_default_unit:
        gp_unit = str(existing["gp_default_unit_type"])
        max_price = max_price_for_unit(gp_unit)
        if Decimal(existing["price_pkr"]) > max_price:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                f"price_pkr must be <= {max_price} for unit_type '{gp_unit}'.",
            )
        set_parts.append("unit_type = :unit_type")
        set_parts.append("custom_unit_label = NULL")
        params["unit_type"] = gp_unit
        applied_fields.append("unit_type")
    if opts.apply_reference_image:
        set_parts.append("image_path = :image_path")
        params["image_path"] = existing["gp_reference_image_path"]
        applied_fields.append("image_path")

    await session.execute(
        text(f"UPDATE public.seller_listings SET {', '.join(set_parts)} WHERE id = :listing_id"),
        params,
    )

    listing = await _fetch_listing_item(session, listing_id)
    return AcknowledgeGlobalVersionResponse(listing=listing, applied_fields=applied_fields)
