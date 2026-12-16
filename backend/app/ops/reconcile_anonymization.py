"""Operational CLI for idempotent anonymization reconciliation (`06` §3.1 Step C).

Usage:
    python -m app.ops.reconcile_anonymization --user-id <uuid>
    python -m app.ops.reconcile_anonymization --all

Connects to PostgreSQL strictly as `sabziwala_api_role` under `READ COMMITTED`,
and exits non-zero if any target account has an unresolved Auth or Storage failure.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import uuid
from collections.abc import Sequence

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory
from app.worker.reconciliation import (
    ReconciliationCursor,
    reconcile_single_user,
    run_reconciliation_batch,
)

logger = logging.getLogger("sabziwala.ops.reconcile_anonymization")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ops.reconcile_anonymization",
        description="Idempotently reconcile Supabase Auth & Storage cleanup for anonymized accounts.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--user-id",
        type=uuid.UUID,
        default=None,
        help="Reconcile a single anonymized user_profiles.id UUID.",
    )
    group.add_argument(
        "--all",
        action="store_true",
        default=False,
        help="Run a full keyset-paginated reconciliation pass across all anonymized accounts.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Batch size for --all keyset pagination (default: 50).",
    )
    return parser


async def run_cli(
    argv: Sequence[str] | None = None,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> int:
    """Execute the anonymization reconciliation CLI and return process exit code (0 or 1)."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    active_settings = settings or get_settings()
    owned_engine: AsyncEngine | None = None
    active_factory = session_factory

    if active_factory is None:
        owned_engine = create_db_engine(active_settings)
        active_factory = create_session_factory(owned_engine)

    try:
        if args.user_id is not None:
            result = await reconcile_single_user(
                active_factory,
                user_id=args.user_id,
                settings=active_settings,
                http_client=http_client,
            )
            if result is None:
                logger.error(
                    "Anonymized user not found for user_id=%s", args.user_id
                )
                return 1
            if not result.ok:
                logger.error(
                    "Reconciliation failed for user_id=%s error=%s",
                    result.user_id,
                    result.error,
                )
                return 1
            logger.info(
                "Reconciliation succeeded for user_id=%s (storage_paths=%s)",
                result.user_id,
                len(result.storage_paths),
            )
            return 0

        # --all: full keyset-paginated sweep until wrap
        batch_size = max(1, int(args.batch_size))
        cursor = ReconciliationCursor()
        total_processed = 0
        total_succeeded = 0
        total_failed = 0

        while True:
            batch = await run_reconciliation_batch(
                active_factory,
                cursor=cursor,
                settings=active_settings,
                batch_size=batch_size,
                http_client=http_client,
            )
            total_processed += batch.processed_count
            total_succeeded += batch.succeeded_count
            total_failed += batch.failed_count
            if batch.wrapped:
                break

        logger.info(
            "Reconciliation --all complete: processed=%s succeeded=%s failed=%s",
            total_processed,
            total_succeeded,
            total_failed,
        )
        return 1 if total_failed > 0 else 0
    finally:
        if owned_engine is not None:
            await owned_engine.dispose()


def main(argv: Sequence[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    exit_code = asyncio.run(run_cli(argv))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
