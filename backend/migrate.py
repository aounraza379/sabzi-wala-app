"""Apply numbered SQL migrations in backend/migrations/ in order.

Reads MIGRATION_DATABASE_URL and API_ROLE_PASSWORD from .env (or environment).
Records applied files in public.schema_migrations. Never prints secrets.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

import psycopg


REPO_ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
ENV_PATH = REPO_ROOT / ".env"

PLACEHOLDER_PATTERNS = (
    "[YOUR-DATABASE-PASSWORD]",
    "YOUR_DB_OWNER_PASSWORD",
    "YOUR_API_ROLE_PASSWORD",
    "YOUR_PROJECT_REF",
)


def load_env_file(path: Path) -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def redact_dsn(dsn: str) -> str:
    """Redact password from a PostgreSQL connection URL for safe logging."""
    return re.sub(r":([^:@/]+)@", ":***@", dsn)


def has_placeholder(value: str) -> bool:
    return any(marker in value for marker in PLACEHOLDER_PATTERNS)


def ensure_schema_migrations_table(conn: psycopg.Connection) -> None:
    with conn.transaction():
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS public.schema_migrations (
                filename TEXT PRIMARY KEY,
                checksum_sha256 TEXT NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            ALTER TABLE public.schema_migrations ENABLE ROW LEVEL SECURITY;
            REVOKE ALL ON public.schema_migrations FROM PUBLIC, anon, authenticated;
            """
        )


def main() -> int:
    load_env_file(ENV_PATH)

    migration_url = os.environ.get("MIGRATION_DATABASE_URL", "").strip()
    api_role_password = os.environ.get("API_ROLE_PASSWORD", "").strip()

    if not migration_url:
        print("ERROR: MIGRATION_DATABASE_URL is not set in .env or environment.", file=sys.stderr)
        return 1

    if has_placeholder(migration_url):
        print(
            "ERROR: MIGRATION_DATABASE_URL in .env still contains a placeholder "
            f"({redact_dsn(migration_url)}). Replace it with your real database password first.",
            file=sys.stderr,
        )
        return 1

    if not MIGRATIONS_DIR.exists():
        print(f"ERROR: Migrations directory not found: {MIGRATIONS_DIR}", file=sys.stderr)
        return 1

    sql_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not sql_files:
        print("No .sql migration files found.")
        return 0

    print(f"Connecting via MIGRATION_DATABASE_URL ({redact_dsn(migration_url)})...")

    try:
        with psycopg.connect(migration_url, autocommit=False) as conn:
            ensure_schema_migrations_table(conn)

            rows = conn.execute(
                "SELECT filename, checksum_sha256 FROM public.schema_migrations ORDER BY filename"
            ).fetchall()
            applied = {row[0]: row[1] for row in rows}

            pending = [f for f in sql_files if f.name not in applied]
            if not pending:
                print(f"All {len(sql_files)} migrations are already applied.")
                return 0

            for sql_file in pending:
                if sql_file.name.startswith("001_") and (not api_role_password or has_placeholder(api_role_password)):
                    print(
                        "ERROR: API_ROLE_PASSWORD is missing or a placeholder in .env. "
                        "Add API_ROLE_PASSWORD=<your-password> to .env before running 001.",
                        file=sys.stderr,
                    )
                    return 1

                sql_text = sql_file.read_text(encoding="utf-8")
                checksum = hashlib.sha256(sql_text.encode("utf-8")).hexdigest()

                print(f"Applying {sql_file.name}...")
                try:
                    with conn.transaction():
                        if api_role_password:
                            conn.execute(
                                "SELECT pg_catalog.set_config('sabziwala.api_role_password', %s, true)",
                                (api_role_password,),
                            )
                        conn.execute(sql_text)
                        conn.execute(
                            """
                            INSERT INTO public.schema_migrations (filename, checksum_sha256)
                            VALUES (%s, %s)
                            """,
                            (sql_file.name, checksum),
                        )
                    print(f"[OK] Applied {sql_file.name}")
                except psycopg.Error as exc:
                    sqlstate = getattr(exc, "sqlstate", None) or "UNKNOWN"
                    print(
                        f"ERROR applying {sql_file.name} (SQLSTATE={sqlstate}): {exc}",
                        file=sys.stderr,
                    )
                    return 1
    except psycopg.Error as exc:
        sqlstate = getattr(exc, "sqlstate", None) or "CONNECTION_ERROR"
        print(f"Database connection/execution error (SQLSTATE={sqlstate}): {exc}", file=sys.stderr)
        return 1

    print("Migrations complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
