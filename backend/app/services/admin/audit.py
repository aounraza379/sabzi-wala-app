"""Shared admin audit-log & role resolution helpers (`06` §10)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser


def resolve_admin_role(current_user: CurrentUser) -> str:
    """Return authoritative admin role (`super_admin` takes precedence over `operational_admin`)."""
    if "super_admin" in current_user.roles:
        return "super_admin"
    return "operational_admin"


def _json_default(obj: Any) -> Any:
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return str(obj)
    return str(obj)


async def record_admin_audit_log(
    session: AsyncSession,
    *,
    admin_user_id: uuid.UUID,
    admin_role: str,
    action_type: str,
    target_entity_type: str,
    target_entity_id: uuid.UUID | None = None,
    before_json: dict[str, Any] | None = None,
    after_json: dict[str, Any] | None = None,
    reason: str | None = None,
    now_utc: datetime | None = None,
) -> uuid.UUID:
    """Append one immutable row to `public.admin_audit_logs` inside the caller's transaction."""
    ts = now_utc or datetime.now(timezone.utc)
    audit_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.admin_audit_logs (
                    admin_user_id,
                    admin_role,
                    action_type,
                    target_entity_type,
                    target_entity_id,
                    before_json,
                    after_json,
                    reason,
                    created_at
                )
                VALUES (
                    :admin_user_id,
                    :admin_role,
                    :action_type,
                    :target_entity_type,
                    :target_entity_id,
                    CAST(:before_json AS jsonb),
                    CAST(:after_json AS jsonb),
                    :reason,
                    :created_at
                )
                RETURNING id
                """
            ),
            {
                "admin_user_id": admin_user_id,
                "admin_role": admin_role,
                "action_type": action_type,
                "target_entity_type": target_entity_type,
                "target_entity_id": target_entity_id,
                "before_json": (
                    json.dumps(before_json, default=_json_default)
                    if before_json is not None
                    else None
                ),
                "after_json": (
                    json.dumps(after_json, default=_json_default)
                    if after_json is not None
                    else None
                ),
                "reason": reason,
                "created_at": ts,
            },
        )
    ).scalar_one()
    return audit_id
