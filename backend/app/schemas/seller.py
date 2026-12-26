"""Pydantic schemas for Seller Onboarding, Verification, Profile & Setup (`06` §5)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

DocType = Literal["CNIC_FRONT", "CNIC_BACK", "SHOPFRONT_PHOTO", "UTILITY_BILL", "OTHER"]
SuggestionUnitType = Literal["kg", "500g", "250g", "100g", "dozen", "piece", "bundle", "custom"]

_TWO_DP = Decimal("0.01")


def quantize_money(value: Decimal | None) -> Decimal | None:
    """Round money/km Decimal values to 2 decimal places using ROUND_HALF_UP."""
    if value is None:
        return None
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# 1. Signed upload URL for verification documents
# ---------------------------------------------------------------------------


class VerificationUploadUrlRequest(BaseModel):
    doc_type: DocType
    mime_type: str = Field(..., min_length=1, max_length=128)
    file_size_bytes: int


class VerificationUploadUrlResponse(BaseModel):
    bucket: str
    storage_path: str
    upload_url: str
    token: str | None = None
    expires_in_seconds: int


class ShopImageUploadUrlRequest(BaseModel):
    mime_type: str = Field(..., min_length=1, max_length=128)
    file_size_bytes: int


class ShopImageUploadUrlResponse(BaseModel):
    bucket: str
    storage_path: str
    upload_url: str
    token: str | None = None
    expires_in_seconds: int


# ---------------------------------------------------------------------------
# 2 & 3. Seller onboarding & additional verification
# ---------------------------------------------------------------------------


class VerificationDocumentInput(BaseModel):
    doc_type: DocType
    storage_path: str = Field(..., min_length=1, max_length=512)
    mime_type: str = Field(..., min_length=1, max_length=128)
    file_size_bytes: int


class VerificationDocumentItem(BaseModel):
    id: uuid.UUID
    doc_type: str
    storage_path: str
    mime_type: str
    file_size_bytes: int
    created_at: datetime


class VerificationRequestSummary(BaseModel):
    id: uuid.UUID
    verification_tier: str
    status: str
    request_reason: str | None = None
    admin_notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    documents: list[VerificationDocumentItem]


class SellerOnboardingRequest(BaseModel):
    city_id: uuid.UUID
    area_id: uuid.UUID
    shop_name_en: str = Field(..., min_length=1, max_length=120)
    shop_name_ur: str = Field(..., min_length=1, max_length=120)
    owner_full_name: str = Field(..., min_length=1, max_length=120)
    contact_phone: str = Field(..., min_length=7, max_length=32)
    shop_address: str = Field(..., min_length=1, max_length=300)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    pickup_enabled: bool = True
    delivery_enabled: bool = True
    max_delivery_radius_km: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("999.99"))
    default_delivery_fee_pkr: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"), le=Decimal("99999999.99"))
    min_order_amount_pkr: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("99999999.99"))
    documents: list[VerificationDocumentInput] = Field(..., min_length=1, max_length=10)
    request_reason: str | None = Field(default=None, max_length=500)

    @field_validator("max_delivery_radius_km", "default_delivery_fee_pkr", "min_order_amount_pkr", mode="after")
    @classmethod
    def _quantize_decimals(cls, value: Decimal | None) -> Decimal | None:
        return quantize_money(value)

    @model_validator(mode="after")
    def _validate_fulfilment_and_strings(self) -> SellerOnboardingRequest:
        if not self.pickup_enabled and not self.delivery_enabled:
            raise ValueError("At least one of pickup_enabled or delivery_enabled must be true.")
        if self.max_delivery_radius_km is not None and self.max_delivery_radius_km <= Decimal("0"):
            raise ValueError("max_delivery_radius_km must be at least 0.01.")
        for field_name in ("shop_name_en", "shop_name_ur", "owner_full_name", "contact_phone", "shop_address"):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} cannot be blank.")
        return self


class SellerOnboardingResponse(BaseModel):
    seller_id: uuid.UUID
    user_id: uuid.UUID
    verification_status: str
    verification_request: VerificationRequestSummary


class AdditionalVerificationRequest(BaseModel):
    documents: list[VerificationDocumentInput] = Field(..., min_length=1, max_length=10)
    request_reason: str | None = Field(default=None, max_length=500)


class AdditionalVerificationResponse(BaseModel):
    seller_id: uuid.UUID
    verification_status: str
    verification_request: VerificationRequestSummary


# ---------------------------------------------------------------------------
# 4, 5, 6. Seller profile & availability
# ---------------------------------------------------------------------------


class OpeningHourItem(BaseModel):
    id: uuid.UUID
    day_of_week: int
    open_time: time
    close_time: time


class ServiceAreaItem(BaseModel):
    area_id: uuid.UUID
    area_name_en: str | None = None
    area_name_ur: str | None = None
    delivery_fee_override_pkr: Decimal | None = None
    created_at: datetime


class SellerAvailabilityState(BaseModel):
    is_manually_open: bool
    temp_closed_until: datetime | None = None
    temp_close_reason: str | None = None
    vacation_start_date: date | None = None
    vacation_end_date: date | None = None


class SellerProfileResponse(BaseModel):
    seller_id: uuid.UUID
    user_id: uuid.UUID
    city_id: uuid.UUID
    area_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    owner_full_name: str | None = None
    contact_phone: str | None = None
    shop_address: str | None = None
    shop_image_path: str | None = None
    shop_image_url: str | None = None
    lat: float | None = None
    lng: float | None = None
    verification_status: str
    pickup_enabled: bool
    delivery_enabled: bool
    max_delivery_radius_km: Decimal | None = None
    default_delivery_fee_pkr: Decimal
    min_order_amount_pkr: Decimal | None = None
    rating_count: int
    rating_sum: int
    availability: SellerAvailabilityState
    latest_verification_request: VerificationRequestSummary | None = None
    opening_hours: list[OpeningHourItem]
    service_areas: list[ServiceAreaItem]
    created_at: datetime
    updated_at: datetime


class SellerProfileUpdateRequest(BaseModel):
    shop_name_en: str | None = Field(default=None, min_length=1, max_length=120)
    shop_name_ur: str | None = Field(default=None, min_length=1, max_length=120)
    contact_phone: str | None = Field(default=None, min_length=7, max_length=32)
    pickup_enabled: bool | None = None
    delivery_enabled: bool | None = None
    default_delivery_fee_pkr: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("99999999.99"))
    max_delivery_radius_km: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("999.99"))
    min_order_amount_pkr: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("99999999.99"))
    shop_image_path: str | None = Field(default=None, max_length=512)

    @field_validator("default_delivery_fee_pkr", "max_delivery_radius_km", "min_order_amount_pkr", mode="after")
    @classmethod
    def _quantize_decimals(cls, value: Decimal | None) -> Decimal | None:
        return quantize_money(value)

    @model_validator(mode="after")
    def _validate_non_empty_and_non_null(self) -> SellerProfileUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided.")
        non_nullable = (
            "shop_name_en",
            "shop_name_ur",
            "contact_phone",
            "pickup_enabled",
            "delivery_enabled",
            "default_delivery_fee_pkr",
        )
        for field_name in non_nullable:
            if field_name in self.model_fields_set:
                val = getattr(self, field_name)
                if val is None:
                    raise ValueError(f"{field_name} cannot be null.")
                if isinstance(val, str) and not val.strip():
                    raise ValueError(f"{field_name} cannot be blank.")
        if self.max_delivery_radius_km is not None and self.max_delivery_radius_km <= Decimal("0"):
            raise ValueError("max_delivery_radius_km must be at least 0.01.")
        return self


class SellerProfilePatchResponse(BaseModel):
    seller_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    contact_phone: str | None = None
    pickup_enabled: bool
    delivery_enabled: bool
    default_delivery_fee_pkr: Decimal
    max_delivery_radius_km: Decimal | None = None
    min_order_amount_pkr: Decimal | None = None
    shop_image_path: str | None = None
    shop_image_url: str | None = None
    updated_at: datetime


class SellerAvailabilityUpdateRequest(BaseModel):
    is_manually_open: bool | None = None
    temp_closed_until: datetime | None = None
    temp_close_reason: str | None = Field(default=None, max_length=250)
    vacation_start_date: date | None = None
    vacation_end_date: date | None = None

    @model_validator(mode="after")
    def _validate_non_empty(self) -> SellerAvailabilityUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one availability field must be provided.")
        if "is_manually_open" in self.model_fields_set and self.is_manually_open is None:
            raise ValueError("is_manually_open cannot be null.")
        return self


class SellerAvailabilityResponse(BaseModel):
    seller_id: uuid.UUID
    is_manually_open: bool
    temp_closed_until: datetime | None = None
    temp_close_reason: str | None = None
    vacation_start_date: date | None = None
    vacation_end_date: date | None = None
    updated_at: datetime


# ---------------------------------------------------------------------------
# 7. Opening hours PUT
# ---------------------------------------------------------------------------


class OpeningHourSlotInput(BaseModel):
    day_of_week: int = Field(..., ge=0, le=6)
    open_time: time
    close_time: time

    @field_validator("open_time", "close_time", mode="after")
    @classmethod
    def _reject_tz_aware_time(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("Time values must not include a timezone offset.")
        return value

    @model_validator(mode="after")
    def _validate_range(self) -> OpeningHourSlotInput:
        if self.close_time <= self.open_time:
            raise ValueError("close_time must be strictly greater than open_time.")
        return self


class OpeningHoursPutRequest(BaseModel):
    slots: list[OpeningHourSlotInput] = Field(..., max_length=42)

    @model_validator(mode="after")
    def _validate_no_overlaps(self) -> OpeningHoursPutRequest:
        by_day: dict[int, list[OpeningHourSlotInput]] = {}
        for slot in self.slots:
            by_day.setdefault(slot.day_of_week, []).append(slot)
        for day, day_slots in by_day.items():
            ordered = sorted(day_slots, key=lambda s: (s.open_time, s.close_time))
            for prev, curr in zip(ordered, ordered[1:]):
                if curr.open_time < prev.close_time:
                    raise ValueError(
                        f"Overlapping opening hours on day_of_week={day}: "
                        f"{prev.open_time}-{prev.close_time} overlaps {curr.open_time}-{curr.close_time}."
                    )
        return self


class OpeningHoursResponse(BaseModel):
    seller_id: uuid.UUID
    slots: list[OpeningHourItem]


# ---------------------------------------------------------------------------
# 8. Service areas PUT
# ---------------------------------------------------------------------------


class ServiceAreaInput(BaseModel):
    area_id: uuid.UUID
    delivery_fee_override_pkr: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("99999999.99"))

    @field_validator("delivery_fee_override_pkr", mode="after")
    @classmethod
    def _quantize_fee(cls, value: Decimal | None) -> Decimal | None:
        return quantize_money(value)


class ServiceAreasPutRequest(BaseModel):
    areas: list[ServiceAreaInput] = Field(..., max_length=200)

    @model_validator(mode="after")
    def _validate_unique_areas(self) -> ServiceAreasPutRequest:
        seen: set[uuid.UUID] = set()
        for item in self.areas:
            if item.area_id in seen:
                raise ValueError(f"Duplicate area_id in request: {item.area_id}.")
            seen.add(item.area_id)
        return self


class ServiceAreasResponse(BaseModel):
    seller_id: uuid.UUID
    areas: list[ServiceAreaItem]


# ---------------------------------------------------------------------------
# 9-12. Seller categories CRUD
# ---------------------------------------------------------------------------


class SellerCategoryCreateRequest(BaseModel):
    name_en: str = Field(..., min_length=1, max_length=100)
    name_ur: str = Field(..., min_length=1, max_length=100)
    display_order: int = Field(default=0, ge=0, le=10000)

    @model_validator(mode="after")
    def _validate_strings(self) -> SellerCategoryCreateRequest:
        if not self.name_en.strip() or not self.name_ur.strip():
            raise ValueError("name_en and name_ur cannot be blank.")
        return self


class SellerCategoryUpdateRequest(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=100)
    name_ur: str | None = Field(default=None, min_length=1, max_length=100)
    display_order: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def _validate_non_empty_and_non_null(self) -> SellerCategoryUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one category field must be provided.")
        for field_name in ("name_en", "name_ur", "display_order", "is_active"):
            if field_name in self.model_fields_set:
                val = getattr(self, field_name)
                if val is None:
                    raise ValueError(f"{field_name} cannot be null.")
                if isinstance(val, str) and not val.strip():
                    raise ValueError(f"{field_name} cannot be blank.")
        return self


class SellerCategoryItem(BaseModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    name_en: str
    name_ur: str
    display_order: int
    is_active: bool
    created_at: datetime


class SellerCategoryListResponse(BaseModel):
    items: list[SellerCategoryItem]


class SellerCategoryDeleteResponse(BaseModel):
    id: uuid.UUID
    is_active: bool
    deleted_at: datetime


# ---------------------------------------------------------------------------
# 13 & 14. Global products & global product suggestions
# ---------------------------------------------------------------------------


class GlobalProductItem(BaseModel):
    id: uuid.UUID
    marketplace_category_id: uuid.UUID
    marketplace_category_name_en: str | None = None
    marketplace_category_name_ur: str | None = None
    canonical_name_en: str
    canonical_name_ur: str
    roman_urdu_aliases: str
    default_unit_type: str
    reference_image_path: str | None = None
    current_version: int
    updated_at: datetime


class GlobalProductSuggestionCreateRequest(BaseModel):
    source_listing_id: uuid.UUID | None = None
    suggested_marketplace_category_id: uuid.UUID | None = None
    suggested_name_en: str = Field(..., min_length=1, max_length=120)
    suggested_name_ur: str = Field(..., min_length=1, max_length=120)
    suggested_unit_type: SuggestionUnitType
    notes: str | None = Field(default=None, max_length=500)
    reference_image_path: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def _validate_strings(self) -> GlobalProductSuggestionCreateRequest:
        if not self.suggested_name_en.strip() or not self.suggested_name_ur.strip():
            raise ValueError("suggested_name_en and suggested_name_ur cannot be blank.")
        return self


class GlobalProductSuggestionResponse(BaseModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    source_listing_id: uuid.UUID | None = None
    suggested_marketplace_category_id: uuid.UUID
    suggested_name_en: str
    suggested_name_ur: str
    suggested_unit_type: str
    notes: str | None = None
    reference_image_path: str | None = None
    status: str
    created_at: datetime
