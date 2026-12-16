"""Service layer for Disputes, Evidence Files, and Verified Reviews (`06` §9, §9.1).

All mutations execute inside the caller's single READ COMMITTED transaction and
preserve the canonical global lock hierarchy (1 -> 2 -> 3 -> 4 -> 5 -> 6):
  - Complaints / COD discrepancies / Evidence delete: `orders (3)` -> dispute row
  - Verified Reviews (`06` §9.1): unlocked `orders.seller_id` lookup -> `seller_profiles (2)` -> `orders (3)`
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, assert_owner
from app.core.errors import AppError
from app.schemas.disputes import (
    CodDiscrepancyCreateRequest,
    CodDiscrepancyCustomerNoteRequest,
    CodDiscrepancyResponse,
    ComplaintSellerResponseRequest,
    DisputeEvidenceDeleteResponse,
    DisputeEvidenceFileInput,
    DisputeEvidenceFileItem,
    OrderComplaintCreateRequest,
    OrderComplaintResponse,
    ReviewCreateRequest,
    ReviewResponse,
)
from app.services.order_events import (
    NotificationSpec,
    emit_bilingual_notification,
    record_status_transition,
)
from app.services.storage import (
    validate_dispute_evidence_meta,
    validate_owned_dispute_evidence_path,
)

_TWO_DP = Decimal("0.01")
_ADMIN_ROLES: frozenset[str] = frozenset({"operational_admin", "super_admin"})
_DISPUTE_ALLOWED_ORDER_STATUSES: frozenset[str] = frozenset(
    {"DELIVERED_PENDING_CONFIRM", "COMPLETED"}
)


def _ensure_utc(dt: datetime | None) -> datetime:
    ts = dt or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _normalize_dt_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _d2(val: Any) -> Decimal:
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _d2_opt(val: Any) -> Decimal | None:
    if val is None:
        return None
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _validate_evidence_inputs(
    *,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    evidence_files: list[DisputeEvidenceFileInput],
) -> list[tuple[str, str, int]]:
    """Validate MIME, <= 5 MB size, and caller-owned storage path for each evidence file."""
    validated: list[tuple[str, str, int]] = []
    for item in evidence_files:
        normalized_mime = validate_dispute_evidence_meta(item.mime_type, item.file_size_bytes)
        cleaned_path = validate_owned_dispute_evidence_path(
            user_id,
            item.storage_path,
            order_id=order_id,
        )
        validated.append((cleaned_path, normalized_mime, item.file_size_bytes))
    return validated


async def _lock_order_for_update(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> dict[str, Any]:
    """Acquire Rank 3 lock on `orders` ONLY (`FOR UPDATE OF o`) without locking `seller_profiles`."""
    row = (
        await session.execute(
            text(
                """
                SELECT o.*,
                       sp.user_id AS seller_user_id,
                       sp.shop_name_en,
                       sp.shop_name_ur
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                WHERE o.id = :order_id
                FOR UPDATE OF o
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()
    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")
    return dict(row)


def _enforce_issue_window(order: dict[str, Any], ts: datetime) -> None:
    """Require handed-over order state and `ts <= issue_window_ends_at`, else 409 ISSUE_WINDOW_CLOSED."""
    if order["order_status"] not in _DISPUTE_ALLOWED_ORDER_STATUSES:
        raise AppError(
            409,
            "ISSUE_WINDOW_CLOSED",
            "Disputes can only be submitted after handover within the 2-hour issue window.",
            details={"order_status": order["order_status"]},
        )
    window_end = _normalize_dt_utc(order["issue_window_ends_at"])
    if window_end is None or ts > window_end:
        raise AppError(
            409,
            "ISSUE_WINDOW_CLOSED",
            "The 2-hour issue reporting window for this order has closed.",
            details={
                "issue_window_ends_at": window_end.isoformat() if window_end else None,
            },
        )


async def _load_active_admin_recipients(session: AsyncSession) -> list[tuple[uuid.UUID, str]]:
    """Return all active, non-banned, non-anonymized admin `(user_id, role)` pairs."""
    rows = (
        await session.execute(
            text(
                """
                SELECT DISTINCT ur.user_id, ur.role
                FROM public.user_roles ur
                JOIN public.user_profiles up ON up.id = ur.user_id
                WHERE ur.role IN ('operational_admin', 'super_admin')
                  AND ur.revoked_at IS NULL
                  AND up.anonymized_at IS NULL
                  AND up.is_banned = FALSE
                ORDER BY ur.user_id ASC, ur.role ASC
                """
            )
        )
    ).all()
    return [(r[0], r[1]) for r in rows]


