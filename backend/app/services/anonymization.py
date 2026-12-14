"""Atomic account anonymization (`Tx 1`) and post-commit external cleanup (`05` §6, `06` §3.1)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger("sabziwala.anonymization")

RETRY_BACKOFF_SECONDS: tuple[float, ...] = (0.5, 1.5, 3.0)
VERIFICATION_DOCS_BUCKET = "verification-docs"


@dataclass(frozen=True, slots=True)
class AnonymizationTxResult:
    """Committed Tx 1 outcome needed for post-commit external cleanup."""

    user_id: uuid.UUID
    seller_id: uuid.UUID | None
    anonymized_at: datetime
    storage_paths: list[str]


async def execute_anonymization_tx(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
    now_utc: datetime | None = None,
) -> AnonymizationTxResult:
    """Execute Tx 1 atomically: lock rows, check blocking orders/disputes, scrub PII."""
    ts = now_utc or datetime.now(timezone.utc)
    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()

    async with tx_ctx:
        # 1. Lock user_profiles FOR UPDATE
        profile_row = (
            await session.execute(
                text(
                    """
                    SELECT id, anonymized_at
                    FROM public.user_profiles
                    WHERE id = :uid
                    FOR UPDATE
                    """
                ),
                {"uid": user_id},
            )
        ).mappings().first()

        if profile_row is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "User profile not found.")
        if profile_row["anonymized_at"] is not None:
            raise AppError(403, "ACCOUNT_ANONYMIZED", "This account has already been anonymized.")

        # 2. If seller_profiles exists, lock seller_profiles FOR UPDATE
        seller_row = (
            await session.execute(
                text(
                    """
                    SELECT id
                    FROM public.seller_profiles
                    WHERE user_id = :uid
                    FOR UPDATE
                    """
                ),
                {"uid": user_id},
            )
        ).mappings().first()
        seller_id: uuid.UUID | None = seller_row["id"] if seller_row is not None else None

        # 3. Blocking gate check across orders & disputes
        if seller_id is not None:
            party_filter = "(customer_id = :uid OR seller_id = :seller_id)"
            blocking_params: dict[str, object] = {"uid": user_id, "seller_id": seller_id}
        else:
            party_filter = "customer_id = :uid"
            blocking_params = {"uid": user_id}

        blocking_orders = (
            await session.execute(
                text(
                    f"""
                    SELECT id
                    FROM public.orders
                    WHERE {party_filter}
                      AND (
                          order_status NOT IN (
                              'COMPLETED',
                              'REJECTED',
                              'EXPIRED_NO_RESPONSE',
                              'CANCELLED',
                              'FAILED_HANDOVER'
                          )
                          OR complaint_open = TRUE
                          OR payment_status IN ('DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION')
                      )
                    ORDER BY created_at ASC, id ASC
                    """
                ),
                blocking_params,
            )
        ).scalars().all()

        if blocking_orders:
            blocking_order_ids = [str(oid) for oid in blocking_orders]
            complaint_ids = (
                await session.execute(
                    text(
                        """
                        SELECT id
                        FROM public.order_complaints
                        WHERE order_id = ANY(:order_ids)
                          AND status IN ('OPEN', 'UNDER_ADMIN_REVIEW')
                        ORDER BY created_at ASC, id ASC
                        """
                    ),
                    {"order_ids": list(blocking_orders)},
                )
            ).scalars().all()
            discrepancy_ids = (
                await session.execute(
                    text(
                        """
                        SELECT id
                        FROM public.cod_discrepancies
                        WHERE order_id = ANY(:order_ids)
                          AND status IN ('DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION')
                        ORDER BY created_at ASC, id ASC
                        """
                    ),
                    {"order_ids": list(blocking_orders)},
                )
            ).scalars().all()
            blocking_dispute_ids = [str(did) for did in (*complaint_ids, *discrepancy_ids)]
            raise AppError(
                409,
                "DELETION_BLOCKED_ACTIVE_ORDERS_OR_DISPUTES",
                "Account cannot be deleted while active orders or open disputes exist.",
                details={
                    "blocking_order_ids": blocking_order_ids,
                    "blocking_dispute_ids": blocking_dispute_ids,
                },
            )

        # 4. Customer & shared account anonymization
        await session.execute(
            text(
                """
                UPDATE public.user_roles
                SET revoked_at = :ts
                WHERE user_id = :uid AND revoked_at IS NULL
                """
            ),
            {"uid": user_id, "ts": ts},
        )
        await session.execute(
            text(
                """
                UPDATE public.user_device_tokens
                SET is_active = FALSE
                WHERE user_id = :uid AND is_active = TRUE
                """
            ),
            {"uid": user_id},
        )
        await session.execute(
            text("DELETE FROM public.carts WHERE customer_id = :uid"),
            {"uid": user_id},
        )
        await session.execute(
            text(
                """
                UPDATE public.user_addresses
                SET street_address = '[REDACTED]',
                    landmark = NULL,
                    lat = NULL,
                    lng = NULL,
                    is_default = FALSE,
                    deleted_at = COALESCE(deleted_at, :ts),
                    anonymized_at = :ts
                WHERE user_id = :uid AND anonymized_at IS NULL
                """
            ),
            {"uid": user_id, "ts": ts},
        )
        await session.execute(
            text(
                """
                UPDATE public.user_profiles
                SET full_name = 'Deleted User',
                    email = NULL,
                    contact_phone = NULL,
                    deletion_requested_at = COALESCE(deletion_requested_at, :ts),
                    deleted_at = COALESCE(deleted_at, :ts),
                    anonymized_at = :ts,
                    updated_at = :ts
                WHERE id = :uid
                """
            ),
            {"uid": user_id, "ts": ts},
        )
        await session.execute(
            text(
                """
                UPDATE public.orders
                SET customer_contact_phone = NULL,
                    delivery_address_snapshot = CASE
                        WHEN delivery_address_snapshot IS NOT NULL THEN '{"anonymized": true}'::jsonb
                        ELSE NULL
                    END,
                    updated_at = :ts
                WHERE customer_id = :uid
                """
            ),
            {"uid": user_id, "ts": ts},
        )

        # 5. Seller PII anonymization & shop deactivation (if seller_profiles exists)
        storage_paths: list[str] = []
        if seller_id is not None:
            await session.execute(
                text(
                    """
                    UPDATE public.seller_profiles
                    SET owner_full_name = NULL,
                        contact_phone = NULL,
                        shop_address = NULL,
                        lat = NULL,
                        lng = NULL,
                        is_manually_open = FALSE,
                        verification_status = 'SUSPENDED',
                        deleted_at = COALESCE(deleted_at, :ts),
                        anonymized_at = :ts,
                        updated_at = :ts
                    WHERE id = :seller_id
                    """
                ),
                {"seller_id": seller_id, "ts": ts},
            )
            await session.execute(
                text(
                    """
                    UPDATE public.seller_listings
                    SET seller_is_available = FALSE,
                        deleted_at = COALESCE(deleted_at, :ts),
                        updated_at = :ts
                    WHERE seller_id = :seller_id
                    """
                ),
                {"seller_id": seller_id, "ts": ts},
            )
            await session.execute(
                text(
                    """
                    UPDATE public.seller_categories
                    SET is_active = FALSE,
                        deleted_at = COALESCE(deleted_at, :ts)
                    WHERE seller_id = :seller_id
                    """
                ),
                {"seller_id": seller_id, "ts": ts},
            )
            await session.execute(
                text("DELETE FROM public.seller_opening_hours WHERE seller_id = :seller_id"),
                {"seller_id": seller_id},
            )
            await session.execute(
                text("DELETE FROM public.seller_service_areas WHERE seller_id = :seller_id"),
                {"seller_id": seller_id},
            )
            await session.execute(
                text("DELETE FROM public.carts WHERE seller_id = :seller_id"),
                {"seller_id": seller_id},
            )
            await session.execute(
                text(
                    """
                    UPDATE public.seller_verification_requests
                    SET status = 'SUPERSEDED'
                    WHERE seller_id = :seller_id AND status = 'PENDING'
                    """
                ),
                {"seller_id": seller_id},
            )
            storage_paths = list(
                (
                    await session.execute(
                        text(
                            """
                            SELECT storage_path
                            FROM public.seller_verification_documents
                            WHERE seller_id = :seller_id
                            ORDER BY created_at ASC
                            """
                        ),
                        {"seller_id": seller_id},
                    )
                ).scalars().all()
            )

        # 6. Audit security event
        await session.execute(
            text(
                """
                INSERT INTO public.user_security_events (user_id, event_type, ip_address, user_agent)
                VALUES (:uid, 'ACCOUNT_ANONYMIZED', :ip_address, :user_agent)
                """
            ),
            {"uid": user_id, "ip_address": ip_address, "user_agent": user_agent},
        )

    return AnonymizationTxResult(
        user_id=user_id,
        seller_id=seller_id,
        anonymized_at=ts,
        storage_paths=storage_paths,
    )


async def _delete_supabase_auth_user(
    client: httpx.AsyncClient,
    *,
    supabase_url: str,
    service_role_key: str,
    user_id: uuid.UUID,
) -> None:
    """Idempotently delete a Supabase Auth user via Admin REST API (404 = already deleted)."""
    url = f"{supabase_url.rstrip('/')}/auth/v1/admin/users/{user_id}"
    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
    }
    resp = await client.delete(url, headers=headers)
    if resp.status_code == 404:
        return
    resp.raise_for_status()


async def _delete_verification_storage_paths(
    client: httpx.AsyncClient,
    *,
    supabase_url: str,
    service_role_key: str,
    storage_paths: list[str],
) -> None:
    """Idempotently delete verification-docs objects via Supabase Storage REST API."""
    if not storage_paths:
        return
    url = f"{supabase_url.rstrip('/')}/storage/v1/object/{VERIFICATION_DOCS_BUCKET}"
    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
        "Content-Type": "application/json",
    }
    resp = await client.request("DELETE", url, headers=headers, json={"prefixes": storage_paths})
    if resp.status_code == 404:
        return
    resp.raise_for_status()


async def _run_with_bounded_retries(
    fn: Callable[[], Awaitable[None]],
    *,
    backoffs: tuple[float, ...] = RETRY_BACKOFF_SECONDS,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Exception | None:
    """Run an async cleanup operation with up to len(backoffs) attempts; return last error or None."""
    last_exc: Exception | None = None
    for attempt_idx, delay in enumerate(backoffs):
        try:
            await fn()
            return None
        except Exception as exc:
            last_exc = exc
            if attempt_idx < len(backoffs) - 1 and delay > 0:
                await sleep_fn(delay)
    return last_exc


async def run_post_commit_external_cleanup(
    result: AnonymizationTxResult,
    *,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    backoffs: tuple[float, ...] = RETRY_BACKOFF_SECONDS,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> str:
    """Execute post-commit Auth & Storage cleanup with bounded retries (`06` §3.1 Step A & B).

    Never raises and never rolls back Tx 1. Returns "COMPLETED" or "PENDING_ASYNC_RETRY".
    """
    if not settings.SUPABASE_SERVICE_ROLE_KEY:
        logger.critical(
            "ANONYMIZATION_CLEANUP_FAILED user_id=%s seller_id=%s target=AUTH_DISABLE "
            "storage_paths=%s error=SUPABASE_SERVICE_ROLE_KEY_NOT_CONFIGURED",
            result.user_id,
            result.seller_id,
            result.storage_paths,
        )
        return "PENDING_ASYNC_RETRY"

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=10.0)
    all_ok = True
    try:
        auth_err = await _run_with_bounded_retries(
            lambda: _delete_supabase_auth_user(
                client,
                supabase_url=settings.SUPABASE_URL,
                service_role_key=settings.SUPABASE_SERVICE_ROLE_KEY or "",
                user_id=result.user_id,
            ),
            backoffs=backoffs,
            sleep_fn=sleep_fn,
        )
        if auth_err is not None:
            all_ok = False
            logger.critical(
                "ANONYMIZATION_CLEANUP_FAILED user_id=%s seller_id=%s target=AUTH_DISABLE "
                "storage_paths=%s error=%s",
                result.user_id,
                result.seller_id,
                result.storage_paths,
                repr(auth_err),
            )

        if result.storage_paths:
            storage_err = await _run_with_bounded_retries(
                lambda: _delete_verification_storage_paths(
                    client,
                    supabase_url=settings.SUPABASE_URL,
                    service_role_key=settings.SUPABASE_SERVICE_ROLE_KEY or "",
                    storage_paths=result.storage_paths,
                ),
                backoffs=backoffs,
                sleep_fn=sleep_fn,
            )
            if storage_err is not None:
                all_ok = False
                logger.critical(
                    "ANONYMIZATION_CLEANUP_FAILED user_id=%s seller_id=%s target=STORAGE_DELETE "
                    "storage_paths=%s error=%s",
                    result.user_id,
                    result.seller_id,
                    result.storage_paths,
                    repr(storage_err),
                )
    finally:
        if owns_client:
            await client.aclose()

    return "COMPLETED" if all_ok else "PENDING_ASYNC_RETRY"
