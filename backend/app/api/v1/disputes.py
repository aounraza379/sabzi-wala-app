"""Thin FastAPI routes for Disputes, Evidence Files, and Verified Reviews (`06` §9, §9.1)."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    DownloadUrlSigner,
    get_current_user,
    get_download_url_signer,
    require_roles,
    require_seller,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import (
    RATE_LIMIT_AUTH_ACCOUNT,
    RATE_LIMIT_SIGNED_UPLOAD,
    limiter,
)
from app.schemas.disputes import (
    CodDiscrepancyCreateRequest,
    CodDiscrepancyCustomerNoteRequest,
    CodDiscrepancyResponse,
    ComplaintSellerResponseRequest,
    DisputeEvidenceDeleteResponse,
    DisputeEvidenceSignedUrlResponse,
    DisputeEvidenceUploadUrlRequest,
    DisputeEvidenceUploadUrlResponse,
    OrderComplaintCreateRequest,
    OrderComplaintResponse,
    ReviewCreateRequest,
    ReviewResponse,
)
from app.services.disputes import (
    add_cod_discrepancy_customer_note,
    authorize_dispute_evidence_download,
    create_cod_discrepancy,
    create_order_complaint,
    create_order_review,
    delete_dispute_evidence,
    submit_complaint_seller_response,
)
from app.services.storage import (
    DISPUTE_EVIDENCE_BUCKET,
    SIGNED_DOWNLOAD_EXPIRES_SECONDS,
    SignedUploadUrlResult,
    build_dispute_evidence_path,
    create_signed_dispute_evidence_upload_url,
    validate_dispute_evidence_meta,
)

router = APIRouter(tags=["disputes"])

DisputeUploadUrlCreator = Callable[[str, Settings], Awaitable[SignedUploadUrlResult]]


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


def get_dispute_upload_url_creator() -> DisputeUploadUrlCreator:
    """Injectable signed upload URL creator (override in tests to avoid live Storage calls)."""

    async def _creator(storage_path: str, settings: Settings) -> SignedUploadUrlResult:
        return await create_signed_dispute_evidence_upload_url(
            storage_path=storage_path,
            settings=settings,
        )

    return _creator


# ---------------------------------------------------------------------------
# 1. POST /api/v1/disputes/evidence/upload-url
# ---------------------------------------------------------------------------


@router.post(
    "/disputes/evidence/upload-url",
    response_model=DisputeEvidenceUploadUrlResponse,
)
@limiter.limit(RATE_LIMIT_SIGNED_UPLOAD)
async def create_dispute_evidence_upload_url(
    request: Request,
    response: Response,
    payload: DisputeEvidenceUploadUrlRequest,
    current_user: CurrentUser = Depends(require_roles("customer", "seller")),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    upload_url_creator: DisputeUploadUrlCreator = Depends(get_dispute_upload_url_creator),
) -> DisputeEvidenceUploadUrlResponse:
    """Validate MIME & size (<= 5 MB) and issue a 5-min signed upload URL in `dispute-evidence` (`06` §9)."""
    normalized_mime = validate_dispute_evidence_meta(payload.mime_type, payload.file_size_bytes)
    storage_path = build_dispute_evidence_path(
        current_user.id,
        normalized_mime,
        order_id=payload.order_id,
    )
    await session.commit()
    result = await upload_url_creator(storage_path, settings)
    return DisputeEvidenceUploadUrlResponse(
        bucket=result.bucket,
        storage_path=result.storage_path,
        upload_url=result.upload_url,
        token=result.token,
        expires_in_seconds=result.expires_in_seconds,
    )


# ---------------------------------------------------------------------------
# 2. POST /api/v1/orders/{order_id}/complaints
# ---------------------------------------------------------------------------


@router.post(
    "/orders/{order_id}/complaints",
    response_model=OrderComplaintResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_order_complaint(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: OrderComplaintCreateRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> OrderComplaintResponse:
    """Create an order complaint within the 2-hour post-handover issue window (`06` §9)."""
    return await create_order_complaint(
        session,
        order_id=order_id,
        customer_id=current_user.id,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 3. POST /api/v1/orders/{order_id}/cod-discrepancy
# ---------------------------------------------------------------------------


@router.post(
    "/orders/{order_id}/cod-discrepancy",
    response_model=CodDiscrepancyResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_order_cod_discrepancy(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: CodDiscrepancyCreateRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CodDiscrepancyResponse:
    """Create a customer COD discrepancy within the 2-hour post-handover issue window (`06` §9)."""
    return await create_cod_discrepancy(
        session,
        order_id=order_id,
        customer_id=current_user.id,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 4. POST /api/v1/orders/{order_id}/cod-discrepancy/customer-note
# ---------------------------------------------------------------------------


@router.post(
    "/orders/{order_id}/cod-discrepancy/customer-note",
    response_model=CodDiscrepancyResponse,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_cod_discrepancy_customer_note(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: CodDiscrepancyCustomerNoteRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CodDiscrepancyResponse:
    """Append a customer note and optional evidence to a seller-filed COD discrepancy (`06` §9)."""
    return await add_cod_discrepancy_customer_note(
        session,
        order_id=order_id,
        customer_id=current_user.id,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 5. POST /api/v1/complaints/{complaint_id}/seller-response
# ---------------------------------------------------------------------------


@router.post(
    "/complaints/{complaint_id}/seller-response",
    response_model=OrderComplaintResponse,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_complaint_seller_response(
    request: Request,
    response: Response,
    complaint_id: uuid.UUID,
    payload: ComplaintSellerResponseRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> OrderComplaintResponse:
    """Attach seller response text and optional evidence to an open complaint (`06` §9)."""
    return await submit_complaint_seller_response(
        session,
        complaint_id=complaint_id,
        current_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 6. GET /api/v1/disputes/evidence/{evidence_id}/signed-url
# ---------------------------------------------------------------------------


@router.get(
    "/disputes/evidence/{evidence_id}/signed-url",
    response_model=DisputeEvidenceSignedUrlResponse,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_dispute_evidence_signed_url(
    request: Request,
    response: Response,
    evidence_id: uuid.UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
) -> DisputeEvidenceSignedUrlResponse:
    """Authorize party/admin access and return a 5-min signed download URL (`06` §9)."""
    storage_path = await authorize_dispute_evidence_download(
        session,
        evidence_id=evidence_id,
        current_user=current_user,
    )
    await session.commit()
    signed_url = await download_url_signer(DISPUTE_EVIDENCE_BUCKET, storage_path)
    if signed_url is None:
        raise AppError(
            500,
            "INTERNAL_ERROR",
            "Failed to generate signed download URL.",
        )
    return DisputeEvidenceSignedUrlResponse(
        evidence_id=evidence_id,
        bucket=DISPUTE_EVIDENCE_BUCKET,
        storage_path=storage_path,
        signed_url=signed_url,
        expires_in_seconds=SIGNED_DOWNLOAD_EXPIRES_SECONDS,
    )


# ---------------------------------------------------------------------------
# 7. DELETE /api/v1/disputes/evidence/{evidence_id}
# ---------------------------------------------------------------------------


@router.delete(
    "/disputes/evidence/{evidence_id}",
    response_model=DisputeEvidenceDeleteResponse,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def delete_dispute_evidence_file(
    request: Request,
    response: Response,
    evidence_id: uuid.UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DisputeEvidenceDeleteResponse:
    """Delete uploader's dispute evidence file while parent dispute is still OPEN (`06` §9)."""
    return await delete_dispute_evidence(
        session,
        evidence_id=evidence_id,
        current_user=current_user,
    )


# ---------------------------------------------------------------------------
# 8. POST /api/v1/orders/{order_id}/review
# ---------------------------------------------------------------------------


@router.post(
    "/orders/{order_id}/review",
    response_model=ReviewResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_order_review(
    request: Request,
    response: Response,
    order_id: uuid.UUID,
    payload: ReviewCreateRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> ReviewResponse:
    """Submit a verified review using exact §9.1 lock order (seller_profiles -> orders)."""
    return await create_order_review(
        session,
        order_id=order_id,
        customer_id=current_user.id,
        payload=payload,
        now_utc=now_utc,
    )
