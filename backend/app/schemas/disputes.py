"""Pydantic schemas for Disputes, Evidence Files, and Verified Reviews (`06` §9, §9.1)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.services.storage import is_safe_storage_path

_TWO_DP = Decimal("0.01")
_MAX_MONEY_PKR = Decimal("99999999.99")

ComplaintType = Literal[
    "SPOILED_ITEM",
    "WRONG_WEIGHT",
    "MISSING_ITEM",
    "LATE_HANDOVER",
    "BEHAVIOR",
    "OTHER",
]


def _validate_non_blank_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL bytes are not allowed.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Text must not be blank.")
    return cleaned


def _validate_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    if "\x00" in value:
        raise ValueError("NUL bytes are not allowed.")
    cleaned = value.strip()
    return cleaned if cleaned else None


# ---------------------------------------------------------------------------
# 1. Signed upload URL for dispute evidence
# ---------------------------------------------------------------------------


class DisputeEvidenceUploadUrlRequest(BaseModel):
    mime_type: str = Field(..., min_length=1, max_length=128)
    file_size_bytes: int
    order_id: uuid.UUID | None = None

    @field_validator("mime_type")
    @classmethod
    def _clean_mime(cls, v: str) -> str:
        return _validate_non_blank_text(v)


class DisputeEvidenceUploadUrlResponse(BaseModel):
    bucket: str
    storage_path: str
    upload_url: str
    token: str | None = None
    expires_in_seconds: int


# ---------------------------------------------------------------------------
# Shared evidence file input & item schemas
# ---------------------------------------------------------------------------


class DisputeEvidenceFileInput(BaseModel):
    storage_path: str = Field(..., min_length=1, max_length=512)
    mime_type: str = Field(..., min_length=1, max_length=128)
    file_size_bytes: int

    @field_validator("storage_path")
    @classmethod
    def _validate_storage_path(cls, v: str) -> str:
        cleaned = _validate_non_blank_text(v)
        if not is_safe_storage_path(cleaned):
            raise ValueError("Invalid storage_path.")
        return cleaned

    @field_validator("mime_type")
    @classmethod
    def _clean_mime(cls, v: str) -> str:
        return _validate_non_blank_text(v)


class DisputeEvidenceFileItem(BaseModel):
    id: uuid.UUID
    complaint_id: uuid.UUID | None = None
    cod_discrepancy_id: uuid.UUID | None = None
    uploaded_by: uuid.UUID
    storage_path: str
    mime_type: str
    file_size_bytes: int
    created_at: datetime


# ---------------------------------------------------------------------------
# 2. Order complaints
# ---------------------------------------------------------------------------


class OrderComplaintCreateRequest(BaseModel):
    complaint_type: ComplaintType
    description: str = Field(..., min_length=1, max_length=2000)
    evidence_files: list[DisputeEvidenceFileInput] = Field(default_factory=list, max_length=10)

    @field_validator("description")
    @classmethod
    def _clean_description(cls, v: str) -> str:
        return _validate_non_blank_text(v)


class OrderComplaintResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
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
    updated_at: datetime
    evidence_files: list[DisputeEvidenceFileItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 3 & 4. COD discrepancies & customer note
# ---------------------------------------------------------------------------


class CodDiscrepancyCreateRequest(BaseModel):
    claimed_cash_pkr: Decimal = Field(
        ...,
        ge=Decimal("0.00"),
        le=_MAX_MONEY_PKR,
        allow_inf_nan=False,
    )
    description: str = Field(..., min_length=1, max_length=2000)
    evidence_files: list[DisputeEvidenceFileInput] = Field(default_factory=list, max_length=10)

    @field_validator("claimed_cash_pkr", mode="after")
    @classmethod
    def _validate_claimed_cash(cls, value: Decimal) -> Decimal:
        exp = value.as_tuple().exponent
        if not isinstance(exp, int) or exp < -2:
            raise ValueError("claimed_cash_pkr must have at most 2 decimal places.")
        return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    @field_validator("description")
    @classmethod
    def _clean_description(cls, v: str) -> str:
        return _validate_non_blank_text(v)


class CodDiscrepancyCustomerNoteRequest(BaseModel):
    note: str = Field(..., min_length=1, max_length=2000)
    evidence_files: list[DisputeEvidenceFileInput] = Field(default_factory=list, max_length=10)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, v: str) -> str:
        return _validate_non_blank_text(v)


class CodDiscrepancyResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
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
    updated_at: datetime
    evidence_files: list[DisputeEvidenceFileItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 5. Seller response to complaint
# ---------------------------------------------------------------------------


class ComplaintSellerResponseRequest(BaseModel):
    seller_response: str = Field(..., min_length=1, max_length=2000)
    evidence_files: list[DisputeEvidenceFileInput] = Field(default_factory=list, max_length=10)

    @field_validator("seller_response")
    @classmethod
    def _clean_seller_response(cls, v: str) -> str:
        return _validate_non_blank_text(v)


# ---------------------------------------------------------------------------
# 6 & 7. Dispute evidence signed download URL & delete
# ---------------------------------------------------------------------------


class DisputeEvidenceSignedUrlResponse(BaseModel):
    evidence_id: uuid.UUID
    bucket: str
    storage_path: str
    signed_url: str
    expires_in_seconds: int


class DisputeEvidenceDeleteResponse(BaseModel):
    deleted: bool = True
    evidence_id: uuid.UUID


# ---------------------------------------------------------------------------
# 8. Verified order review
# ---------------------------------------------------------------------------


class ReviewCreateRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    comment_text: str | None = Field(default=None, max_length=2000)
    image_paths: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("comment_text")
    @classmethod
    def _clean_comment(cls, v: str | None) -> str | None:
        return _validate_optional_text(v)

    @field_validator("image_paths")
    @classmethod
    def _validate_image_paths(cls, values: list[str]) -> list[str]:
        cleaned_list: list[str] = []
        for item in values:
            cleaned = _validate_non_blank_text(item)
            if len(cleaned) > 512 or not is_safe_storage_path(cleaned):
                raise ValueError("Each image path must be a safe storage path.")
            cleaned_list.append(cleaned)
        return cleaned_list


class ReviewResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    customer_id: uuid.UUID
    seller_id: uuid.UUID
    rating: int
    comment_text: str | None = None
    image_paths: list[str] = Field(default_factory=list)
    moderation_status: str
    created_at: datetime
