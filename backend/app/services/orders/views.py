"""Customer and Seller order view queries and phone privacy masking (`06` §2.5, §7)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_owner
from app.core.errors import AppError
from app.schemas.orders import (
    CodDiscrepancySummary,
    CustomerOrderDetailResponse,
    CustomerOrderListResponse,
    CustomerOrderSummary,
    CustomerStatusGroup,
    OrderChangeProposalResponse,
    OrderItemSnapshotResponse,
    OrderProposalItemResponse,
    OrderStatusHistoryEntry,
    SellerOrderDetailResponse,
    SellerOrderListResponse,
    SellerOrderSummary,
    SellerOrderTab,
    StockMovementSummaryEntry,
)
from app.services.storage import DISPUTE_EVIDENCE_BUCKET, create_signed_download_url

_TWO_DP = Decimal("0.01")
_THREE_DP = Decimal("0.001")

CLOSED_ORDER_STATUSES: frozenset[str] = frozenset(
    {
        "COMPLETED",
        "REJECTED",
        "EXPIRED_NO_RESPONSE",
        "CANCELLED",
        "FAILED_HANDOVER",
    }
)

SELLER_TAB_STATUSES: dict[SellerOrderTab, tuple[str, ...]] = {
    "new": ("PLACED",),
    "preparing": (
        "ACCEPTED",
        "AWAITING_CUSTOMER_ITEM_APPROVAL",
        "MODIFICATION_REQUESTED",
        "PREPARING",
        "PREP_CANCEL_REQUESTED",
        "ADMIN_ESCALATED",
    ),
    "dispatch_ready": (
        "READY_FOR_PICKUP",
        "OUT_FOR_DELIVERY",
        "DISPATCH_INTERCEPT_REQUESTED",
        "DELIVERED_PENDING_CONFIRM",
    ),
    "completed": ("COMPLETED",),
    "cancelled": (
        "REJECTED",
        "EXPIRED_NO_RESPONSE",
        "CANCELLED",
        "FAILED_HANDOVER",
    ),
}


def _d2(val: Any) -> Decimal:
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _d2_opt(val: Any) -> Decimal | None:
    if val is None:
        return None
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _d3(val: Any) -> Decimal:
    return Decimal(val).quantize(_THREE_DP, rounding=ROUND_HALF_UP)


def resolve_counterparty_phone(
    raw_phone: str | None,
    *,
    order_status: str,
    complaint_open: bool,
    issue_window_ends_at: datetime | None,
    now_utc: datetime,
) -> tuple[str | None, bool]:
    """Apply `06` §2.5 phone privacy masking rule.

    Expose counterparty phone ONLY while:
      order_status NOT IN closed states
      OR complaint_open = TRUE
      OR (issue_window_ends_at IS NOT NULL AND now_utc < issue_window_ends_at)
    Otherwise return `(None, True)`.
    """
    current_utc = now_utc if now_utc.tzinfo is not None else now_utc.replace(tzinfo=timezone.utc)
    within_issue_window = False
    if issue_window_ends_at is not None:
        window_end = (
            issue_window_ends_at
            if issue_window_ends_at.tzinfo is not None
            else issue_window_ends_at.replace(tzinfo=timezone.utc)
        )
        within_issue_window = current_utc < window_end

    expose = (
        order_status not in CLOSED_ORDER_STATUSES
        or bool(complaint_open)
        or within_issue_window
    )
    if expose:
        return raw_phone, False
    return None, True


async def _load_order_items(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> list[OrderItemSnapshotResponse]:
    rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       listing_id,
                       global_product_id,
                       snapshot_name_en,
                       snapshot_name_ur,
                       snapshot_unit_type,
                       snapshot_custom_unit,
                       snapshot_unit_price_pkr,
                       original_quantity,
                       original_line_total_pkr,
                       added_via_proposal_id,
                       active_quantity,
                       active_line_total_pkr,
                       line_status
                FROM public.order_item_snapshots
                WHERE order_id = :order_id
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().all()

    return [
        OrderItemSnapshotResponse(
            id=r["id"],
            listing_id=r["listing_id"],
            global_product_id=r["global_product_id"],
            snapshot_name_en=r["snapshot_name_en"],
            snapshot_name_ur=r["snapshot_name_ur"],
            snapshot_unit_type=r["snapshot_unit_type"],
            snapshot_custom_unit=r["snapshot_custom_unit"],
            snapshot_unit_price_pkr=_d2(r["snapshot_unit_price_pkr"]),
            original_quantity=_d3(r["original_quantity"]),
            original_line_total_pkr=_d2(r["original_line_total_pkr"]),
            added_via_proposal_id=r["added_via_proposal_id"],
            active_quantity=_d3(r["active_quantity"]),
            active_line_total_pkr=_d2(r["active_line_total_pkr"]),
            line_status=r["line_status"],
        )
        for r in rows
    ]


async def _load_status_history(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> list[OrderStatusHistoryEntry]:
    rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       from_order_status,
                       to_order_status,
                       from_payment_status,
                       to_payment_status,
                       from_delivery_status,
                       to_delivery_status,
                       actor_user_id,
                       actor_role,
                       reason_code,
                       note,
                       created_at
                FROM public.order_status_history
                WHERE order_id = :order_id
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().all()

    return [
        OrderStatusHistoryEntry(
            id=r["id"],
            from_order_status=r["from_order_status"],
            to_order_status=r["to_order_status"],
            from_payment_status=r["from_payment_status"],
            to_payment_status=r["to_payment_status"],
            from_delivery_status=r["from_delivery_status"],
            to_delivery_status=r["to_delivery_status"],
            actor_user_id=r["actor_user_id"],
            actor_role=r["actor_role"],
            reason_code=r["reason_code"],
            note=r["note"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


async def _load_active_proposals(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> list[OrderChangeProposalResponse]:
    prop_rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       proposal_type,
                       origin_state,
                       initiated_by,
                       status,
                       proposed_subtotal_pkr,
                       promised_eta_at,
                       reason_note,
                       expires_at,
                       responded_at,
                       created_at
                FROM public.order_change_proposals
                WHERE order_id = :order_id
                  AND status = 'PENDING'
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().all()

    if not prop_rows:
        return []

    prop_ids = [r["id"] for r in prop_rows]
    item_rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       proposal_id,
                       action,
                       source_listing_id,
                       target_listing_id,
                       old_quantity,
                       new_quantity,
                       target_unit_price_pkr
                FROM public.order_change_proposal_items
                WHERE proposal_id = ANY(:proposal_ids)
                ORDER BY id ASC
                """
            ),
            {"proposal_ids": prop_ids},
        )
    ).mappings().all()

    items_by_prop: dict[uuid.UUID, list[OrderProposalItemResponse]] = {}
    for ir in item_rows:
        items_by_prop.setdefault(ir["proposal_id"], []).append(
            OrderProposalItemResponse(
                id=ir["id"],
                action=ir["action"],
                source_listing_id=ir["source_listing_id"],
                target_listing_id=ir["target_listing_id"],
                old_quantity=_d3(ir["old_quantity"]),
                new_quantity=_d3(ir["new_quantity"]),
                target_unit_price_pkr=_d2_opt(ir["target_unit_price_pkr"]),
            )
        )

    return [
        OrderChangeProposalResponse(
            id=r["id"],
            proposal_type=r["proposal_type"],
            origin_state=r["origin_state"],
            initiated_by=r["initiated_by"],
            status=r["status"],
            proposed_subtotal_pkr=_d2(r["proposed_subtotal_pkr"]),
            promised_eta_at=r["promised_eta_at"],
            reason_note=r["reason_note"],
            expires_at=r["expires_at"],
            responded_at=r["responded_at"],
            created_at=r["created_at"],
            items=items_by_prop.get(r["id"], []),
        )
        for r in prop_rows
    ]