async def _insert_evidence_files(
    session: AsyncSession,
    *,
    complaint_id: uuid.UUID | None,
    cod_discrepancy_id: uuid.UUID | None,
    uploaded_by: uuid.UUID,
    validated_files: list[tuple[str, str, int]],
    ts: datetime,
) -> list[DisputeEvidenceFileItem]:
    """Insert validated dispute evidence rows and return serialized items."""
    inserted: list[DisputeEvidenceFileItem] = []
    for storage_path, mime_type, file_size_bytes in validated_files:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.dispute_evidence_files (
                        complaint_id,
                        cod_discrepancy_id,
                        uploaded_by,
                        storage_path,
                        mime_type,
                        file_size_bytes,
                        created_at
                    )
                    VALUES (
                        :complaint_id,
                        :cod_discrepancy_id,
                        :uploaded_by,
                        :storage_path,
                        :mime_type,
                        :file_size_bytes,
                        :created_at
                    )
                    RETURNING id, complaint_id, cod_discrepancy_id, uploaded_by,
                              storage_path, mime_type, file_size_bytes, created_at
                    """
                ),
                {
                    "complaint_id": complaint_id,
                    "cod_discrepancy_id": cod_discrepancy_id,
                    "uploaded_by": uploaded_by,
                    "storage_path": storage_path,
                    "mime_type": mime_type,
                    "file_size_bytes": file_size_bytes,
                    "created_at": ts,
                },
            )
        ).mappings().one()
        inserted.append(
            DisputeEvidenceFileItem(
                id=row["id"],
                complaint_id=row["complaint_id"],
                cod_discrepancy_id=row["cod_discrepancy_id"],
                uploaded_by=row["uploaded_by"],
                storage_path=row["storage_path"],
                mime_type=row["mime_type"],
                file_size_bytes=int(row["file_size_bytes"]),
                created_at=row["created_at"],
            )
        )
    return inserted


async def _load_evidence_files(
    session: AsyncSession,
    *,
    complaint_id: uuid.UUID | None = None,
    cod_discrepancy_id: uuid.UUID | None = None,
) -> list[DisputeEvidenceFileItem]:
    if complaint_id is not None:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT id, complaint_id, cod_discrepancy_id, uploaded_by,
                           storage_path, mime_type, file_size_bytes, created_at
                    FROM public.dispute_evidence_files
                    WHERE complaint_id = :target_id
                    ORDER BY created_at ASC, id ASC
                    """
                ),
                {"target_id": complaint_id},
            )
        ).mappings().all()
    else:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT id, complaint_id, cod_discrepancy_id, uploaded_by,
                           storage_path, mime_type, file_size_bytes, created_at
                    FROM public.dispute_evidence_files
                    WHERE cod_discrepancy_id = :target_id
                    ORDER BY created_at ASC, id ASC
                    """
                ),
                {"target_id": cod_discrepancy_id},
            )
        ).mappings().all()

    return [
        DisputeEvidenceFileItem(
            id=r["id"],
            complaint_id=r["complaint_id"],
            cod_discrepancy_id=r["cod_discrepancy_id"],
            uploaded_by=r["uploaded_by"],
            storage_path=r["storage_path"],
            mime_type=r["mime_type"],
            file_size_bytes=int(r["file_size_bytes"]),
            created_at=r["created_at"],
        )
        for r in rows
    ]


def _serialize_complaint(
    row: dict[str, Any],
    evidence_files: list[DisputeEvidenceFileItem],
) -> OrderComplaintResponse:
    return OrderComplaintResponse(
        id=row["id"],
        order_id=row["order_id"],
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
        updated_at=row["updated_at"],
        evidence_files=evidence_files,
    )


def _serialize_cod_discrepancy(
    row: dict[str, Any],
    evidence_files: list[DisputeEvidenceFileItem],
) -> CodDiscrepancyResponse:
    return CodDiscrepancyResponse(
        id=row["id"],
        order_id=row["order_id"],
        reported_by=row["reported_by"],
        reported_by_role=row["reported_by_role"],
        expected_cash_pkr=_d2(row["expected_cash_pkr"]),
        claimed_cash_pkr=_d2(row["claimed_cash_pkr"]),
        description=row["description"],
        status=row["status"],
        admin_adjusted_cash_pkr=_d2_opt(row["admin_adjusted_cash_pkr"]),
        admin_verdict_notes=row["admin_verdict_notes"],
        resolved_by=row["resolved_by"],
        resolved_at=row["resolved_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        evidence_files=evidence_files,
    )


# ---------------------------------------------------------------------------
# 2. POST /api/v1/orders/{order_id}/complaints
# ---------------------------------------------------------------------------


async def create_order_complaint(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: OrderComplaintCreateRequest,
    now_utc: datetime | None = None,
) -> OrderComplaintResponse:
    """File a customer complaint within the 2-hour post-handover issue window (`06` §9)."""
    ts = _ensure_utc(now_utc)
    validated_files = _validate_evidence_inputs(
        user_id=customer_id,
        order_id=order_id,
        evidence_files=payload.evidence_files,
    )

    # Rank 3 lock on orders
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")
    _enforce_issue_window(order, ts)

    complaint_row = dict(
        (
            await session.execute(
                text(
                    """
                    INSERT INTO public.order_complaints (
                        order_id,
                        customer_id,
                        seller_id,
                        complaint_type,
                        description,
                        status,
                        created_at,
                        updated_at
                    )
                    VALUES (
                        :order_id,
                        :customer_id,
                        :seller_id,
                        :complaint_type,
                        :description,
                        'OPEN',
                        :ts,
                        :ts
                    )
                    RETURNING id, order_id, customer_id, seller_id, complaint_type,
                              description, seller_response, status, admin_verdict_notes,
                              resolved_by, resolved_at, created_at, updated_at
                    """
                ),
                {
                    "order_id": order_id,
                    "customer_id": customer_id,
                    "seller_id": order["seller_id"],
                    "complaint_type": payload.complaint_type,
                    "description": payload.description,
                    "ts": ts,
                },
            )
        ).mappings().one()
    )
    complaint_id: uuid.UUID = complaint_row["id"]

    evidence_items = await _insert_evidence_files(
        session,
        complaint_id=complaint_id,
        cod_discrepancy_id=None,
        uploaded_by=customer_id,
        validated_files=validated_files,
        ts=ts,
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET complaint_open = TRUE,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": ts},
    )

    order_number: str = order["order_number"]
    event_type = f"COMPLAINT_OPENED:{complaint_id}"

    # Notify seller
    await emit_bilingual_notification(
        session,
        order_id=order_id,
        spec=NotificationSpec(
            user_id=order["seller_user_id"],
            target_role="seller",
            event_type=event_type,
            event_seq=1,
            title_en="New Order Complaint Filed",
            title_ur="آرڈر پر نئی شکایت درج ہوئی ہے",
            body_en=f"A customer filed a {payload.complaint_type} complaint on order {order_number}.",
            body_ur=f"کسٹمر نے آرڈر {order_number} پر شکایت ({payload.complaint_type}) درج کرائی ہے۔",
            deep_link_route=f"/seller/orders/{order_id}/complaints/{complaint_id}",
            extra_payload={
                "order_number": order_number,
                "complaint_id": str(complaint_id),
                "complaint_type": payload.complaint_type,
            },
        ),
        now_utc=ts,
    )

    # Notify active admins
    admin_recipients = await _load_active_admin_recipients(session)
    for admin_uid, admin_role in admin_recipients:
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=NotificationSpec(
                user_id=admin_uid,
                target_role=admin_role,
                event_type=event_type,
                event_seq=1,
                title_en="New Order Complaint Requires Review",
                title_ur="آرڈر کی نئی شکایت کا جائزہ درکار ہے",
                body_en=f"Complaint ({payload.complaint_type}) opened on order {order_number}.",
                body_ur=f"آرڈر {order_number} پر نئی شکایت ({payload.complaint_type}) درج ہوئی ہے۔",
                deep_link_route=f"/admin/complaints/{complaint_id}",
                extra_payload={
                    "order_number": order_number,
                    "complaint_id": str(complaint_id),
                    "complaint_type": payload.complaint_type,
                },
            ),
            now_utc=ts,
        )

    return _serialize_complaint(complaint_row, evidence_items)


# ---------------------------------------------------------------------------
# 3. POST /api/v1/orders/{order_id}/cod-discrepancy
# ---------------------------------------------------------------------------


async def create_cod_discrepancy(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CodDiscrepancyCreateRequest,
    now_utc: datetime | None = None,
) -> CodDiscrepancyResponse:
    """File a customer COD discrepancy within the 2-hour issue window (`06` §9)."""
    ts = _ensure_utc(now_utc)
    validated_files = _validate_evidence_inputs(
        user_id=customer_id,
        order_id=order_id,
        evidence_files=payload.evidence_files,
    )

    # Rank 3 lock on orders
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")
    _enforce_issue_window(order, ts)

    existing = (
        await session.execute(
            text("SELECT id FROM public.cod_discrepancies WHERE order_id = :order_id"),
            {"order_id": order_id},
        )
    ).first()
    if existing is not None:
        raise AppError(
            409,
            "COD_DISCREPANCY_ALREADY_EXISTS",
            "A COD discrepancy already exists for this order.",
            details={"order_id": str(order_id)},
        )

    expected_cash = _d2(order["total_cod_due_pkr"])
    claimed_cash = _d2(payload.claimed_cash_pkr)

    discrepancy_row = dict(
        (
            await session.execute(
                text(
                    """
                    INSERT INTO public.cod_discrepancies (
                        order_id,
                        reported_by,
                        reported_by_role,
                        expected_cash_pkr,
                        claimed_cash_pkr,
                        description,
                        status,
                        created_at,
                        updated_at
                    )
                    VALUES (
                        :order_id,
                        :reported_by,
                        'customer',
                        :expected_cash_pkr,
                        :claimed_cash_pkr,
                        :description,
                        'DISCREPANCY_REPORTED',
                        :ts,
                        :ts
                    )
                    RETURNING id, order_id, reported_by, reported_by_role,
                              expected_cash_pkr, claimed_cash_pkr, description, status,
                              admin_adjusted_cash_pkr, admin_verdict_notes,
                              resolved_by, resolved_at, created_at, updated_at
                    """
                ),
                {
                    "order_id": order_id,
                    "reported_by": customer_id,
                    "expected_cash_pkr": expected_cash,
                    "claimed_cash_pkr": claimed_cash,
                    "description": payload.description,
                    "ts": ts,
                },
            )
        ).mappings().one()
    )
    discrepancy_id: uuid.UUID = discrepancy_row["id"]

    evidence_items = await _insert_evidence_files(
        session,
        complaint_id=None,
        cod_discrepancy_id=discrepancy_id,
        uploaded_by=customer_id,
        validated_files=validated_files,
        ts=ts,
    )

    prev_payment_status: str = order["payment_status"]
    await session.execute(
        text(
            """
            UPDATE public.orders
            SET payment_status = 'DISCREPANCY_REPORTED',
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {"order_id": order_id, "ts": ts},
    )

    if prev_payment_status != "DISCREPANCY_REPORTED":
        await record_status_transition(
            session,
            order_id=order_id,
            from_order_status=order["order_status"],
            to_order_status=order["order_status"],
            from_payment_status=prev_payment_status,
            to_payment_status="DISCREPANCY_REPORTED",
            from_delivery_status=order["delivery_status"],
            to_delivery_status=order["delivery_status"],
            actor_user_id=customer_id,
            actor_role="customer",
            note=payload.description,
            now_utc=ts,
        )

    order_number: str = order["order_number"]
    event_type = f"COD_DISCREPANCY_REPORTED:{discrepancy_id}"

    await emit_bilingual_notification(
        session,
        order_id=order_id,
        spec=NotificationSpec(
            user_id=order["seller_user_id"],
            target_role="seller",
            event_type=event_type,
            event_seq=1,
            title_en="COD Discrepancy Reported",
            title_ur="کیش آن ڈیلیوری میں فرق کی اطلاع",
            body_en=f"Customer reported a COD discrepancy on order {order_number} (claimed PKR {claimed_cash}).",
            body_ur=f"کسٹمر نے آرڈر {order_number} پر کیش کی رقم میں فرق (دعویٰ شدہ {claimed_cash} روپے) کی اطلاع دی ہے۔",
            deep_link_route=f"/seller/orders/{order_id}",
            extra_payload={
                "order_number": order_number,
                "cod_discrepancy_id": str(discrepancy_id),
                "claimed_cash_pkr": str(claimed_cash),
            },
        ),
        now_utc=ts,
    )

    admin_recipients = await _load_active_admin_recipients(session)
    for admin_uid, admin_role in admin_recipients:
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=NotificationSpec(
                user_id=admin_uid,
                target_role=admin_role,
                event_type=event_type,
                event_seq=1,
                title_en="COD Discrepancy Requires Investigation",
                title_ur="کیش آن ڈیلیوری فرق کی جانچ درکار ہے",
                body_en=f"Customer reported a COD discrepancy on order {order_number} (expected PKR {expected_cash}, claimed PKR {claimed_cash}).",
                body_ur=f"کسٹمر نے آرڈر {order_number} پر کیش کی رقم میں فرق (متوقع {expected_cash}، دعویٰ شدہ {claimed_cash} روپے) کی اطلاع دی ہے۔",
                deep_link_route=f"/admin/cod-discrepancies/{discrepancy_id}",
                extra_payload={
                    "order_number": order_number,
                    "cod_discrepancy_id": str(discrepancy_id),
                    "expected_cash_pkr": str(expected_cash),
                    "claimed_cash_pkr": str(claimed_cash),
                },
            ),
            now_utc=ts,
        )

    return _serialize_cod_discrepancy(discrepancy_row, evidence_items)


