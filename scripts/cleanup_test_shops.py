"""Safe, idempotent cleanup script for leftover automated-test seller shops.

Connects to PostgreSQL strictly as `sabziwala_api_role` (via app.core.db).
Default mode is `--dry-run`, which only lists matching test shops without
modifying the database. Pass `--apply` to hide them by setting:
    verification_status = 'SUSPENDED', is_manually_open = FALSE

Never hard-deletes rows and NEVER touches `@sabziwala.demo` or
`admin@sabziwala.pk` accounts.

Usage (from repo root):
    python scripts/cleanup_test_shops.py              # dry-run (default)
    python scripts/cleanup_test_shops.py --dry-run    # explicit dry-run
    python scripts/cleanup_test_shops.py --apply      # suspend & close matching test shops
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.db import create_db_engine, create_session_factory  # noqa: E402

MATCH_TEST_SHOPS_WHERE = """
    LOWER(COALESCE(up.email, '')) NOT LIKE '%@sabziwala.demo'
    AND LOWER(COALESCE(up.email, '')) <> 'admin@sabziwala.pk'
    AND (
        sp.shop_name_en ILIKE 'M%Race%'
        OR sp.shop_name_en ILIKE 'Test%'
        OR sp.shop_name_en ILIKE '%pytest%'
        OR LOWER(COALESCE(up.email, '')) LIKE '%@example.com'
        OR LOWER(COALESCE(up.email, '')) LIKE '%@test.local'
        OR LOWER(COALESCE(up.email, '')) LIKE '%@test.sabziwala.%'
        OR LOWER(COALESCE(up.email, '')) ~ '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    )
"""

FIND_TEST_SHOPS_SQL = text(f"""
    SELECT
        sp.id AS seller_id,
        sp.shop_name_en,
        sp.verification_status,
        sp.is_manually_open,
        up.email
    FROM public.seller_profiles sp
    JOIN public.user_profiles up ON up.id = sp.user_id
    WHERE {MATCH_TEST_SHOPS_WHERE}
    ORDER BY sp.created_at DESC, sp.id
""")

HIDE_TEST_SHOPS_SQL = text(f"""
    UPDATE public.seller_profiles sp
    SET
        verification_status = 'SUSPENDED',
        is_manually_open = FALSE,
        updated_at = NOW()
    FROM public.user_profiles up
    WHERE up.id = sp.user_id
      AND ({MATCH_TEST_SHOPS_WHERE})
      AND (sp.verification_status <> 'SUSPENDED' OR sp.is_manually_open = TRUE)
    RETURNING sp.id AS seller_id, sp.shop_name_en, up.email
""")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find or safely hide leftover automated-test seller shops.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="List matching leftover test shops without making any changes (default).",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Hide matching leftover test shops (SUSPENDED + is_manually_open = FALSE).",
    )
    return parser.parse_args(argv)


async def run_cleanup(apply: bool) -> int:
    settings = get_settings()
    engine = create_db_engine(settings)
    factory = create_session_factory(engine)

    try:
        async with factory() as session:
            async with session.begin():
                rows = (await session.execute(FIND_TEST_SHOPS_SQL)).mappings().all()

                if not rows:
                    print("No leftover automated-test seller shops found.")
                    return 0

                active_rows = [
                    r
                    for r in rows
                    if r["verification_status"] != "SUSPENDED" or r["is_manually_open"]
                ]

                mode_label = "APPLY" if apply else "DRY-RUN"
                print(
                    f"[{mode_label}] Found {len(rows)} matching test shop(s) "
                    f"({len(active_rows)} currently visible/open):"
                )
                for row in rows:
                    state = (
                        "already hidden"
                        if row["verification_status"] == "SUSPENDED"
                        and not row["is_manually_open"]
                        else "needs hide"
                    )
                    print(
                        f"  - {row['seller_id']} | {row['shop_name_en']!r} | "
                        f"email={row['email'] or '<none>'} | "
                        f"status={row['verification_status']} | "
                        f"is_manually_open={row['is_manually_open']} ({state})"
                    )

                if not apply:
                    print("\nDry-run complete. Re-run with --apply to hide the shops marked 'needs hide'.")
                    return 0

                if not active_rows:
                    print("\nAll matching test shops are already SUSPENDED and closed. Nothing to update.")
                    return 0

                updated = (await session.execute(HIDE_TEST_SHOPS_SQL)).mappings().all()
                print(
                    f"\nUpdated {len(updated)} test shop(s) to "
                    "verification_status='SUSPENDED', is_manually_open=FALSE."
                )
                return 0
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(run_cleanup(apply=bool(args.apply)))


if __name__ == "__main__":
    raise SystemExit(main())
