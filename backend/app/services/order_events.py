"""Transactional order event helpers: status history, bilingual notifications/outbox, and scheduled jobs.

All helpers execute inside the caller's existing READ COMMITTED transaction so
state changes, audit trails, outbox rows, and timers commit or roll back atomically.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class NotificationSpec:
    """Bilingual notification + outbox specification for one recipient."""

    user_id: uuid.UUID
    target_role: str
    event_type: str
    event_seq: int
    title_en: str
    title_ur: str
    body_en: str
    body_ur: str
    deep_link_route: str
    extra_payload: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ScheduledJobSpec:
    """Scheduled timer specification for `scheduled_jobs`."""

    job_type: str
    run_at: datetime
    payload_json: dict[str, Any] | None = None


def build_notification_idempotency_key(
    *,
    order_id: uuid.UUID,
    event_type: str,
    event_seq: int,
    user_id: uuid.UUID,
    target_role: str,
) -> str:
    """Canonical idempotency key: `order:{order_id}:{event_type}:{event_seq}:user:{user_id}:{target_role}`."""
    return f"order:{order_id}:{event_type}:{event_seq}:user:{user_id}:{target_role}"


def build_entity_notification_idempotency_key(
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    event_type: str,
    event_seq: int,
    user_id: uuid.UUID,
    target_role: str,
) -> str:
    """Canonical idempotency key for non-order notifications (`order_id IS NULL`)."""
    return f"entity:{entity_type}:{entity_id}:{event_type}:{event_seq}:user:{user_id}:{target_role}"


async def record_status_transition(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    from_order_status: str | None,
    to_order_status: str,
    from_payment_status: str | None,
    to_payment_status: str,
    from_delivery_status: str | None,
    to_delivery_status: str,
    actor_user_id: uuid.UUID | None,
    actor_role: str,
    reason_code: str | None = None,
    note: str | None = None,
    now_utc: datetime | None = None,
) -> uuid.UUID:
    """Append one immutable row to `public.order_status_history`."""
    ts = now_utc or datetime.now(timezone.utc)
    history_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.order_status_history (
                    order_id,
                    from_order_status,
                    to_order_status,
                    from_payment_status,
                    to_payment_status,
                    from_delivery_status,
                    to_delivery_status,
                    actor_user_id,
                    actor_role,
                    reason_code,
                    note,
                    created_at
                )
                VALUES (
                    :order_id,
                    :from_order_status,
                    :to_order_status,
                    :from_payment_status,
                    :to_payment_status,
                    :from_delivery_status,
                    :to_delivery_status,
                    :actor_user_id,
                    :actor_role,
                    :reason_code,
                    :note,
                    :created_at
                )
                RETURNING id
                """
            ),
            {
                "order_id": order_id,
                "from_order_status": from_order_status,
                "to_order_status": to_order_status,
                "from_payment_status": from_payment_status,
                "to_payment_status": to_payment_status,
                "from_delivery_status": from_delivery_status,
                "to_delivery_status": to_delivery_status,
                "actor_user_id": actor_user_id,
                "actor_role": actor_role,
                "reason_code": reason_code,
                "note": note,
                "created_at": ts,
            },
        )
    ).scalar_one()
    return history_id


