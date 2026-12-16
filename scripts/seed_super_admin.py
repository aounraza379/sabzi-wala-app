"""Idempotent CLI bootstrap to seed the initial `super_admin` in PostgreSQL (`06` §10).

Connects strictly as `sabziwala_api_role` under `READ COMMITTED` via `create_db_engine`.
Reads `SUPER_ADMIN_USER_ID` and `SUPER_ADMIN_EMAIL` (and optional `SUPER_ADMIN_FULL_NAME`)
from environment variables or CLI flags.

Usage:
    python scripts/seed_super_admin.py --user-id <uuid> --email admin@sabziwala.pk
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.db import create_db_engine, create_session_factory  # noqa: E402


async def seed_super_admin_in_session(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    email: str,
    full_name: str = "Super Admin",
    now_utc: datetime | None = None,
) -> dict[str, object]:
    """Idempotently upsert `user_profiles` and active `super_admin` in `user_roles`."""
    ts = now_utc or datetime.now(timezone.utc)
    normalized_email = email.strip().lower()
    cleaned_name = full_name.strip() or "Super Admin"

    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (
                id,
                full_name,
                email,
                preferred_language,
                created_at,
                updated_at
            )
            VALUES (
                :uid,
                :full_name,
                :email,
                'en',
                :ts,
                :ts
            )
            ON CONFLICT (id) DO UPDATE
            SET full_name = COALESCE(public.user_profiles.full_name, EXCLUDED.full_name),
                email = EXCLUDED.email,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "uid": user_id,
            "full_name": cleaned_name,
            "email": normalized_email,
            "ts": ts,
        },
    )

    inserted_role_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.user_roles (user_id, role, granted_by, created_at)
                VALUES (:uid, 'super_admin', :uid, :ts)
                ON CONFLICT (user_id, role) WHERE revoked_at IS NULL DO NOTHING
                RETURNING id
                """
            ),
            {"uid": user_id, "ts": ts},
        )
    ).scalar_one_or_none()

    return {
        "user_id": str(user_id),
        "email": normalized_email,
        "role": "super_admin",
        "role_created": inserted_role_id is not None,
    }


async def _run_cli(user_id: uuid.UUID, email: str, full_name: str) -> dict[str, object]:
    settings = get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            async with session.begin():
                return await seed_super_admin_in_session(
                    session,
                    user_id=user_id,
                    email=email,
                    full_name=full_name,
                )
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Idempotently seed a Sabzi Wala super_admin user.")
    parser.add_argument(
        "--user-id",
        default=os.environ.get("SUPER_ADMIN_USER_ID"),
        help="Supabase Auth UUID for the super_admin (or set SUPER_ADMIN_USER_ID).",
    )
    parser.add_argument(
        "--email",
        default=os.environ.get("SUPER_ADMIN_EMAIL"),
        help="Email address for the super_admin (or set SUPER_ADMIN_EMAIL).",
    )
    parser.add_argument(
        "--full-name",
        default=os.environ.get("SUPER_ADMIN_FULL_NAME", "Super Admin"),
        help="Display name for the super_admin.",
    )
    args = parser.parse_args(argv)

    if not args.user_id or not args.email:
        parser.error("Both --user-id (SUPER_ADMIN_USER_ID) and --email (SUPER_ADMIN_EMAIL) are required.")

    try:
        parsed_uid = uuid.UUID(args.user_id.strip())
    except ValueError:
        parser.error(f"Invalid UUID for --user-id: {args.user_id!r}")

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    result = asyncio.run(_run_cli(parsed_uid, args.email, args.full_name))
    status_label = "CREATED" if result["role_created"] else "ALREADY_ACTIVE"
    print(f"super_admin bootstrap {status_label}: user_id={result['user_id']} email={result['email']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
