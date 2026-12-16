"""Keyset-paginated anonymization reconciliation worker (`06` §3.1 Step C).

Reconciles external Supabase Auth user deletion and private `verification-docs`
storage cleanup for all anonymized accounts (`user_profiles.anonymized_at IS NOT NULL`)
with zero schema changes and a strictly process-local cursor.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.services.anonymization import (
    _delete_supabase_auth_user,
    _delete_verification_storage_paths,
)

logger = logging.getLogger("sabziwala.reconciliation")

ZERO_UUID = uuid.UUID(int=0)
RECONCILE_HTTP_TIMEOUT = httpx.Timeout(10.0, connect=3.0, read=10.0)


@dataclass(slots=True)
class ReconciliationCursor:
    """Strictly process-local keyset cursor (`(-infinity, 00000000-0000-0000-0000-000000000000)` initially).

    Never persisted in PostgreSQL; unconditionally resets on worker restart or crash.
    """

    anonymized_at: datetime | None = None
    user_id: uuid.UUID = ZERO_UUID

    def reset(self) -> None:
        self.anonymized_at = None
        self.user_id = ZERO_UUID


@dataclass(frozen=True, slots=True)
class _AnonymizedAccountRow:
    user_id: uuid.UUID
    anonymized_at: datetime
    seller_id: uuid.UUID | None
    storage_paths: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AccountReconciliationResult:
    """Per-account reconciliation outcome."""

    user_id: uuid.UUID
    seller_id: uuid.UUID | None
    anonymized_at: datetime
    storage_paths: tuple[str, ...]
    auth_ok: bool
    storage_ok: bool
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.auth_ok and self.storage_ok


@dataclass(frozen=True, slots=True)
class ReconciliationBatchResult:
    """Outcome summary for one keyset-paginated reconciliation batch."""

    processed_count: int
    succeeded_count: int
    failed_count: int
    wrapped: bool
    results: tuple[AccountReconciliationResult, ...]


def _safe_log_cleanup_failure(
    *,
    user_id: uuid.UUID,
    seller_id: uuid.UUID | None,
    target: str,
    storage_paths: tuple[str, ...],
    error: str,
) -> None:
    """Emit `ANONYMIZATION_CLEANUP_FAILED` inside a guarded block so logger errors never stall advancement."""
    try:
        logger.error(
            "ANONYMIZATION_CLEANUP_FAILED user_id=%s seller_id=%s target=%s storage_paths=%s error=%s",
            user_id,
            seller_id,
            target,
            list(storage_paths),
            error,
        )
    except Exception:
        # Guarded per 06 §3.1 Step C: logging failures must never stall cursor advancement
        pass


async def _fetch_reconciliation_batch(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    cursor: ReconciliationCursor,
    batch_size: int,
    user_ids: Sequence[uuid.UUID] | None = None,
) -> list[_AnonymizedAccountRow]:
    """Fetch up to `batch_size` anonymized accounts & their storage paths in one short read tx."""
    if user_ids is not None and len(user_ids) == 0:
        return []

    async with session_factory() as session:
        async with session.begin():
            params: dict[str, object] = {"limit": batch_size}
            clauses = ["up.anonymized_at IS NOT NULL"]
            if cursor.anonymized_at is not None:
                clauses.append("(up.anonymized_at, up.id) > (:cursor_anonymized_at, :cursor_user_id)")
                params["cursor_anonymized_at"] = cursor.anonymized_at
                params["cursor_user_id"] = cursor.user_id
            if user_ids is not None:
                clauses.append("up.id = ANY(CAST(:user_ids AS uuid[]))")
                params["user_ids"] = list(user_ids)

            where_sql = " AND ".join(clauses)
            rows = (
                await session.execute(
                    text(
                        f"""
                        SELECT up.id AS user_id,
                               up.anonymized_at,
                               sp.id AS seller_id
                        FROM public.user_profiles up
                        LEFT JOIN public.seller_profiles sp ON sp.user_id = up.id
                        WHERE {where_sql}
                        ORDER BY up.anonymized_at ASC, up.id ASC
                        LIMIT :limit
                        """
                    ),
                    params,
                )
            ).mappings().all()

            if not rows:
                return []

            seller_ids = [r["seller_id"] for r in rows if r["seller_id"] is not None]
            paths_by_seller: dict[uuid.UUID, list[str]] = {}
            if seller_ids:
                doc_rows = (
                    await session.execute(
                        text(
                            """
                            SELECT seller_id, storage_path
                            FROM public.seller_verification_documents
                            WHERE seller_id = ANY(:seller_ids)
                            ORDER BY seller_id ASC, created_at ASC, id ASC
                            """
                        ),
                        {"seller_ids": seller_ids},
                    )
                ).mappings().all()
                for dr in doc_rows:
                    paths_by_seller.setdefault(dr["seller_id"], []).append(
                        dr["storage_path"]
                    )

            accounts = [
                _AnonymizedAccountRow(
                    user_id=r["user_id"],
                    anonymized_at=r["anonymized_at"],
                    seller_id=r["seller_id"],
                    storage_paths=tuple(paths_by_seller.get(r["seller_id"], ()))
                    if r["seller_id"] is not None
                    else (),
                )
                for r in rows
            ]

    # Short read tx is closed before returning
    return accounts


async def _reconcile_account(
    account: _AnonymizedAccountRow,
    *,
    settings: Settings,
    client: httpx.AsyncClient,
) -> AccountReconciliationResult:
    """Idempotently verify/complete Auth delete & Storage cleanup for one anonymized account."""
    service_role_key = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
    if not service_role_key:
        err = "SUPABASE_SERVICE_ROLE_KEY_NOT_CONFIGURED"
        _safe_log_cleanup_failure(
            user_id=account.user_id,
            seller_id=account.seller_id,
            target="AUTH_DISABLE",
            storage_paths=account.storage_paths,
            error=err,
        )
        return AccountReconciliationResult(
            user_id=account.user_id,
            seller_id=account.seller_id,
            anonymized_at=account.anonymized_at,
            storage_paths=account.storage_paths,
            auth_ok=False,
            storage_ok=not bool(account.storage_paths),
            error=err,
        )

    auth_ok = True
    storage_ok = True
    errors: list[str] = []

    try:
        await _delete_supabase_auth_user(
            client,
            supabase_url=settings.SUPABASE_URL,
            service_role_key=service_role_key,
            user_id=account.user_id,
        )
    except Exception as exc:
        auth_ok = False
        err_text = repr(exc)
        errors.append(f"AUTH_DISABLE: {err_text}")
        _safe_log_cleanup_failure(
            user_id=account.user_id,
            seller_id=account.seller_id,
            target="AUTH_DISABLE",
            storage_paths=account.storage_paths,
            error=err_text,
        )

    if account.storage_paths:
        try:
            await _delete_verification_storage_paths(
                client,
                supabase_url=settings.SUPABASE_URL,
                service_role_key=service_role_key,
                storage_paths=list(account.storage_paths),
            )
        except Exception as exc:
            storage_ok = False
            err_text = repr(exc)
            errors.append(f"STORAGE_DELETE: {err_text}")
            _safe_log_cleanup_failure(
                user_id=account.user_id,
                seller_id=account.seller_id,
                target="STORAGE_DELETE",
                storage_paths=account.storage_paths,
                error=err_text,
            )

    return AccountReconciliationResult(
        user_id=account.user_id,
        seller_id=account.seller_id,
        anonymized_at=account.anonymized_at,
        storage_paths=account.storage_paths,
        auth_ok=auth_ok,
        storage_ok=storage_ok,
        error="; ".join(errors) if errors else None,
    )


async def run_reconciliation_batch(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    cursor: ReconciliationCursor,
    settings: Settings,
    batch_size: int = 50,
    http_client: httpx.AsyncClient | None = None,
    user_ids: Sequence[uuid.UUID] | None = None,
) -> ReconciliationBatchResult:
    """Run one keyset-paginated batch of anonymization reconciliation.

    Advances `cursor` ONLY AFTER the entire per-account loop finishes (wrapping to
    `(None, ZERO_UUID)` when fewer than `batch_size` rows are returned).
    """
    accounts = await _fetch_reconciliation_batch(
        session_factory,
        cursor=cursor,
        batch_size=batch_size,
        user_ids=user_ids,
    )

    if not accounts:
        cursor.reset()
        return ReconciliationBatchResult(
            processed_count=0,
            succeeded_count=0,
            failed_count=0,
            wrapped=True,
            results=(),
        )

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=RECONCILE_HTTP_TIMEOUT)
    results: list[AccountReconciliationResult] = []
    succeeded = 0
    failed = 0

    try:
        for account in accounts:
            res = await _reconcile_account(
                account,
                settings=settings,
                client=client,
            )
            results.append(res)
            if res.ok:
                succeeded += 1
            else:
                failed += 1
    finally:
        if owns_client:
            await client.aclose()

    # Advance cursor ONLY after the batch loop finishes completely
    wrapped = len(accounts) < batch_size
    if wrapped:
        cursor.reset()
    else:
        last = accounts[-1]
        cursor.anonymized_at = last.anonymized_at
        cursor.user_id = last.user_id

    return ReconciliationBatchResult(
        processed_count=len(accounts),
        succeeded_count=succeeded,
        failed_count=failed,
        wrapped=wrapped,
        results=tuple(results),
    )


async def reconcile_single_user(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: uuid.UUID,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> AccountReconciliationResult | None:
    """Idempotently reconcile one anonymized user by `user_id` (used by ops CLI)."""
    async with session_factory() as session:
        async with session.begin():
            row = (
                await session.execute(
                    text(
                        """
                        SELECT up.id AS user_id,
                               up.anonymized_at,
                               sp.id AS seller_id
                        FROM public.user_profiles up
                        LEFT JOIN public.seller_profiles sp ON sp.user_id = up.id
                        WHERE up.id = :user_id
                          AND up.anonymized_at IS NOT NULL
                        """
                    ),
                    {"user_id": user_id},
                )
            ).mappings().first()

            if row is None:
                return None

            storage_paths: tuple[str, ...] = ()
            if row["seller_id"] is not None:
                doc_paths = (
                    await session.execute(
                        text(
                            """
                            SELECT storage_path
                            FROM public.seller_verification_documents
                            WHERE seller_id = :seller_id
                            ORDER BY created_at ASC, id ASC
                            """
                        ),
                        {"seller_id": row["seller_id"]},
                    )
                ).scalars().all()
                storage_paths = tuple(doc_paths)

            account = _AnonymizedAccountRow(
                user_id=row["user_id"],
                anonymized_at=row["anonymized_at"],
                seller_id=row["seller_id"],
                storage_paths=storage_paths,
            )

    # DB session closed before external HTTP calls
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=RECONCILE_HTTP_TIMEOUT)
    try:
        return await _reconcile_account(
            account,
            settings=settings,
            client=client,
        )
    finally:
        if owns_client:
            await client.aclose()