async def emit_bilingual_notification(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    spec: NotificationSpec,
    now_utc: datetime | None = None,
) -> uuid.UUID | None:
    """Idempotently insert `notifications` and matching `notification_outbox` preserving 4-col FK."""
    ts = now_utc or datetime.now(timezone.utc)
    idem_key = build_notification_idempotency_key(
        order_id=order_id,
        event_type=spec.event_type,
        event_seq=spec.event_seq,
        user_id=spec.user_id,
        target_role=spec.target_role,
    )

    notification_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.notifications (
                    user_id,
                    target_role,
                    order_id,
                    idempotency_key,
                    title_en,
                    title_ur,
                    body_en,
                    body_ur,
                    deep_link_route,
                    created_at
                )
                VALUES (
                    :user_id,
                    :target_role,
                    :order_id,
                    :idempotency_key,
                    :title_en,
                    :title_ur,
                    :body_en,
                    :body_ur,
                    :deep_link_route,
                    :created_at
                )
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING id
                """
            ),
            {
                "user_id": spec.user_id,
                "target_role": spec.target_role,
                "order_id": order_id,
                "idempotency_key": idem_key,
                "title_en": spec.title_en,
                "title_ur": spec.title_ur,
                "body_en": spec.body_en,
                "body_ur": spec.body_ur,
                "deep_link_route": spec.deep_link_route,
                "created_at": ts,
            },
        )
    ).scalar_one_or_none()

    if notification_id is None:
        return None

    payload: dict[str, Any] = {
        "order_id": str(order_id),
        "event_type": spec.event_type,
        "event_seq": spec.event_seq,
        "title_en": spec.title_en,
        "title_ur": spec.title_ur,
        "body_en": spec.body_en,
        "body_ur": spec.body_ur,
        "deep_link_route": spec.deep_link_route,
    }
    if spec.extra_payload:
        payload.update(spec.extra_payload)

    await session.execute(
        text(
            """
            INSERT INTO public.notification_outbox (
                notification_id,
                idempotency_key,
                target_user_id,
                target_role,
                payload_json,
                status,
                next_retry_at,
                created_at
            )
            VALUES (
                :notification_id,
                :idempotency_key,
                :target_user_id,
                :target_role,
                CAST(:payload_json AS jsonb),
                'PENDING',
                :next_retry_at,
                :created_at
            )
            ON CONFLICT (idempotency_key) DO NOTHING
            """
        ),
        {
            "notification_id": notification_id,
            "idempotency_key": idem_key,
            "target_user_id": spec.user_id,
            "target_role": spec.target_role,
            "payload_json": json.dumps(payload),
            "next_retry_at": ts,
            "created_at": ts,
        },
    )
    return notification_id


async def emit_entity_notification(
    session: AsyncSession,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    spec: NotificationSpec,
    order_id: uuid.UUID | None = None,
    now_utc: datetime | None = None,
) -> uuid.UUID | None:
    """Idempotently insert a non-order (or entity-scoped) `notifications` + `notification_outbox` pair."""
    ts = now_utc or datetime.now(timezone.utc)
    idem_key = build_entity_notification_idempotency_key(
        entity_type=entity_type,
        entity_id=entity_id,
        event_type=spec.event_type,
        event_seq=spec.event_seq,
        user_id=spec.user_id,
        target_role=spec.target_role,
    )

    notification_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.notifications (
                    user_id,
                    target_role,
                    order_id,
                    idempotency_key,
                    title_en,
                    title_ur,
                    body_en,
                    body_ur,
                    deep_link_route,
                    created_at
                )
                VALUES (
                    :user_id,
                    :target_role,
                    :order_id,
                    :idempotency_key,
                    :title_en,
                    :title_ur,
                    :body_en,
                    :body_ur,
                    :deep_link_route,
                    :created_at
                )
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING id
                """
            ),
            {
                "user_id": spec.user_id,
                "target_role": spec.target_role,
                "order_id": order_id,
                "idempotency_key": idem_key,
                "title_en": spec.title_en,
                "title_ur": spec.title_ur,
                "body_en": spec.body_en,
                "body_ur": spec.body_ur,
                "deep_link_route": spec.deep_link_route,
                "created_at": ts,
            },
        )
    ).scalar_one_or_none()

    if notification_id is None:
        return None

    payload: dict[str, Any] = {
        "entity_type": entity_type,
        "entity_id": str(entity_id),
        "order_id": str(order_id) if order_id is not None else None,
        "event_type": spec.event_type,
        "event_seq": spec.event_seq,
        "title_en": spec.title_en,
        "title_ur": spec.title_ur,
        "body_en": spec.body_en,
        "body_ur": spec.body_ur,
        "deep_link_route": spec.deep_link_route,
    }
    if spec.extra_payload:
        payload.update(spec.extra_payload)

    await session.execute(
        text(
            """
            INSERT INTO public.notification_outbox (
                notification_id,
                idempotency_key,
                target_user_id,
                target_role,
                payload_json,
                status,
                next_retry_at,
                created_at
            )
            VALUES (
                :notification_id,
                :idempotency_key,
                :target_user_id,
                :target_role,
                CAST(:payload_json AS jsonb),
                'PENDING',
                :next_retry_at,
                :created_at
            )
            ON CONFLICT (idempotency_key) DO NOTHING
            """
        ),
        {
            "notification_id": notification_id,
            "idempotency_key": idem_key,
            "target_user_id": spec.user_id,
            "target_role": spec.target_role,
            "payload_json": json.dumps(payload),
            "next_retry_at": ts,
            "created_at": ts,
        },
    )
    return notification_id


