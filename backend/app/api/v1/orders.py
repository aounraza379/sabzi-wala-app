"""Customer order placement and order view endpoints (`06` §7, §7.1)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    DownloadUrlSigner,
    get_download_url_signer,
    require_roles,
)
from app.core.db import get_db
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, RATE_LIMIT_ORDER_CREATE, limiter
from app.schemas.orders import (
    CustomerOrderDetailResponse,
    CustomerOrderListResponse,
    CustomerStatusGroup,
    OrderCancelRequest,
    OrderCreateRequest,
    OrderUnavailableProposalRespondRequest,
)
from app.services.orders.lifecycle import cancel_order_customer, confirm_order_received
from app.services.orders.placement import place_order
from app.services.orders.unavailable import respond_unavailable_proposal
from app.services.orders.views import get_customer_order_detail, list_customer_orders
from app.services.storage import DISPUTE_EVIDENCE_BUCKET

router = APIRouter(prefix="/orders", tags=["orders"])


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


@router.post("", response_model=CustomerOrderDetailResponse, status_code=201)
@limiter.limit(RATE_LIMIT_ORDER_CREATE)
async def create_order(
    request: Request,
    response: Response,
    payload: OrderCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CustomerOrderDetailResponse:
    """Place a new COD order atomically with Idempotency-Key replay & lock-first guarantees (`06` §7.1)."""
    result = await place_order(
        session,
        customer_id=current_user.id,
        idempotency_key_raw=idempotency_key,
        payload=payload,
        now_utc=now_utc,
    )
    if result.is_replay:
        response.status_code = 200
        response.headers["X-Idempotency-Replay"] = "true"
    return result.order


@router.get("", response_model=CustomerOrderListResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_customer_orders(
    request: Request,
    response: Response,
    status_group: CustomerStatusGroup | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CustomerOrderListResponse:
    """List paginated customer orders filtered by `status_group=active|history` (`06` §7)."""
    return await list_customer_orders(
        session,
        customer_id=current_user.id,
        status_group=status_group,
        limit=limit,
        offset=offset,
        now_utc=now_utc,
    )


@router.get("/{order_id}", response_model=CustomerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_customer_order(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
) -> CustomerOrderDetailResponse:
    """Return customer order detail with snapshots, history, active proposals, and phone masking (`06` §7)."""
    detail = await get_customer_order_detail(
        session,
        order_id=order_id,
        customer_id=current_user.id,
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


@router.post("/{order_id}/cancel", response_model=CustomerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_customer_order_cancel(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderCancelRequest | None = Body(default=None),
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CustomerOrderDetailResponse:
    """Customer cancellation (Branch A free cancel or Branch B prep-cancel request) (`06` §8.3)."""
    return await cancel_order_customer(
        session,
        order_id=order_id,
        customer_id=current_user.id,
        note=payload.note if payload is not None else None,
        now_utc=now_utc,
    )


@router.post("/{order_id}/confirm-received", response_model=CustomerOrderDetailResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_customer_order_confirm_received(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CustomerOrderDetailResponse:
    """Customer confirms order receipt, preserving the 2-hour issue window (`06` §8.3)."""
    return await confirm_order_received(
        session,
        order_id=order_id,
        customer_id=current_user.id,
        now_utc=now_utc,
    )


@router.post(
    "/{order_id}/unavailable-proposal/respond",
    response_model=CustomerOrderDetailResponse,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_customer_order_unavailable_proposal_respond(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderUnavailableProposalRespondRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CustomerOrderDetailResponse:
    """Customer approves or rejects an active OP-05 unavailable-item proposal (`06` §8.2)."""
    return await respond_unavailable_proposal(
        session,
        order_id=order_id,
        customer_id=current_user.id,
        decision=payload.decision,
        note=payload.note,
        now_utc=now_utc,
    )