async def _load_stock_movements(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> list[StockMovementSummaryEntry]:
    rows = (
        await session.execute(
            text(
                """
                SELECT id,
                       listing_id,
                       order_item_snapshot_id,
                       movement_type,
                       operation_id,
                       quantity_delta,
                       reversed_movement_id,
                       created_at
                FROM public.stock_movements
                WHERE order_id = :order_id
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().all()

    return [
        StockMovementSummaryEntry(
            id=r["id"],
            listing_id=r["listing_id"],
            order_item_snapshot_id=r["order_item_snapshot_id"],
            movement_type=r["movement_type"],
            operation_id=r["operation_id"],
            quantity_delta=_d3(r["quantity_delta"]),
            reversed_movement_id=r["reversed_movement_id"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


async def _load_cod_discrepancy(
    session: AsyncSession,
    order_id: uuid.UUID,
) -> CodDiscrepancySummary | None:
    row = (
        await session.execute(
            text(
                """
                SELECT id,
                       order_id,
                       reported_by,
                       reported_by_role,
                       expected_cash_pkr,
                       claimed_cash_pkr,
                       description,
                       status,
                       admin_adjusted_cash_pkr,
                       admin_verdict_notes,
                       resolved_by,
                       resolved_at,
                       created_at,
                       updated_at
                FROM public.cod_discrepancies
                WHERE order_id = :order_id
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if row is None:
        return None

    return CodDiscrepancySummary(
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
    )


async def _sign_failed_handover_image(image_path: str | None) -> str | None:
    if not image_path:
        return None
    return await create_signed_download_url(
        bucket=DISPUTE_EVIDENCE_BUCKET,
        storage_path=image_path,
    )


async def list_customer_orders(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    status_group: CustomerStatusGroup | None,
    limit: int,
    offset: int,
    now_utc: datetime,
) -> CustomerOrderListResponse:
    """List paginated customer orders filtered optionally by `status_group=active|history`."""
    where_clauses = ["o.customer_id = :customer_id"]
    params: dict[str, Any] = {
        "customer_id": customer_id,
        "limit": limit,
        "offset": offset,
    }
    if status_group == "active":
        where_clauses.append("o.order_status <> ALL(:closed_statuses)")
        params["closed_statuses"] = list(CLOSED_ORDER_STATUSES)
    elif status_group == "history":
        where_clauses.append("o.order_status = ANY(:closed_statuses)")
        params["closed_statuses"] = list(CLOSED_ORDER_STATUSES)

    where_sql = " AND ".join(where_clauses)

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.orders o WHERE {where_sql}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT o.id,
                       o.order_number,
                       o.seller_id,
                       sp.shop_name_en,
                       sp.shop_name_ur,
                       sp.contact_phone AS seller_contact_phone,
                       o.order_status,
                       o.payment_status,
                       o.delivery_status,
                       o.fulfilment_type,
                       o.schedule_type,
                       o.scheduled_slot_start,
                       o.scheduled_slot_end,
                       o.items_subtotal_pkr,
                       o.delivery_fee_pkr,
                       o.platform_fee_pkr,
                       o.total_cod_due_pkr,
                       o.complaint_open,
                       o.issue_window_ends_at,
                       o.created_at,
                       o.updated_at,
                       (
                           SELECT COUNT(*)
                           FROM public.order_item_snapshots ois
                           WHERE ois.order_id = o.id
                       ) AS item_count
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                WHERE {where_sql}
                ORDER BY o.created_at DESC, o.id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items: list[CustomerOrderSummary] = []
    for r in rows:
        phone, masked = resolve_counterparty_phone(
            r["seller_contact_phone"],
            order_status=r["order_status"],
            complaint_open=bool(r["complaint_open"]),
            issue_window_ends_at=r["issue_window_ends_at"],
            now_utc=now_utc,
        )
        items.append(
            CustomerOrderSummary(
                id=r["id"],
                order_number=r["order_number"],
                seller_id=r["seller_id"],
                shop_name_en=r["shop_name_en"],
                shop_name_ur=r["shop_name_ur"],
                order_status=r["order_status"],
                payment_status=r["payment_status"],
                delivery_status=r["delivery_status"],
                fulfilment_type=r["fulfilment_type"],
                schedule_type=r["schedule_type"],
                scheduled_slot_start=r["scheduled_slot_start"],
                scheduled_slot_end=r["scheduled_slot_end"],
                items_subtotal_pkr=_d2(r["items_subtotal_pkr"]),
                delivery_fee_pkr=_d2(r["delivery_fee_pkr"]),
                platform_fee_pkr=_d2(r["platform_fee_pkr"]),
                total_cod_due_pkr=_d2(r["total_cod_due_pkr"]),
                item_count=int(r["item_count"]),
                complaint_open=bool(r["complaint_open"]),
                contact_phone=phone,
                phone_masked=masked,
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
        )

    return CustomerOrderListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


async def get_customer_order_detail(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    now_utc: datetime,
) -> CustomerOrderDetailResponse:
    """Return full customer order detail enforcing ownership and phone privacy masking."""
    row = (
        await session.execute(
            text(
                """
                SELECT o.*,
                       sp.shop_name_en,
                       sp.shop_name_ur,
                       sp.contact_phone AS seller_contact_phone
                FROM public.orders o
                JOIN public.seller_profiles sp ON sp.id = o.seller_id
                WHERE o.id = :order_id
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")

    assert_owner(row["customer_id"], customer_id, "Order does not belong to you.")

    seller_phone, phone_masked = resolve_counterparty_phone(
        row["seller_contact_phone"],
        order_status=row["order_status"],
        complaint_open=bool(row["complaint_open"]),
        issue_window_ends_at=row["issue_window_ends_at"],
        now_utc=now_utc,
    )

    items = await _load_order_items(session, order_id)
    status_history = await _load_status_history(session, order_id)
    active_proposals = await _load_active_proposals(session, order_id)
    cod_discrepancy = await _load_cod_discrepancy(session, order_id)
    failed_handover_signed_url = await _sign_failed_handover_image(
        row["failed_handover_image_path"]
    )

    can_review = row["order_status"] == "COMPLETED" and not bool(row["complaint_open"])

    return CustomerOrderDetailResponse(
        id=row["id"],
        order_number=row["order_number"],
        customer_id=row["customer_id"],
        seller_id=row["seller_id"],
        city_id=row["city_id"],
        shop_name_en=row["shop_name_en"],
        shop_name_ur=row["shop_name_ur"],
        order_status=row["order_status"],
        payment_status=row["payment_status"],
        delivery_status=row["delivery_status"],
        fulfilment_type=row["fulfilment_type"],
        schedule_type=row["schedule_type"],
        scheduled_slot_start=row["scheduled_slot_start"],
        scheduled_slot_end=row["scheduled_slot_end"],
        promised_eta_at=row["promised_eta_at"],
        revised_eta_at=row["revised_eta_at"],
        unavailable_pref=row["unavailable_pref"],
        customer_contact_phone=row["customer_contact_phone"],
        contact_phone=seller_phone,
        phone_masked=phone_masked,
        delivery_area_id=row["delivery_area_id"],
        delivery_address_snapshot=row["delivery_address_snapshot"],
        pickup_code=row["pickup_code"],
        items_subtotal_pkr=_d2(row["items_subtotal_pkr"]),
        delivery_fee_pkr=_d2(row["delivery_fee_pkr"]),
        platform_fee_pkr=_d2(row["platform_fee_pkr"]),
        commission_rate_bps=int(row["commission_rate_bps"]),
        commission_amount_pkr=_d2(row["commission_amount_pkr"]),
        total_cod_due_pkr=_d2(row["total_cod_due_pkr"]),
        collected_cash_pkr=_d2_opt(row["collected_cash_pkr"]),
        complaint_open=bool(row["complaint_open"]),
        can_review=can_review,
        stock_reserved_at=row["stock_reserved_at"],
        stock_restored_at=row["stock_restored_at"],
        accepted_at=row["accepted_at"],
        preparing_started_at=row["preparing_started_at"],
        prep_cancel_used=bool(row["prep_cancel_used"]),
        prep_cancel_origin_state=row["prep_cancel_origin_state"],
        prep_cancel_requested_at=row["prep_cancel_requested_at"],
        ready_for_pickup_at=row["ready_for_pickup_at"],
        dispatched_at=row["dispatched_at"],
        handed_over_at=row["handed_over_at"],
        issue_window_ends_at=row["issue_window_ends_at"],
        completed_at=row["completed_at"],
        cancelled_at=row["cancelled_at"],
        cancellation_actor=row["cancellation_actor"],
        cancellation_reason_code=row["cancellation_reason_code"],
        cancellation_note=row["cancellation_note"],
        failed_handover_at=row["failed_handover_at"],
        failed_handover_reason=row["failed_handover_reason"],
        failed_handover_evidence_note=row["failed_handover_evidence_note"],
        failed_handover_image_path=row["failed_handover_image_path"],
        failed_handover_image_signed_url=failed_handover_signed_url,
        failed_handover_admin_status=row["failed_handover_admin_status"],
        cod_discrepancy=cod_discrepancy,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        items=items,
        status_history=status_history,
        active_proposals=active_proposals,
    )


async def list_seller_orders(
    session: AsyncSession,
    *,
    seller_id: uuid.UUID,
    tab: SellerOrderTab | None,
    limit: int,
    offset: int,
    now_utc: datetime,
) -> SellerOrderListResponse:
    """List paginated seller orders filtered optionally by the 5-tab 16-state partition."""
    where_clauses = ["o.seller_id = :seller_id"]
    params: dict[str, Any] = {
        "seller_id": seller_id,
        "limit": limit,
        "offset": offset,
    }
    if tab is not None:
        where_clauses.append("o.order_status = ANY(:tab_statuses)")
        params["tab_statuses"] = list(SELLER_TAB_STATUSES[tab])

    where_sql = " AND ".join(where_clauses)

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.orders o WHERE {where_sql}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT o.id,
                       o.order_number,
                       o.customer_id,
                       up.full_name AS customer_name,
                       o.customer_contact_phone,
                       o.order_status,
                       o.payment_status,
                       o.delivery_status,
                       o.fulfilment_type,
                       o.schedule_type,
                       o.scheduled_slot_start,
                       o.scheduled_slot_end,
                       o.items_subtotal_pkr,
                       o.delivery_fee_pkr,
                       o.platform_fee_pkr,
                       o.total_cod_due_pkr,
                       o.complaint_open,
                       o.issue_window_ends_at,
                       o.created_at,
                       o.updated_at,
                       (
                           SELECT COUNT(*)
                           FROM public.order_item_snapshots ois
                           WHERE ois.order_id = o.id
                       ) AS item_count
                FROM public.orders o
                JOIN public.user_profiles up ON up.id = o.customer_id
                WHERE {where_sql}
                ORDER BY o.created_at DESC, o.id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items: list[SellerOrderSummary] = []
    for r in rows:
        phone, masked = resolve_counterparty_phone(
            r["customer_contact_phone"],
            order_status=r["order_status"],
            complaint_open=bool(r["complaint_open"]),
            issue_window_ends_at=r["issue_window_ends_at"],
            now_utc=now_utc,
        )
        items.append(
            SellerOrderSummary(
                id=r["id"],
                order_number=r["order_number"],
                customer_id=r["customer_id"],
                customer_name=r["customer_name"],
                order_status=r["order_status"],
                payment_status=r["payment_status"],
                delivery_status=r["delivery_status"],
                fulfilment_type=r["fulfilment_type"],
                schedule_type=r["schedule_type"],
                scheduled_slot_start=r["scheduled_slot_start"],
                scheduled_slot_end=r["scheduled_slot_end"],
                items_subtotal_pkr=_d2(r["items_subtotal_pkr"]),
                delivery_fee_pkr=_d2(r["delivery_fee_pkr"]),
                platform_fee_pkr=_d2(r["platform_fee_pkr"]),
                total_cod_due_pkr=_d2(r["total_cod_due_pkr"]),
                item_count=int(r["item_count"]),
                complaint_open=bool(r["complaint_open"]),
                contact_phone=phone,
                phone_masked=masked,
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
        )

    return SellerOrderListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


async def get_seller_order_detail(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    seller_id: uuid.UUID,
    now_utc: datetime,
) -> SellerOrderDetailResponse:
    """Return full seller order detail with stock movements, enforcing ownership & phone masking."""
    row = (
        await session.execute(
            text(
                """
                SELECT o.*,
                       up.full_name AS customer_name
                FROM public.orders o
                JOIN public.user_profiles up ON up.id = o.customer_id
                WHERE o.id = :order_id
                """
            ),
            {"order_id": order_id},
        )
    ).mappings().first()

    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Order not found.")

    assert_owner(row["seller_id"], seller_id, "Order does not belong to your shop.")

    customer_phone, phone_masked = resolve_counterparty_phone(
        row["customer_contact_phone"],
        order_status=row["order_status"],
        complaint_open=bool(row["complaint_open"]),
        issue_window_ends_at=row["issue_window_ends_at"],
        now_utc=now_utc,
    )

    items = await _load_order_items(session, order_id)
    stock_movements = await _load_stock_movements(session, order_id)
    status_history = await _load_status_history(session, order_id)
    active_proposals = await _load_active_proposals(session, order_id)
    cod_discrepancy = await _load_cod_discrepancy(session, order_id)
    failed_handover_signed_url = await _sign_failed_handover_image(
        row["failed_handover_image_path"]
    )

    return SellerOrderDetailResponse(
        id=row["id"],
        order_number=row["order_number"],
        customer_id=row["customer_id"],
        customer_name=row["customer_name"],
        seller_id=row["seller_id"],
        city_id=row["city_id"],
        order_status=row["order_status"],
        payment_status=row["payment_status"],
        delivery_status=row["delivery_status"],
        fulfilment_type=row["fulfilment_type"],
        schedule_type=row["schedule_type"],
        scheduled_slot_start=row["scheduled_slot_start"],
        scheduled_slot_end=row["scheduled_slot_end"],
        promised_eta_at=row["promised_eta_at"],
        revised_eta_at=row["revised_eta_at"],
        unavailable_pref=row["unavailable_pref"],
        contact_phone=customer_phone,
        phone_masked=phone_masked,
        delivery_area_id=row["delivery_area_id"],
        delivery_address_snapshot=row["delivery_address_snapshot"],
        pickup_code=row["pickup_code"],
        items_subtotal_pkr=_d2(row["items_subtotal_pkr"]),
        delivery_fee_pkr=_d2(row["delivery_fee_pkr"]),
        platform_fee_pkr=_d2(row["platform_fee_pkr"]),
        commission_rate_bps=int(row["commission_rate_bps"]),
        commission_amount_pkr=_d2(row["commission_amount_pkr"]),
        total_cod_due_pkr=_d2(row["total_cod_due_pkr"]),
        collected_cash_pkr=_d2_opt(row["collected_cash_pkr"]),
        complaint_open=bool(row["complaint_open"]),
        stock_reserved_at=row["stock_reserved_at"],
        stock_restored_at=row["stock_restored_at"],
        accepted_at=row["accepted_at"],
        preparing_started_at=row["preparing_started_at"],
        prep_cancel_used=bool(row["prep_cancel_used"]),
        prep_cancel_origin_state=row["prep_cancel_origin_state"],
        prep_cancel_requested_at=row["prep_cancel_requested_at"],
        ready_for_pickup_at=row["ready_for_pickup_at"],
        dispatched_at=row["dispatched_at"],
        handed_over_at=row["handed_over_at"],
        issue_window_ends_at=row["issue_window_ends_at"],
        completed_at=row["completed_at"],
        cancelled_at=row["cancelled_at"],
        cancellation_actor=row["cancellation_actor"],
        cancellation_reason_code=row["cancellation_reason_code"],
        cancellation_note=row["cancellation_note"],
        failed_handover_at=row["failed_handover_at"],
        failed_handover_reason=row["failed_handover_reason"],
        failed_handover_evidence_note=row["failed_handover_evidence_note"],
        failed_handover_image_path=row["failed_handover_image_path"],
        failed_handover_image_signed_url=failed_handover_signed_url,
        failed_handover_admin_status=row["failed_handover_admin_status"],
        cod_discrepancy=cod_discrepancy,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        items=items,
        stock_movements=stock_movements,
        status_history=status_history,
        active_proposals=active_proposals,
    )