async def schedule_job(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    job_type: str,
    run_at: datetime,
    payload_json: dict[str, Any] | None = None,
    now_utc: datetime | None = None,
) -> uuid.UUID:
    """Insert a `PENDING` timer row in `public.scheduled_jobs`."""
    ts = now_utc or datetime.now(timezone.utc)
    job_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.scheduled_jobs (
                    order_id,
                    job_type,
                    status,
                    run_at,
                    next_retry_at,
                    payload_json,
                    created_at
                )
                VALUES (
                    :order_id,
                    :job_type,
                    'PENDING',
                    :run_at,
                    :next_retry_at,
                    CAST(:payload_json AS jsonb),
                    :created_at
                )
                RETURNING id
                """
            ),
            {
                "order_id": order_id,
                "job_type": job_type,
                "run_at": run_at,
                "next_retry_at": run_at,
                "payload_json": json.dumps(payload_json or {}),
                "created_at": ts,
            },
        )
    ).scalar_one()
    return job_id


async def cancel_pending_jobs(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    job_types: Sequence[str] | None = None,
    now_utc: datetime | None = None,
) -> list[uuid.UUID]:
    """Lock (Rank 4) and cancel `PENDING` `scheduled_jobs` for `order_id`."""
    ts = now_utc or datetime.now(timezone.utc)
    if job_types is not None:
        job_ids = list(
            (
                await session.execute(
                    text(
                        """
                        SELECT id
                        FROM public.scheduled_jobs
                        WHERE order_id = :order_id
                          AND status = 'PENDING'
                          AND job_type = ANY(:job_types)
                        ORDER BY id ASC
                        FOR UPDATE
                        """
                    ),
                    {"order_id": order_id, "job_types": list(job_types)},
                )
            ).scalars().all()
        )
    else:
        job_ids = list(
            (
                await session.execute(
                    text(
                        """
                        SELECT id
                        FROM public.scheduled_jobs
                        WHERE order_id = :order_id
                          AND status = 'PENDING'
                        ORDER BY id ASC
                        FOR UPDATE
                        """
                    ),
                    {"order_id": order_id},
                )
            ).scalars().all()
        )

    if not job_ids:
        return []

    await session.execute(
        text(
            """
            UPDATE public.scheduled_jobs
            SET status = 'CANCELLED', cancelled_at = :cancelled_at
            WHERE id = ANY(:job_ids)
            """
        ),
        {"job_ids": job_ids, "cancelled_at": ts},
    )
    return job_ids


async def emit_order_event(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    from_order_status: str | None,
    to_order_status: str,
    from_payment_status: str | None,
    to_payment_status: str,
    from_delivery_status: str | None,
    to_delivery_status: str,
    actor_user_id: uuid.UUID | None,
    actor_role: str,
    reason_code: str | None = None,
    note: str | None = None,
    notifications: Sequence[NotificationSpec] = (),
    cancel_job_types: Sequence[str] | None = None,
    schedule_jobs: Sequence[ScheduledJobSpec] = (),
    now_utc: datetime | None = None,
) -> uuid.UUID:
    """Atomically record status history, update scheduled jobs, and emit notifications/outbox."""
    ts = now_utc or datetime.now(timezone.utc)

    history_id = await record_status_transition(
        session,
        order_id=order_id,
        from_order_status=from_order_status,
        to_order_status=to_order_status,
        from_payment_status=from_payment_status,
        to_payment_status=to_payment_status,
        from_delivery_status=from_delivery_status,
        to_delivery_status=to_delivery_status,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        reason_code=reason_code,
        note=note,
        now_utc=ts,
    )

    if cancel_job_types is not None:
        await cancel_pending_jobs(
            session,
            order_id=order_id,
            job_types=cancel_job_types,
            now_utc=ts,
        )

    for job_spec in schedule_jobs:
        await schedule_job(
            session,
            order_id=order_id,
            job_type=job_spec.job_type,
            run_at=job_spec.run_at,
            payload_json=job_spec.payload_json,
            now_utc=ts,
        )

    for notif_spec in notifications:
        await emit_bilingual_notification(
            session,
            order_id=order_id,
            spec=notif_spec,
            now_utc=ts,
        )

    return history_id
