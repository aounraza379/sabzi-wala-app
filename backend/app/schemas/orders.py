"""Pydantic schemas for Order Placement and Customer/Seller Order Views (`06` §7, §7.1)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

FulfilmentType = Literal["DELIVERY", "PICKUP"]
ScheduleType = Literal["IMMEDIATE", "SCHEDULED"]
UnavailablePref = Literal["ASK_ME_FIRST", "REMOVE_AND_DELIVER_REST", "CANCEL_ENTIRE_ORDER"]
CustomerStatusGroup = Literal["active", "history"]
SellerOrderTab = Literal["new", "preparing", "dispatch_ready", "completed", "cancelled"]

_THREE_DP = Decimal("0.001")
_PHONE_STRIP_RE = re.compile(r"[\s\-()]+")
_PK_MOBILE_CANONICAL_RE = re.compile(r"^\+923[0-9]{9}$")


def normalize_pk_phone(raw: str) -> str:
    """Normalize Pakistani mobile phone numbers to canonical `+923XXXXXXXXX` format.

    Accepts `03XXXXXXXXX`, `923XXXXXXXXX`, `00923XXXXXXXXX`, or `+923XXXXXXXXX`
    (with optional spaces, dashes, or parentheses). Rejects malformed values.
    """
    cleaned = _PHONE_STRIP_RE.sub("", raw.strip())
    if cleaned.startswith("0092"):
        cleaned = "+" + cleaned[2:]
    elif cleaned.startswith("92") and not cleaned.startswith("+"):
        cleaned = "+" + cleaned
    elif cleaned.startswith("03"):
        cleaned = "+92" + cleaned[1:]

    if not _PK_MOBILE_CANONICAL_RE.match(cleaned):
        raise ValueError("Invalid Pakistani mobile phone number. Expected format like +923001234567 or 03001234567.")
    return cleaned


def quantize_order_qty(value: Decimal) -> Decimal:
    """Round order quantity to 3 decimal places using ROUND_HALF_UP."""
    q = value.quantize(_THREE_DP, rounding=ROUND_HALF_UP)
    if q <= Decimal("0.000"):
        raise ValueError("quantity must be greater than 0.000 after rounding to 3 decimal places.")
    return q


class OrderItemInput(BaseModel):
    listing_id: uuid.UUID
    quantity: Decimal = Field(..., gt=Decimal("0"), le=Decimal("9999999.999"), allow_inf_nan=False)

    @field_validator("quantity", mode="after")
    @classmethod
    def _quantize_quantity(cls, value: Decimal) -> Decimal:
        return quantize_order_qty(value)


class OrderCreateRequest(BaseModel):
    seller_id: uuid.UUID
    fulfilment_type: FulfilmentType
    schedule_type: ScheduleType = "IMMEDIATE"
    scheduled_slot_start: datetime | None = None
    scheduled_slot_end: datetime | None = None
    delivery_address_id: uuid.UUID | None = None
    contact_phone: str = Field(..., min_length=1, max_length=32)
    unavailable_pref: UnavailablePref = "ASK_ME_FIRST"
    items: list[OrderItemInput] = Field(..., min_length=1, max_length=100)

    @field_validator("contact_phone", mode="after")
    @classmethod
    def _normalize_contact_phone(cls, value: str) -> str:
        return normalize_pk_phone(value)


class OrderAcceptRequest(BaseModel):
    eta_minutes: int | None = Field(default=None, ge=5, le=240)


class OrderRejectRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_non_blank_reason(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("reason must not be blank.")
            return stripped
        return value


class OrderDispatchRequest(BaseModel):
    revised_eta_minutes: int | None = Field(default=None, ge=5, le=240)


class OrderCancelRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note", mode="before")
    @classmethod
    def _strip_optional_note(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value


class OrderItemSnapshotResponse(BaseModel):
    id: uuid.UUID
    listing_id: uuid.UUID
    global_product_id: uuid.UUID | None = None
    snapshot_name_en: str
    snapshot_name_ur: str
    snapshot_unit_type: str
    snapshot_custom_unit: str | None = None
    snapshot_unit_price_pkr: Decimal
    original_quantity: Decimal
    original_line_total_pkr: Decimal
    added_via_proposal_id: uuid.UUID | None = None
    active_quantity: Decimal
    active_line_total_pkr: Decimal
    line_status: str


class OrderStatusHistoryEntry(BaseModel):
    id: uuid.UUID
    from_order_status: str | None = None
    to_order_status: str
    from_payment_status: str | None = None
    to_payment_status: str
    from_delivery_status: str | None = None
    to_delivery_status: str
    actor_user_id: uuid.UUID | None = None
    actor_role: str
    reason_code: str | None = None
    note: str | None = None
    created_at: datetime


class OrderProposalItemResponse(BaseModel):
    id: uuid.UUID
    action: str
    source_listing_id: uuid.UUID | None = None
    target_listing_id: uuid.UUID | None = None
    old_quantity: Decimal
    new_quantity: Decimal
    target_unit_price_pkr: Decimal | None = None


class OrderChangeProposalResponse(BaseModel):
    id: uuid.UUID
    proposal_type: str
    origin_state: str
    initiated_by: uuid.UUID
    status: str
    proposed_subtotal_pkr: Decimal
    promised_eta_at: datetime | None = None
    reason_note: str | None = None
    expires_at: datetime
    responded_at: datetime | None = None
    created_at: datetime
    items: list[OrderProposalItemResponse] = Field(default_factory=list)


class StockMovementSummaryEntry(BaseModel):
    id: uuid.UUID
    listing_id: uuid.UUID
    order_item_snapshot_id: uuid.UUID
    movement_type: str
    operation_id: uuid.UUID | None = None
    quantity_delta: Decimal
    reversed_movement_id: uuid.UUID | None = None
    created_at: datetime


class CustomerOrderSummary(BaseModel):
    id: uuid.UUID
    order_number: str
    seller_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    order_status: str
    payment_status: str
    delivery_status: str
    fulfilment_type: FulfilmentType
    schedule_type: ScheduleType
    scheduled_slot_start: datetime | None = None
    scheduled_slot_end: datetime | None = None
    items_subtotal_pkr: Decimal
    delivery_fee_pkr: Decimal
    platform_fee_pkr: Decimal
    total_cod_due_pkr: Decimal
    item_count: int
    complaint_open: bool
    contact_phone: str | None = None
    phone_masked: bool
    created_at: datetime
    updated_at: datetime


class CustomerOrderListResponse(BaseModel):
    items: list[CustomerOrderSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    has_more: bool


class CustomerOrderDetailResponse(BaseModel):
    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    seller_id: uuid.UUID
    city_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    order_status: str
    payment_status: str
    delivery_status: str
    fulfilment_type: FulfilmentType
    schedule_type: ScheduleType
    scheduled_slot_start: datetime | None = None
    scheduled_slot_end: datetime | None = None
    promised_eta_at: datetime | None = None
    revised_eta_at: datetime | None = None
    unavailable_pref: UnavailablePref
    customer_contact_phone: str | None = None
    contact_phone: str | None = None
    phone_masked: bool
    delivery_area_id: uuid.UUID | None = None
    delivery_address_snapshot: dict[str, Any] | None = None
    pickup_code: str | None = None
    items_subtotal_pkr: Decimal
    delivery_fee_pkr: Decimal
    platform_fee_pkr: Decimal
    commission_rate_bps: int
    commission_amount_pkr: Decimal
    total_cod_due_pkr: Decimal
    collected_cash_pkr: Decimal | None = None
    complaint_open: bool
    can_review: bool
    stock_reserved_at: datetime | None = None
    stock_restored_at: datetime | None = None
    accepted_at: datetime | None = None
    preparing_started_at: datetime | None = None
    ready_for_pickup_at: datetime | None = None
    dispatched_at: datetime | None = None
    handed_over_at: datetime | None = None
    issue_window_ends_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancellation_actor: str | None = None
    cancellation_reason_code: str | None = None
    cancellation_note: str | None = None
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemSnapshotResponse] = Field(default_factory=list)
    status_history: list[OrderStatusHistoryEntry] = Field(default_factory=list)
    active_proposals: list[OrderChangeProposalResponse] = Field(default_factory=list)


class SellerOrderSummary(BaseModel):
    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    customer_name: str | None = None
    order_status: str
    payment_status: str
    delivery_status: str
    fulfilment_type: FulfilmentType
    schedule_type: ScheduleType
    scheduled_slot_start: datetime | None = None
    scheduled_slot_end: datetime | None = None
    items_subtotal_pkr: Decimal
    delivery_fee_pkr: Decimal
    platform_fee_pkr: Decimal
    total_cod_due_pkr: Decimal
    item_count: int
    complaint_open: bool
    contact_phone: str | None = None
    phone_masked: bool
    created_at: datetime
    updated_at: datetime


class SellerOrderListResponse(BaseModel):
    items: list[SellerOrderSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    has_more: bool


class SellerOrderDetailResponse(BaseModel):
    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    customer_name: str | None = None
    seller_id: uuid.UUID
    city_id: uuid.UUID
    order_status: str
    payment_status: str
    delivery_status: str
    fulfilment_type: FulfilmentType
    schedule_type: ScheduleType
    scheduled_slot_start: datetime | None = None
    scheduled_slot_end: datetime | None = None
    promised_eta_at: datetime | None = None
    revised_eta_at: datetime | None = None
    unavailable_pref: UnavailablePref
    contact_phone: str | None = None
    phone_masked: bool
    delivery_area_id: uuid.UUID | None = None
    delivery_address_snapshot: dict[str, Any] | None = None
    pickup_code: str | None = None
    items_subtotal_pkr: Decimal
    delivery_fee_pkr: Decimal
    platform_fee_pkr: Decimal
    commission_rate_bps: int
    commission_amount_pkr: Decimal
    total_cod_due_pkr: Decimal
    collected_cash_pkr: Decimal | None = None
    complaint_open: bool
    stock_reserved_at: datetime | None = None
    stock_restored_at: datetime | None = None
    accepted_at: datetime | None = None
    preparing_started_at: datetime | None = None
    ready_for_pickup_at: datetime | None = None
    dispatched_at: datetime | None = None
    handed_over_at: datetime | None = None
    issue_window_ends_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancellation_actor: str | None = None
    cancellation_reason_code: str | None = None
    cancellation_note: str | None = None
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemSnapshotResponse] = Field(default_factory=list)
    stock_movements: list[StockMovementSummaryEntry] = Field(default_factory=list)
    status_history: list[OrderStatusHistoryEntry] = Field(default_factory=list)
    active_proposals: list[OrderChangeProposalResponse] = Field(default_factory=list)
