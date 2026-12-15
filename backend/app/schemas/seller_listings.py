"""Pydantic schemas for Seller Listings (`06` §5, §5.1)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

UnitType = Literal["kg", "500g", "250g", "100g", "dozen", "piece", "bundle", "custom"]
StockMode = Literal["NUMERICAL", "TOGGLE"]

_TWO_DP = Decimal("0.01")
_THREE_DP = Decimal("0.001")

MAX_PRICE_BY_UNIT: dict[str, Decimal] = {
    "100g": Decimal("9999999.99"),
    "250g": Decimal("24999999.99"),
    "500g": Decimal("49999999.99"),
}
DEFAULT_MAX_PRICE_PKR = Decimal("99999999.99")


def max_price_for_unit(unit_type: str) -> Decimal:
    """Return max allowed price_pkr for unit_type so normalized_unit_price_pkr fits NUMERIC(12,4)."""
    return MAX_PRICE_BY_UNIT.get(unit_type, DEFAULT_MAX_PRICE_PKR)


def quantize_price(value: Decimal | None) -> Decimal | None:
    """Round PKR price to 2 decimal places using ROUND_HALF_UP."""
    if value is None:
        return None
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def quantize_qty(value: Decimal | None) -> Decimal | None:
    """Round stock/item quantity to 3 decimal places using ROUND_HALF_UP."""
    if value is None:
        return None
    return value.quantize(_THREE_DP, rounding=ROUND_HALF_UP)


class ListingWarning(BaseModel):
    code: str
    message: str
    existing_listing_id: uuid.UUID
    existing_title_en: str
    existing_title_ur: str


class SellerListingItem(BaseModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    global_product_id: uuid.UUID | None = None
    acknowledged_global_version: int | None = None
    global_current_version: int | None = None
    has_newer_global_version: bool
    seller_category_id: uuid.UUID
    marketplace_category_id: uuid.UUID | None = None
    title_en: str
    title_ur: str
    description_en: str | None = None
    description_ur: str | None = None
    image_path: str | None = None
    price_pkr: Decimal
    unit_type: str
    custom_unit_label: str | None = None
    normalized_base_unit: str | None = None
    normalized_unit_price_pkr: Decimal | None = None
    stock_mode: str
    stock_qty: Decimal | None = None
    seller_is_available: bool
    effective_is_available: bool
    moderation_status: str
    moderation_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class SellerListingCreateRequest(BaseModel):
    seller_category_id: uuid.UUID
    global_product_id: uuid.UUID | None = None
    marketplace_category_id: uuid.UUID | None = None
    title_en: str = Field(..., min_length=1, max_length=160)
    title_ur: str = Field(..., min_length=1, max_length=160)
    description_en: str | None = Field(default=None, max_length=1000)
    description_ur: str | None = Field(default=None, max_length=1000)
    image_path: str | None = Field(default=None, max_length=512)
    price_pkr: Decimal = Field(..., gt=Decimal("0"), le=Decimal("99999999.99"))
    unit_type: UnitType
    custom_unit_label: str | None = Field(default=None, max_length=60)
    stock_mode: StockMode
    stock_qty: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("9999999.999"))
    seller_is_available: bool = True

    @field_validator("price_pkr", mode="after")
    @classmethod
    def _quantize_price(cls, value: Decimal) -> Decimal:
        q = quantize_price(value)
        assert q is not None
        if q <= Decimal("0.00"):
            raise ValueError("price_pkr must be greater than 0.00 after rounding to 2 decimal places.")
        return q

    @field_validator("stock_qty", mode="after")
    @classmethod
    def _quantize_stock_qty(cls, value: Decimal | None) -> Decimal | None:
        return quantize_qty(value)

    @model_validator(mode="after")
    def _validate_invariants(self) -> SellerListingCreateRequest:
        self.title_en = self.title_en.strip()
        self.title_ur = self.title_ur.strip()
        if not self.title_en:
            raise ValueError("title_en cannot be blank.")
        if not self.title_ur:
            raise ValueError("title_ur cannot be blank.")

        if self.unit_type == "custom":
            if self.custom_unit_label is None or not self.custom_unit_label.strip():
                raise ValueError("custom_unit_label is required when unit_type is 'custom'.")
            self.custom_unit_label = self.custom_unit_label.strip()
        else:
            if self.custom_unit_label is not None:
                raise ValueError("custom_unit_label must be null unless unit_type is 'custom'.")

        if self.stock_mode == "TOGGLE":
            if self.stock_qty is not None:
                raise ValueError("stock_qty must be null when stock_mode is 'TOGGLE'.")
        else:
            if self.stock_qty is None or self.stock_qty < Decimal("0"):
                raise ValueError("stock_qty is required and must be >= 0 when stock_mode is 'NUMERICAL'.")

        max_price = max_price_for_unit(self.unit_type)
        if self.price_pkr > max_price:
            raise ValueError(f"price_pkr exceeds maximum allowed ({max_price}) for unit_type '{self.unit_type}'.")

        return self


class SellerListingCreateResponse(BaseModel):
    listing: SellerListingItem
    warnings: list[ListingWarning] = Field(default_factory=list)


class SellerListingUpdateRequest(BaseModel):
    seller_category_id: uuid.UUID | None = None
    global_product_id: uuid.UUID | None = None
    marketplace_category_id: uuid.UUID | None = None
    title_en: str | None = Field(default=None, min_length=1, max_length=160)
    title_ur: str | None = Field(default=None, min_length=1, max_length=160)
    description_en: str | None = Field(default=None, max_length=1000)
    description_ur: str | None = Field(default=None, max_length=1000)
    image_path: str | None = Field(default=None, max_length=512)
    price_pkr: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("99999999.99"))
    unit_type: UnitType | None = None
    custom_unit_label: str | None = Field(default=None, max_length=60)
    stock_mode: StockMode | None = None
    stock_qty: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("9999999.999"))
    seller_is_available: bool | None = None

    @field_validator("price_pkr", mode="after")
    @classmethod
    def _quantize_price(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        q = quantize_price(value)
        assert q is not None
        if q <= Decimal("0.00"):
            raise ValueError("price_pkr must be greater than 0.00 after rounding to 2 decimal places.")
        return q

    @field_validator("stock_qty", mode="after")
    @classmethod
    def _quantize_stock_qty(cls, value: Decimal | None) -> Decimal | None:
        return quantize_qty(value)

    @model_validator(mode="after")
    def _validate_partial_update(self) -> SellerListingUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")

        non_nullable = (
            "seller_category_id",
            "title_en",
            "title_ur",
            "price_pkr",
            "unit_type",
            "stock_mode",
            "seller_is_available",
        )
        for field_name in non_nullable:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")

        if "title_en" in self.model_fields_set and self.title_en is not None:
            self.title_en = self.title_en.strip()
            if not self.title_en:
                raise ValueError("title_en cannot be blank.")
        if "title_ur" in self.model_fields_set and self.title_ur is not None:
            self.title_ur = self.title_ur.strip()
            if not self.title_ur:
                raise ValueError("title_ur cannot be blank.")
        if "custom_unit_label" in self.model_fields_set and self.custom_unit_label is not None:
            self.custom_unit_label = self.custom_unit_label.strip()
            if not self.custom_unit_label:
                raise ValueError("custom_unit_label cannot be blank.")

        return self


class SellerListingDeleteResponse(BaseModel):
    id: uuid.UUID
    deleted_at: datetime
    seller_is_available: bool


class AcknowledgeGlobalVersionRequest(BaseModel):
    apply_title_en: bool = False
    apply_title_ur: bool = False
    apply_default_unit: bool = False
    apply_reference_image: bool = False


class AcknowledgeGlobalVersionResponse(BaseModel):
    listing: SellerListingItem
    applied_fields: list[str]
