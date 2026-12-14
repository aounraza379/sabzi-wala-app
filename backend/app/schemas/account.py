"""Pydantic schemas for Account, Device Tokens, Security Events, Addresses & Deletion (`06` §3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    contact_phone: str | None = Field(default=None, min_length=7, max_length=32)
    preferred_language: Literal["en", "ur"] | None = None

    @model_validator(mode="after")
    def _ensure_at_least_one_field(self) -> ProfileUpdateRequest:
        if (
            self.full_name is None
            and self.contact_phone is None
            and self.preferred_language is None
        ):
            raise ValueError("At least one profile field must be provided.")
        return self


class ProfileResponse(BaseModel):
    user_id: uuid.UUID
    full_name: str | None = None
    email: str | None = None
    contact_phone: str | None = None
    preferred_language: str
    updated_at: datetime


class DeviceTokenUpsertRequest(BaseModel):
    fcm_token: str = Field(..., min_length=10, max_length=4096)
    platform: Literal["android", "ios", "web"]


class DeviceTokenResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    fcm_token: str
    platform: str
    is_active: bool
    last_seen_at: datetime
    created_at: datetime


class DeviceTokenDeleteResponse(BaseModel):
    id: uuid.UUID
    is_active: bool


class SecurityEventItem(BaseModel):
    id: uuid.UUID
    event_type: str
    ip_address: str | None = None
    user_agent: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class PasswordChangedEventResponse(BaseModel):
    id: uuid.UUID
    event_type: str
    created_at: datetime


class AddressCreateRequest(BaseModel):
    city_id: uuid.UUID
    area_id: uuid.UUID
    label: str = Field(..., min_length=1, max_length=64)
    street_address: str = Field(..., min_length=1, max_length=300)
    landmark: str | None = Field(default=None, max_length=200)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    is_default: bool = False


class AddressUpdateRequest(BaseModel):
    city_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    label: str | None = Field(default=None, min_length=1, max_length=64)
    street_address: str | None = Field(default=None, min_length=1, max_length=300)
    landmark: str | None = Field(default=None, max_length=200)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    is_default: bool | None = None

    @model_validator(mode="after")
    def _ensure_non_empty(self) -> AddressUpdateRequest:
        if all(
            getattr(self, field) is None
            for field in (
                "city_id",
                "area_id",
                "label",
                "street_address",
                "landmark",
                "lat",
                "lng",
                "is_default",
            )
        ):
            raise ValueError("At least one address field must be provided.")
        return self


class AddressItem(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    city_id: uuid.UUID
    area_id: uuid.UUID
    area_name_en: str | None = None
    area_name_ur: str | None = None
    label: str
    street_address: str
    landmark: str | None = None
    lat: float
    lng: float
    is_default: bool
    created_at: datetime


class AddressListResponse(BaseModel):
    items: list[AddressItem]


class AddressDeleteResponse(BaseModel):
    id: uuid.UUID
    deleted_at: datetime


class AccountDeletionResponse(BaseModel):
    status: Literal["ANONYMIZED"] = "ANONYMIZED"
    anonymized_at: datetime
    cleanup_status: Literal["COMPLETED", "PENDING_ASYNC_RETRY"]
