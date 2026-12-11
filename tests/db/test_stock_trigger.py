"""Integration test suite for public.stock_movements trigger & role hardening.

Covers all 6 mandatory test categories in docs/05_DATABASE_ERD.md v1.7 Section 4 #24.
Connects strictly as sabziwala_api_role via DATABASE_URL from .env / environment.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import psycopg
import pytest
from psycopg import errors as pg_errors


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

PLACEHOLDER_MARKERS = (
    "[YOUR-DATABASE-PASSWORD]",
    "YOUR_API_ROLE_PASSWORD",
    "YOUR_DB_OWNER_PASSWORD",
    "YOUR_PROJECT_REF",
)


def _load_env_file(path: Path) -> None:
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


def _get_api_dsn() -> str:
    _load_env_file(ENV_PATH)
    raw_url = os.environ.get("DATABASE_URL", "").strip()
    if not raw_url:
        pytest.fail("DATABASE_URL is not set in .env or environment.")
    if any(marker in raw_url for marker in PLACEHOLDER_MARKERS):
        pytest.fail("DATABASE_URL still contains a placeholder password/ref in .env.")

    # Normalize SQLAlchemy asyncpg URL for psycopg3 sync connection
    if raw_url.startswith("postgresql+asyncpg://"):
        raw_url = "postgresql://" + raw_url[len("postgresql+asyncpg://"):]

    parsed = urlparse(raw_url)
    query_items = [(k, v) for k, v in parse_qsl(parsed.query) if k != "prepared_statement_cache_size"]
    return urlunparse(parsed._replace(query=urlencode(query_items)))


@pytest.fixture(scope="module")
def api_dsn() -> str:
    dsn = _get_api_dsn()
    with psycopg.connect(dsn) as conn:
        current_user = conn.execute("SELECT CURRENT_USER").fetchone()[0]
        assert current_user == "sabziwala_api_role", (
            f"Tests must run strictly as sabziwala_api_role, got {current_user}"
        )
    return dsn


def _seed_order_fixture(
    conn: psycopg.Connection,
    *,
    order_id: uuid.UUID | None = None,
    seller_id: uuid.UUID | None = None,
    listing_id: uuid.UUID | None = None,
) -> dict[str, uuid.UUID]:
    """Insert a minimal valid order + snapshot graph as sabziwala_api_role."""
    city_row = conn.execute("SELECT id FROM public.cities WHERE slug = 'faisalabad' LIMIT 1").fetchone()
    assert city_row is not None, "Seeded Faisalabad city not found; run migrations first."
    city_id = city_row[0]

    area_row = conn.execute(
        "SELECT id FROM public.faisalabad_areas WHERE city_id = %s LIMIT 1", (city_id,)
    ).fetchone()
    assert area_row is not None, "Seeded Faisalabad area not found; run migrations first."
    area_id = area_row[0]

    customer_id = uuid.uuid4()
    seller_user_id = uuid.uuid4()
    seller_id = seller_id or uuid.uuid4()
    seller_cat_id = uuid.uuid4()
    listing_id = listing_id or uuid.uuid4()
    order_id = order_id or uuid.uuid4()
    snapshot_id = uuid.uuid4()

    with conn.transaction():
        conn.execute(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone)
            VALUES (%s, 'Test Customer', %s, '03001234567'),
                   (%s, 'Test Seller', %s, '03007654321')
            """,
            (
                customer_id,
                f"cust-{customer_id}@example.test",
                seller_user_id,
                f"sell-{seller_user_id}@example.test",
            ),
        )
        conn.execute(
            """
            INSERT INTO public.seller_profiles (
                id, user_id, city_id, area_id,
                shop_name_en, shop_name_ur, owner_full_name,
                contact_phone, shop_address, lat, lng,
                verification_status
            )
            VALUES (
                %s, %s, %s, %s,
                'Test Sabzi Shop', 'ٹیسٹ سبزی شاپ', 'Test Owner',
                '03007654321', 'Street 1, Faisalabad', 31.45, 73.13,
                'VERIFIED_ACTIVE'
            )
            """,
            (seller_id, seller_user_id, city_id, area_id),
        )
        conn.execute(
            """
            INSERT INTO public.seller_categories (id, seller_id, name_en, name_ur)
            VALUES (%s, %s, %s, 'سبزیاں')
            """,
            (seller_cat_id, seller_id, f"Veg-{seller_cat_id}"),
        )
        conn.execute(
            """
            INSERT INTO public.seller_listings (
                id, seller_id, seller_category_id,
                title_en, title_ur, price_pkr, unit_type,
                stock_mode, stock_qty
            )
            VALUES (%s, %s, %s, 'Aloo', 'آلو', 100.00, 'kg', 'NUMERICAL', 50.000)
            """,
            (listing_id, seller_id, seller_cat_id),
        )
        conn.execute(
            """
            INSERT INTO public.orders (
                id, order_number, customer_id, seller_id, city_id,
                idempotency_key, fulfilment_type, schedule_type,
                items_subtotal_pkr, delivery_fee_pkr, total_cod_due_pkr,
                stock_reserved_at
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, 'DELIVERY', 'IMMEDIATE',
                200.00, 0.00, 200.00,
                NOW()
            )
            """,
            (
                order_id,
                f"ORD-{str(order_id)[:8]}",
                customer_id,
                seller_id,
                city_id,
                f"idem-{order_id}",
            ),
        )
        conn.execute(
            """
            INSERT INTO public.order_item_snapshots (
                id, order_id, seller_id, listing_id,
                snapshot_name_en, snapshot_name_ur, snapshot_unit_type,
                snapshot_unit_price_pkr, original_quantity, original_line_total_pkr,
                active_quantity, active_line_total_pkr
            )
            VALUES (
                %s, %s, %s, %s,
                'Aloo', 'آلو', 'kg',
                100.00, 2.000, 200.00,
                2.000, 200.00
            )
            """,
            (snapshot_id, order_id, seller_id, listing_id),
        )

    return {
        "customer_id": customer_id,
        "seller_id": seller_id,
        "listing_id": listing_id,
        "order_id": order_id,
        "snapshot_id": snapshot_id,
    }


