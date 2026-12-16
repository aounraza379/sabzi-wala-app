"""Admin services for Seller Verification, Listing/Review Moderation, and Global Catalogue (`06` §10)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.errors import AppError
from app.schemas.admin import (
    GlobalProductCreateRequest,
    GlobalProductResponse,
    GlobalProductSuggestionDecisionRequest,
    GlobalProductSuggestionDecisionResponse,
    GlobalProductSuggestionItem,
    GlobalProductUpdateRequest,
    ListingModerateRequest,
    ListingModerateResponse,
    ReviewModerateRequest,
    ReviewModerateResponse,
    VerificationDecisionRequest,
    VerificationDecisionResponse,
    VerificationQueueItem,
)
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.services.admin.audit import record_admin_audit_log, resolve_admin_role
from app.services.order_events import NotificationSpec, emit_entity_notification

_STANDARD_GLOBAL_UNITS: frozenset[str] = frozenset(
    {"kg", "500g", "250g", "100g", "dozen", "piece", "bundle"}
)

_VERIFICATION_DECISION_MAP: dict[str, tuple[str, str]] = {
    "APPROVE": ("APPROVED", "VERIFIED_ACTIVE"),
    "REJECT": ("REJECTED", "REJECTED"),
    "REQUEST_ADDITIONAL": ("REJECTED", "ADDITIONAL_VERIFICATION_REQUIRED"),
    "HOLD": ("REJECTED", "ON_HOLD"),
}


# ---------------------------------------------------------------------------
# 1. GET /api/v1/admin/sellers/verification-queue
# ---------------------------------------------------------------------------


async def list_verification_queue(
    session: AsyncSession,
    *,
    status_filter: str | None = None,
    limit: int = 30,
    offset: int = 0,
) -> PaginatedResponse[VerificationQueueItem]:
    """List sellers in verification queue (`PENDING_VERIFICATION`, `ADDITIONAL_VERIFICATION_REQUIRED`, `ON_HOLD`)."""
    allowed_statuses = (
        "PENDING_VERIFICATION",
        "ADDITIONAL_VERIFICATION_REQUIRED",
        "ON_HOLD",
    )
    if status_filter is not None:
        if status_filter not in allowed_statuses:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Invalid verification status filter.",
                details={"allowed": list(allowed_statuses)},
            )
        target_statuses = [status_filter]
    else:
        target_statuses = list(allowed_statuses)

    total = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.seller_profiles sp
                    WHERE sp.deleted_at IS NULL
                      AND sp.verification_status = ANY(:statuses)
                    """
                ),
                {"statuses": target_statuses},
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                """
                SELECT
                    sp.id AS seller_id,
                    sp.user_id,
                    sp.shop_name_en,
                    sp.shop_name_ur,
                    sp.owner_full_name,
                    sp.city_id,
                    sp.area_id,
                    sp.verification_status,
                    sp.created_at AS seller_created_at,
                    lr.id AS latest_request_id,
                    lr.verification_tier AS latest_request_tier,
                    lr.status AS latest_request_status,
                    lr.created_at AS latest_request_created_at
                FROM public.seller_profiles sp
                LEFT JOIN LATERAL (
                    SELECT svr.id, svr.verification_tier, svr.status, svr.created_at
                    FROM public.seller_verification_requests svr
                    WHERE svr.seller_id = sp.id
                    ORDER BY svr.created_at DESC, svr.id DESC
                    LIMIT 1
                ) lr ON TRUE
                WHERE sp.deleted_at IS NULL
                  AND sp.verification_status = ANY(:statuses)
                ORDER BY COALESCE(lr.created_at, sp.created_at) ASC, sp.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"statuses": target_statuses, "limit": limit, "offset": offset},
        )
    ).mappings().all()

    items = [
        VerificationQueueItem(
            seller_id=r["seller_id"],
            user_id=r["user_id"],
            shop_name_en=r["shop_name_en"],
            shop_name_ur=r["shop_name_ur"],
            owner_full_name=r["owner_full_name"],
            city_id=r["city_id"],
            area_id=r["area_id"],
            verification_status=r["verification_status"],
            latest_request_id=r["latest_request_id"],
            latest_request_tier=r["latest_request_tier"],
            latest_request_status=r["latest_request_status"],
            latest_request_created_at=r["latest_request_created_at"],
            seller_created_at=r["seller_created_at"],
        )
        for r in rows
    ]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


# ---------------------------------------------------------------------------
# 2. GET /api/v1/admin/sellers/verification-requests/{request_id}
# ---------------------------------------------------------------------------


async def fetch_verification_request_raw(
    session: AsyncSession,
    *,
    request_id: uuid.UUID,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fetch verification request + seller details + document rows (commit before signing URLs)."""
    req_row = (
        await session.execute(
            text(
                """
                SELECT
                    svr.id,
                    svr.seller_id,
                    sp.user_id,
                    sp.shop_name_en,
                    sp.shop_name_ur,
                    sp.owner_full_name,
                    sp.contact_phone,
                    sp.shop_address,
                    sp.verification_status AS seller_verification_status,
                    svr.verification_tier,
                    svr.status,
                    svr.request_reason,
                    svr.admin_notes,
                    svr.reviewed_by,
                    svr.reviewed_at,
                    svr.created_at
                FROM public.seller_verification_requests svr
                JOIN public.seller_profiles sp ON sp.id = svr.seller_id
                WHERE svr.id = :request_id
                """
            ),
            {"request_id": request_id},
        )
    ).mappings().first()

    if req_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Verification request not found.")

    doc_rows = (
        await session.execute(
            text(
                """
                SELECT id, doc_type, storage_path, mime_type, file_size_bytes, created_at
                FROM public.seller_verification_documents
                WHERE verification_request_id = :request_id
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"request_id": request_id},
        )
    ).mappings().all()

    return dict(req_row), [dict(d) for d in doc_rows]


# ---------------------------------------------------------------------------
# 3. POST /api/v1/admin/sellers/verification-requests/{request_id}/decision
# ---------------------------------------------------------------------------


async def decide_verification_request(
    session: AsyncSession,
    *,
    request_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: VerificationDecisionRequest,
    now_utc: datetime | None = None,
) -> VerificationDecisionResponse:
    """Lock `seller_profiles` (Rank 2) then `seller_verification_requests`, apply decision, notify & audit."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    # Unlocked lookup of seller_id to preserve Rank 2 lock order
    pre = (
        await session.execute(
            text(
                """
                SELECT seller_id
                FROM public.seller_verification_requests
                WHERE id = :request_id
                """
            ),
            {"request_id": request_id},
        )
    ).mappings().first()

    if pre is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Verification request not found.")

    seller_id: uuid.UUID = pre["seller_id"]

    # Rank 2 lock: seller_profiles FOR UPDATE
    seller = (
        await session.execute(
            text(
                """
                SELECT id, user_id, shop_name_en, verification_status, deleted_at, anonymized_at
                FROM public.seller_profiles
                WHERE id = :seller_id
                FOR UPDATE
                """
            ),
            {"seller_id": seller_id},
        )
    ).mappings().first()

    if seller is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller profile not found.")
    if (
        seller["anonymized_at"] is not None
        or seller["deleted_at"] is not None
        or seller["verification_status"] == "SUSPENDED"
    ):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Cannot decide verification for an anonymized, deleted, or suspended seller.",
            details={"seller_verification_status": seller["verification_status"]},
        )

    req = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, status, verification_tier
                FROM public.seller_verification_requests
                WHERE id = :request_id
                FOR UPDATE
                """
            ),
            {"request_id": request_id},
        )
    ).mappings().first()

    if req is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Verification request not found.")
    if req["status"] != "PENDING":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Verification request is not in PENDING status.",
            details={"current_status": req["status"]},
        )

    new_req_status, new_seller_status = _VERIFICATION_DECISION_MAP[payload.decision]
    old_seller_status = seller["verification_status"]

    await session.execute(
        text(
            """
            UPDATE public.seller_verification_requests
            SET status = :new_status,
                admin_notes = :admin_notes,
                reviewed_by = :reviewed_by,
                reviewed_at = :reviewed_at
            WHERE id = :request_id
            """
        ),
        {
            "new_status": new_req_status,
            "admin_notes": payload.reason,
            "reviewed_by": admin_user.id,
            "reviewed_at": ts,
            "request_id": request_id,
        },
    )

    await session.execute(
        text(
            """
            UPDATE public.seller_profiles
            SET verification_status = :new_seller_status,
                updated_at = :updated_at
            WHERE id = :seller_id
            """
        ),
        {
            "new_seller_status": new_seller_status,
            "updated_at": ts,
            "seller_id": seller_id,
        },
    )

    # Notify seller
    if payload.decision == "APPROVE":
        title_en = "Shop Verification Approved"
        title_ur = "دکان کی تصدیق منظور ہوگئی"
        body_en = f"Your shop {seller['shop_name_en']} is now verified and active."
        body_ur = f"آپ کی دکان {seller['shop_name_en']} کی تصدیق مکمل ہو گئی ہے اور اب فعال ہے۔"
    else:
        title_en = "Shop Verification Update"
        title_ur = "دکان کی تصدیق کی تازہ کاری"
        body_en = f"Verification decision: {new_seller_status}. {payload.reason or ''}".strip()
        body_ur = f"تصدیق کا فیصلہ: {new_seller_status}۔ {payload.reason or ''}".strip()

    await emit_entity_notification(
        session,
        entity_type="seller_verification_request",
        entity_id=request_id,
        spec=NotificationSpec(
            user_id=seller["user_id"],
            target_role="seller",
            event_type=f"SELLER_VERIFICATION_{payload.decision}",
            event_seq=1,
            title_en=title_en,
            title_ur=title_ur,
            body_en=body_en,
            body_ur=body_ur,
            deep_link_route="/seller/verification",
            extra_payload={
                "verification_request_id": str(request_id),
                "seller_verification_status": new_seller_status,
            },
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type=f"SELLER_VERIFICATION_{payload.decision}",
        target_entity_type="seller_verification_requests",
        target_entity_id=request_id,
        before_json={
            "request_status": req["status"],
            "seller_verification_status": old_seller_status,
        },
        after_json={
            "request_status": new_req_status,
            "seller_verification_status": new_seller_status,
        },
        reason=payload.reason,
        now_utc=ts,
    )

    return VerificationDecisionResponse(
        request_id=request_id,
        seller_id=seller_id,
        request_status=new_req_status,
        seller_verification_status=new_seller_status,
        reviewed_by=admin_user.id,
        reviewed_at=ts,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 13. POST /api/v1/admin/listings/{listing_id}/moderate
# ---------------------------------------------------------------------------


async def moderate_listing(
    session: AsyncSession,
    *,
    listing_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: ListingModerateRequest,
    now_utc: datetime | None = None,
) -> ListingModerateResponse:
    """Lock `seller_listings` (Rank 5), update moderation_status, notify seller, and audit."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    listing = (
        await session.execute(
            text(
                """
                SELECT sl.id, sl.seller_id, sl.title_en, sl.moderation_status, sl.deleted_at,
                       sp.user_id AS seller_user_id
                FROM public.seller_listings sl
                JOIN public.seller_profiles sp ON sp.id = sl.seller_id
                WHERE sl.id = :listing_id
                FOR UPDATE OF sl
                """
            ),
            {"listing_id": listing_id},
        )
    ).mappings().first()

    if listing is None or listing["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Listing not found.")

    old_status = listing["moderation_status"]

    await session.execute(
        text(
            """
            UPDATE public.seller_listings
            SET moderation_status = :moderation_status,
                moderation_reason = :moderation_reason,
                moderated_by = :moderated_by,
                moderated_at = :moderated_at,
                updated_at = :updated_at
            WHERE id = :listing_id
            """
        ),
        {
            "moderation_status": payload.moderation_status,
            "moderation_reason": payload.reason,
            "moderated_by": admin_user.id,
            "moderated_at": ts,
            "updated_at": ts,
            "listing_id": listing_id,
        },
    )

    next_seq = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*) + 1
                    FROM public.admin_audit_logs
                    WHERE target_entity_type = 'seller_listings'
                      AND target_entity_id = :eid
                    """
                ),
                {"eid": listing_id},
            )
        ).scalar_one()
    )

    await emit_entity_notification(
        session,
        entity_type="seller_listing",
        entity_id=listing_id,
        spec=NotificationSpec(
            user_id=listing["seller_user_id"],
            target_role="seller",
            event_type=f"LISTING_MODERATED_{payload.moderation_status}",
            event_seq=next_seq,
            title_en="Listing Moderation Update",
            title_ur="فہرست کی جانچ کی تازہ کاری",
            body_en=f"Listing '{listing['title_en']}' status updated to {payload.moderation_status}. {payload.reason}",
            body_ur=f"آپ کی فہرست '{listing['title_en']}' کی حیثیت {payload.moderation_status} کر دی گئی ہے۔",
            deep_link_route=f"/seller/listings/{listing_id}",
            extra_payload={"moderation_status": payload.moderation_status},
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="LISTING_MODERATED",
        target_entity_type="seller_listings",
        target_entity_id=listing_id,
        before_json={"moderation_status": old_status},
        after_json={"moderation_status": payload.moderation_status},
        reason=payload.reason,
        now_utc=ts,
    )

    return ListingModerateResponse(
        listing_id=listing_id,
        seller_id=listing["seller_id"],
        moderation_status=payload.moderation_status,
        moderation_reason=payload.reason,
        moderated_by=admin_user.id,
        moderated_at=ts,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 14. POST /api/v1/admin/reviews/{review_id}/moderate
# ---------------------------------------------------------------------------


async def moderate_review(
    session: AsyncSession,
    *,
    review_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: ReviewModerateRequest,
    now_utc: datetime | None = None,
) -> ReviewModerateResponse:
    """Lock `seller_profiles FOR UPDATE` FIRST (Rank 2) -> `reviews FOR UPDATE`, recalculate ratings atomically."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    # Unlocked lookup of seller_id to enforce Rank 2 lock first
    pre = (
        await session.execute(
            text("SELECT seller_id FROM public.reviews WHERE id = :review_id"),
            {"review_id": review_id},
        )
    ).mappings().first()

    if pre is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Review not found.")

    seller_id: uuid.UUID = pre["seller_id"]

    # Rank 2 lock: seller_profiles FOR UPDATE
    seller = (
        await session.execute(
            text(
                """
                SELECT id, user_id, rating_count, rating_sum
                FROM public.seller_profiles
                WHERE id = :seller_id
                FOR UPDATE
                """
            ),
            {"seller_id": seller_id},
        )
    ).mappings().first()

    if seller is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller profile not found.")

    review = (
        await session.execute(
            text(
                """
                SELECT id, order_id, customer_id, seller_id, rating, moderation_status
                FROM public.reviews
                WHERE id = :review_id
                FOR UPDATE
                """
            ),
            {"review_id": review_id},
        )
    ).mappings().first()

    if review is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Review not found.")

    old_status = review["moderation_status"]

    await session.execute(
        text(
            """
            UPDATE public.reviews
            SET moderation_status = :moderation_status,
                moderated_by = :moderated_by,
                moderation_reason = :moderation_reason,
                moderated_at = :moderated_at
            WHERE id = :review_id
            """
        ),
        {
            "moderation_status": payload.moderation_status,
            "moderated_by": admin_user.id,
            "moderation_reason": payload.reason,
            "moderated_at": ts,
            "review_id": review_id,
        },
    )

    agg = (
        await session.execute(
            text(
                """
                SELECT COUNT(*)::int AS rating_count,
                       COALESCE(SUM(rating), 0)::int AS rating_sum
                FROM public.reviews
                WHERE seller_id = :seller_id
                  AND moderation_status = 'PUBLISHED'
                """
            ),
            {"seller_id": seller_id},
        )
    ).mappings().one()

    new_count = int(agg["rating_count"])
    new_sum = int(agg["rating_sum"])

    await session.execute(
        text(
            """
            UPDATE public.seller_profiles
            SET rating_count = :rating_count,
                rating_sum = :rating_sum,
                updated_at = :updated_at
            WHERE id = :seller_id
            """
        ),
        {
            "rating_count": new_count,
            "rating_sum": new_sum,
            "updated_at": ts,
            "seller_id": seller_id,
        },
    )

    next_seq = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*) + 1
                    FROM public.admin_audit_logs
                    WHERE target_entity_type = 'reviews'
                      AND target_entity_id = :eid
                    """
                ),
                {"eid": review_id},
            )
        ).scalar_one()
    )

    await emit_entity_notification(
        session,
        entity_type="review",
        entity_id=review_id,
        order_id=review["order_id"],
        spec=NotificationSpec(
            user_id=review["customer_id"],
            target_role="customer",
            event_type=f"REVIEW_MODERATED_{payload.moderation_status}",
            event_seq=next_seq,
            title_en="Review Moderation Update",
            title_ur="جائزے کی جانچ کی تازہ کاری",
            body_en=f"Your review moderation status was updated to {payload.moderation_status}.",
            body_ur=f"آپ کے جائزے کی حیثیت {payload.moderation_status} کر دی گئی ہے۔",
            deep_link_route=f"/orders/{review['order_id']}",
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="REVIEW_MODERATED",
        target_entity_type="reviews",
        target_entity_id=review_id,
        before_json={
            "moderation_status": old_status,
            "seller_rating_count": int(seller["rating_count"]),
            "seller_rating_sum": int(seller["rating_sum"]),
        },
        after_json={
            "moderation_status": payload.moderation_status,
            "seller_rating_count": new_count,
            "seller_rating_sum": new_sum,
        },
        reason=payload.reason,
        now_utc=ts,
    )

    return ReviewModerateResponse(
        review_id=review_id,
        seller_id=seller_id,
        moderation_status=payload.moderation_status,
        moderation_reason=payload.reason,
        seller_rating_count=new_count,
        seller_rating_sum=new_sum,
        moderated_by=admin_user.id,
        moderated_at=ts,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 15. Global Product Suggestions
# ---------------------------------------------------------------------------


async def list_global_product_suggestions(
    session: AsyncSession,
    *,
    status_filter: str | None = "PENDING",
    limit: int = 30,
    offset: int = 0,
) -> PaginatedResponse[GlobalProductSuggestionItem]:
    """List seller-submitted global product suggestions (`status=PENDING` default)."""
    allowed = ("PENDING", "APPROVED", "REJECTED")
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    where_clause = ""
    if status_filter is not None:
        if status_filter not in allowed:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Invalid suggestion status filter.",
                details={"allowed": list(allowed)},
            )
        where_clause = "WHERE status = :status_filter"
        params["status_filter"] = status_filter

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.global_product_suggestions {where_clause}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT
                    id, seller_id, source_listing_id, suggested_marketplace_category_id,
                    suggested_name_en, suggested_name_ur, suggested_unit_type,
                    notes, reference_image_path, status, approved_global_product_id,
                    reviewed_by, review_notes, reviewed_at, created_at
                FROM public.global_product_suggestions
                {where_clause}
                ORDER BY created_at ASC, id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items = [GlobalProductSuggestionItem(**dict(r)) for r in rows]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


async def decide_global_product_suggestion(
    session: AsyncSession,
    *,
    suggestion_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: GlobalProductSuggestionDecisionRequest,
    now_utc: datetime | None = None,
) -> GlobalProductSuggestionDecisionResponse:
    """Approve (creating `global_products` + v1 `global_product_versions`) or Reject a suggestion."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    row = (
        await session.execute(
            text(
                """
                SELECT gps.*, sp.user_id AS seller_user_id
                FROM public.global_product_suggestions gps
                JOIN public.seller_profiles sp ON sp.id = gps.seller_id
                WHERE gps.id = :suggestion_id
                FOR UPDATE OF gps
                """
            ),
            {"suggestion_id": suggestion_id},
        )
    ).mappings().first()

    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Global product suggestion not found.")
    if row["status"] != "PENDING":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Global product suggestion has already been reviewed.",
            details={"current_status": row["status"]},
        )

    approved_gp_id: uuid.UUID | None = None
    new_status = "APPROVED" if payload.decision == "APPROVE" else "REJECTED"

    if payload.decision == "APPROVE":
        unit_type = payload.default_unit_type or row["suggested_unit_type"]
        if unit_type not in _STANDARD_GLOBAL_UNITS:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Cannot approve a suggestion with 'custom' unit type without providing a standard default_unit_type override.",
                details={"suggested_unit_type": row["suggested_unit_type"]},
            )

        category_id = payload.marketplace_category_id or row["suggested_marketplace_category_id"]
        cat_exists = (
            await session.execute(
                text("SELECT 1 FROM public.marketplace_categories WHERE id = :cid"),
                {"cid": category_id},
            )
        ).scalar_one_or_none()
        if cat_exists is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Marketplace category not found.")

        name_en = payload.canonical_name_en or row["suggested_name_en"]
        name_ur = payload.canonical_name_ur or row["suggested_name_ur"]
        aliases = payload.roman_urdu_aliases or ""
        ref_image = (
            payload.reference_image_path
            if payload.reference_image_path is not None
            else row["reference_image_path"]
        )

        approved_gp_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.global_products (
                        marketplace_category_id,
                        canonical_name_en,
                        canonical_name_ur,
                        roman_urdu_aliases,
                        default_unit_type,
                        reference_image_path,
                        current_version,
                        is_active,
                        created_by,
                        created_at,
                        updated_at
                    )
                    VALUES (
                        :category_id,
                        :name_en,
                        :name_ur,
                        :aliases,
                        :unit_type,
                        :ref_image,
                        1,
                        TRUE,
                        :created_by,
                        :ts,
                        :ts
                    )
                    RETURNING id
                    """
                ),
                {
                    "category_id": category_id,
                    "name_en": name_en,
                    "name_ur": name_ur,
                    "aliases": aliases,
                    "unit_type": unit_type,
                    "ref_image": ref_image,
                    "created_by": admin_user.id,
                    "ts": ts,
                },
            )
        ).scalar_one()

        await session.execute(
            text(
                """
                INSERT INTO public.global_product_versions (
                    global_product_id,
                    version_number,
                    canonical_name_en,
                    canonical_name_ur,
                    roman_urdu_aliases,
                    default_unit_type,
                    reference_image_path,
                    change_summary,
                    published_by,
                    created_at
                )
                VALUES (
                    :gp_id,
                    1,
                    :name_en,
                    :name_ur,
                    :aliases,
                    :unit_type,
                    :ref_image,
                    :change_summary,
                    :published_by,
                    :ts
                )
                """
            ),
            {
                "gp_id": approved_gp_id,
                "name_en": name_en,
                "name_ur": name_ur,
                "aliases": aliases,
                "unit_type": unit_type,
                "ref_image": ref_image,
                "change_summary": f"Approved from seller suggestion {suggestion_id}",
                "published_by": admin_user.id,
                "ts": ts,
            },
        )

    await session.execute(
        text(
            """
            UPDATE public.global_product_suggestions
            SET status = :new_status,
                approved_global_product_id = :approved_gp_id,
                reviewed_by = :reviewed_by,
                review_notes = :review_notes,
                reviewed_at = :reviewed_at
            WHERE id = :suggestion_id
            """
        ),
        {
            "new_status": new_status,
            "approved_gp_id": approved_gp_id,
            "reviewed_by": admin_user.id,
            "review_notes": payload.review_notes,
            "reviewed_at": ts,
            "suggestion_id": suggestion_id,
        },
    )

    await emit_entity_notification(
        session,
        entity_type="global_product_suggestion",
        entity_id=suggestion_id,
        spec=NotificationSpec(
            user_id=row["seller_user_id"],
            target_role="seller",
            event_type=f"GLOBAL_SUGGESTION_{new_status}",
            event_seq=1,
            title_en="Product Suggestion Reviewed",
            title_ur="پروڈکٹ تجویز کا جائزہ مکمل",
            body_en=f"Your product suggestion '{row['suggested_name_en']}' was {new_status.lower()}.",
            body_ur=f"آپ کی پروڈکٹ تجویز '{row['suggested_name_ur']}' کا فیصلہ: {new_status}۔",
            deep_link_route="/seller/listings",
            extra_payload={
                "suggestion_id": str(suggestion_id),
                "approved_global_product_id": str(approved_gp_id) if approved_gp_id else None,
            },
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type=f"GLOBAL_PRODUCT_SUGGESTION_{new_status}",
        target_entity_type="global_product_suggestions",
        target_entity_id=suggestion_id,
        before_json={"status": "PENDING"},
        after_json={
            "status": new_status,
            "approved_global_product_id": approved_gp_id,
        },
        reason=payload.review_notes,
        now_utc=ts,
    )

    return GlobalProductSuggestionDecisionResponse(
        suggestion_id=suggestion_id,
        status=new_status,
        approved_global_product_id=approved_gp_id,
        reviewed_by=admin_user.id,
        reviewed_at=ts,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 16. POST & PATCH /api/v1/admin/global-products
# ---------------------------------------------------------------------------


async def create_global_product(
    session: AsyncSession,
    *,
    admin_user: CurrentUser,
    payload: GlobalProductCreateRequest,
    now_utc: datetime | None = None,
) -> GlobalProductResponse:
    """Create a `global_products` entry + v1 `global_product_versions` snapshot + audit log."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    cat_exists = (
        await session.execute(
            text("SELECT 1 FROM public.marketplace_categories WHERE id = :cid"),
            {"cid": payload.marketplace_category_id},
        )
    ).scalar_one_or_none()
    if cat_exists is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Marketplace category not found.")

    gp = (
        await session.execute(
            text(
                """
                INSERT INTO public.global_products (
                    marketplace_category_id,
                    canonical_name_en,
                    canonical_name_ur,
                    roman_urdu_aliases,
                    default_unit_type,
                    reference_image_path,
                    current_version,
                    is_active,
                    created_by,
                    created_at,
                    updated_at
                )
                VALUES (
                    :category_id,
                    :name_en,
                    :name_ur,
                    :aliases,
                    :unit_type,
                    :ref_image,
                    1,
                    :is_active,
                    :created_by,
                    :ts,
                    :ts
                )
                RETURNING *
                """
            ),
            {
                "category_id": payload.marketplace_category_id,
                "name_en": payload.canonical_name_en,
                "name_ur": payload.canonical_name_ur,
                "aliases": payload.roman_urdu_aliases,
                "unit_type": payload.default_unit_type,
                "ref_image": payload.reference_image_path,
                "is_active": payload.is_active,
                "created_by": admin_user.id,
                "ts": ts,
            },
        )
    ).mappings().one()

    await session.execute(
        text(
            """
            INSERT INTO public.global_product_versions (
                global_product_id,
                version_number,
                canonical_name_en,
                canonical_name_ur,
                roman_urdu_aliases,
                default_unit_type,
                reference_image_path,
                change_summary,
                published_by,
                created_at
            )
            VALUES (
                :gp_id,
                1,
                :name_en,
                :name_ur,
                :aliases,
                :unit_type,
                :ref_image,
                :change_summary,
                :published_by,
                :ts
            )
            """
        ),
        {
            "gp_id": gp["id"],
            "name_en": gp["canonical_name_en"],
            "name_ur": gp["canonical_name_ur"],
            "aliases": gp["roman_urdu_aliases"],
            "unit_type": gp["default_unit_type"],
            "ref_image": gp["reference_image_path"],
            "change_summary": payload.change_summary or "Initial version",
            "published_by": admin_user.id,
            "ts": ts,
        },
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="GLOBAL_PRODUCT_CREATED",
        target_entity_type="global_products",
        target_entity_id=gp["id"],
        before_json=None,
        after_json={
            "canonical_name_en": gp["canonical_name_en"],
            "default_unit_type": gp["default_unit_type"],
            "current_version": 1,
        },
        reason=payload.change_summary,
        now_utc=ts,
    )

    return GlobalProductResponse(**dict(gp), audit_log_id=audit_log_id)


