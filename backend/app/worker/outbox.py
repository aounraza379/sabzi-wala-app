"""Notification outbox dispatcher (`notification_outbox`) implementing `06` §11.3.

Enforces strict single-loop, sequential, non-overlapping cycle serialization:
  1. `Tx A` (READ COMMITTED): claim due `PENDING` outbox rows (`FOR UPDATE SKIP LOCKED`)
     and load active `user_device_tokens`, then **commit and close `Tx A` before any HTTP call**.
  2. External FCM HTTP v1 dispatch (zero open DB transactions).
  3. `Tx B` (READ COMMITTED): lock `notification_outbox FOR UPDATE` (never touching
     `notifications` or `orders`), deactivate invalid tokens, and commit `SENT`, retry
     backoff (`+10s`, `+30s`, `+60s` clamped), or `FAILED` (at `attempts >= max_attempts`
     or when all active tokens are invalid).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.worker.fcm import FCMSender, build_fcm_data_payload

logger = logging.getLogger(__name__)

# Exponential retry delays (+10s, +30s, +60s; clamped at +60s for attempt 4 -> 5)
OUTBOX_RETRY_BACKOFF_SECONDS: tuple[int, ...] = (10, 30, 60)
_LAST_ERROR_MAX_LEN = 500


@dataclass(frozen=True, slots=True)
class _ActiveToken:
    id: uuid.UUID
    user_id: uuid.UUID
    fcm_token: str


@dataclass(frozen=True, slots=True)
class _DispatchBatchItem:
    outbox_id: uuid.UUID
    notification_id: uuid.UUID
    total_tokens: int
    sent_count: int
    invalid_token_ids: tuple[uuid.UUID, ...]
    retryable_error: str | None
    invalid_error: str | None


@dataclass(frozen=True, slots=True)
class OutboxDispatchOutcome:
    """Outcome of dispatching one `notification_outbox` row."""

    outbox_id: uuid.UUID
    notification_id: uuid.UUID
    status: str  # SENT | RETRIED | FAILED | NOOP
    attempts: int
    deactivated_token_ids: tuple[uuid.UUID, ...] = ()
    next_retry_at: datetime | None = None


def _utc_now(now_fn: Callable[[], datetime] | None = None) -> datetime:
    dt = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _truncate_error(msg: str | None) -> str | None:
    if msg is None:
        return None
    cleaned = msg.replace("\x00", "").strip()
    if len(cleaned) > _LAST_ERROR_MAX_LEN:
        return cleaned[: _LAST_ERROR_MAX_LEN - 3] + "..."
    return cleaned


async def _claim_outbox_batch_tx_a(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    now_utc: datetime,
    batch_size: int,
    target_user_ids: Sequence[uuid.UUID] | None = None,
) -> tuple[list[dict[str, Any]], dict[uuid.UUID, list[_ActiveToken]]]:
    """`Tx A`: claim due `PENDING` outbox rows & active device tokens, then commit and close."""
    if target_user_ids is not None and len(target_user_ids) == 0:
        return [], {}

    async with session_factory() as session:
        async with session.begin():
            if target_user_ids is not None:
                rows = (
                    await session.execute(
                        text(
                            """
                            SELECT id,
                                   notification_id,
                                   idempotency_key,
                                   target_user_id,
                                   target_role,
                                   payload_json,
                                   attempts,
                                   max_attempts
                            FROM public.notification_outbox
                            WHERE status = 'PENDING'
                              AND next_retry_at <= :now_utc
                              AND target_user_id = ANY(CAST(:target_user_ids AS uuid[]))
                            ORDER BY next_retry_at ASC, id ASC
                            LIMIT :limit
                            FOR UPDATE SKIP LOCKED
                            """
                        ),
                        {
                            "now_utc": now_utc,
                            "limit": batch_size,
                            "target_user_ids": list(target_user_ids),
                        },
                    )
                ).mappings().all()
            else:
                rows = (
                    await session.execute(
                        text(
                            """
                            SELECT id,
                                   notification_id,
                                   idempotency_key,
                                   target_user_id,
                                   target_role,
                                   payload_json,
                                   attempts,
                                   max_attempts
                            FROM public.notification_outbox
                            WHERE status = 'PENDING'
                              AND next_retry_at <= :now_utc
                            ORDER BY next_retry_at ASC, id ASC
                            LIMIT :limit
                            FOR UPDATE SKIP LOCKED
                            """
                        ),
                        {"now_utc": now_utc, "limit": batch_size},
                    )
                ).mappings().all()

            claimed = [dict(r) for r in rows]
            if not claimed:
                return [], {}

            user_ids = sorted({row["target_user_id"] for row in claimed})
            token_rows = (
                await session.execute(
                    text(
                        """
                        SELECT id, user_id, fcm_token
                        FROM public.user_device_tokens
                        WHERE user_id = ANY(:user_ids)
                          AND is_active = TRUE
                        ORDER BY user_id ASC, id ASC
                        """
                    ),
                    {"user_ids": user_ids},
                )
            ).mappings().all()

            tokens_by_user: dict[uuid.UUID, list[_ActiveToken]] = {}
            for tr in token_rows:
                tokens_by_user.setdefault(tr["user_id"], []).append(
                    _ActiveToken(
                        id=tr["id"],
                        user_id=tr["user_id"],
                        fcm_token=tr["fcm_token"],
                    )
                )

    # Tx A is now committed and closed before returning
    return claimed, tokens_by_user


async def _commit_outcome_tx_b(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    item: _DispatchBatchItem,
    now_utc: datetime,
) -> OutboxDispatchOutcome:
    """`Tx B`: lock `notification_outbox FOR UPDATE` (never touch `notifications`/`orders`)."""
    async with session_factory() as session:
        async with session.begin():
            row = (
                await session.execute(
                    text(
                        """
                        SELECT id, notification_id, status, attempts, max_attempts
                        FROM public.notification_outbox
                        WHERE id = :outbox_id
                        FOR UPDATE
                        """
                    ),
                    {"outbox_id": item.outbox_id},
                )
            ).mappings().first()

            if row is None or row["status"] != "PENDING":
                return OutboxDispatchOutcome(
                    outbox_id=item.outbox_id,
                    notification_id=item.notification_id,
                    status="NOOP",
                    attempts=int(row["attempts"]) if row is not None else 0,
                )

            if item.invalid_token_ids:
                await session.execute(
                    text(
                        """
                        UPDATE public.user_device_tokens
                        SET is_active = FALSE
                        WHERE id = ANY(:token_ids)
                        """
                    ),
                    {"token_ids": list(item.invalid_token_ids)},
                )

            current_attempts = int(row["attempts"])
            max_attempts = int(row["max_attempts"])

            # Case 1: Any token succeeded OR user has 0 active tokens -> SENT
            if item.total_tokens == 0 or item.sent_count > 0:
                await session.execute(
                    text(
                        """
                        UPDATE public.notification_outbox
                        SET status = 'SENT',
                            sent_at = :now_utc,
                            last_error = NULL
                        WHERE id = :outbox_id
                        """
                    ),
                    {"outbox_id": item.outbox_id, "now_utc": now_utc},
                )
                return OutboxDispatchOutcome(
                    outbox_id=item.outbox_id,
                    notification_id=item.notification_id,
                    status="SENT",
                    attempts=current_attempts,
                    deactivated_token_ids=item.invalid_token_ids,
                )

            # Case 2: All active tokens were INVALID_TOKEN -> FAILED immediately
            if item.retryable_error is None:
                attempts_next = current_attempts + 1
                err_msg = _truncate_error(
                    item.invalid_error or "ALL_DEVICE_TOKENS_INVALID"
                )
                await session.execute(
                    text(
                        """
                        UPDATE public.notification_outbox
                        SET status = 'FAILED',
                            attempts = :attempts_next,
                            last_error = :last_error
                        WHERE id = :outbox_id
                        """
                    ),
                    {
                        "outbox_id": item.outbox_id,
                        "attempts_next": attempts_next,
                        "last_error": err_msg,
                    },
                )
                return OutboxDispatchOutcome(
                    outbox_id=item.outbox_id,
                    notification_id=item.notification_id,
                    status="FAILED",
                    attempts=attempts_next,
                    deactivated_token_ids=item.invalid_token_ids,
                )

            # Case 3: Retryable failure -> backoff (+10s, +30s, +60s clamped) or FAILED at max_attempts
            attempts_next = current_attempts + 1
            err_msg = _truncate_error(item.retryable_error)
            if attempts_next >= max_attempts:
                await session.execute(
                    text(
                        """
                        UPDATE public.notification_outbox
                        SET status = 'FAILED',
                            attempts = :attempts_next,
                            last_error = :last_error
                        WHERE id = :outbox_id
                        """
                    ),
                    {
                        "outbox_id": item.outbox_id,
                        "attempts_next": attempts_next,
                        "last_error": err_msg,
                    },
                )
                logger.critical(
                    "CRITICAL_OUTBOX_DELIVERY_FAILED outbox_id=%s notification_id=%s attempts=%s last_error=%s",
                    item.outbox_id,
                    item.notification_id,
                    attempts_next,
                    err_msg,
                )
                return OutboxDispatchOutcome(
                    outbox_id=item.outbox_id,
                    notification_id=item.notification_id,
                    status="FAILED",
                    attempts=attempts_next,
                    deactivated_token_ids=item.invalid_token_ids,
                )

            delay_idx = min(attempts_next - 1, len(OUTBOX_RETRY_BACKOFF_SECONDS) - 1)
            delay_seconds = OUTBOX_RETRY_BACKOFF_SECONDS[delay_idx]
            next_retry_at = now_utc + timedelta(seconds=delay_seconds)

            await session.execute(
                text(
                    """
                    UPDATE public.notification_outbox
                    SET attempts = :attempts_next,
                        next_retry_at = :next_retry_at,
                        last_error = :last_error
                    WHERE id = :outbox_id
                    """
                ),
                {
                    "outbox_id": item.outbox_id,
                    "attempts_next": attempts_next,
                    "next_retry_at": next_retry_at,
                    "last_error": err_msg,
                },
            )
            return OutboxDispatchOutcome(
                outbox_id=item.outbox_id,
                notification_id=item.notification_id,
                status="RETRIED",
                attempts=attempts_next,
                deactivated_token_ids=item.invalid_token_ids,
                next_retry_at=next_retry_at,
            )


async def run_outbox_poll_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    sender: FCMSender,
    batch_size: int = 50,
    now_fn: Callable[[], datetime] | None = None,
    target_user_ids: Sequence[uuid.UUID] | None = None,
) -> list[OutboxDispatchOutcome]:
    """Execute one strictly sequential, non-overlapping outbox dispatch cycle (`Tx A` -> FCM -> `Tx B`)."""
    ts_claim = _utc_now(now_fn)

    # 1. Tx A: claim batch & active tokens, then commit and close DB session BEFORE FCM
    claimed_rows, tokens_by_user = await _claim_outbox_batch_tx_a(
        session_factory,
        now_utc=ts_claim,
        batch_size=batch_size,
        target_user_ids=target_user_ids,
    )
    if not claimed_rows:
        return []

    # 2. External FCM HTTP v1 calls with ZERO open DB transactions
    dispatch_items: list[_DispatchBatchItem] = []
    for row in claimed_rows:
        outbox_id: uuid.UUID = row["id"]
        notification_id: uuid.UUID = row["notification_id"]
        target_user_id: uuid.UUID = row["target_user_id"]
        tokens = tokens_by_user.get(target_user_id, [])

        if not tokens:
            dispatch_items.append(
                _DispatchBatchItem(
                    outbox_id=outbox_id,
                    notification_id=notification_id,
                    total_tokens=0,
                    sent_count=0,
                    invalid_token_ids=(),
                    retryable_error=None,
                    invalid_error=None,
                )
            )
            continue

        title, body, data = build_fcm_data_payload(row)
        sent_count = 0
        invalid_ids: list[uuid.UUID] = []
        retryable_error: str | None = None
        invalid_error: str | None = None

        for tok in tokens:
            try:
                status, err = await sender.send(
                    fcm_token=tok.fcm_token,
                    title=title,
                    body=body,
                    data=data,
                )
            except Exception as exc:
                status = "RETRYABLE"
                err = f"{type(exc).__name__}: {exc}"

            if status == "SENT":
                sent_count += 1
            elif status == "INVALID_TOKEN":
                invalid_ids.append(tok.id)
                if invalid_error is None:
                    invalid_error = err or "INVALID_TOKEN"
            else:
                if retryable_error is None:
                    retryable_error = err or "FCM_RETRYABLE_ERROR"

        dispatch_items.append(
            _DispatchBatchItem(
                outbox_id=outbox_id,
                notification_id=notification_id,
                total_tokens=len(tokens),
                sent_count=sent_count,
                invalid_token_ids=tuple(invalid_ids),
                retryable_error=retryable_error,
                invalid_error=invalid_error,
            )
        )

    # 3. Tx B: commit every outcome before returning (strict cycle serialization)
    outcomes: list[OutboxDispatchOutcome] = []
    for item in dispatch_items:
        ts_commit = _utc_now(now_fn)
        outcome = await _commit_outcome_tx_b(
            session_factory,
            item=item,
            now_utc=ts_commit,
        )
        outcomes.append(outcome)

    return outcomes