# ---------------------------------------------------------------------------
# 4. POST /api/v1/orders/{order_id}/cod-discrepancy/customer-note
# ---------------------------------------------------------------------------


async def add_cod_discrepancy_customer_note(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CodDiscrepancyCustomerNoteRequest,
    now_utc: datetime | None = None,
) -> CodDiscrepancyResponse:
    """Append a customer note + optional evidence on an existing seller-filed COD discrepancy (`06` §9)."""
    ts = _ensure_utc(now_utc)
    validated_files = _validate_evidence_inputs(
        user_id=customer_id,
        order_id=order_id,
        evidence_files=payload.evidence_files,
    )

    # Rank 3 lock on orders
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")
    _enforce_issue_window(order, ts)

    discrepancy_row = (
        await session.execute(
            text(
                """
                SELECT id, order_id, reported_by, reported_by_role,
                       expected_cash_pkr, claimed_cash_pkr, description, status,
                       admin_adjusted_cash_pkr, admin_verdict_notes,
                       resolved_by, resolved_at, created_at, updated_at
                FROM public.cod_discrepancies
                WHERE order_id = :order_id
                FOR UPDATE
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if discrepancy_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "COD discrepancy not found for this order.")

    if discrepancy_row["reported_by_role"] != "seller":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Customer note can only be appended to a seller-filed COD discrepancy.",
        )

    if discrepancy_row["status"] not in ("DISCREPANCY_REPORTED", "UNDER_ADMIN_INVESTIGATION"):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot add customer note to COD discrepancy in status {discrepancy_row['status']}.",
        )

    discrepancy_id: uuid.UUID = discrepancy_row["id"]
    updated_description = f"{discrepancy_row['description']}\n\n[Customer Note]: {payload.note}"

    updated_row = dict(
        (
            await session.execute(
                text(
                    """
                    UPDATE public.cod_discrepancies
                    SET description = :description,
                        updated_at = :ts
                    WHERE id = :discrepancy_id
                    RETURNING id, order_id, reported_by, reported_by_role,
                              expected_cash_pkr, claimed_cash_pkr, description, status,
                              admin_adjusted_cash_pkr, admin_verdict_notes,
                              resolved_by, resolved_at, created_at, updated_at
                    """
                ),
                {
                    "discrepancy_id": discrepancy_id,
                    "description": updated_description,
                    "ts": ts,
                },
            )
        ).mappings().one()
    )

    await _insert_evidence_files(
        session,
        complaint_id=None,
        cod_discrepancy_id=discrepancy_id,
        uploaded_by=customer_id,
        validated_files=validated_files,
        ts=ts,
    )

    order_number: str = order["order_number"]
    event_type = f"COD_DISCREPANCY_CUSTOMER_NOTE:{discrepancy_id}:{uuid.uuid4().hex[:12]}"

    await emit_bilingual_notification(
        session,
        order_id=order_id,
        spec=NotificationSpec(
            user_id=order["seller_user_id"],
            target_role="seller",
            event_type=event_type,
            event_seq=1,
            title_en="Customer Added Note on COD Discrepancy",
            title_ur="کسٹمر نے کیش فرق پر نوٹ شامل کیا ہے",
            body_en=f"Customer added a note on the COD discrepancy for order {order_number}.",
            body_ur=f"کسٹمر نے آرڈر {order_number} کے کیش فرق پر اپنا نوٹ شامل کیا ہے۔",
            deep_link_route=f"/seller/orders/{order_id}",
            extra_payload={
                "order_number": order_number,
                "cod_discrepancy_id": str(discrepancy_id),
            },
        ),
        now_utc=ts,
    )

    admin_recipients = await _load_active_admin_recipients(session)
    for admin_uid, admin_role in admin_recipients:
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=NotificationSpec(
                user_id=admin_uid,
                target_role=admin_role,
                event_type=event_type,
                event_seq=1,
                title_en="Customer Updated COD Discrepancy",
                title_ur="کسٹمر نے کیش فرق کی تفصیل اپڈیٹ کی ہے",
                body_en=f"Customer added a note on the COD discrepancy for order {order_number}.",
                body_ur=f"کسٹمر نے آرڈر {order_number} کے کیش فرق پر نوٹ شامل کیا ہے۔",
                deep_link_route=f"/admin/cod-discrepancies/{discrepancy_id}",
                extra_payload={
                    "order_number": order_number,
                    "cod_discrepancy_id": str(discrepancy_id),
                },
            ),
            now_utc=ts,
        )

    evidence_items = await _load_evidence_files(session, cod_discrepancy_id=discrepancy_id)
    return _serialize_cod_discrepancy(updated_row, evidence_items)


# ---------------------------------------------------------------------------
# 5. POST /api/v1/complaints/{complaint_id}/seller-response
# ---------------------------------------------------------------------------


async def submit_complaint_seller_response(
    session: AsyncSession,
    *,
    complaint_id: uuid.UUID,
    current_user: CurrentUser,
    payload: ComplaintSellerResponseRequest,
    now_utc: datetime | None = None,
) -> OrderComplaintResponse:
    """Allow the complaint's seller owner to attach response text and evidence (`06` §9)."""
    ts = _ensure_utc(now_utc)
    if current_user.seller_id is None:
        raise AppError(403, "FORBIDDEN_ROLE", "Seller role and profile are required.")
    seller_id = current_user.seller_id

    # Unlocked lookup to obtain order_id before acquiring Rank 3 lock
    lookup = (
        await session.execute(
            text("SELECT order_id FROM public.order_complaints WHERE id = :complaint_id"),
            {"complaint_id": complaint_id},
        )
    ).first()
    if lookup is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Complaint not found.")
    order_id: uuid.UUID = lookup[0]

    # Rank 3 lock on orders FIRST, then verify ownership before validating evidence paths
    order = await _lock_order_for_update(session, order_id)
    assert_owner(order["seller_id"], seller_id, "Complaint does not belong to your shop.")

    validated_files = _validate_evidence_inputs(
        user_id=current_user.id,
        order_id=order_id,
        evidence_files=payload.evidence_files,
    )

    complaint_row = (
        await session.execute(
            text(
                """
                SELECT id, order_id, customer_id, seller_id, complaint_type,
                       description, seller_response, status, admin_verdict_notes,
                       resolved_by, resolved_at, created_at, updated_at
                FROM public.order_complaints
                WHERE id = :complaint_id
                FOR UPDATE
                """
            ),
            {"complaint_id": complaint_id},
        )
    ).mappings().first()
    if complaint_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Complaint not found.")

    if complaint_row["status"] not in ("OPEN", "UNDER_ADMIN_REVIEW"):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot submit seller response when complaint status is {complaint_row['status']}.",
        )

    updated_row = dict(
        (
            await session.execute(
                text(
                    """
                    UPDATE public.order_complaints
                    SET seller_response = :seller_response,
                        updated_at = :ts
                    WHERE id = :complaint_id
                    RETURNING id, order_id, customer_id, seller_id, complaint_type,
                              description, seller_response, status, admin_verdict_notes,
                              resolved_by, resolved_at, created_at, updated_at
                    """
                ),
                {
                    "complaint_id": complaint_id,
                    "seller_response": payload.seller_response,
                    "ts": ts,
                },
            )
        ).mappings().one()
    )

    await _insert_evidence_files(
        session,
        complaint_id=complaint_id,
        cod_discrepancy_id=None,
        uploaded_by=current_user.id,
        validated_files=validated_files,
        ts=ts,
    )

    order_number: str = order["order_number"]
    shop_en: str = order["shop_name_en"]
    shop_ur: str = order["shop_name_ur"]
    event_type = f"COMPLAINT_SELLER_RESPONSE:{complaint_id}:{uuid.uuid4().hex[:12]}"

    await emit_bilingual_notification(
        session,
        order_id=order_id,
        spec=NotificationSpec(
            user_id=order["customer_id"],
            target_role="customer",
            event_type=event_type,
            event_seq=1,
            title_en="Seller Responded to Your Complaint",
            title_ur="دکاندار نے آپ کی شکایت کا جواب دیا ہے",
            body_en=f"{shop_en} responded to your complaint on order {order_number}.",
            body_ur=f"{shop_ur} نے آرڈر {order_number} پر آپ کی شکایت کا جواب دیا ہے۔",
            deep_link_route=f"/orders/{order_id}/complaints/{complaint_id}",
            extra_payload={
                "order_number": order_number,
                "complaint_id": str(complaint_id),
            },
        ),
        now_utc=ts,
    )

    admin_recipients = await _load_active_admin_recipients(session)
    for admin_uid, admin_role in admin_recipients:
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=NotificationSpec(
                user_id=admin_uid,
                target_role=admin_role,
                event_type=event_type,
                event_seq=1,
                title_en="Seller Responded to Complaint",
                title_ur="دکاندار نے شکایت کا جواب جمع کرایا ہے",
                body_en=f"{shop_en} submitted a response on complaint for order {order_number}.",
                body_ur=f"{shop_ur} نے آرڈر {order_number} کی شکایت پر جواب جمع کرایا ہے۔",
                deep_link_route=f"/admin/complaints/{complaint_id}",
                extra_payload={
                    "order_number": order_number,
                    "complaint_id": str(complaint_id),
                },
            ),
            now_utc=ts,
        )

    evidence_items = await _load_evidence_files(session, complaint_id=complaint_id)
    return _serialize_complaint(updated_row, evidence_items)


# ---------------------------------------------------------------------------
# 6. GET /api/v1/disputes/evidence/{evidence_id}/signed-url (DB authorization)
# ---------------------------------------------------------------------------


async def authorize_dispute_evidence_download(
    session: AsyncSession,
    *,
    evidence_id: uuid.UUID,
    current_user: CurrentUser,
) -> str:
    """Verify caller is a party on the linked order or an active admin; return storage_path."""
    row = (
        await session.execute(
            text(
                """
                SELECT e.id,
                       e.storage_path,
                       o.customer_id,
                       o.seller_id
                FROM public.dispute_evidence_files e
                LEFT JOIN public.order_complaints oc ON oc.id = e.complaint_id
                LEFT JOIN public.cod_discrepancies cd ON cd.id = e.cod_discrepancy_id
                JOIN public.orders o ON o.id = COALESCE(oc.order_id, cd.order_id)
                WHERE e.id = :evidence_id
                """
            ),
            {"evidence_id": evidence_id},
        )
    ).mappings().first()

    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Dispute evidence file not found.")

    is_admin = bool(current_user.roles & _ADMIN_ROLES)
    is_customer_party = row["customer_id"] == current_user.id
    is_seller_party = (
        "seller" in current_user.roles
        and current_user.seller_id is not None
        and row["seller_id"] == current_user.seller_id
    )
    if not (is_admin or is_customer_party or is_seller_party):
        raise AppError(
            403,
            "RESOURCE_OWNERSHIP_DENIED",
            "You are not authorized to access this dispute evidence file.",
        )

    return str(row["storage_path"])


# ---------------------------------------------------------------------------
# 7. DELETE /api/v1/disputes/evidence/{evidence_id}
# ---------------------------------------------------------------------------


async def delete_dispute_evidence(
    session: AsyncSession,
    *,
    evidence_id: uuid.UUID,
    current_user: CurrentUser,
) -> DisputeEvidenceDeleteResponse:
    """Delete uploader's evidence row while the parent dispute is still OPEN (`06` §9)."""
    lookup = (
        await session.execute(
            text(
                """
                SELECT e.id,
                       e.complaint_id,
                       e.cod_discrepancy_id,
                       COALESCE(oc.order_id, cd.order_id) AS order_id
                FROM public.dispute_evidence_files e
                LEFT JOIN public.order_complaints oc ON oc.id = e.complaint_id
                LEFT JOIN public.cod_discrepancies cd ON cd.id = e.cod_discrepancy_id
                WHERE e.id = :evidence_id
                """
            ),
            {"evidence_id": evidence_id},
        )
    ).mappings().first()

    if lookup is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Dispute evidence file not found.")

    order_id: uuid.UUID = lookup["order_id"]
    complaint_id: uuid.UUID | None = lookup["complaint_id"]
    cod_discrepancy_id: uuid.UUID | None = lookup["cod_discrepancy_id"]

    # Rank 3 lock on orders FIRST
    await _lock_order_for_update(session, order_id)

    # Lock parent dispute row
    if complaint_id is not None:
        parent = (
            await session.execute(
                text(
                    """
                    SELECT id, status
                    FROM public.order_complaints
                    WHERE id = :complaint_id
                    FOR UPDATE
                    """
                ),
                {"complaint_id": complaint_id},
            )
        ).mappings().first()
        if parent is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Parent complaint not found.")
        parent_open = parent["status"] == "OPEN"
        parent_status = parent["status"]
    else:
        parent = (
            await session.execute(
                text(
                    """
                    SELECT id, status
                    FROM public.cod_discrepancies
                    WHERE id = :cod_discrepancy_id
                    FOR UPDATE
                    """
                ),
                {"cod_discrepancy_id": cod_discrepancy_id},
            )
        ).mappings().first()
        if parent is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Parent COD discrepancy not found.")
        parent_open = parent["status"] == "DISCREPANCY_REPORTED"
        parent_status = parent["status"]

    # Re-fetch evidence row under locks
    ev_row = (
        await session.execute(
            text(
                """
                SELECT id, uploaded_by
                FROM public.dispute_evidence_files
                WHERE id = :evidence_id
                """
            ),
            {"evidence_id": evidence_id},
        )
    ).mappings().first()
    if ev_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Dispute evidence file not found.")

    assert_owner(
        ev_row["uploaded_by"],
        current_user.id,
        "Only the uploader can delete this evidence file.",
    )

    if not parent_open:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Evidence cannot be deleted when parent dispute status is {parent_status}.",
        )

    await session.execute(
        text("DELETE FROM public.dispute_evidence_files WHERE id = :evidence_id"),
        {"evidence_id": evidence_id},
    )

    return DisputeEvidenceDeleteResponse(deleted=True, evidence_id=evidence_id)


