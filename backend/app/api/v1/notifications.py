"""Thin FastAPI routes for Notifications Feed & Read-State Updates (`06` §9)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user
from app.core.db import get_db
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, limiter
from app.schemas.notifications import (
    NotificationListResponse,
    NotificationReadAllResponse,
    NotificationReadResponse,
    NotificationTargetRole,
)
from app.services.notifications import (
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


@router.get("", response_model=NotificationListResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_notifications_feed(
    request: Request,
    response: Response,
    target_role: NotificationTargetRole | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> NotificationListResponse:
    """Return paginated notifications for the authenticated caller (`<= 30`) with `unread_count` (`06` §9)."""
    return await list_notifications(
        session,
        user_id=current_user.id,
        target_role=target_role,
        limit=limit,
        offset=offset,
    )


@router.patch("/{notification_id}/read", response_model=NotificationReadResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def patch_notification_read(
    request: Request,
    response: Response,
    notification_id: uuid.UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> NotificationReadResponse:
    """Mark one notification as read via column-restricted `UPDATE (is_read, read_at)` (`06` §9)."""
    return await mark_notification_read(
        session,
        notification_id=notification_id,
        user_id=current_user.id,
        now_utc=now_utc,
    )


@router.post("/read-all", response_model=NotificationReadAllResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def post_notifications_read_all(
    request: Request,
    response: Response,
    target_role: NotificationTargetRole | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> NotificationReadAllResponse:
    """Mark all caller notifications (optionally filtered by `target_role`) as read (`06` §9)."""
    return await mark_all_notifications_read(
        session,
        user_id=current_user.id,
        target_role=target_role,
        now_utc=now_utc,
    )
