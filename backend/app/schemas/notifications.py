"""Pydantic schemas for Notifications Feed & Read State (`06` §9)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

NotificationTargetRole = Literal[
    "customer",
    "seller",
    "operational_admin",
    "super_admin",
]


class NotificationItem(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    target_role: str
    order_id: uuid.UUID | None = None
    title_en: str
    title_ur: str
    body_en: str
    body_ur: str
    deep_link_route: str
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationItem]
    total: int
    limit: int
    offset: int
    has_more: bool
    unread_count: int


class NotificationReadResponse(BaseModel):
    id: uuid.UUID
    is_read: bool
    read_at: datetime


class NotificationReadAllResponse(BaseModel):
    marked_count: int
    target_role: str | None = None
    read_at: datetime
