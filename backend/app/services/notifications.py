"""Service layer for Notifications Feed & Column-Restricted Read-State Updates (`06` §9)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_owner
from app.core.errors import AppError
from app.schemas.notifications import (
    NotificationItem,
    NotificationListResponse,
    NotificationReadAllResponse,
    NotificationReadResponse,
    NotificationTargetRole,
)


def _ensure_utc(dt: datetime | None) -> datetime:
    ts = dt or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


async def list_notifications(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    target_role: NotificationTargetRole | None,
    limit: int,
    offset: int,
) -> NotificationListResponse:
    """List paginated notifications for `user_id` with optional `target_role` filter and `unread_count`."""
    where_clauses = ["user_id = :user_id"]
    params: dict[str, Any] = {
        "user_id": user_id,
        "limit": limit,
        "offset": offset,
    }
    if target_role is not None:
        where_clauses.append("target_role = :target_role")
        params["target_role"] = target_role

    where_sql = " AND ".join(where_clauses)

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.notifications WHERE {where_sql}"),
                params,
            )
        ).scalar_one()
    )

    unread_count = int(
        (
            await session.execute(
                text(
                    f"SELECT COUNT(*) FROM public.notifications WHERE {where_sql} AND is_read = FALSE"
                ),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT id,
                       user_id,
                       target_role,
                       order_id,
                       title_en,
                       title_ur,
                       body_en,
                       body_ur,
                       deep_link_route,
                       is_read,
                       read_at,
                       created_at
                FROM public.notifications
                WHERE {where_sql}
                ORDER BY created_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items = [
        NotificationItem(
            id=r["id"],
            user_id=r["user_id"],
            target_role=r["target_role"],
            order_id=r["order_id"],
            title_en=r["title_en"],
            title_ur=r["title_ur"],
            body_en=r["body_en"],
            body_ur=r["body_ur"],
            deep_link_route=r["deep_link_route"],
            is_read=bool(r["is_read"]),
            read_at=r["read_at"],
            created_at=r["created_at"],
        )
        for r in rows
    ]

    return NotificationListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
        unread_count=unread_count,
    )


async def mark_notification_read(
    session: AsyncSession,
    *,
    notification_id: uuid.UUID,
    user_id: uuid.UUID,
    now_utc: datetime | None = None,
) -> NotificationReadResponse:
    """Mark one notification read via column-restricted `UPDATE (is_read, read_at)`."""
    ts = _ensure_utc(now_utc)
    row = (
        await session.execute(
            text(
                """
                SELECT id, user_id, is_read, read_at
                FROM public.notifications
                WHERE id = :notification_id
                FOR UPDATE
                """
            ),
            {"notification_id": notification_id},
        )
    ).mappings().first()

    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Notification not found.")

    assert_owner(row["user_id"], user_id, "Notification does not belong to you.")

    if bool(row["is_read"]) and row["read_at"] is not None:
        return NotificationReadResponse(
            id=row["id"],
            is_read=True,
            read_at=row["read_at"],
        )

    updated = (
        await session.execute(
            text(
                """
                UPDATE public.notifications
                SET is_read = TRUE,
                    read_at = :ts
                WHERE id = :notification_id
                RETURNING id, is_read, read_at
                """
            ),
            {"notification_id": notification_id, "ts": ts},
        )
    ).mappings().one()

    return NotificationReadResponse(
        id=updated["id"],
        is_read=bool(updated["is_read"]),
        read_at=updated["read_at"],
    )


async def mark_all_notifications_read(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    target_role: NotificationTargetRole | None,
    now_utc: datetime | None = None,
) -> NotificationReadAllResponse:
    """Mark all unread notifications for `user_id` (optionally scoped to `target_role`) read."""
    ts = _ensure_utc(now_utc)
    where_clauses = ["user_id = :user_id", "is_read = FALSE"]
    params: dict[str, Any] = {"user_id": user_id, "ts": ts}
    if target_role is not None:
        where_clauses.append("target_role = :target_role")
        params["target_role"] = target_role

    where_sql = " AND ".join(where_clauses)
    result = await session.execute(
        text(
            f"""
            UPDATE public.notifications
            SET is_read = TRUE,
                read_at = :ts
            WHERE {where_sql}
            """
        ),
        params,
    )
    marked_count = int(result.rowcount or 0)
    return NotificationReadAllResponse(
        marked_count=marked_count,
        target_role=target_role,
        read_at=ts,
    )
