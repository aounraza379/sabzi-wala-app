"""Pydantic schemas for Customer Cart (`06` §6, §6.1)."""

from __future__ import annotations

import uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import BaseModel, Field, field_validator

FulfilmentType = Literal["DELIVERY", "PICKUP"]

_THREE_DP = Decimal("0.001")


def quantize_cart_qty(value: Decimal) -> Decimal:
    """Round cart quantity to 3 decimal places using ROUND_HALF_UP."""
    q = value.quantize(_THREE_DP, rounding=ROUND_HALF_UP)
    if q <= Decimal("0.000"):
        raise ValueError("quantity must be greater than 0.000 after rounding to 3 decimal places.")
    return q


class CartSellerSummary(BaseModel):
    id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    verification_status: str
    pickup_enabled: bool
    delivery_enabled: bool
    default_delivery_fee_pkr: Decimal
    min_order_amount_pkr: Decimal | None = None
    max_delivery_radius_km: Decimal | None = None
    is_currently_open: bool
    closed_reason_badge: str | None = None


class CartItemResponse(BaseModel):
    listing_id: uuid.UUID
    title_en: str
    title_ur: str
    unit_type: str
    custom_unit_label: str | None = None
    image_path: str | None = None
    unit_price_pkr: Decimal
    quantity: Decimal
    line_total_pkr: Decimal
    stock_mode: str
    stock_qty: Decimal | None = None
    effective_is_available: bool
    is_quantity_available: bool
    unavailable_reason: str | None = None


class CartDeliveryEligibility(BaseModel):
    address_id: uuid.UUID
    delivery_eligible: bool
    pickup_eligible: bool
    delivery_fee_pkr: Decimal | None = None
    distance_km: float | None = None
    ineligible_reason: str | None = None


class CartResponse(BaseModel):
    cart_id: uuid.UUID | None = None
    seller: CartSellerSummary | None = None
    fulfilment_type: FulfilmentType | None = None
    items: list[CartItemResponse] = Field(default_factory=list)
    items_subtotal_pkr: Decimal = Decimal("0.00")
    delivery_fee_pkr: Decimal | None = None
    platform_fee_pkr: Decimal = Decimal("0.00")
    estimated_total_pkr: Decimal = Decimal("0.00")
    min_order_amount_pkr: Decimal | None = None
    meets_min_order: bool = True
    has_unavailable_items: bool = False
    delivery_eligibility: CartDeliveryEligibility | None = None


class CartItemUpsertRequest(BaseModel):
    listing_id: uuid.UUID
    quantity: Decimal = Field(..., gt=Decimal("0"), le=Decimal("9999999.999"))
    confirm_seller_switch: bool = False
    fulfilment_type: FulfilmentType | None = None

    @field_validator("quantity", mode="after")
    @classmethod
    def _quantize_quantity(cls, value: Decimal) -> Decimal:
        return quantize_cart_qty(value)


class CartMergeItemInput(BaseModel):
    listing_id: uuid.UUID
    quantity: Decimal = Field(..., gt=Decimal("0"), le=Decimal("9999999.999"))

    @field_validator("quantity", mode="after")
    @classmethod
    def _quantize_quantity(cls, value: Decimal) -> Decimal:
        return quantize_cart_qty(value)


class CartMergeRequest(BaseModel):
    items: list[CartMergeItemInput] = Field(default_factory=list, max_length=100)
    confirm_seller_switch: bool = False
    fulfilment_type: FulfilmentType | None = None


class CartMergeSkippedItem(BaseModel):
    listing_id: uuid.UUID
    reason: str


class CartMergeWarning(BaseModel):
    code: str
    listing_id: uuid.UUID
    requested_quantity: Decimal
    applied_quantity: Decimal
    message: str


class CartMergeResponse(BaseModel):
    cart: CartResponse
    skipped_items: list[CartMergeSkippedItem] = Field(default_factory=list)
    warnings: list[CartMergeWarning] = Field(default_factory=list)