async def update_global_product(
    session: AsyncSession,
    *,
    global_product_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: GlobalProductUpdateRequest,
    now_utc: datetime | None = None,
) -> GlobalProductResponse:
    """Update a `global_products` entry (`current_version += 1`) + append immutable version snapshot.

    Never alters any `seller_listings` row.
    """
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    existing = (
        await session.execute(
            text("SELECT * FROM public.global_products WHERE id = :id FOR UPDATE"),
            {"id": global_product_id},
        )
    ).mappings().first()

    if existing is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Global product not found.")

    if payload.marketplace_category_id is not None:
        cat_exists = (
            await session.execute(
                text("SELECT 1 FROM public.marketplace_categories WHERE id = :cid"),
                {"cid": payload.marketplace_category_id},
            )
        ).scalar_one_or_none()
        if cat_exists is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Marketplace category not found.")

    new_category_id = payload.marketplace_category_id or existing["marketplace_category_id"]
    new_name_en = payload.canonical_name_en if payload.canonical_name_en is not None else existing["canonical_name_en"]
    new_name_ur = payload.canonical_name_ur if payload.canonical_name_ur is not None else existing["canonical_name_ur"]
    new_aliases = payload.roman_urdu_aliases if payload.roman_urdu_aliases is not None else existing["roman_urdu_aliases"]
    new_unit_type = payload.default_unit_type if payload.default_unit_type is not None else existing["default_unit_type"]
    new_ref_image = (
        payload.reference_image_path
        if "reference_image_path" in payload.model_fields_set
        else existing["reference_image_path"]
    )
    new_is_active = payload.is_active if payload.is_active is not None else existing["is_active"]
    next_version = int(existing["current_version"]) + 1

    updated = (
        await session.execute(
            text(
                """
                UPDATE public.global_products
                SET marketplace_category_id = :category_id,
                    canonical_name_en = :name_en,
                    canonical_name_ur = :name_ur,
                    roman_urdu_aliases = :aliases,
                    default_unit_type = :unit_type,
                    reference_image_path = :ref_image,
                    current_version = :current_version,
                    is_active = :is_active,
                    updated_at = :ts
                WHERE id = :id
                RETURNING *
                """
            ),
            {
                "id": global_product_id,
                "category_id": new_category_id,
                "name_en": new_name_en,
                "name_ur": new_name_ur,
                "aliases": new_aliases,
                "unit_type": new_unit_type,
                "ref_image": new_ref_image,
                "current_version": next_version,
                "is_active": new_is_active,
                "ts": ts,
            },
        )
    ).mappings().one()

    await session.execute(
        text(
            """
            INSERT INTO public.global_product_versions (
                global_product_id,
                version_number,
                canonical_name_en,
                canonical_name_ur,
                roman_urdu_aliases,
                default_unit_type,
                reference_image_path,
                change_summary,
                published_by,
                created_at
            )
            VALUES (
                :gp_id,
                :version_number,
                :name_en,
                :name_ur,
                :aliases,
                :unit_type,
                :ref_image,
                :change_summary,
                :published_by,
                :ts
            )
            """
        ),
        {
            "gp_id": global_product_id,
            "version_number": next_version,
            "name_en": new_name_en,
            "name_ur": new_name_ur,
            "aliases": new_aliases,
            "unit_type": new_unit_type,
            "ref_image": new_ref_image,
            "change_summary": payload.change_summary,
            "published_by": admin_user.id,
            "ts": ts,
        },
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="GLOBAL_PRODUCT_UPDATED",
        target_entity_type="global_products",
        target_entity_id=global_product_id,
        before_json={
            "canonical_name_en": existing["canonical_name_en"],
            "default_unit_type": existing["default_unit_type"],
            "current_version": int(existing["current_version"]),
            "is_active": bool(existing["is_active"]),
        },
        after_json={
            "canonical_name_en": new_name_en,
            "default_unit_type": new_unit_type,
            "current_version": next_version,
            "is_active": bool(new_is_active),
        },
        reason=payload.change_summary,
        now_utc=ts,
    )

    return GlobalProductResponse(**dict(updated), audit_log_id=audit_log_id)