def _insert_movement(
    conn: psycopg.Connection,
    fx: dict[str, uuid.UUID],
    *,
    movement_type: str,
    quantity_delta: str,
    operation_id: uuid.UUID | None = None,
    reversed_movement_id: uuid.UUID | None = None,
) -> uuid.UUID:
    row = conn.execute(
        """
        INSERT INTO public.stock_movements (
            order_id, seller_id, listing_id, order_item_snapshot_id,
            movement_type, operation_id, quantity_delta, reversed_movement_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            fx["order_id"],
            fx["seller_id"],
            fx["listing_id"],
            fx["snapshot_id"],
            movement_type,
            operation_id,
            quantity_delta,
            reversed_movement_id,
        ),
    ).fetchone()
    return row[0]


# -----------------------------------------------------------------------------
# Category 1: Append-Only Boundary Check (42501)
# -----------------------------------------------------------------------------
def test_1_append_only_boundary(api_dsn: str) -> None:
    with psycopg.connect(api_dsn) as conn:
        fx = _seed_order_fixture(conn)
        with conn.transaction():
            reserve_id = _insert_movement(
                conn, fx, movement_type="RESERVE", quantity_delta="-2.000"
            )

        with pytest.raises(pg_errors.InsufficientPrivilege) as exc_upd:
            with conn.transaction():
                conn.execute(
                    "UPDATE public.stock_movements SET quantity_delta = -1.000 WHERE id = %s",
                    (reserve_id,),
                )
        assert exc_upd.value.sqlstate == "42501"

        with pytest.raises(pg_errors.InsufficientPrivilege) as exc_del:
            with conn.transaction():
                conn.execute("DELETE FROM public.stock_movements WHERE id = %s", (reserve_id,))
        assert exc_del.value.sqlstate == "42501"


# -----------------------------------------------------------------------------
# Category 2: Valid Reversals Commit Under sabziwala_api_role
# -----------------------------------------------------------------------------
def test_2_valid_reversals_commit(api_dsn: str) -> None:
    with psycopg.connect(api_dsn) as conn:
        fx = _seed_order_fixture(conn)
        op_id = uuid.uuid4()

        with conn.transaction():
            reserve_id = _insert_movement(
                conn, fx, movement_type="RESERVE", quantity_delta="-2.000"
            )
            restore_id = _insert_movement(
                conn,
                fx,
                movement_type="RESTORE",
                quantity_delta="2.000",
                reversed_movement_id=reserve_id,
            )

            reserve_adj_id = _insert_movement(
                conn,
                fx,
                movement_type="RESERVE_ADJUST",
                quantity_delta="-1.500",
                operation_id=op_id,
            )
            restore_adj_id = _insert_movement(
                conn,
                fx,
                movement_type="RESTORE_ADJUST",
                quantity_delta="1.500",
                operation_id=op_id,
                reversed_movement_id=reserve_adj_id,
            )

        rows = conn.execute(
            "SELECT id FROM public.stock_movements WHERE id = ANY(%s)",
            ([reserve_id, restore_id, reserve_adj_id, restore_adj_id],),
        ).fetchall()
        assert len(rows) == 4


# -----------------------------------------------------------------------------
# Category 3: Negative Invariant Enforcement
# -----------------------------------------------------------------------------
def test_3_negative_invariant_enforcement(api_dsn: str) -> None:
    with psycopg.connect(api_dsn) as conn:
        fx1 = _seed_order_fixture(conn)
        fx2 = _seed_order_fixture(conn)
        op_id = uuid.uuid4()
        wrong_op_id = uuid.uuid4()

        with conn.transaction():
            reserve_id = _insert_movement(
                conn, fx1, movement_type="RESERVE", quantity_delta="-2.000"
            )
            reserve_adj_id = _insert_movement(
                conn,
                fx1,
                movement_type="RESERVE_ADJUST",
                quantity_delta="-1.500",
                operation_id=op_id,
            )
            other_reserve_id = _insert_movement(
                conn, fx2, movement_type="RESERVE", quantity_delta="-3.000"
            )

        # 3a. RESTORE targeting RESERVE_ADJUST -> 23514
        with pytest.raises(pg_errors.CheckViolation) as exc_a:
            with conn.transaction():
                _insert_movement(
                    conn,
                    fx1,
                    movement_type="RESTORE",
                    quantity_delta="1.500",
                    reversed_movement_id=reserve_adj_id,
                )
        assert exc_a.value.sqlstate == "23514"

        # 3b. RESTORE_ADJUST targeting RESERVE -> 23514
        with pytest.raises(pg_errors.CheckViolation) as exc_b:
            with conn.transaction():
                _insert_movement(
                    conn,
                    fx1,
                    movement_type="RESTORE_ADJUST",
                    quantity_delta="2.000",
                    operation_id=op_id,
                    reversed_movement_id=reserve_id,
                )
        assert exc_b.value.sqlstate == "23514"

        # 3c. RESTORE_ADJUST with mismatched operation_id -> 23514
        with pytest.raises(pg_errors.CheckViolation) as exc_c:
            with conn.transaction():
                _insert_movement(
                    conn,
                    fx1,
                    movement_type="RESTORE_ADJUST",
                    quantity_delta="1.500",
                    operation_id=wrong_op_id,
                    reversed_movement_id=reserve_adj_id,
                )
        assert exc_c.value.sqlstate == "23514"

        # 3d. Mismatched quantity_delta -> 23514
        with pytest.raises(pg_errors.CheckViolation) as exc_d:
            with conn.transaction():
                _insert_movement(
                    conn,
                    fx1,
                    movement_type="RESTORE",
                    quantity_delta="1.000",
                    reversed_movement_id=reserve_id,
                )
        assert exc_d.value.sqlstate == "23514"

        # 3e. Cross-order/listing/seller reversed_movement_id -> 23503
        with pytest.raises(pg_errors.ForeignKeyViolation) as exc_e:
            with conn.transaction():
                _insert_movement(
                    conn,
                    fx1,
                    movement_type="RESTORE",
                    quantity_delta="3.000",
                    reversed_movement_id=other_reserve_id,
                )
        assert exc_e.value.sqlstate == "23503"


# -----------------------------------------------------------------------------
# Category 4: Concurrent FOR UPDATE Wait + Serialization Check (23505)
# -----------------------------------------------------------------------------
def test_4_concurrent_for_update_wait_and_serialization(api_dsn: str) -> None:
    with psycopg.connect(api_dsn) as setup_conn:
        fx = _seed_order_fixture(setup_conn)
        with setup_conn.transaction():
            reserve_id = _insert_movement(
                setup_conn, fx, movement_type="RESERVE", quantity_delta="-2.000"
            )

    tx_a_locked = threading.Event()
    release_tx_a = threading.Event()
    tx_b_started = threading.Event()
    results: dict[str, object] = {}

    def run_tx_a() -> None:
        with psycopg.connect(api_dsn, autocommit=False) as conn_a:
            conn_a.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            tx_a_pid = conn_a.execute("SELECT pg_backend_pid()").fetchone()[0]
            results["tx_a_pid"] = tx_a_pid
            _insert_movement(
                conn_a,
                fx,
                movement_type="RESTORE",
                quantity_delta="2.000",
                reversed_movement_id=reserve_id,
            )
            tx_a_locked.set()
            assert release_tx_a.wait(timeout=15), "Timed out waiting to release Tx A"
            conn_a.commit()
            results["tx_a_committed"] = True

    def run_tx_b() -> None:
        assert tx_a_locked.wait(timeout=10)
        with psycopg.connect(api_dsn, autocommit=False) as conn_b:
            conn_b.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            tx_b_pid = conn_b.execute("SELECT pg_backend_pid()").fetchone()[0]
            results["tx_b_pid"] = tx_b_pid
            tx_b_started.set()
            t0 = time.monotonic()
            try:
                _insert_movement(
                    conn_b,
                    fx,
                    movement_type="RESTORE",
                    quantity_delta="2.000",
                    reversed_movement_id=reserve_id,
                )
                conn_b.commit()
                results["tx_b_error"] = None
            except psycopg.Error as exc:
                conn_b.rollback()
                results["tx_b_error"] = exc
                results["tx_b_elapsed"] = time.monotonic() - t0

    thread_a = threading.Thread(target=run_tx_a, daemon=True)
    thread_b = threading.Thread(target=run_tx_b, daemon=True)
    thread_a.start()
    thread_b.start()

    assert tx_b_started.wait(timeout=10)

    # Observe Tx B genuinely waiting on Tx A via pg_stat_activity before releasing Tx A
    observed_lock_wait = False
    with psycopg.connect(api_dsn) as obs_conn:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            row = obs_conn.execute(
                """
                SELECT wait_event_type, wait_event, pg_blocking_pids(pid)
                FROM pg_stat_activity
                WHERE pid = %s
                """,
                (results["tx_b_pid"],),
            ).fetchone()
            if row and row[0] == "Lock" and results["tx_a_pid"] in (row[2] or []):
                observed_lock_wait = True
                results["wait_event_type"] = row[0]
                results["wait_event"] = row[1]
                break
            time.sleep(0.05)

        # Hold Tx A slightly so elapsed wait timing is unambiguous (>= 0.4s)
        time.sleep(0.45)

    release_tx_a.set()
    thread_a.join(timeout=10)
    thread_b.join(timeout=10)

    assert observed_lock_wait, f"Tx B did not enter Lock wait on Tx A: {results}"
    assert results.get("tx_a_committed") is True
    err = results.get("tx_b_error")
    assert isinstance(err, pg_errors.UniqueViolation), f"Expected UniqueViolation, got {err!r}"
    assert err.sqlstate == "23505"
    assert float(results["tx_b_elapsed"]) >= 0.4

    with psycopg.connect(api_dsn) as verify_conn:
        cnt = verify_conn.execute(
            "SELECT COUNT(*) FROM public.stock_movements WHERE reversed_movement_id = %s",
            (reserve_id,),
        ).fetchone()[0]
        assert cnt == 1


# -----------------------------------------------------------------------------
# Category 5: Public Role Exposure Check
# -----------------------------------------------------------------------------
def test_5_public_role_exposure(api_dsn: str) -> None:
    with psycopg.connect(api_dsn) as conn:
        for role_name in ("public", "anon", "authenticated"):
            role_exists = role_name == "public" or bool(
                conn.execute(
                    "SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = %s", (role_name,)
                ).fetchone()
            )
            if not role_exists:
                continue

            can_exec = conn.execute(
                """
                SELECT pg_catalog.has_function_privilege(
                    %s,
                    'public.fn_validate_stock_movement_reversal()',
                    'EXECUTE'
                )
                """,
                (role_name,),
            ).fetchone()[0]
            assert can_exec is False, f"{role_name} must not have EXECUTE on reversal trigger fn"

            if role_name != "public":
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    has_priv = conn.execute(
                        "SELECT pg_catalog.has_table_privilege(%s, 'public.stock_movements', %s)",
                        (role_name, priv),
                    ).fetchone()[0]
                    assert has_priv is False, f"{role_name} must not have {priv} on stock_movements"


# -----------------------------------------------------------------------------
# Category 6: Trigger-Owner, Schema & Membership Hardening Check
# -----------------------------------------------------------------------------
def test_6_trigger_owner_schema_and_membership_hardening(api_dsn: str) -> None:
    with psycopg.connect(api_dsn) as conn:
        role_row = conn.execute(
            """
            SELECT rolcanlogin, rolinherit, rolbypassrls
            FROM pg_catalog.pg_roles
            WHERE rolname = 'sabziwala_stock_lock_owner'
            """
        ).fetchone()
        assert role_row is not None, "sabziwala_stock_lock_owner role missing"
        assert role_row == (False, False, False), (
            f"Expected (rolcanlogin=False, rolinherit=False, rolbypassrls=False), got {role_row}"
        )

        has_usage, has_create = conn.execute(
            """
            SELECT
                pg_catalog.has_schema_privilege('sabziwala_stock_lock_owner', 'public', 'USAGE'),
                pg_catalog.has_schema_privilege('sabziwala_stock_lock_owner', 'public', 'CREATE')
            """
        ).fetchone()
        assert has_usage is True
        assert has_create is False

        fn_owner = conn.execute(
            """
            SELECT pg_catalog.pg_get_userbyid(p.proowner)
            FROM pg_catalog.pg_proc p
            JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public'
              AND p.proname = 'fn_validate_stock_movement_reversal'
            """
        ).fetchone()
        assert fn_owner is not None and fn_owner[0] == "sabziwala_stock_lock_owner"

        # Verify sabziwala_api_role is not a member and does not inherit lock owner privileges
        api_has_lock_owner = conn.execute(
            "SELECT pg_catalog.pg_has_role('sabziwala_api_role', 'sabziwala_stock_lock_owner', 'MEMBER')"
        ).fetchone()[0]
        assert api_has_lock_owner is False

        # Verify no role inherits USAGE of sabziwala_stock_lock_owner via pg_auth_members
        pg_ver = conn.execute("SELECT pg_catalog.current_setting('server_version_num')::int").fetchone()[0]
        if pg_ver >= 160000:
            inherited_members = conn.execute(
                """
                SELECT m.member::regrole::text
                FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles r ON r.oid = m.roleid
                WHERE r.rolname = 'sabziwala_stock_lock_owner'
                  AND m.inherit_option = TRUE
                """
            ).fetchall()
            assert inherited_members == [], (
                f"Expected no inheriting members of sabziwala_stock_lock_owner, found {inherited_members}"
            )
        else:
            remaining_members = conn.execute(
                """
                SELECT m.member::regrole::text
                FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles r ON r.oid = m.roleid
                WHERE r.rolname = 'sabziwala_stock_lock_owner'
                """
            ).fetchall()
            assert remaining_members == [], (
                f"Expected transient membership revoked on PG <16, found {remaining_members}"
            )
