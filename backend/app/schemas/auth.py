"""Auth response schemas (`06` §3.1)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

CodTrustTier = Literal["NEW", "TRUSTED", "WATCHLIST", "PICKUP_ONLY"]


class CodTrustSummary(BaseModel):
    """Customer Smart COD trust tier, order/strike counters, and per-order COD cap."""

    tier: CodTrustTier
    completed_orders: int
    verified_refusals_30d: int
    max_cod_pkr: Decimal


class AuthMeResponse(BaseModel):
    """Response payload for `GET /api/v1/auth/me`."""

    user_id: uuid.UUID
    full_name: str | None
    email: str | None
    contact_phone: str | None
    preferred_language: str
    roles: list[str]
    seller_status: str
    seller_id: uuid.UUID | None
    is_restricted: bool
    restriction_until: datetime | None
    is_banned: bool
    cod_trust: CodTrustSummary
