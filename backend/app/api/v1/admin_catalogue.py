"""Thin FastAPI routes for Admin Listing/Review Moderation and Global Catalogue (`06` §10)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, require_admin
from app.core.db import get_db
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
)
from app.schemas.common import PaginatedResponse
from app.services.admin.verification_catalogue import (
    create_global_product,
    decide_global_product_suggestion,
    list_global_product_suggestions,
    moderate_listing,
    moderate_review,
    update_global_product,
)

router = APIRouter(prefix="/admin", tags=["admin-catalogue"])


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# 13. POST /api/v1/admin/listings/{listing_id}/moderate
# ---------------------------------------------------------------------------


@router.post(
    "/listings/{listing_id}/moderate",
    response_model=ListingModerateResponse,
)
async def post_listing_moderate(
    listing_id: uuid.UUID,
    payload: ListingModerateRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> ListingModerateResponse:
    """Moderate a seller listing (`ACTIVE | HIDDEN_BY_ADMIN | DELISTED_BY_ADMIN`) (`06` §10)."""
    return await moderate_listing(
        session,
        listing_id=listing_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 14. POST /api/v1/admin/reviews/{review_id}/moderate
# ---------------------------------------------------------------------------


@router.post(
    "/reviews/{review_id}/moderate",
    response_model=ReviewModerateResponse,
)
async def post_review_moderate(
    review_id: uuid.UUID,
    payload: ReviewModerateRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> ReviewModerateResponse:
    """Moderate a review and atomically recalculate `seller_profiles` rating counters (`06` §10)."""
    return await moderate_review(
        session,
        review_id=review_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 15. Global Product Suggestions
# ---------------------------------------------------------------------------


@router.get(
    "/global-product-suggestions",
    response_model=PaginatedResponse[GlobalProductSuggestionItem],
)
async def get_global_product_suggestions(
    status_filter: str | None = Query(default="PENDING", alias="status"),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[GlobalProductSuggestionItem]:
    """List seller-submitted global product suggestions (`06` §10)."""
    return await list_global_product_suggestions(
        session,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/global-product-suggestions/{suggestion_id}/decision",
    response_model=GlobalProductSuggestionDecisionResponse,
)
async def post_global_product_suggestion_decision(
    suggestion_id: uuid.UUID,
    payload: GlobalProductSuggestionDecisionRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> GlobalProductSuggestionDecisionResponse:
    """Approve or reject a seller global product suggestion (`06` §10)."""
    return await decide_global_product_suggestion(
        session,
        suggestion_id=suggestion_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 16. Global Products Create & Single Update
# ---------------------------------------------------------------------------


@router.post(
    "/global-products",
    response_model=GlobalProductResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_global_product(
    payload: GlobalProductCreateRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> GlobalProductResponse:
    """Create a canonical global product + v1 `global_product_versions` snapshot (`06` §10)."""
    return await create_global_product(
        session,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


@router.patch(
    "/global-products/{global_product_id}",
    response_model=GlobalProductResponse,
)
async def patch_global_product(
    global_product_id: uuid.UUID,
    payload: GlobalProductUpdateRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> GlobalProductResponse:
    """Update a global product (`current_version += 1`) + append version snapshot without altering seller listings."""
    return await update_global_product(
        session,
        global_product_id=global_product_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )
