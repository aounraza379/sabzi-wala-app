"""Seller order list and order detail endpoints (`06` §7)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, require_seller
from app.core.db import get_db
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, limiter
from app.schemas.orders import (
    SellerOrderDetailResponse,
    SellerOrderListResponse,
    SellerOrderTab,
)
from app.services.orders.views import get_seller_order_detail, list_seller_orders

router = APIRouter(prefix="/seller/orders", tags=["seller-orders"])


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


@router.get("", response_model=SellerOrderListResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_seller_orders(
    request: Request,
    response: Response,
    tab: SellerOrderTab | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderListResponse:
    """List paginated seller orders across the 5-tab 16-state partition (`06` §7)."""
    assert current_user.seller_id is not None
    return await list_seller_orders(
        session,
        seller_id=current_user.seller_id,
        tab=tab,
        limit=limit,
        offset=offset,
        now_utc=now_utc,
    )


@router.get("/{order_id}", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_seller_order(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Return seller order detail with snapshots, stock movements, history, and phone masking (`06` §7)."""
    assert current_user.seller_id is not None
    return await get_seller_order_detail(
        session,
        order_id=order_id,
        seller_id=current_user.seller_id,
        now_utc=now_utc,
    )