# ---------------------------------------------------------------------------
# 8. POST /api/v1/orders/{order_id}/review (`06` §9.1 exact lock order 2 -> 3)
# ---------------------------------------------------------------------------


async def create_order_review(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: ReviewCreateRequest,
    now_utc: datetime | None = None,
) -> ReviewResponse:
    """Create a verified review preserving exact §9.1 lock order: seller_profiles (2) -> orders (3)."""
    ts = _ensure_utc(now_utc)

    # Step 1: Unlocked seller_id lookup
    seller_lookup = (
        await session.execute(
            text("SELECT seller_id FROM public.orders WHERE id = :order_id"),
            {"order_id": order_id},
        )
    ).first()
    if seller_lookup is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")
    seller_id: uuid.UUID = seller_lookup[0]

    # Step 2: Lock seller_profiles FIRST (Rank 2)
    seller_lock = (
        await session.execute(
            text(
                """
                SELECT id
                FROM public.seller_profiles
                WHERE id = :seller_id
                FOR UPDATE
                """
            ),
            {"seller_id": seller_id},
        )
    ).first()
    if seller_lock is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller profile not found.")

    # Step 3: Lock orders SECOND (Rank 3)
    order = (
        await session.execute(
            text(
                """
                SELECT id, customer_id, seller_id, order_status, complaint_open
                FROM public.orders
                WHERE id = :order_id
                FOR UPDATE
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()
    if order is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")

    # Step 4: Post-lock revalidation while holding BOTH locks
    if order["seller_id"] != seller_id:
        raise AppError(409, "INVALID_STATE_TRANSITION", "Order seller mismatch.")

    assert_owner(order["customer_id"], customer_id, "Order does not belong to you.")

    if order["order_status"] != "COMPLETED":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Reviews can only be submitted for COMPLETED orders (current status: {order['order_status']}).",
        )

    if bool(order["complaint_open"]):
        raise AppError(
            409,
            "REVIEW_BLOCKED_COMPLAINT_OPEN",
            "Cannot submit a review while an open complaint exists on this order.",
        )

    existing_review = (
        await session.execute(
            text("SELECT 1 FROM public.reviews WHERE order_id = :order_id"),
            {"order_id": order_id},
        )
    ).first()
    if existing_review is not None:
        raise AppError(
            409,
            "REVIEW_ALREADY_SUBMITTED",
            "A review has already been submitted for this order.",
        )

    # Step 5: Atomic insert + seller rating aggregate update
    review_row = (
        await session.execute(
            text(
                """
                INSERT INTO public.reviews (
                    order_id,
                    customer_id,
                    seller_id,
                    rating,
                    comment_text,
                    image_paths,
                    moderation_status,
                    created_at
                )
                VALUES (
                    :order_id,
                    :customer_id,
                    :seller_id,
                    :rating,
                    :comment_text,
                    CAST(:image_paths AS jsonb),
                    'PUBLISHED',
                    :ts
                )
                RETURNING id, order_id, customer_id, seller_id, rating,
                          comment_text, image_paths, moderation_status, created_at
                """
            ),
            {
                "order_id": order_id,
                "customer_id": customer_id,
                "seller_id": seller_id,
                "rating": payload.rating,
                "comment_text": payload.comment_text,
                "image_paths": json.dumps(payload.image_paths),
                "ts": ts,
            },
        )
    ).mappings().one()

    await session.execute(
        text(
            """
            UPDATE public.seller_profiles
            SET rating_count = rating_count + 1,
                rating_sum = rating_sum + :rating,
                updated_at = :ts
            WHERE id = :seller_id
            """
        ),
        {
            "seller_id": seller_id,
            "rating": payload.rating,
            "ts": ts,
        },
    )

    return ReviewResponse(
        id=review_row["id"],
        order_id=review_row["order_id"],
        customer_id=review_row["customer_id"],
        seller_id=review_row["seller_id"],
        rating=int(review_row["rating"]),
        comment_text=review_row["comment_text"],
        image_paths=list(review_row["image_paths"] or []),
        moderation_status=review_row["moderation_status"],
        created_at=review_row["created_at"],
    )
