"""Thin FastAPI routes for Admin Operations: Verification, Escalations, Disputes, OP-09, Moderation (`06` §10)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    DownloadUrlSigner,
    get_auth_admin_client,
    get_download_url_signer,
    require_admin,
)
from app.core.db import get_db
from app.schemas.admin import (
    AdminCodDiscrepancyItem,
    AdminComplaintItem,
    AdminEvidenceLinkItem,
    CodDiscrepancyResolveRequest,
    CodDiscrepancyResolveResponse,
    ComplaintResolveRequest,
    ComplaintResolveResponse,
    FailedHandoverVerifyRequest,
    FailedHandoverVerifyResponse,
    ModerationActionCreateRequest,
    ModerationActionResponse,
    OrderEscalationItem,
    PendingFailedHandoverItem,
    PrepCancelResolveRequest,
    PrepCancelResolveResponse,
    VerificationDecisionRequest,
    VerificationDecisionResponse,
    VerificationDocumentDetail,
    VerificationQueueItem,
    VerificationRequestDetailResponse,
)
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.services.admin.disputes_ops import (
    create_moderation_action,
    fetch_admin_cod_discrepancies_raw,
    fetch_admin_complaints_raw,
    fetch_pending_failed_handovers_raw,
    list_order_escalations,
    resolve_admin_cod_discrepancy,
    resolve_admin_complaint,
    resolve_prep_cancel_escalation,
    verify_failed_handover,
)
from app.services.admin.verification_catalogue import (
    decide_verification_request,
    fetch_verification_request_raw,
    list_verification_queue,
)
from app.services.storage import (
    DISPUTE_EVIDENCE_BUCKET,
    SIGNED_DOWNLOAD_EXPIRES_SECONDS,
    VERIFICATION_DOCS_BUCKET,
)
from app.services.supabase_auth_admin import AuthAdminClient

router = APIRouter(prefix="/admin", tags=["admin-ops"])

_TWO_DP = Decimal("0.01")


def _q2(val: Decimal | str | int) -> Decimal:
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# 1-3. Seller Verification Queue & Decisions
# ---------------------------------------------------------------------------


@router.get(
    "/sellers/verification-queue",
    response_model=PaginatedResponse[VerificationQueueItem],
)
async def get_verification_queue(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[VerificationQueueItem]:
    """List sellers awaiting verification review (`06` §10)."""
    return await list_verification_queue(
        session,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/sellers/verification-requests/{request_id}",
    response_model=VerificationRequestDetailResponse,
)
async def get_verification_request_detail(
    request_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
) -> VerificationRequestDetailResponse:
    """Return verification request + 5-min signed URLs (committed BEFORE Storage HTTP calls)."""
    req_row, doc_rows = await fetch_verification_request_raw(session, request_id=request_id)
    await session.commit()

    documents: list[VerificationDocumentDetail] = []
    for doc in doc_rows:
        signed = await download_url_signer(VERIFICATION_DOCS_BUCKET, doc["storage_path"])
        documents.append(
            VerificationDocumentDetail(
                id=doc["id"],
                doc_type=doc["doc_type"],
                storage_path=doc["storage_path"],
                mime_type=doc["mime_type"],
                file_size_bytes=doc["file_size_bytes"],
                signed_url=signed,
                expires_in_seconds=SIGNED_DOWNLOAD_EXPIRES_SECONDS,
                created_at=doc["created_at"],
            )
        )

    return VerificationRequestDetailResponse(**req_row, documents=documents)


@router.post(
    "/sellers/verification-requests/{request_id}/decision",
    response_model=VerificationDecisionResponse,
)
async def post_verification_decision(
    request_id: uuid.UUID,
    payload: VerificationDecisionRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> VerificationDecisionResponse:
    """Approve, reject, request additional docs, or hold a seller verification request (`06` §10)."""
    return await decide_verification_request(
        session,
        request_id=request_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 4-5. Order Escalations & Prep-Cancel Resolution
# ---------------------------------------------------------------------------


@router.get(
    "/orders/escalations",
    response_model=PaginatedResponse[OrderEscalationItem],
)
async def get_order_escalations(
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[OrderEscalationItem]:
    """List `ADMIN_ESCALATED` orders ordered by `OP03_PREP_CANCEL_ADMIN.run_at ASC` (`06` §10)."""
    return await list_order_escalations(session, limit=limit, offset=offset)


@router.post(
    "/orders/{order_id}/prep-cancel/resolve",
    response_model=PrepCancelResolveResponse,
)
async def post_prep_cancel_resolve(
    order_id: uuid.UUID,
    payload: PrepCancelResolveRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> PrepCancelResolveResponse:
    """Resolve an `ADMIN_ESCALATED` prep-cancel request (`06` §10, `AC-6.3`)."""
    return await resolve_prep_cancel_escalation(
        session,
        order_id=order_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 6-7. Admin Complaints
# ---------------------------------------------------------------------------


@router.get(
    "/complaints",
    response_model=PaginatedResponse[AdminComplaintItem],
)
async def get_admin_complaints(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
) -> PaginatedResponse[AdminComplaintItem]:
    """List `order_complaints` with order snapshots & post-commit 5-min signed evidence links."""
    total, rows, evidence_by_complaint = await fetch_admin_complaints_raw(
        session,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    await session.commit()

    items: list[AdminComplaintItem] = []
    for row in rows:
        ev_list: list[AdminEvidenceLinkItem] = []
        for ev in evidence_by_complaint.get(row["id"], []):
            signed = await download_url_signer(DISPUTE_EVIDENCE_BUCKET, ev["storage_path"])
            ev_list.append(
                AdminEvidenceLinkItem(
                    id=ev["id"],
                    uploaded_by=ev["uploaded_by"],
                    storage_path=ev["storage_path"],
                    mime_type=ev["mime_type"],
                    file_size_bytes=ev["file_size_bytes"],
                    signed_url=signed,
                    expires_in_seconds=SIGNED_DOWNLOAD_EXPIRES_SECONDS,
                    created_at=ev["created_at"],
                )
            )
        items.append(
            AdminComplaintItem(
                id=row["id"],
                order_id=row["order_id"],
                order_number=row["order_number"],
                order_status=row["order_status"],
                total_cod_due_pkr=_q2(row["total_cod_due_pkr"]),
                customer_id=row["customer_id"],
                seller_id=row["seller_id"],
                complaint_type=row["complaint_type"],
                description=row["description"],
                seller_response=row["seller_response"],
                status=row["status"],
                admin_verdict_notes=row["admin_verdict_notes"],
                resolved_by=row["resolved_by"],
                resolved_at=row["resolved_at"],
                created_at=row["created_at"],
                evidence_files=ev_list,
            )
        )

    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/complaints/{complaint_id}/resolve",
    response_model=ComplaintResolveResponse,
)
async def post_complaint_resolve(
    complaint_id: uuid.UUID,
    payload: ComplaintResolveRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> ComplaintResolveResponse:
    """Resolve an order complaint and re-check `orders.complaint_open` (`06` §10)."""
    return await resolve_admin_complaint(
        session,
        complaint_id=complaint_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 8-9. Admin COD Discrepancies
# ---------------------------------------------------------------------------


@router.get(
    "/cod-discrepancies",
    response_model=PaginatedResponse[AdminCodDiscrepancyItem],
)
async def get_admin_cod_discrepancies(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
) -> PaginatedResponse[AdminCodDiscrepancyItem]:
    """List `cod_discrepancies` with post-commit 5-min signed evidence links."""
    total, rows, evidence_by_disc = await fetch_admin_cod_discrepancies_raw(
        session,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    await session.commit()

    items: list[AdminCodDiscrepancyItem] = []
    for row in rows:
        ev_list: list[AdminEvidenceLinkItem] = []
        for ev in evidence_by_disc.get(row["id"], []):
            signed = await download_url_signer(DISPUTE_EVIDENCE_BUCKET, ev["storage_path"])
            ev_list.append(
                AdminEvidenceLinkItem(
                    id=ev["id"],
                    uploaded_by=ev["uploaded_by"],
                    storage_path=ev["storage_path"],
                    mime_type=ev["mime_type"],
                    file_size_bytes=ev["file_size_bytes"],
                    signed_url=signed,
                    expires_in_seconds=SIGNED_DOWNLOAD_EXPIRES_SECONDS,
                    created_at=ev["created_at"],
                )
            )
        items.append(
            AdminCodDiscrepancyItem(
                id=row["id"],
                order_id=row["order_id"],
                order_number=row["order_number"],
                order_status=row["order_status"],
                payment_status=row["payment_status"],
                customer_id=row["customer_id"],
                seller_id=row["seller_id"],
                reported_by=row["reported_by"],
                reported_by_role=row["reported_by_role"],
                expected_cash_pkr=_q2(row["expected_cash_pkr"]),
                claimed_cash_pkr=_q2(row["claimed_cash_pkr"]),
                description=row["description"],
                status=row["status"],
                admin_adjusted_cash_pkr=(
                    _q2(row["admin_adjusted_cash_pkr"])
                    if row["admin_adjusted_cash_pkr"] is not None
                    else None
                ),
                admin_verdict_notes=row["admin_verdict_notes"],
                resolved_by=row["resolved_by"],
                resolved_at=row["resolved_at"],
                created_at=row["created_at"],
                evidence_files=ev_list,
            )
        )

    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/cod-discrepancies/{discrepancy_id}/resolve",
    response_model=CodDiscrepancyResolveResponse,
)
async def post_cod_discrepancy_resolve(
    discrepancy_id: uuid.UUID,
    payload: CodDiscrepancyResolveRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> CodDiscrepancyResolveResponse:
    """Resolve a COD discrepancy and update `orders.payment_status` atomically (`06` §10)."""
    return await resolve_admin_cod_discrepancy(
        session,
        discrepancy_id=discrepancy_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 10-11. Failed Handovers (OP-09)
# ---------------------------------------------------------------------------


@router.get(
    "/failed-handovers/pending",
    response_model=PaginatedResponse[PendingFailedHandoverItem],
)
async def get_pending_failed_handovers(
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    download_url_signer: DownloadUrlSigner = Depends(get_download_url_signer),
    now_utc: datetime = Depends(get_utc_now),
) -> PaginatedResponse[PendingFailedHandoverItem]:
    """List `FAILED_HANDOVER` orders pending admin review with post-commit signed evidence URL."""
    total, rows = await fetch_pending_failed_handovers_raw(
        session, limit=limit, offset=offset, now_utc=now_utc
    )
    await session.commit()

    items: list[PendingFailedHandoverItem] = []
    for row in rows:
        signed: str | None = None
        if row["failed_handover_image_path"]:
            signed = await download_url_signer(
                DISPUTE_EVIDENCE_BUCKET,
                row["failed_handover_image_path"],
            )
        items.append(
            PendingFailedHandoverItem(
                order_id=row["order_id"],
                order_number=row["order_number"],
                customer_id=row["customer_id"],
                seller_id=row["seller_id"],
                fulfilment_type=row["fulfilment_type"],
                total_cod_due_pkr=_q2(row["total_cod_due_pkr"]),
                failed_handover_at=row["failed_handover_at"],
                failed_handover_reason=row["failed_handover_reason"],
                failed_handover_evidence_note=row["failed_handover_evidence_note"],
                failed_handover_image_path=row["failed_handover_image_path"],
                failed_handover_image_signed_url=signed,
                failed_handover_admin_status=row["failed_handover_admin_status"],
                customer_trust=row["customer_trust"],
                created_at=row["created_at"],
            )
        )

    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/failed-handovers/{order_id}/verify",
    response_model=FailedHandoverVerifyResponse,
)
async def post_failed_handover_verify(
    order_id: uuid.UUID,
    payload: FailedHandoverVerifyRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> FailedHandoverVerifyResponse:
    """Verify or dismiss a failed handover (`OP-09`, lock `1 -> 3`, flags at `>= 3`, never auto-bans)."""
    return await verify_failed_handover(
        session,
        order_id=order_id,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 12. Account Moderation Actions
# ---------------------------------------------------------------------------


@router.post(
    "/moderation/actions",
    response_model=ModerationActionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_moderation_action(
    payload: ModerationActionCreateRequest,
    current_user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    auth_admin_client: AuthAdminClient = Depends(get_auth_admin_client),
    now_utc: datetime = Depends(get_utc_now),
) -> ModerationActionResponse:
    """Apply account moderation (`operational_admin` vs `super_admin` matrix; post-commit Auth disable)."""
    result, should_disable_auth = await create_moderation_action(
        session,
        admin_user=current_user,
        payload=payload,
        now_utc=now_utc,
    )
    if should_disable_auth:
        await session.commit()
        await auth_admin_client.disable_user(user_id=payload.target_user_id)
    return result
