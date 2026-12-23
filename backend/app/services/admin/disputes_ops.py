"""Admin services for Order Escalations, Complaints, COD Discrepancies, Failed Handovers, and Moderation (`06` §10)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.errors import AppError
from app.schemas.admin import (
    CodDiscrepancyResolveRequest,
    CodDiscrepancyResolveResponse,
    ComplaintResolveRequest,
    ComplaintResolveResponse,
    FailedHandoverVerifyRequest,
    FailedHandoverVerifyResponse,
    ModerationActionCreateRequest,
    ModerationActionResponse,
    OrderEscalationItem,
    PrepCancelResolveRequest,
    PrepCancelResolveResponse,
)
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.services.admin.audit import record_admin_audit_log, resolve_admin_role
from app.services.cod_trust import (
    compute_customers_cod_trust_batch,
    load_cod_trust_settings,
)
from app.services.order_events import (
    NotificationSpec,
    emit_bilingual_notification,
    emit_entity_notification,
    emit_order_event,
)
from app.services.orders.stock import restore_order_stock

_TWO_DP = Decimal("0.01")
_SUPER_ADMIN_ONLY_MODERATION: frozenset[str] = frozenset(
    {"INDEFINITE_SUSPENSION", "PERMANENT_BAN"}
)


def _q2(val: Decimal | str | int) -> Decimal:
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# 4. GET /api/v1/admin/orders/escalations
# ---------------------------------------------------------------------------


async def list_order_escalations(
    session: AsyncSession,
    *,
    limit: int = 30,
    offset: int = 0,
) -> PaginatedResponse[OrderEscalationItem]:
    """List `ADMIN_ESCALATED` orders ordered by `OP03_PREP_CANCEL_ADMIN.run_at ASC`."""
    total = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.orders
                    WHERE order_status = 'ADMIN_ESCALATED'
                    """
                )
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                """
                SELECT
                    o.id AS order_id,
                    o.order_number,
                    o.customer_id,
                    o.seller_id,
                    o.fulfilment_type,
                    o.order_status,
                    o.prep_cancel_origin_state,
                    o.prep_cancel_requested_at,
                    o.total_cod_due_pkr,
                    sj.run_at AS sla_deadline_at,
                    o.created_at
                FROM public.orders o
                LEFT JOIN public.scheduled_jobs sj
                  ON sj.order_id = o.id
                 AND sj.job_type = 'OP03_PREP_CANCEL_ADMIN'
                 AND sj.status = 'PENDING'
                WHERE o.order_status = 'ADMIN_ESCALATED'
                ORDER BY sj.run_at ASC NULLS LAST, o.prep_cancel_requested_at ASC NULLS LAST, o.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"limit": limit, "offset": offset},
        )
    ).mappings().all()

    items = [
        OrderEscalationItem(
            order_id=r["order_id"],
            order_number=r["order_number"],
            customer_id=r["customer_id"],
            seller_id=r["seller_id"],
            fulfilment_type=r["fulfilment_type"],
            order_status=r["order_status"],
            prep_cancel_origin_state=r["prep_cancel_origin_state"],
            prep_cancel_requested_at=r["prep_cancel_requested_at"],
            total_cod_due_pkr=_q2(r["total_cod_due_pkr"]),
            sla_deadline_at=r["sla_deadline_at"],
            created_at=r["created_at"],
        )
        for r in rows
    ]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


# ---------------------------------------------------------------------------
# 5. POST /api/v1/admin/orders/{order_id}/prep-cancel/resolve
# ---------------------------------------------------------------------------


async def resolve_prep_cancel_escalation(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: PrepCancelResolveRequest,
    now_utc: datetime | None = None,
) -> PrepCancelResolveResponse:
    """Resolve an `ADMIN_ESCALATED` prep-cancel request preserving lock order `3 -> 4 -> 5 -> 6`."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    # Rank 3 lock: orders FOR UPDATE
    order = (
        await session.execute(
            text(
                """
                SELECT
                    o.id,
                    o.order_number,
                    o.customer_id,
                    o.seller_id,
                    o.fulfilment_type,
                    o.order_status,
                    o.payment_status,
                    o.delivery_status,
                    o.prep_cancel_origin_state,
                    o.stock_reserved_at,
                    o.stock_restored_at,
                    sp.user_id AS seller_user_id
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                WHERE o.id = :order_id
                FOR UPDATE OF o
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if order is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")

    if order["order_status"] != "ADMIN_ESCALATED":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Order is not in ADMIN_ESCALATED state.",
            details={"current_order_status": order["order_status"]},
        )

    old_order_status = order["order_status"]
    old_payment_status = order["payment_status"]
    old_delivery_status = order["delivery_status"]
    stock_restored = False
    paused_seconds_added = 0

    if payload.decision == "APPROVE_CANCEL":
        new_order_status = "CANCELLED"
        new_payment_status = "NOT_APPLICABLE_CANCELLED"
        new_delivery_status = "NOT_FULFILLED_CANCELLED"
        reason_code = "CUS_PREP_CANCEL_APPROVED"

        # Rank 4 lock: cancel OP03_PREP_CANCEL_ADMIN (and any other pending jobs on order)
        # Executed inside emit_order_event BEFORE Rank 5/6 stock restore!
        # Wait: let's cancel jobs first (Rank 4), then restore stock (Rank 5 -> 6), then update order & emit history/notifs.
        from app.services.order_events import cancel_pending_jobs

        await cancel_pending_jobs(
            session,
            order_id=order_id,
            job_types=("OP03_PREP_CANCEL_ADMIN", "OP03_PREP_CANCEL_SELLER", "OP07_MISSED_SLOT_CHECK"),
            now_utc=ts,
        )

        # Rank 5 -> 6: restore reserved stock strictly 1-to-1
        stock_restored_at = order["stock_restored_at"]
        if order["stock_reserved_at"] is not None and order["stock_restored_at"] is None:
            await restore_order_stock(
                session,
                order_id=order_id,
                seller_id=order["seller_id"],
                now_utc=ts,
            )
            stock_restored_at = ts
            stock_restored = True

        await session.execute(
            text(
                """
                UPDATE public.orders
                SET order_status = :order_status,
                    payment_status = :payment_status,
                    delivery_status = :delivery_status,
                    cancellation_actor = 'ADMIN',
                    cancellation_reason_code = :reason_code,
                    cancellation_note = :note,
                    cancelled_at = :ts,
                    stock_restored_at = :stock_restored_at,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {
                "order_status": new_order_status,
                "payment_status": new_payment_status,
                "delivery_status": new_delivery_status,
                "reason_code": reason_code,
                "note": payload.reason,
                "ts": ts,
                "stock_restored_at": stock_restored_at,
                "order_id": order_id,
            },
        )

        await session.execute(
            text(
                """
                UPDATE public.order_monitor_states
                SET escalation_paused_at = NULL,
                    updated_at = :ts
                WHERE order_id = :order_id
                """
            ),
            {"order_id": order_id, "ts": ts},
        )

        notifications = (
            NotificationSpec(
                user_id=order["customer_id"],
                target_role="customer",
                event_type="ADMIN_PREP_CANCEL_APPROVED",
                event_seq=1,
                title_en="Cancellation Request Approved",
                title_ur="منسوخی کی درخواست منظور ہوگئی",
                body_en=f"Admin approved cancellation for order {order['order_number']}.",
                body_ur=f"ایڈمن نے آرڈر {order['order_number']} کی منسوخی منظور کر لی ہے۔",
                deep_link_route=f"/orders/{order_id}",
            ),
            NotificationSpec(
                user_id=order["seller_user_id"],
                target_role="seller",
                event_type="ADMIN_PREP_CANCEL_APPROVED",
                event_seq=1,
                title_en="Order Cancelled by Admin",
                title_ur="ایڈمن کی جانب سے آرڈر منسوخ",
                body_en=f"Admin approved customer cancellation for order {order['order_number']}. Stock restored.",
                body_ur=f"ایڈمن نے آرڈر {order['order_number']} منسوخ کر دیا ہے۔ اسٹاک بحال کر دیا گیا ہے۔",
                deep_link_route=f"/seller/orders/{order_id}",
            ),
        )

        await emit_order_event(
            session,
            order_id=order_id,
            from_order_status=old_order_status,
            to_order_status=new_order_status,
            from_payment_status=old_payment_status,
            to_payment_status=new_payment_status,
            from_delivery_status=old_delivery_status,
            to_delivery_status=new_delivery_status,
            actor_user_id=admin_user.id,
            actor_role=admin_role,
            reason_code=reason_code,
            note=payload.reason,
            notifications=notifications,
            now_utc=ts,
        )

        audit_log_id = await record_admin_audit_log(
            session,
            admin_user_id=admin_user.id,
            admin_role=admin_role,
            action_type="PREP_CANCEL_APPROVE",
            target_entity_type="orders",
            target_entity_id=order_id,
            before_json={"order_status": old_order_status},
            after_json={
                "order_status": new_order_status,
                "cancellation_reason_code": reason_code,
                "stock_restored": stock_restored,
            },
            reason=payload.reason,
            now_utc=ts,
        )

        return PrepCancelResolveResponse(
            order_id=order_id,
            order_status=new_order_status,
            payment_status=new_payment_status,
            delivery_status=new_delivery_status,
            cancellation_reason_code=reason_code,
            stock_restored=stock_restored,
            paused_seconds_added=0,
            audit_log_id=audit_log_id,
        )

    # DENY_CANCEL -> return strictly to prep_cancel_origin_state
    origin_state = order["prep_cancel_origin_state"]
    if origin_state not in ("PREPARING", "READY_FOR_PICKUP"):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Order has no valid prep_cancel_origin_state to resume.",
            details={"prep_cancel_origin_state": origin_state},
        )

    new_order_status = origin_state
    new_payment_status = old_payment_status
    new_delivery_status = (
        "AWAITING_PICKUP" if origin_state == "READY_FOR_PICKUP" else old_delivery_status
    )

    # Compute elapsed pause duration from order_monitor_states
    monitor = (
        await session.execute(
            text(
                """
                SELECT escalation_paused_at, preparing_paused_seconds, pickup_paused_seconds
                FROM public.order_monitor_states
                WHERE order_id = :order_id
                FOR UPDATE
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if monitor is not None and monitor["escalation_paused_at"] is not None:
        elapsed = int((ts - monitor["escalation_paused_at"]).total_seconds())
        paused_seconds_added = max(0, elapsed)
        if origin_state == "PREPARING":
            await session.execute(
                text(
                    """
                    UPDATE public.order_monitor_states
                    SET escalation_paused_at = NULL,
                        preparing_paused_seconds = preparing_paused_seconds + :added,
                        updated_at = :ts
                    WHERE order_id = :order_id
                    """
                ),
                {"added": paused_seconds_added, "ts": ts, "order_id": order_id},
            )
        else:
            await session.execute(
                text(
                    """
                    UPDATE public.order_monitor_states
                    SET escalation_paused_at = NULL,
                        pickup_paused_seconds = pickup_paused_seconds + :added,
                        updated_at = :ts
                    WHERE order_id = :order_id
                    """
                ),
                {"added": paused_seconds_added, "ts": ts, "order_id": order_id},
            )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET order_status = :order_status,
                delivery_status = :delivery_status,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "order_status": new_order_status,
            "delivery_status": new_delivery_status,
            "ts": ts,
            "order_id": order_id,
        },
    )

    # AC-6.3: Notify BOTH Customer and Seller
    notifications = (
        NotificationSpec(
            user_id=order["customer_id"],
            target_role="customer",
            event_type="ADMIN_PREP_CANCEL_DENIED",
            event_seq=1,
            title_en="Cancellation Request Denied",
            title_ur="منسوخی کی درخواست مسترد ہوگئی",
            body_en=f"Admin denied cancellation for order {order['order_number']}. Order resumed in {new_order_status}.",
            body_ur=f"ایڈمن نے آرڈر {order['order_number']} کی منسوخی مسترد کر دی ہے۔ آرڈر دوبارہ جاری ہے۔",
            deep_link_route=f"/orders/{order_id}",
        ),
        NotificationSpec(
            user_id=order["seller_user_id"],
            target_role="seller",
            event_type="ADMIN_PREP_CANCEL_DENIED",
            event_seq=1,
            title_en="Cancellation Denied — Resume Order",
            title_ur="منسوخی مسترد — آرڈر جاری رکھیں",
            body_en=f"Admin denied cancellation for order {order['order_number']}. Please proceed from {new_order_status}.",
            body_ur=f"ایڈمن نے آرڈر {order['order_number']} کی منسوخی مسترد کر دی ہے۔ براہ کرم آرڈر جاری رکھیں۔",
            deep_link_route=f"/seller/orders/{order_id}",
        ),
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=old_order_status,
        to_order_status=new_order_status,
        from_payment_status=old_payment_status,
        to_payment_status=new_payment_status,
        from_delivery_status=old_delivery_status,
        to_delivery_status=new_delivery_status,
        actor_user_id=admin_user.id,
        actor_role=admin_role,
        reason_code=None,
        note=payload.reason,
        notifications=notifications,
        cancel_job_types=("OP03_PREP_CANCEL_ADMIN",),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="PREP_CANCEL_DENY",
        target_entity_type="orders",
        target_entity_id=order_id,
        before_json={"order_status": old_order_status},
        after_json={
            "order_status": new_order_status,
            "paused_seconds_added": paused_seconds_added,
        },
        reason=payload.reason,
        now_utc=ts,
    )

    return PrepCancelResolveResponse(
        order_id=order_id,
        order_status=new_order_status,
        payment_status=new_payment_status,
        delivery_status=new_delivery_status,
        cancellation_reason_code=None,
        stock_restored=False,
        paused_seconds_added=paused_seconds_added,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 6-7. Admin Complaints
# ---------------------------------------------------------------------------


async def fetch_admin_complaints_raw(
    session: AsyncSession,
    *,
    status_filter: str | None = None,
    limit: int = 30,
    offset: int = 0,
) -> tuple[int, list[dict[str, Any]], dict[uuid.UUID, list[dict[str, Any]]]]:
    """Fetch complaints + order snapshots + evidence rows (commit before signing URLs)."""
    allowed = (
        "OPEN",
        "UNDER_ADMIN_REVIEW",
        "RESOLVED_DISMISSED",
        "RESOLVED_SELLER_REMEDY",
        "RESOLVED_SELLER_HOLD",
    )
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    where_clause = ""
    if status_filter is not None:
        if status_filter not in allowed:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Invalid complaint status filter.",
                details={"allowed": list(allowed)},
            )
        where_clause = "WHERE oc.status = :status_filter"
        params["status_filter"] = status_filter

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.order_complaints oc {where_clause}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT
                    oc.id,
                    oc.order_id,
                    o.order_number,
                    o.order_status,
                    o.total_cod_due_pkr,
                    oc.customer_id,
                    oc.seller_id,
                    oc.complaint_type,
                    oc.description,
                    oc.seller_response,
                    oc.status,
                    oc.admin_verdict_notes,
                    oc.resolved_by,
                    oc.resolved_at,
                    oc.created_at
                FROM public.order_complaints oc
                JOIN public.orders o ON o.id = oc.order_id
                {where_clause}
                ORDER BY oc.created_at ASC, oc.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    complaint_ids = [r["id"] for r in rows]
    evidence_by_complaint: dict[uuid.UUID, list[dict[str, Any]]] = {}
    if complaint_ids:
        ev_rows = (
            await session.execute(
                text(
                    """
                    SELECT id, complaint_id, uploaded_by, storage_path, mime_type, file_size_bytes, created_at
                    FROM public.dispute_evidence_files
                    WHERE complaint_id = ANY(:ids)
                    ORDER BY created_at ASC, id ASC
                    """
                ),
                {"ids": complaint_ids},
            )
        ).mappings().all()
        for ev in ev_rows:
            evidence_by_complaint.setdefault(ev["complaint_id"], []).append(dict(ev))

    return total, [dict(r) for r in rows], evidence_by_complaint


async def resolve_admin_complaint(
    session: AsyncSession,
    *,
    complaint_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: ComplaintResolveRequest,
    now_utc: datetime | None = None,
) -> ComplaintResolveResponse:
    """Resolve complaint with lock order `2 -> 3` (`seller_profiles` -> `orders` -> `order_complaints`)."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    # Unlocked lookup to enforce canonical Rank 2 -> Rank 3 lock order
    pre = (
        await session.execute(
            text(
                """
                SELECT order_id, seller_id, customer_id
                FROM public.order_complaints
                WHERE id = :complaint_id
                """
            ),
            {"complaint_id": complaint_id},
        )
    ).mappings().first()

    if pre is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Complaint not found.")

    seller_id: uuid.UUID = pre["seller_id"]
    order_id: uuid.UUID = pre["order_id"]

    # Rank 2 lock: seller_profiles FOR UPDATE
    seller = (
        await session.execute(
            text(
                """
                SELECT id, user_id, verification_status, deleted_at, anonymized_at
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

    # Rank 3 lock: orders FOR UPDATE
    order = (
        await session.execute(
            text(
                """
                SELECT id, order_number, customer_id, seller_id, complaint_open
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

    complaint = (
        await session.execute(
            text(
                """
                SELECT id, status, complaint_type
                FROM public.order_complaints
                WHERE id = :complaint_id
                FOR UPDATE
                """
            ),
            {"complaint_id": complaint_id},
        )
    ).mappings().first()

    if complaint is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Complaint not found.")

    if complaint["status"] not in ("OPEN", "UNDER_ADMIN_REVIEW"):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Complaint has already been resolved.",
            details={"current_status": complaint["status"]},
        )

    old_complaint_status = complaint["status"]
    old_seller_status = seller["verification_status"]

    await session.execute(
        text(
            """
            UPDATE public.order_complaints
            SET status = :verdict,
                admin_verdict_notes = :notes,
                resolved_by = :resolved_by,
                resolved_at = :ts,
                updated_at = :ts
            WHERE id = :complaint_id
            """
        ),
        {
            "verdict": payload.verdict,
            "notes": payload.notes,
            "resolved_by": admin_user.id,
            "ts": ts,
            "complaint_id": complaint_id,
        },
    )

    # Re-check remaining open complaints on order
    remaining_open = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.order_complaints
                    WHERE order_id = :order_id
                      AND status IN ('OPEN', 'UNDER_ADMIN_REVIEW')
                    """
                ),
                {"order_id": order_id},
            )
        ).scalar_one()
    )

    new_complaint_open = remaining_open > 0
    if bool(order["complaint_open"]) != new_complaint_open:
        await session.execute(
            text(
                """
                UPDATE public.orders
                SET complaint_open = :complaint_open,
                    updated_at = :ts
                WHERE id = :order_id
                """
            ),
            {"complaint_open": new_complaint_open, "ts": ts, "order_id": order_id},
        )

    new_seller_status = old_seller_status
    moderation_action_id: uuid.UUID | None = None

    if payload.verdict == "RESOLVED_SELLER_HOLD":
        can_hold_seller = (
            seller["anonymized_at"] is None
            and seller["deleted_at"] is None
            and old_seller_status != "SUSPENDED"
        )
        if can_hold_seller:
            new_seller_status = "ON_HOLD"
            await session.execute(
                text(
                    """
                    UPDATE public.seller_profiles
                    SET verification_status = 'ON_HOLD',
                        updated_at = :ts
                    WHERE id = :seller_id
                    """
                ),
                {"ts": ts, "seller_id": seller_id},
            )
        moderation_action_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.moderation_actions (
                        target_user_id,
                        target_seller_id,
                        trigger_source,
                        action_type,
                        is_active,
                        reason,
                        acted_by,
                        acted_by_role,
                        created_at
                    )
                    VALUES (
                        :target_user_id,
                        :target_seller_id,
                        'COMPLAINT_VERDICT',
                        'TEMP_SELLER_HOLD',
                        :is_active,
                        :reason,
                        :acted_by,
                        :acted_by_role,
                        :ts
                    )
                    RETURNING id
                    """
                ),
                {
                    "target_user_id": seller["user_id"],
                    "target_seller_id": seller_id,
                    "is_active": can_hold_seller,
                    "reason": payload.notes,
                    "acted_by": admin_user.id,
                    "acted_by_role": admin_role,
                    "ts": ts,
                },
            )
        ).scalar_one()
    elif payload.issue_formal_warning:
        moderation_action_id = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.moderation_actions (
                        target_user_id,
                        target_seller_id,
                        trigger_source,
                        action_type,
                        is_active,
                        reason,
                        acted_by,
                        acted_by_role,
                        created_at
                    )
                    VALUES (
                        :target_user_id,
                        :target_seller_id,
                        'COMPLAINT_VERDICT',
                        'FORMAL_WARNING',
                        TRUE,
                        :reason,
                        :acted_by,
                        :acted_by_role,
                        :ts
                    )
                    RETURNING id
                    """
                ),
                {
                    "target_user_id": seller["user_id"],
                    "target_seller_id": seller_id,
                    "reason": payload.notes,
                    "acted_by": admin_user.id,
                    "acted_by_role": admin_role,
                    "ts": ts,
                },
            )
        ).scalar_one()

    # Notify customer & seller
    await emit_entity_notification(
        session,
        entity_type="order_complaint",
        entity_id=complaint_id,
        order_id=order_id,
        spec=NotificationSpec(
            user_id=order["customer_id"],
            target_role="customer",
            event_type=f"COMPLAINT_{payload.verdict}",
            event_seq=1,
            title_en="Complaint Resolved",
            title_ur="شکایت حل ہوگئی",
            body_en=f"Your complaint for order {order['order_number']} was resolved ({payload.verdict}).",
            body_ur=f"آرڈر {order['order_number']} پر آپ کی شکایت حل کر دی گئی ہے۔",
            deep_link_route=f"/orders/{order_id}",
        ),
        now_utc=ts,
    )
    await emit_entity_notification(
        session,
        entity_type="order_complaint",
        entity_id=complaint_id,
        order_id=order_id,
        spec=NotificationSpec(
            user_id=seller["user_id"],
            target_role="seller",
            event_type=f"COMPLAINT_{payload.verdict}",
            event_seq=1,
            title_en="Complaint Verdict Issued",
            title_ur="شکایت کا فیصلہ جاری ہوگیا",
            body_en=f"Complaint for order {order['order_number']} was resolved ({payload.verdict}).",
            body_ur=f"آرڈر {order['order_number']} کی شکایت کا فیصلہ جاری ہو گیا ہے۔",
            deep_link_route=f"/seller/orders/{order_id}",
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="COMPLAINT_RESOLVED",
        target_entity_type="order_complaints",
        target_entity_id=complaint_id,
        before_json={
            "status": old_complaint_status,
            "order_complaint_open": bool(order["complaint_open"]),
            "seller_verification_status": old_seller_status,
        },
        after_json={
            "status": payload.verdict,
            "order_complaint_open": new_complaint_open,
            "seller_verification_status": new_seller_status,
            "moderation_action_id": moderation_action_id,
        },
        reason=payload.notes,
        now_utc=ts,
    )

    return ComplaintResolveResponse(
        complaint_id=complaint_id,
        order_id=order_id,
        status=payload.verdict,
        order_complaint_open=new_complaint_open,
        seller_verification_status=new_seller_status,
        moderation_action_id=moderation_action_id,
        resolved_by=admin_user.id,
        resolved_at=ts,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 8-9. Admin COD Discrepancies
# ---------------------------------------------------------------------------


async def fetch_admin_cod_discrepancies_raw(
    session: AsyncSession,
    *,
    status_filter: str | None = None,
    limit: int = 30,
    offset: int = 0,
) -> tuple[int, list[dict[str, Any]], dict[uuid.UUID, list[dict[str, Any]]]]:
    """Fetch COD discrepancies + evidence rows (commit before signing URLs)."""
    allowed = (
        "DISCREPANCY_REPORTED",
        "UNDER_ADMIN_INVESTIGATION",
        "RESOLVED_ADJUSTED",
        "RESOLVED_CONFIRMED",
    )
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if status_filter is not None:
        if status_filter not in allowed:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Invalid COD discrepancy status filter.",
                details={"allowed": list(allowed)},
            )
        where_clause = "WHERE cd.status = :status_filter"
        params["status_filter"] = status_filter
    else:
        where_clause = "WHERE cd.status IN ('DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION')"

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.cod_discrepancies cd {where_clause}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT
                    cd.id,
                    cd.order_id,
                    o.order_number,
                    o.order_status,
                    o.payment_status,
                    o.customer_id,
                    o.seller_id,
                    cd.reported_by,
                    cd.reported_by_role,
                    cd.expected_cash_pkr,
                    cd.claimed_cash_pkr,
                    cd.description,
                    cd.status,
                    cd.admin_adjusted_cash_pkr,
                    cd.admin_verdict_notes,
                    cd.resolved_by,
                    cd.resolved_at,
                    cd.created_at
                FROM public.cod_discrepancies cd
                JOIN public.orders o ON o.id = cd.order_id
                {where_clause}
                ORDER BY cd.created_at ASC, cd.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    disc_ids = [r["id"] for r in rows]
    evidence_by_disc: dict[uuid.UUID, list[dict[str, Any]]] = {}
    if disc_ids:
        ev_rows = (
            await session.execute(
                text(
                    """
                    SELECT id, cod_discrepancy_id, uploaded_by, storage_path, mime_type, file_size_bytes, created_at
                    FROM public.dispute_evidence_files
                    WHERE cod_discrepancy_id = ANY(:ids)
                    ORDER BY created_at ASC, id ASC
                    """
                ),
                {"ids": disc_ids},
            )
        ).mappings().all()
        for ev in ev_rows:
            evidence_by_disc.setdefault(ev["cod_discrepancy_id"], []).append(dict(ev))

    return total, [dict(r) for r in rows], evidence_by_disc


async def resolve_admin_cod_discrepancy(
    session: AsyncSession,
    *,
    discrepancy_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: CodDiscrepancyResolveRequest,
    now_utc: datetime | None = None,
) -> CodDiscrepancyResolveResponse:
    """Lock `orders` (Rank 3) -> `cod_discrepancies`, update both atomically, record history + audit + notifs."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    pre = (
        await session.execute(
            text("SELECT order_id FROM public.cod_discrepancies WHERE id = :id"),
            {"id": discrepancy_id},
        )
    ).mappings().first()

    if pre is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "COD discrepancy not found.")

    order_id: uuid.UUID = pre["order_id"]

    # Rank 3 lock: orders FOR UPDATE
    order = (
        await session.execute(
            text(
                """
                SELECT
                    o.id,
                    o.order_number,
                    o.customer_id,
                    o.seller_id,
                    o.order_status,
                    o.payment_status,
                    o.delivery_status,
                    o.collected_cash_pkr,
                    sp.user_id AS seller_user_id
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                WHERE o.id = :order_id
                FOR UPDATE OF o
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if order is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")

    disc = (
        await session.execute(
            text(
                """
                SELECT id, status, expected_cash_pkr, claimed_cash_pkr
                FROM public.cod_discrepancies
                WHERE id = :id
                FOR UPDATE
                """
            ),
            {"id": discrepancy_id},
        )
    ).mappings().first()

    if disc is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "COD discrepancy not found.")

    if disc["status"] not in ("DISCREPANCY_REPORTED", "UNDER_ADMIN_INVESTIGATION"):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "COD discrepancy has already been resolved.",
            details={"current_status": disc["status"]},
        )

    old_disc_status = disc["status"]
    old_payment_status = order["payment_status"]
    new_payment_status = payload.verdict

    if payload.verdict == "RESOLVED_ADJUSTED":
        if payload.admin_adjusted_cash_pkr is None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "admin_adjusted_cash_pkr is required when verdict is RESOLVED_ADJUSTED.",
            )
        new_collected_cash = _q2(payload.admin_adjusted_cash_pkr)
        adjusted_cash = new_collected_cash
    else:
        adjusted_cash = None
        new_collected_cash = (
            _q2(order["collected_cash_pkr"])
            if order["collected_cash_pkr"] is not None
            else _q2(disc["expected_cash_pkr"])
        )

    await session.execute(
        text(
            """
            UPDATE public.cod_discrepancies
            SET status = :verdict,
                admin_adjusted_cash_pkr = :adjusted_cash,
                admin_verdict_notes = :notes,
                resolved_by = :resolved_by,
                resolved_at = :ts,
                updated_at = :ts
            WHERE id = :id
            """
        ),
        {
            "verdict": payload.verdict,
            "adjusted_cash": adjusted_cash,
            "notes": payload.notes,
            "resolved_by": admin_user.id,
            "ts": ts,
            "id": discrepancy_id,
        },
    )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET payment_status = :payment_status,
                collected_cash_pkr = :collected_cash_pkr,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "payment_status": new_payment_status,
            "collected_cash_pkr": new_collected_cash,
            "ts": ts,
            "order_id": order_id,
        },
    )

    notifications = (
        NotificationSpec(
            user_id=order["customer_id"],
            target_role="customer",
            event_type=f"COD_DISCREPANCY_{payload.verdict}",
            event_seq=1,
            title_en="COD Discrepancy Resolved",
            title_ur="نقد رقم کا تنازعہ حل ہوگیا",
            body_en=f"COD discrepancy for order {order['order_number']} resolved ({payload.verdict}).",
            body_ur=f"آرڈر {order['order_number']} کی نقد رقم کا تنازعہ حل کر دیا گیا ہے۔",
            deep_link_route=f"/orders/{order_id}",
        ),
        NotificationSpec(
            user_id=order["seller_user_id"],
            target_role="seller",
            event_type=f"COD_DISCREPANCY_{payload.verdict}",
            event_seq=1,
            title_en="COD Discrepancy Resolved",
            title_ur="نقد رقم کا تنازعہ حل ہوگیا",
            body_en=f"COD discrepancy for order {order['order_number']} resolved ({payload.verdict}).",
            body_ur=f"آرڈر {order['order_number']} کی نقد رقم کا تنازعہ حل کر دیا گیا ہے۔",
            deep_link_route=f"/seller/orders/{order_id}",
        ),
    )

    await emit_order_event(
        session,
        order_id=order_id,
        from_order_status=order["order_status"],
        to_order_status=order["order_status"],
        from_payment_status=old_payment_status,
        to_payment_status=new_payment_status,
        from_delivery_status=order["delivery_status"],
        to_delivery_status=order["delivery_status"],
        actor_user_id=admin_user.id,
        actor_role=admin_role,
        note=payload.notes,
        notifications=notifications,
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="COD_DISCREPANCY_RESOLVED",
        target_entity_type="cod_discrepancies",
        target_entity_id=discrepancy_id,
        before_json={
            "status": old_disc_status,
            "order_payment_status": old_payment_status,
            "collected_cash_pkr": str(order["collected_cash_pkr"]) if order["collected_cash_pkr"] is not None else None,
        },
        after_json={
            "status": payload.verdict,
            "order_payment_status": new_payment_status,
            "collected_cash_pkr": str(new_collected_cash),
            "admin_adjusted_cash_pkr": str(adjusted_cash) if adjusted_cash is not None else None,
        },
        reason=payload.notes,
        now_utc=ts,
    )

    return CodDiscrepancyResolveResponse(
        discrepancy_id=discrepancy_id,
        order_id=order_id,
        status=payload.verdict,
        order_payment_status=new_payment_status,
        collected_cash_pkr=new_collected_cash,
        admin_adjusted_cash_pkr=adjusted_cash,
        resolved_by=admin_user.id,
        resolved_at=ts,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 10-11. Failed Handovers (OP-09)
# ---------------------------------------------------------------------------


async def fetch_pending_failed_handovers_raw(
    session: AsyncSession,
    *,
    limit: int = 30,
    offset: int = 0,
    now_utc: datetime | None = None,
) -> tuple[int, list[dict[str, Any]]]:
    """Fetch `FAILED_HANDOVER` orders with `failed_handover_admin_status = 'PENDING_REVIEW'` and batch-compute trust."""
    total = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.orders
                    WHERE order_status = 'FAILED_HANDOVER'
                      AND failed_handover_admin_status = 'PENDING_REVIEW'
                    """
                )
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                """
                SELECT
                    id AS order_id,
                    order_number,
                    customer_id,
                    seller_id,
                    fulfilment_type,
                    total_cod_due_pkr,
                    failed_handover_at,
                    failed_handover_reason,
                    failed_handover_evidence_note,
                    failed_handover_image_path,
                    failed_handover_admin_status,
                    created_at
                FROM public.orders
                WHERE order_status = 'FAILED_HANDOVER'
                  AND failed_handover_admin_status = 'PENDING_REVIEW'
                ORDER BY failed_handover_at ASC NULLS LAST, id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"limit": limit, "offset": offset},
        )
    ).mappings().all()

    row_dicts = [dict(r) for r in rows]
    trust_map = await compute_customers_cod_trust_batch(
        session,
        [r["customer_id"] for r in row_dicts],
        now=now_utc,
    )
    for r in row_dicts:
        r["customer_trust"] = trust_map[r["customer_id"]].to_schema()

    return total, row_dicts


async def verify_failed_handover(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    admin_user: CurrentUser,
    payload: FailedHandoverVerifyRequest,
    now_utc: datetime | None = None,
) -> FailedHandoverVerifyResponse:
    """Lock `user_profiles` (customer, Rank 1) FIRST -> `orders` (Rank 3), verify OP-09 count, never auto-ban."""
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    # Unlocked lookup of customer_id to enforce Rank 1 -> Rank 3 lock order
    pre = (
        await session.execute(
            text("SELECT customer_id FROM public.orders WHERE id = :order_id"),
            {"order_id": order_id},
        )
    ).mappings().first()

    if pre is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")

    customer_id: uuid.UUID = pre["customer_id"]

    # Rank 1 lock: user_profiles FOR UPDATE
    customer = (
        await session.execute(
            text(
                """
                SELECT id, failed_handover_review_needed, is_restricted, restriction_until
                FROM public.user_profiles
                WHERE id = :customer_id
                FOR UPDATE
                """
            ),
            {"customer_id": customer_id},
        )
    ).mappings().first()

    if customer is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Customer profile not found.")

    # Rank 3 lock: orders FOR UPDATE
    order = (
        await session.execute(
            text(
                """
                SELECT
                    o.id,
                    o.order_number,
                    o.customer_id,
                    o.seller_id,
                    o.order_status,
                    o.failed_handover_admin_status,
                    o.failed_handover_at,
                    sp.user_id AS seller_user_id
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                WHERE o.id = :order_id
                FOR UPDATE OF o
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if order is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")

    if order["order_status"] != "FAILED_HANDOVER" or order["failed_handover_admin_status"] != "PENDING_REVIEW":
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Order is not a pending FAILED_HANDOVER review.",
            details={
                "order_status": order["order_status"],
                "failed_handover_admin_status": order["failed_handover_admin_status"],
            },
        )

    await session.execute(
        text(
            """
            UPDATE public.orders
            SET failed_handover_admin_status = :verdict,
                failed_handover_verified_by = :verified_by,
                failed_handover_verified_at = :ts,
                updated_at = :ts
            WHERE id = :order_id
            """
        ),
        {
            "verdict": payload.verdict,
            "verified_by": admin_user.id,
            "ts": ts,
            "order_id": order_id,
        },
    )

    window_start = ts - timedelta(days=30)
    rolling_count = int(
        (
            await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.orders
                    WHERE customer_id = :customer_id
                      AND order_status = 'FAILED_HANDOVER'
                      AND failed_handover_admin_status = 'VERIFIED_CUSTOMER_CAUSED'
                      AND failed_handover_at >= :window_start
                    """
                ),
                {"customer_id": customer_id, "window_start": window_start},
            )
        ).scalar_one()
    )

    cod_settings = await load_cod_trust_settings(session)
    review_needed = bool(customer["failed_handover_review_needed"])
    auto_restricted = False
    effective_restriction_until: datetime | None = None
    moderation_action_id: uuid.UUID | None = None

    if (
        payload.verdict == "VERIFIED_CUSTOMER_CAUSED"
        and rolling_count >= cod_settings.cod_auto_restrict_strikes
    ):
        review_needed = True
        auto_restricted = True
        restrict_days = cod_settings.cod_auto_restrict_days
        new_until = ts + timedelta(days=restrict_days)

        already_indefinite = (
            bool(customer["is_restricted"]) and customer["restriction_until"] is None
        )
        if already_indefinite:
            effective_restriction_until = None
            await session.execute(
                text(
                    """
                    UPDATE public.user_profiles
                    SET failed_handover_review_needed = TRUE,
                        is_restricted = TRUE,
                        updated_at = :ts
                    WHERE id = :customer_id
                    """
                ),
                {"ts": ts, "customer_id": customer_id},
            )
        else:
            existing_until: datetime | None = customer["restriction_until"]
            effective_restriction_until = (
                max(existing_until, new_until) if existing_until is not None else new_until
            )
            await session.execute(
                text(
                    """
                    UPDATE public.user_profiles
                    SET failed_handover_review_needed = TRUE,
                        is_restricted = TRUE,
                        restriction_until = :restriction_until,
                        updated_at = :ts
                    WHERE id = :customer_id
                    """
                ),
                {
                    "restriction_until": effective_restriction_until,
                    "ts": ts,
                    "customer_id": customer_id,
                },
            )

        moderation_action_id = uuid.uuid4()
        auto_reason = (
            f"Auto-restricted for {restrict_days} days after {rolling_count} verified "
            f"customer-caused failed handovers within 30 days (order {order['order_number']})."
        )
        await session.execute(
            text(
                """
                INSERT INTO public.moderation_actions (
                    id,
                    target_user_id,
                    target_seller_id,
                    trigger_source,
                    action_type,
                    duration_days,
                    expires_at,
                    is_active,
                    reason,
                    acted_by,
                    acted_by_role,
                    created_at
                )
                VALUES (
                    :id,
                    :target_user_id,
                    NULL,
                    'OP09_3_FAILED_HANDOVERS',
                    'TEMP_CUSTOMER_RESTRICTION',
                    :duration_days,
                    :expires_at,
                    TRUE,
                    :reason,
                    :acted_by,
                    :acted_by_role,
                    :created_at
                )
                """
            ),
            {
                "id": moderation_action_id,
                "target_user_id": customer_id,
                "duration_days": restrict_days,
                "expires_at": new_until,
                "reason": auto_reason,
                "acted_by": admin_user.id,
                "acted_by_role": admin_role,
                "created_at": ts,
            },
        )

    await emit_bilingual_notification(
        session,
        order_id=order_id,
        spec=NotificationSpec(
            user_id=order["seller_user_id"],
            target_role="seller",
            event_type=f"FAILED_HANDOVER_{payload.verdict}",
            event_seq=1,
            title_en="Failed Handover Reviewed",
            title_ur="ناکام ترسیل کا جائزہ مکمل",
            body_en=f"Admin reviewed failed handover for order {order['order_number']}: {payload.verdict}.",
            body_ur=f"ایڈمن نے آرڈر {order['order_number']} کی ناکام ترسیل کا جائزہ مکمل کر لیا ہے۔",
            deep_link_route=f"/seller/orders/{order_id}",
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type="FAILED_HANDOVER_VERIFIED",
        target_entity_type="orders",
        target_entity_id=order_id,
        before_json={
            "failed_handover_admin_status": "PENDING_REVIEW",
            "failed_handover_review_needed": bool(customer["failed_handover_review_needed"]),
            "is_restricted": bool(customer["is_restricted"]),
            "restriction_until": (
                customer["restriction_until"].isoformat()
                if customer["restriction_until"] is not None
                else None
            ),
        },
        after_json={
            "failed_handover_admin_status": payload.verdict,
            "rolling_30d_verified_count": rolling_count,
            "failed_handover_review_needed": review_needed,
            "auto_restricted": auto_restricted,
            "restriction_until": (
                effective_restriction_until.isoformat()
                if effective_restriction_until is not None
                else None
            ),
            "moderation_action_id": str(moderation_action_id) if moderation_action_id is not None else None,
        },
        reason=payload.notes,
        now_utc=ts,
    )

    return FailedHandoverVerifyResponse(
        order_id=order_id,
        customer_id=customer_id,
        failed_handover_admin_status=payload.verdict,
        rolling_30d_verified_count=rolling_count,
        failed_handover_review_needed=review_needed,
        auto_restricted=auto_restricted,
        restriction_until=effective_restriction_until,
        moderation_action_id=moderation_action_id,
        verified_by=admin_user.id,
        verified_at=ts,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 12. POST /api/v1/admin/moderation/actions
# ---------------------------------------------------------------------------


async def create_moderation_action(
    session: AsyncSession,
    *,
    admin_user: CurrentUser,
    payload: ModerationActionCreateRequest,
    now_utc: datetime | None = None,
) -> tuple[ModerationActionResponse, bool]:
    """Execute account moderation action with lock order `1 -> 2` (`user_profiles` -> `seller_profiles`).

    Returns `(response, should_disable_auth_user)` so the route calls `AuthAdminClient.disable_user`
    strictly AFTER `await session.commit()`.
    """
    ts = now_utc or datetime.now(timezone.utc)
    admin_role = resolve_admin_role(admin_user)

    if payload.action_type in _SUPER_ADMIN_ONLY_MODERATION and admin_role != "super_admin":
        raise AppError(
            403,
            "FORBIDDEN_ROLE",
            f"Action {payload.action_type} requires super_admin role.",
        )

    # Rank 1 lock: user_profiles FOR UPDATE
    target_user = (
        await session.execute(
            text(
                """
                SELECT
                    id,
                    is_restricted,
                    restriction_until,
                    is_banned,
                    failed_handover_review_needed,
                    anonymized_at
                FROM public.user_profiles
                WHERE id = :uid
                FOR UPDATE
                """
            ),
            {"uid": payload.target_user_id},
        )
    ).mappings().first()

    if target_user is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Target user profile not found.")
    if target_user["anonymized_at"] is not None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Cannot moderate an anonymized user account.",
        )

    # Self-moderation guard
    if payload.target_user_id == admin_user.id:
        raise AppError(
            403,
            "FORBIDDEN_ROLE",
            "Admins cannot apply moderation actions to their own account.",
        )

    # Target admin-role guard
    target_roles = frozenset(
        (
            await session.execute(
                text(
                    """
                    SELECT role
                    FROM public.user_roles
                    WHERE user_id = :uid
                      AND revoked_at IS NULL
                    """
                ),
                {"uid": payload.target_user_id},
            )
        ).scalars().all()
    )
    if target_roles & {"operational_admin", "super_admin"}:
        if admin_role != "super_admin":
            raise AppError(
                403,
                "FORBIDDEN_ROLE",
                "Operational admins cannot moderate admin accounts.",
            )
        if "super_admin" in target_roles and payload.action_type in (
            "TEMP_CUSTOMER_RESTRICTION",
            "INDEFINITE_SUSPENSION",
            "PERMANENT_BAN",
        ):
            raise AppError(
                403,
                "FORBIDDEN_ROLE",
                "Cannot restrict, suspend, or ban a super_admin account.",
            )

    # Rank 2 lock: seller_profiles FOR UPDATE (if exists)
    seller = (
        await session.execute(
            text(
                """
                SELECT id, user_id, verification_status, deleted_at
                FROM public.seller_profiles
                WHERE user_id = :uid
                FOR UPDATE
                """
            ),
            {"uid": payload.target_user_id},
        )
    ).mappings().first()

    if payload.target_seller_id is not None:
        if seller is None or seller["id"] != payload.target_seller_id:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "target_seller_id does not belong to target_user_id.",
            )

    resolved_seller_id: uuid.UUID | None = (
        payload.target_seller_id
        if payload.target_seller_id is not None
        else (seller["id"] if seller is not None and payload.action_type in ("TEMP_SELLER_HOLD", "INDEFINITE_SUSPENSION", "PERMANENT_BAN", "REINSTATED") else None)
    )

    if payload.action_type == "TEMP_SELLER_HOLD" and seller is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "TEMP_SELLER_HOLD requires target user to have a seller profile.",
        )

    # Prevent downgrading/lifting active super_admin bans or indefinite suspensions
    is_indefinite_or_banned = bool(target_user["is_banned"]) or (
        bool(target_user["is_restricted"]) and target_user["restriction_until"] is None
    )
    is_seller_suspended = seller is not None and seller["verification_status"] == "SUSPENDED"

    if is_indefinite_or_banned or is_seller_suspended:
        if admin_role != "super_admin" and payload.action_type in (
            "TEMP_CUSTOMER_RESTRICTION",
            "TEMP_SELLER_HOLD",
            "REINSTATED",
        ):
            raise AppError(
                403,
                "FORBIDDEN_ROLE",
                "Only super_admin can alter or reinstate a banned or indefinitely suspended account.",
            )
        if is_indefinite_or_banned and payload.action_type == "TEMP_CUSTOMER_RESTRICTION":
            raise AppError(
                409,
                "INVALID_STATE_TRANSITION",
                "Cannot downgrade an active ban or indefinite suspension to a temporary restriction; reinstate first.",
            )
        if is_seller_suspended and payload.action_type == "TEMP_SELLER_HOLD":
            raise AppError(
                409,
                "INVALID_STATE_TRANSITION",
                "Cannot downgrade a SUSPENDED seller to ON_HOLD; reinstate first.",
            )

    before_state: dict[str, Any] = {
        "is_restricted": bool(target_user["is_restricted"]),
        "restriction_until": target_user["restriction_until"],
        "is_banned": bool(target_user["is_banned"]),
        "failed_handover_review_needed": bool(target_user["failed_handover_review_needed"]),
        "seller_verification_status": seller["verification_status"] if seller is not None else None,
    }

    expires_at: datetime | None = None
    is_active_row = True
    should_disable_auth_user = False

    if payload.action_type == "DISMISSED_NO_ACTION":
        is_active_row = False
    elif payload.action_type == "FORMAL_WARNING":
        is_active_row = True
    elif payload.action_type == "TEMP_CUSTOMER_RESTRICTION":
        assert payload.duration_days is not None
        expires_at = ts + timedelta(days=payload.duration_days)
        await session.execute(
            text(
                """
                UPDATE public.user_profiles
                SET is_restricted = TRUE,
                    restriction_until = :expires_at,
                    restriction_reason = :reason,
                    updated_at = :ts
                WHERE id = :uid
                """
            ),
            {"expires_at": expires_at, "reason": payload.reason, "ts": ts, "uid": payload.target_user_id},
        )
        await session.execute(
            text(
                """
                INSERT INTO public.user_security_events (user_id, event_type, metadata_json, created_at)
                VALUES (:uid, 'ACCOUNT_RESTRICTED', CAST(:meta AS jsonb), :ts)
                """
            ),
            {
                "uid": payload.target_user_id,
                "meta": json.dumps(
                    {
                        "action_type": payload.action_type,
                        "duration_days": payload.duration_days,
                        "expires_at": expires_at.isoformat(),
                        "acted_by": str(admin_user.id),
                    }
                ),
                "ts": ts,
            },
        )
    elif payload.action_type == "TEMP_SELLER_HOLD":
        assert seller is not None
        if payload.duration_days is not None:
            expires_at = ts + timedelta(days=payload.duration_days)
        await session.execute(
            text(
                """
                UPDATE public.seller_profiles
                SET verification_status = 'ON_HOLD',
                    updated_at = :ts
                WHERE id = :seller_id
                """
            ),
            {"ts": ts, "seller_id": seller["id"]},
        )
    elif payload.action_type == "INDEFINITE_SUSPENSION":
        await session.execute(
            text(
                """
                UPDATE public.user_profiles
                SET is_restricted = TRUE,
                    restriction_until = NULL,
                    restriction_reason = :reason,
                    updated_at = :ts
                WHERE id = :uid
                """
            ),
            {"reason": payload.reason, "ts": ts, "uid": payload.target_user_id},
        )
        if seller is not None:
            await session.execute(
                text(
                    """
                    UPDATE public.seller_profiles
                    SET verification_status = 'SUSPENDED',
                        updated_at = :ts
                    WHERE id = :seller_id
                    """
                ),
                {"ts": ts, "seller_id": seller["id"]},
            )
        await session.execute(
            text(
                """
                INSERT INTO public.user_security_events (user_id, event_type, metadata_json, created_at)
                VALUES (:uid, 'ACCOUNT_RESTRICTED', CAST(:meta AS jsonb), :ts)
                """
            ),
            {
                "uid": payload.target_user_id,
                "meta": json.dumps(
                    {
                        "action_type": payload.action_type,
                        "acted_by": str(admin_user.id),
                    }
                ),
                "ts": ts,
            },
        )
    elif payload.action_type == "PERMANENT_BAN":
        should_disable_auth_user = True
        await session.execute(
            text(
                """
                UPDATE public.user_profiles
                SET is_banned = TRUE,
                    ban_reason = :reason,
                    is_restricted = TRUE,
                    restriction_until = NULL,
                    restriction_reason = :reason,
                    updated_at = :ts
                WHERE id = :uid
                """
            ),
            {"reason": payload.reason, "ts": ts, "uid": payload.target_user_id},
        )
        if seller is not None:
            await session.execute(
                text(
                    """
                    UPDATE public.seller_profiles
                    SET verification_status = 'SUSPENDED',
                        updated_at = :ts
                    WHERE id = :seller_id
                    """
                ),
                {"ts": ts, "seller_id": seller["id"]},
            )
        await session.execute(
            text(
                """
                INSERT INTO public.user_security_events (user_id, event_type, metadata_json, created_at)
                VALUES (:uid, 'ACCOUNT_BANNED', CAST(:meta AS jsonb), :ts)
                """
            ),
            {
                "uid": payload.target_user_id,
                "meta": json.dumps(
                    {
                        "action_type": payload.action_type,
                        "acted_by": str(admin_user.id),
                    }
                ),
                "ts": ts,
            },
        )
    elif payload.action_type == "REINSTATED":
        is_active_row = False
        # Tier 6 column-restricted UPDATE: ONLY (is_active, lifted_by, lifted_at)
        await session.execute(
            text(
                """
                UPDATE public.moderation_actions
                SET is_active = FALSE,
                    lifted_by = :lifted_by,
                    lifted_at = :ts
                WHERE target_user_id = :uid
                  AND is_active = TRUE
                """
            ),
            {"lifted_by": admin_user.id, "ts": ts, "uid": payload.target_user_id},
        )
        await session.execute(
            text(
                """
                UPDATE public.user_profiles
                SET is_restricted = FALSE,
                    restriction_until = NULL,
                    restriction_reason = NULL,
                    is_banned = FALSE,
                    ban_reason = NULL,
                    updated_at = :ts
                WHERE id = :uid
                """
            ),
            {"ts": ts, "uid": payload.target_user_id},
        )
        if seller is not None and seller["verification_status"] in ("ON_HOLD", "SUSPENDED"):
            has_approved_verif = (
                await session.execute(
                    text(
                        """
                        SELECT EXISTS (
                            SELECT 1
                            FROM public.seller_verification_requests
                            WHERE seller_id = :seller_id
                              AND status = 'APPROVED'
                        )
                        """
                    ),
                    {"seller_id": seller["id"]},
                )
            ).scalar_one()
            restored_seller_status = (
                "VERIFIED_ACTIVE" if has_approved_verif else "PENDING_VERIFICATION"
            )
            await session.execute(
                text(
                    """
                    UPDATE public.seller_profiles
                    SET verification_status = :restored_status,
                        updated_at = :ts
                    WHERE id = :seller_id
                    """
                ),
                {
                    "restored_status": restored_seller_status,
                    "ts": ts,
                    "seller_id": seller["id"],
                },
            )

    # Clear OP-09 manual review flag if resolved from OP09 trigger
    if payload.trigger_source == "OP09_3_FAILED_HANDOVERS":
        await session.execute(
            text(
                """
                UPDATE public.user_profiles
                SET failed_handover_review_needed = FALSE,
                    updated_at = :ts
                WHERE id = :uid
                """
            ),
            {"ts": ts, "uid": payload.target_user_id},
        )

    action_row = (
        await session.execute(
            text(
                """
                INSERT INTO public.moderation_actions (
                    target_user_id,
                    target_seller_id,
                    trigger_source,
                    action_type,
                    duration_days,
                    expires_at,
                    is_active,
                    reason,
                    acted_by,
                    acted_by_role,
                    created_at
                )
                VALUES (
                    :target_user_id,
                    :target_seller_id,
                    :trigger_source,
                    :action_type,
                    :duration_days,
                    :expires_at,
                    :is_active,
                    :reason,
                    :acted_by,
                    :acted_by_role,
                    :ts
                )
                RETURNING *
                """
            ),
            {
                "target_user_id": payload.target_user_id,
                "target_seller_id": resolved_seller_id,
                "trigger_source": payload.trigger_source,
                "action_type": payload.action_type,
                "duration_days": payload.duration_days,
                "expires_at": expires_at,
                "is_active": is_active_row,
                "reason": payload.reason,
                "acted_by": admin_user.id,
                "acted_by_role": admin_role,
                "ts": ts,
            },
        )
    ).mappings().one()

    target_notif_role = "seller" if payload.action_type == "TEMP_SELLER_HOLD" else "customer"
    await emit_entity_notification(
        session,
        entity_type="moderation_action",
        entity_id=action_row["id"],
        spec=NotificationSpec(
            user_id=payload.target_user_id,
            target_role=target_notif_role,
            event_type=f"MODERATION_{payload.action_type}",
            event_seq=1,
            title_en="Account Moderation Notice",
            title_ur="اکاؤنٹ ماڈریشن نوٹس",
            body_en=f"Moderation action applied: {payload.action_type}. {payload.reason}",
            body_ur=f"آپ کے اکاؤنٹ پر ماڈریشن کارروائی کی گئی ہے: {payload.action_type}۔",
            deep_link_route="/account",
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=admin_user.id,
        admin_role=admin_role,
        action_type=f"MODERATION_{payload.action_type}",
        target_entity_type="moderation_actions",
        target_entity_id=action_row["id"],
        before_json=before_state,
        after_json={
            "target_user_id": payload.target_user_id,
            "target_seller_id": resolved_seller_id,
            "action_type": payload.action_type,
            "trigger_source": payload.trigger_source,
            "expires_at": expires_at,
        },
        reason=payload.reason,
        now_utc=ts,
    )

    response = ModerationActionResponse(
        id=action_row["id"],
        target_user_id=action_row["target_user_id"],
        target_seller_id=action_row["target_seller_id"],
        trigger_source=action_row["trigger_source"],
        action_type=action_row["action_type"],
        duration_days=action_row["duration_days"],
        expires_at=action_row["expires_at"],
        is_active=bool(action_row["is_active"]),
        reason=action_row["reason"],
        acted_by=action_row["acted_by"],
        acted_by_role=action_row["acted_by_role"],
        created_at=action_row["created_at"],
        audit_log_id=audit_log_id,
    )
    return response, should_disable_auth_user
