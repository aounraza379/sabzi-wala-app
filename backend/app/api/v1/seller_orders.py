"""Seller order list and order detail endpoints (`06` §7)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    DownloadUrlSigner,
    get_download_url_signer,
    require_seller,
)
from app.core.db import get_db
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, limiter
from app.schemas.orders import (
    OrderAcceptRequest,
    OrderDispatchRequest,
    OrderEmergencyCancelRequest,
    OrderFailedHandoverRequest,
    OrderHandoverRequest,
    OrderPrepCancelRespondRequest,
    OrderRejectRequest,
    OrderUnavailableItemsRequest,
    SellerOrderDetailResponse,
    SellerOrderListResponse,
    SellerOrderTab,
)
from app.services.orders.lifecycle import (
    accept_order,
    dispatch_order,
    emergency_cancel_order,
    fail_handover_order,
    handover_order,
    mark_ready_for_pickup,
    reject_order,
    respond_prep_cancel_order,
    start_preparing_order,
)
from app.services.orders.unavailable import flag_unavailable_items
from app.services.orders.views import get_seller_order_detail, list_seller_orders
from app.services.storage import DISPUTE_EVIDENCE_BUCKET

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
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
) -> SellerOrderDetailResponse:
    """Return seller order detail with snapshots, stock movements, history, and phone masking (`06` §7)."""
    assert current_user.seller_id is not None
    detail = await get_seller_order_detail(
        session,
        order_id=order_id,
        seller_id=current_user.seller_id,
        now_utc=now_utc,
    )
    if detail.failed_handover_image_path is not None:
        await session.commit()
        signed_url = await download_url_signer(
            DISPUTE_EVIDENCE_BUCKET,
            detail.failed_handover_image_path,
        )
        detail = detail.model_copy(
            update={"failed_handover_image_signed_url": signed_url}
        )
    return detail


@router.post("/{order_id}/accept", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_accept(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderAcceptRequest | None = Body(default=None),
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Accept a PLACED order, atomically reserving NUMERICAL stock (`06` §8.1)."""
    return await accept_order(
        session,
        order_id=order_id,
        current_user=current_user,
        eta_minutes=payload.eta_minutes if payload is not None else None,
        now_utc=now_utc,
    )


@router.post("/{order_id}/reject", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_reject(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderRejectRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Reject a PLACED order with a required reason (`06` §8.1)."""
    return await reject_order(
        session,
        order_id=order_id,
        current_user=current_user,
        reason=payload.reason,
        now_utc=now_utc,
    )


@router.post("/{order_id}/start-preparing", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_start_preparing(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Move an ACCEPTED order to PREPARING (`06` §8.1)."""
    return await start_preparing_order(
        session,
        order_id=order_id,
        current_user=current_user,
        now_utc=now_utc,
    )


@router.post("/{order_id}/ready-for-pickup", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_ready_for_pickup(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Mark a PICKUP order in PREPARING as READY_FOR_PICKUP (`06` §8.1)."""
    return await mark_ready_for_pickup(
        session,
        order_id=order_id,
        current_user=current_user,
        now_utc=now_utc,
    )


@router.post("/{order_id}/dispatch", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_dispatch(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderDispatchRequest | None = Body(default=None),
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Dispatch a DELIVERY order in PREPARING to OUT_FOR_DELIVERY (`06` §8.1)."""
    return await dispatch_order(
        session,
        order_id=order_id,
        current_user=current_user,
        revised_eta_minutes=payload.revised_eta_minutes if payload is not None else None,
        now_utc=now_utc,
    )


@router.post("/{order_id}/handover", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_handover(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderHandoverRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Record order handover and COD outcome (`06` §8.1)."""
    return await handover_order(
        session,
        order_id=order_id,
        current_user=current_user,
        cash_received=payload.cash_received,
        collected_cash_pkr=payload.collected_cash_pkr,
        discrepancy_note=payload.discrepancy_note,
        now_utc=now_utc,
    )


@router.post("/{order_id}/failed-handover", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_failed_handover(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderFailedHandoverRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
) -> SellerOrderDetailResponse:
    """Log a failed handover attempt with optional 1-to-1 stock restoration (`06` §8.1)."""
    detail = await fail_handover_order(
        session,
        order_id=order_id,
        current_user=current_user,
        reason=payload.reason,
        note=payload.note,
        evidence_image_path=payload.evidence_image_path,
        restore_stock=payload.restore_stock,
        now_utc=now_utc,
    )
    if detail.failed_handover_image_path is not None:
        # Commit BEFORE external Storage signing so zero DB locks/transactions are held during HTTP I/O
        await session.commit()
        signed_url = await download_url_signer(
            DISPUTE_EVIDENCE_BUCKET,
            detail.failed_handover_image_path,
        )
        detail = detail.model_copy(
            update={"failed_handover_image_signed_url": signed_url}
        )
    return detail


@router.post("/{order_id}/prep-cancel/respond", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_prep_cancel_respond(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderPrepCancelRespondRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Accept or reject a customer's prep-stage cancellation request (`06` §8.3)."""
    return await respond_prep_cancel_order(
        session,
        order_id=order_id,
        current_user=current_user,
        decision=payload.decision,
        note=payload.note,
        now_utc=now_utc,
    )


@router.post("/{order_id}/emergency-cancel", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_emergency_cancel(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderEmergencyCancelRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Seller emergency cancellation from ACCEPTED or PREPARING with 1-to-1 stock restore (`06` §8.3)."""
    return await emergency_cancel_order(
        session,
        order_id=order_id,
        current_user=current_user,
        reason_code=payload.reason_code,
        note=payload.note,
        now_utc=now_utc,
    )


@router.post("/{order_id}/unavailable-items", response_model=SellerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_seller_order_unavailable_items(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderUnavailableItemsRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> SellerOrderDetailResponse:
    """Flag unavailable items on a PLACED, ACCEPTED, or PREPARING order (`06` §8.2, OP-05)."""
    return await flag_unavailable_items(
        session,
        order_id=order_id,
        current_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )
