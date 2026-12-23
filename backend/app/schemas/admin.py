"""Pydantic schemas for Admin Web Dashboard APIs (`06` §10 — FYP Mandatory)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.auth import CodTrustSummary

_TWO_DP = Decimal("0.01")
_THREE_DP = Decimal("0.001")
_MAX_MONEY_PKR = Decimal("99999999.99")
_INT4_MIN = -2147483648
_INT4_MAX = 2147483647
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# ---------------------------------------------------------------------------
# Exact CHECK literals (from migrations 002, 003, 004)
# ---------------------------------------------------------------------------

VerificationDecision = Literal["APPROVE", "REJECT", "REQUEST_ADDITIONAL", "HOLD"]
PrepCancelResolveDecision = Literal["APPROVE_CANCEL", "DENY_CANCEL"]
ComplaintResolveVerdict = Literal[
    "RESOLVED_DISMISSED",
    "RESOLVED_SELLER_REMEDY",
    "RESOLVED_SELLER_HOLD",
]
CodDiscrepancyResolveVerdict = Literal["RESOLVED_ADJUSTED", "RESOLVED_CONFIRMED"]
FailedHandoverVerifyVerdict = Literal["VERIFIED_CUSTOMER_CAUSED", "DISMISSED"]

ModerationTriggerSource = Literal[
    "OP09_3_FAILED_HANDOVERS",
    "COMPLAINT_VERDICT",
    "COD_DISCREPANCY",
    "SELLER_VERIFICATION",
    "LISTING_MODERATION",
    "MANUAL",
]
ModerationActionType = Literal[
    "DISMISSED_NO_ACTION",
    "FORMAL_WARNING",
    "TEMP_CUSTOMER_RESTRICTION",
    "TEMP_SELLER_HOLD",
    "INDEFINITE_SUSPENSION",
    "PERMANENT_BAN",
    "REINSTATED",
]
ListingModerationStatus = Literal["ACTIVE", "HIDDEN_BY_ADMIN", "DELISTED_BY_ADMIN"]
ReviewModerationStatus = Literal["PUBLISHED", "HIDDEN_BY_ADMIN"]
GlobalProductUnitType = Literal["kg", "500g", "250g", "100g", "dozen", "piece", "bundle"]
SuggestionDecision = Literal["APPROVE", "REJECT"]


def _clean_required_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL bytes are not allowed.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Text must not be blank.")
    return cleaned


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    if "\x00" in value:
        raise ValueError("NUL bytes are not allowed.")
    cleaned = value.strip()
    return cleaned if cleaned else None


def _clean_slug(value: str) -> str:
    cleaned = _clean_required_text(value).lower()
    if not _SLUG_RE.match(cleaned):
        raise ValueError("Slug must contain lowercase alphanumeric characters and hyphens only.")
    return cleaned


def _validate_finite_decimal(value: Decimal, *, max_decimals: int) -> Decimal:
    if not value.is_finite():
        raise ValueError("Value must be finite.")
    exp = value.as_tuple().exponent
    if isinstance(exp, int) and exp < -max_decimals:
        raise ValueError(f"Value must have at most {max_decimals} decimal places.")
    return value


def _quantize_money(value: Decimal) -> Decimal:
    _validate_finite_decimal(value, max_decimals=2)
    if value < Decimal("0") or value > _MAX_MONEY_PKR:
        raise ValueError("Amount is out of allowed range.")
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _validate_iana_timezone(value: str) -> str:
    cleaned = _clean_required_text(value)
    try:
        ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
        raise ValueError(f"Invalid IANA timezone: {cleaned!r}.") from exc
    return cleaned


# ---------------------------------------------------------------------------
# 1-3. Seller Verification Queue & Decisions
# ---------------------------------------------------------------------------


class VerificationQueueItem(BaseModel):
    seller_id: uuid.UUID
    user_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    owner_full_name: str | None = None
    city_id: uuid.UUID
    area_id: uuid.UUID
    verification_status: str
    latest_request_id: uuid.UUID | None = None
    latest_request_tier: str | None = None
    latest_request_status: str | None = None
    latest_request_created_at: datetime | None = None
    seller_created_at: datetime


class VerificationDocumentDetail(BaseModel):
    id: uuid.UUID
    doc_type: str
    storage_path: str
    mime_type: str
    file_size_bytes: int
    signed_url: str | None = None
    expires_in_seconds: int = 300
    created_at: datetime


class VerificationRequestDetailResponse(BaseModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    user_id: uuid.UUID
    shop_name_en: str
    shop_name_ur: str
    owner_full_name: str | None = None
    contact_phone: str | None = None
    shop_address: str | None = None
    seller_verification_status: str
    verification_tier: str
    status: str
    request_reason: str | None = None
    admin_notes: str | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    documents: list[VerificationDocumentDetail]


class VerificationDecisionRequest(BaseModel):
    decision: VerificationDecision
    reason: str | None = Field(default=None, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)

    @model_validator(mode="after")
    def _require_reason_for_non_approve(self) -> "VerificationDecisionRequest":
        if self.decision != "APPROVE" and not self.reason:
            raise ValueError("reason is required when decision is REJECT, REQUEST_ADDITIONAL, or HOLD.")
        return self


class VerificationDecisionResponse(BaseModel):
    request_id: uuid.UUID
    seller_id: uuid.UUID
    request_status: str
    seller_verification_status: str
    reviewed_by: uuid.UUID
    reviewed_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 4-5. Order Escalations & Prep-Cancel Resolution
# ---------------------------------------------------------------------------


class OrderEscalationItem(BaseModel):
    order_id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    seller_id: uuid.UUID
    fulfilment_type: str
    order_status: str
    prep_cancel_origin_state: str | None = None
    prep_cancel_requested_at: datetime | None = None
    total_cod_due_pkr: Decimal
    sla_deadline_at: datetime | None = None
    created_at: datetime


class PrepCancelResolveRequest(BaseModel):
    decision: PrepCancelResolveDecision
    reason: str = Field(..., min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str) -> str:
        return _clean_required_text(v)


class PrepCancelResolveResponse(BaseModel):
    order_id: uuid.UUID
    order_status: str
    payment_status: str
    delivery_status: str
    cancellation_reason_code: str | None = None
    stock_restored: bool
    paused_seconds_added: int = 0
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 6-7. Admin Complaints
# ---------------------------------------------------------------------------


class AdminEvidenceLinkItem(BaseModel):
    id: uuid.UUID
    uploaded_by: uuid.UUID
    storage_path: str
    mime_type: str
    file_size_bytes: int
    signed_url: str | None = None
    expires_in_seconds: int = 300
    created_at: datetime


class AdminComplaintItem(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    order_number: str
    order_status: str
    total_cod_due_pkr: Decimal
    customer_id: uuid.UUID
    seller_id: uuid.UUID
    complaint_type: str
    description: str
    seller_response: str | None = None
    status: str
    admin_verdict_notes: str | None = None
    resolved_by: uuid.UUID | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    evidence_files: list[AdminEvidenceLinkItem] = Field(default_factory=list)


class ComplaintResolveRequest(BaseModel):
    verdict: ComplaintResolveVerdict
    notes: str = Field(..., min_length=1, max_length=2000)
    issue_formal_warning: bool = False

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, v: str) -> str:
        return _clean_required_text(v)


class ComplaintResolveResponse(BaseModel):
    complaint_id: uuid.UUID
    order_id: uuid.UUID
    status: str
    order_complaint_open: bool
    seller_verification_status: str
    moderation_action_id: uuid.UUID | None = None
    resolved_by: uuid.UUID
    resolved_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 8-9. Admin COD Discrepancies
# ---------------------------------------------------------------------------


class AdminCodDiscrepancyItem(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    order_number: str
    order_status: str
    payment_status: str
    customer_id: uuid.UUID
    seller_id: uuid.UUID
    reported_by: uuid.UUID
    reported_by_role: str
    expected_cash_pkr: Decimal
    claimed_cash_pkr: Decimal
    description: str
    status: str
    admin_adjusted_cash_pkr: Decimal | None = None
    admin_verdict_notes: str | None = None
    resolved_by: uuid.UUID | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    evidence_files: list[AdminEvidenceLinkItem] = Field(default_factory=list)


class CodDiscrepancyResolveRequest(BaseModel):
    verdict: CodDiscrepancyResolveVerdict
    admin_adjusted_cash_pkr: Decimal | None = Field(default=None, allow_inf_nan=False)
    notes: str = Field(..., min_length=1, max_length=2000)

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, v: str) -> str:
        return _clean_required_text(v)

    @field_validator("admin_adjusted_cash_pkr")
    @classmethod
    def _clean_cash(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return _quantize_money(v)

    @model_validator(mode="after")
    def _validate_adjusted_cash(self) -> "CodDiscrepancyResolveRequest":
        if self.verdict == "RESOLVED_ADJUSTED" and self.admin_adjusted_cash_pkr is None:
            raise ValueError("admin_adjusted_cash_pkr is required when verdict is RESOLVED_ADJUSTED.")
        return self


class CodDiscrepancyResolveResponse(BaseModel):
    discrepancy_id: uuid.UUID
    order_id: uuid.UUID
    status: str
    order_payment_status: str
    collected_cash_pkr: Decimal | None = None
    admin_adjusted_cash_pkr: Decimal | None = None
    resolved_by: uuid.UUID
    resolved_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 10-11. Failed Handovers (OP-09)
# ---------------------------------------------------------------------------


class PendingFailedHandoverItem(BaseModel):
    order_id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    seller_id: uuid.UUID
    fulfilment_type: str
    total_cod_due_pkr: Decimal
    failed_handover_at: datetime | None = None
    failed_handover_reason: str | None = None
    failed_handover_evidence_note: str | None = None
    failed_handover_image_path: str | None = None
    failed_handover_image_signed_url: str | None = None
    failed_handover_admin_status: str
    customer_trust: CodTrustSummary
    created_at: datetime


class FailedHandoverVerifyRequest(BaseModel):
    verdict: FailedHandoverVerifyVerdict
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)


class FailedHandoverVerifyResponse(BaseModel):
    order_id: uuid.UUID
    customer_id: uuid.UUID
    failed_handover_admin_status: str
    rolling_30d_verified_count: int
    failed_handover_review_needed: bool
    auto_restricted: bool = False
    restriction_until: datetime | None = None
    moderation_action_id: uuid.UUID | None = None
    verified_by: uuid.UUID
    verified_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 12. Account Moderation Actions
# ---------------------------------------------------------------------------


class ModerationActionCreateRequest(BaseModel):
    target_user_id: uuid.UUID
    target_seller_id: uuid.UUID | None = None
    trigger_source: ModerationTriggerSource
    action_type: ModerationActionType
    duration_days: int | None = Field(default=None, ge=1, le=365)
    reason: str = Field(..., min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str) -> str:
        return _clean_required_text(v)

    @model_validator(mode="after")
    def _validate_duration(self) -> "ModerationActionCreateRequest":
        if self.action_type == "TEMP_CUSTOMER_RESTRICTION":
            if self.duration_days is None or not (1 <= self.duration_days <= 14):
                raise ValueError("duration_days must be between 1 and 14 for TEMP_CUSTOMER_RESTRICTION.")
        return self


class ModerationActionResponse(BaseModel):
    id: uuid.UUID
    target_user_id: uuid.UUID
    target_seller_id: uuid.UUID | None = None
    trigger_source: str
    action_type: str
    duration_days: int | None = None
    expires_at: datetime | None = None
    is_active: bool
    reason: str
    acted_by: uuid.UUID
    acted_by_role: str
    created_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 13-14. Listing & Review Moderation
# ---------------------------------------------------------------------------


class ListingModerateRequest(BaseModel):
    moderation_status: ListingModerationStatus
    reason: str = Field(..., min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str) -> str:
        return _clean_required_text(v)


class ListingModerateResponse(BaseModel):
    listing_id: uuid.UUID
    seller_id: uuid.UUID
    moderation_status: str
    moderation_reason: str | None = None
    moderated_by: uuid.UUID
    moderated_at: datetime
    audit_log_id: uuid.UUID


class ReviewModerateRequest(BaseModel):
    moderation_status: ReviewModerationStatus
    reason: str = Field(..., min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str) -> str:
        return _clean_required_text(v)


class ReviewModerateResponse(BaseModel):
    review_id: uuid.UUID
    seller_id: uuid.UUID
    moderation_status: str
    moderation_reason: str | None = None
    seller_rating_count: int
    seller_rating_sum: int
    moderated_by: uuid.UUID
    moderated_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 15-16. Global Product Suggestions & Global Products
# ---------------------------------------------------------------------------


class GlobalProductSuggestionItem(BaseModel):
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
    approved_global_product_id: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime


class GlobalProductSuggestionDecisionRequest(BaseModel):
    decision: SuggestionDecision
    review_notes: str | None = Field(default=None, max_length=2000)
    canonical_name_en: str | None = Field(default=None, max_length=200)
    canonical_name_ur: str | None = Field(default=None, max_length=200)
    roman_urdu_aliases: str | None = Field(default=None, max_length=500)
    default_unit_type: GlobalProductUnitType | None = None
    marketplace_category_id: uuid.UUID | None = None
    reference_image_path: str | None = Field(default=None, max_length=512)

    @field_validator("review_notes", "canonical_name_en", "canonical_name_ur", "roman_urdu_aliases", "reference_image_path")
    @classmethod
    def _clean_opt(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)

    @model_validator(mode="after")
    def _validate_reject_notes(self) -> "GlobalProductSuggestionDecisionRequest":
        if self.decision == "REJECT" and not self.review_notes:
            raise ValueError("review_notes is required when rejecting a suggestion.")
        return self


class GlobalProductSuggestionDecisionResponse(BaseModel):
    suggestion_id: uuid.UUID
    status: str
    approved_global_product_id: uuid.UUID | None = None
    reviewed_by: uuid.UUID
    reviewed_at: datetime
    audit_log_id: uuid.UUID


class GlobalProductCreateRequest(BaseModel):
    marketplace_category_id: uuid.UUID
    canonical_name_en: str = Field(..., min_length=1, max_length=200)
    canonical_name_ur: str = Field(..., min_length=1, max_length=200)
    roman_urdu_aliases: str = Field(default="", max_length=500)
    default_unit_type: GlobalProductUnitType
    reference_image_path: str | None = Field(default=None, max_length=512)
    is_active: bool = True
    change_summary: str | None = Field(default=None, max_length=500)

    @field_validator("canonical_name_en", "canonical_name_ur")
    @classmethod
    def _clean_req(cls, v: str) -> str:
        return _clean_required_text(v)

    @field_validator("roman_urdu_aliases")
    @classmethod
    def _clean_aliases(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("NUL bytes are not allowed.")
        return v.strip()

    @field_validator("reference_image_path", "change_summary")
    @classmethod
    def _clean_opt(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)


class GlobalProductUpdateRequest(BaseModel):
    marketplace_category_id: uuid.UUID | None = None
    canonical_name_en: str | None = Field(default=None, min_length=1, max_length=200)
    canonical_name_ur: str | None = Field(default=None, min_length=1, max_length=200)
    roman_urdu_aliases: str | None = Field(default=None, max_length=500)
    default_unit_type: GlobalProductUnitType | None = None
    reference_image_path: str | None = Field(default=None, max_length=512)
    is_active: bool | None = None
    change_summary: str | None = Field(default=None, max_length=500)

    @field_validator("canonical_name_en", "canonical_name_ur")
    @classmethod
    def _clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v)

    @field_validator("roman_urdu_aliases")
    @classmethod
    def _clean_aliases(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if "\x00" in v:
            raise ValueError("NUL bytes are not allowed.")
        return v.strip()

    @field_validator("reference_image_path", "change_summary")
    @classmethod
    def _clean_opt(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)

    @model_validator(mode="after")
    def _require_non_empty_patch(self) -> "GlobalProductUpdateRequest":
        mutable_fields = self.model_fields_set - {"change_summary"}
        if not mutable_fields:
            raise ValueError("At least one global product field must be provided for update.")
        return self


class GlobalProductResponse(BaseModel):
    id: uuid.UUID
    marketplace_category_id: uuid.UUID
    canonical_name_en: str
    canonical_name_ur: str
    roman_urdu_aliases: str
    default_unit_type: str
    reference_image_path: str | None = None
    current_version: int
    is_active: bool
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 17. Super-Admin: Admin User Management
# ---------------------------------------------------------------------------


class AdminUserItem(BaseModel):
    user_id: uuid.UUID
    email: str | None = None
    full_name: str | None = None
    role: str
    is_active: bool
    granted_by: uuid.UUID | None = None
    created_at: datetime
    revoked_at: datetime | None = None
    revoked_by: uuid.UUID | None = None


class AdminUserCreateRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, v: str) -> str:
        cleaned = _clean_required_text(v).lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address.")
        return cleaned

    @field_validator("password")
    @classmethod
    def _clean_password(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("NUL bytes are not allowed.")
        if not v.strip():
            raise ValueError("Password must not be blank.")
        return v

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        return _clean_required_text(v)


class AdminUserCreateResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    created_at: datetime
    audit_log_id: uuid.UUID


class AdminUserRevokeResponse(BaseModel):
    user_id: uuid.UUID
    role: str
    revoked_at: datetime
    revoked_by: uuid.UUID
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 18. Super-Admin: Platform Settings
# ---------------------------------------------------------------------------


class PlatformSettingsResponse(BaseModel):
    singleton_key: str
    gps_snap_threshold_km: Decimal
    pickup_default_radius_km: Decimal
    pickup_city_cap_km: Decimal
    weight_distance: Decimal
    weight_rating: Decimal
    weight_reliability: Decimal
    rating_prior: Decimal
    rating_smoothing_m: int
    reliability_prior: Decimal
    reliability_smoothing_m: int
    default_commission_rate_bps: int
    default_platform_fee_pkr: Decimal
    cod_new_user_cap_pkr: Decimal
    cod_trusted_cap_pkr: Decimal
    cod_watchlist_cap_pkr: Decimal
    cod_trusted_min_orders: int
    cod_pickup_only_strikes: int
    cod_auto_restrict_strikes: int
    cod_auto_restrict_days: int
    updated_by: uuid.UUID | None = None
    updated_at: datetime


class PlatformSettingsUpdateRequest(BaseModel):
    gps_snap_threshold_km: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("999.99"), allow_inf_nan=False)
    pickup_default_radius_km: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("999.99"), allow_inf_nan=False)
    pickup_city_cap_km: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("999.99"), allow_inf_nan=False)
    weight_distance: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("1"), allow_inf_nan=False)
    weight_rating: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("1"), allow_inf_nan=False)
    weight_reliability: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("1"), allow_inf_nan=False)
    rating_prior: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("5"), allow_inf_nan=False)
    rating_smoothing_m: int | None = Field(default=None, ge=0, le=_INT4_MAX)
    reliability_prior: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("1"), allow_inf_nan=False)
    reliability_smoothing_m: int | None = Field(default=None, ge=0, le=_INT4_MAX)
    default_commission_rate_bps: int | None = Field(default=None, ge=0, le=10000)
    default_platform_fee_pkr: Decimal | None = Field(default=None, ge=Decimal("0"), le=_MAX_MONEY_PKR, allow_inf_nan=False)
    cod_new_user_cap_pkr: Decimal | None = Field(default=None, gt=Decimal("0"), le=_MAX_MONEY_PKR, allow_inf_nan=False)
    cod_trusted_cap_pkr: Decimal | None = Field(default=None, gt=Decimal("0"), le=_MAX_MONEY_PKR, allow_inf_nan=False)
    cod_watchlist_cap_pkr: Decimal | None = Field(default=None, gt=Decimal("0"), le=_MAX_MONEY_PKR, allow_inf_nan=False)
    cod_trusted_min_orders: int | None = Field(default=None, ge=1, le=_INT4_MAX)
    cod_pickup_only_strikes: int | None = Field(default=None, ge=1, le=_INT4_MAX)
    cod_auto_restrict_strikes: int | None = Field(default=None, ge=1, le=_INT4_MAX)
    cod_auto_restrict_days: int | None = Field(default=None, ge=1, le=14)
    reason: str | None = Field(default=None, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)

    @field_validator(
        "gps_snap_threshold_km",
        "pickup_default_radius_km",
        "pickup_city_cap_km",
        "rating_prior",
        "default_platform_fee_pkr",
        "cod_new_user_cap_pkr",
        "cod_trusted_cap_pkr",
        "cod_watchlist_cap_pkr",
    )
    @classmethod
    def _q2(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        _validate_finite_decimal(v, max_decimals=2)
        return v.quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    @field_validator("weight_distance", "weight_rating", "weight_reliability", "reliability_prior")
    @classmethod
    def _q3(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        _validate_finite_decimal(v, max_decimals=3)
        return v.quantize(_THREE_DP, rounding=ROUND_HALF_UP)

    @model_validator(mode="after")
    def _require_non_empty_patch(self) -> "PlatformSettingsUpdateRequest":
        mutable_fields = self.model_fields_set - {"reason"}
        if not mutable_fields:
            raise ValueError("At least one platform setting field must be provided for update.")
        if (
            self.cod_pickup_only_strikes is not None
            and self.cod_auto_restrict_strikes is not None
            and self.cod_auto_restrict_strikes < self.cod_pickup_only_strikes
        ):
            raise ValueError("cod_auto_restrict_strikes must be greater than or equal to cod_pickup_only_strikes.")
        return self


# ---------------------------------------------------------------------------
# 19. Super-Admin: Cities, Areas, Marketplace Categories
# ---------------------------------------------------------------------------


class AdminCityCreateRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=100)
    name_en: str = Field(..., min_length=1, max_length=200)
    name_ur: str = Field(..., min_length=1, max_length=200)
    timezone: str = Field(default="Asia/Karachi", min_length=1, max_length=64)
    center_lat: float = Field(..., ge=-90.0, le=90.0, allow_inf_nan=False)
    center_lng: float = Field(..., ge=-180.0, le=180.0, allow_inf_nan=False)
    is_active: bool = False

    @field_validator("slug")
    @classmethod
    def _v_slug(cls, v: str) -> str:
        return _clean_slug(v)

    @field_validator("name_en", "name_ur")
    @classmethod
    def _v_text(cls, v: str) -> str:
        return _clean_required_text(v)

    @field_validator("timezone")
    @classmethod
    def _v_timezone(cls, v: str) -> str:
        return _validate_iana_timezone(v)


class AdminCityUpdateRequest(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=200)
    name_ur: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    center_lat: float | None = Field(default=None, ge=-90.0, le=90.0, allow_inf_nan=False)
    center_lng: float | None = Field(default=None, ge=-180.0, le=180.0, allow_inf_nan=False)
    is_active: bool | None = None

    @field_validator("name_en", "name_ur")
    @classmethod
    def _v_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v)

    @field_validator("timezone")
    @classmethod
    def _v_timezone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_iana_timezone(v)

    @model_validator(mode="after")
    def _require_non_empty_patch(self) -> "AdminCityUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one city field must be provided for update.")
        return self


class AdminCityResponse(BaseModel):
    id: uuid.UUID
    slug: str
    name_en: str
    name_ur: str
    timezone: str
    center_lat: float
    center_lng: float
    is_active: bool
    created_at: datetime
    audit_log_id: uuid.UUID


class AdminAreaCreateRequest(BaseModel):
    city_id: uuid.UUID
    name_en: str = Field(..., min_length=1, max_length=200)
    name_ur: str = Field(..., min_length=1, max_length=200)
    centroid_lat: float = Field(..., ge=-90.0, le=90.0, allow_inf_nan=False)
    centroid_lng: float = Field(..., ge=-180.0, le=180.0, allow_inf_nan=False)
    is_active: bool = True

    @field_validator("name_en", "name_ur")
    @classmethod
    def _v_text(cls, v: str) -> str:
        return _clean_required_text(v)


class AdminAreaUpdateRequest(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=200)
    name_ur: str | None = Field(default=None, min_length=1, max_length=200)
    centroid_lat: float | None = Field(default=None, ge=-90.0, le=90.0, allow_inf_nan=False)
    centroid_lng: float | None = Field(default=None, ge=-180.0, le=180.0, allow_inf_nan=False)
    is_active: bool | None = None

    @field_validator("name_en", "name_ur")
    @classmethod
    def _v_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v)

    @model_validator(mode="after")
    def _require_non_empty_patch(self) -> "AdminAreaUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one area field must be provided for update.")
        return self


class AdminAreaResponse(BaseModel):
    id: uuid.UUID
    city_id: uuid.UUID
    name_en: str
    name_ur: str
    centroid_lat: float
    centroid_lng: float
    is_active: bool
    created_at: datetime
    audit_log_id: uuid.UUID


class AdminMarketplaceCategoryCreateRequest(BaseModel):
    parent_id: uuid.UUID | None = None
    slug: str = Field(..., min_length=1, max_length=100)
    name_en: str = Field(..., min_length=1, max_length=200)
    name_ur: str = Field(..., min_length=1, max_length=200)
    display_order: int = Field(default=0, ge=_INT4_MIN, le=_INT4_MAX)
    is_active: bool = True

    @field_validator("slug")
    @classmethod
    def _v_slug(cls, v: str) -> str:
        return _clean_slug(v)

    @field_validator("name_en", "name_ur")
    @classmethod
    def _v_text(cls, v: str) -> str:
        return _clean_required_text(v)


class AdminMarketplaceCategoryUpdateRequest(BaseModel):
    parent_id: uuid.UUID | None = None
    name_en: str | None = Field(default=None, min_length=1, max_length=200)
    name_ur: str | None = Field(default=None, min_length=1, max_length=200)
    display_order: int | None = Field(default=None, ge=_INT4_MIN, le=_INT4_MAX)
    is_active: bool | None = None

    @field_validator("name_en", "name_ur")
    @classmethod
    def _v_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v)

    @model_validator(mode="after")
    def _require_non_empty_patch(self) -> "AdminMarketplaceCategoryUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one marketplace category field must be provided for update.")
        return self


class AdminMarketplaceCategoryResponse(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None = None
    slug: str
    name_en: str
    name_ur: str
    display_order: int
    is_active: bool
    created_at: datetime
    audit_log_id: uuid.UUID


# ---------------------------------------------------------------------------
# 20. Super-Admin: Audit Logs
# ---------------------------------------------------------------------------


class AdminAuditLogItem(BaseModel):
    id: uuid.UUID
    admin_user_id: uuid.UUID
    admin_role: str
    action_type: str
    target_entity_type: str
    target_entity_id: uuid.UUID | None = None
    before_json: dict[str, Any] | None = None
    after_json: dict[str, Any] | None = None
    reason: str | None = None
    created_at: datetime
