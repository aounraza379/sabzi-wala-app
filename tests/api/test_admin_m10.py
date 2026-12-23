"""Integration tests for Milestone M10: Admin Web Dashboard APIs (`06` §10 FYP Mandatory) & super_admin bootstrap.

All tests are `-n 4`-safe:
- Fresh `uuid.uuid4()` for every user/seller/order/entity/slug
- Rollback-only `db_rollback_session` (singleton `platform_settings` is never permanently mutated)
- Mocked Storage download signer, mocked Supabase Auth Admin client, mocked UTC clock (zero real sleeps)
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_auth_admin_client, get_download_url_signer
from app.api.v1.admin_catalogue import get_utc_now as get_catalogue_utc_now
from app.api.v1.admin_governance import get_utc_now as get_governance_utc_now
from app.api.v1.admin_ops import get_utc_now as get_ops_utc_now
from app.core.config import get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.main import create_app
from app.services.supabase_auth_admin import CreatedAuthUser
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.seed_super_admin import seed_super_admin_in_session  # noqa: E402

FIXED_NOW = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)


class FakeAuthAdminClient:
    """In-memory mock for Supabase Auth Admin API."""

    def __init__(self) -> None:
        self.created_users: list[dict[str, Any]] = []
        self.disabled_user_ids: list[uuid.UUID] = []

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        full_name: str | None = None,
    ) -> CreatedAuthUser:
        new_id = uuid.uuid4()
        self.created_users.append(
            {"id": new_id, "email": email, "full_name": full_name}
        )
        return CreatedAuthUser(id=new_id, email=email)

    async def disable_user(self, *, user_id: uuid.UUID) -> None:
        self.disabled_user_ids.append(user_id)


def _build_app(
    session: AsyncSession,
    keys: LocalES256Keys,
    *,
    fixed_now: datetime = FIXED_NOW,
    fake_auth_admin: FakeAuthAdminClient | None = None,
) -> tuple[FastAPI, FakeAuthAdminClient]:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)
    auth_client = fake_auth_admin or FakeAuthAdminClient()

    async def _override_get_db():
        yield session

    async def _fake_signer(bucket: str, storage_path: str) -> str | None:
        return f"https://storage.test/signed/{bucket}/{storage_path}?exp=300"

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_download_url_signer] = lambda: _fake_signer
    app.dependency_overrides[get_auth_admin_client] = lambda: auth_client
    app.dependency_overrides[get_ops_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_catalogue_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_governance_utc_now] = lambda: fixed_now
    return app, auth_client


def _auth_headers(keys: LocalES256Keys, user_id: uuid.UUID, email: str) -> dict[str, str]:
    token = keys.mint_token(sub=str(user_id), email=email)
    return {"Authorization": f"Bearer {token}"}


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Test User",
) -> tuple[uuid.UUID, str]:
    uid = uuid.uuid4()
    email = f"m10-{uid.hex[:12]}@example.com"
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
            VALUES (:uid, :full_name, :email, '+923001234567', 'en')
            """
        ),
        {"uid": uid, "full_name": full_name, "email": email},
    )
    for role in roles:
        await session.execute(
            text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, :role)"),
            {"uid": uid, "role": role},
        )
    return uid, email


async def _get_seeded_city_area_cat(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    city_id = (
        await session.execute(
            text("SELECT id FROM public.cities WHERE is_active = TRUE ORDER BY created_at ASC LIMIT 1")
        )
    ).scalar_one()
    area_id = (
        await session.execute(
            text(
                """
                SELECT id FROM public.faisalabad_areas
                WHERE city_id = :city_id AND is_active = TRUE
                ORDER BY created_at ASC LIMIT 1
                """
            ),
            {"city_id": city_id},
        )
    ).scalar_one()
    cat_id = (
        await session.execute(
            text("SELECT id FROM public.marketplace_categories WHERE is_active = TRUE ORDER BY created_at ASC LIMIT 1")
        )
    ).scalar_one()
    return city_id, area_id, cat_id


async def _seed_seller(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    verification_status: str = "VERIFIED_ACTIVE",
) -> tuple[uuid.UUID, uuid.UUID, str]:
    user_id, email = await _seed_user(session, roles=("customer", "seller"), full_name="Seller Owner")
    seller_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_profiles (
                    user_id, city_id, area_id, shop_name_en, shop_name_ur,
                    owner_full_name, contact_phone, shop_address, lat, lng,
                    verification_status
                )
                VALUES (
                    :uid, :city_id, :area_id, :shop_en, 'سبزی دکان',
                    'Seller Owner', '+923009998877', 'Main Bazaar', 31.418, 73.079,
                    :status
                )
                RETURNING id
                """
            ),
            {
                "uid": user_id,
                "city_id": city_id,
                "area_id": area_id,
                "shop_en": f"Shop {user_id.hex[:6]}",
                "status": verification_status,
            },
        )
    ).scalar_one()
    return seller_id, user_id, email


async def _seed_listing(
    session: AsyncSession,
    *,
    seller_id: uuid.UUID,
    marketplace_category_id: uuid.UUID,
    global_product_id: uuid.UUID | None = None,
    price_pkr: Decimal = Decimal("100.00"),
    stock_qty: Decimal = Decimal("10.000"),
) -> uuid.UUID:
    seller_cat_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_categories (seller_id, name_en, name_ur)
                VALUES (:seller_id, :name_en, 'سبزیاں')
                RETURNING id
                """
            ),
            {"seller_id": seller_id, "name_en": f"Veg {uuid.uuid4().hex[:6]}"},
        )
    ).scalar_one()
    listing_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, global_product_id, seller_category_id, marketplace_category_id,
                    title_en, title_ur, price_pkr, unit_type, stock_mode, stock_qty
                )
                VALUES (
                    :seller_id, :gp_id, :sc_id, :mc_id,
                    'Fresh Tomatoes', 'تازہ ٹماٹر', :price_pkr, 'kg', 'NUMERICAL', :stock_qty
                )
                RETURNING id
                """
            ),
            {
                "seller_id": seller_id,
                "gp_id": global_product_id,
                "sc_id": seller_cat_id,
                "mc_id": marketplace_category_id,
                "price_pkr": price_pkr,
                "stock_qty": stock_qty,
            },
        )
    ).scalar_one()
    return listing_id


async def _seed_order(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    seller_id: uuid.UUID,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    order_status: str = "COMPLETED",
    payment_status: str = "COD_COLLECTED",
    delivery_status: str = "HANDED_OVER",
    fulfilment_type: str = "DELIVERY",
    total_pkr: Decimal = Decimal("200.00"),
    extra_cols: dict[str, Any] | None = None,
) -> uuid.UUID:
    order_number = f"SW-M10-{uuid.uuid4().hex[:10].upper()}"
    idem_key = f"idem-{uuid.uuid4().hex}"
    cols = {
        "order_number": order_number,
        "customer_id": customer_id,
        "seller_id": seller_id,
        "city_id": city_id,
        "idempotency_key": idem_key,
        "order_status": order_status,
        "payment_status": payment_status,
        "delivery_status": delivery_status,
        "fulfilment_type": fulfilment_type,
        "schedule_type": "IMMEDIATE",
        "delivery_area_id": area_id,
        "items_subtotal_pkr": total_pkr,
        "delivery_fee_pkr": Decimal("0.00"),
        "platform_fee_pkr": Decimal("0.00"),
        "total_cod_due_pkr": total_pkr,
    }
    if extra_cols:
        cols.update(extra_cols)

    col_names = ", ".join(cols.keys())
    param_names = ", ".join(f":{k}" for k in cols.keys())
    order_id = (
        await session.execute(
            text(f"INSERT INTO public.orders ({col_names}) VALUES ({param_names}) RETURNING id"),
            cols,
        )
    ).scalar_one()
    return order_id


# ---------------------------------------------------------------------------
# 1. RBAC Matrix: Customer/Seller denied, Operational Admin denied Super-Admin
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_rbac_matrix(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, _ = _build_app(db_rollback_session, local_es256_keys)
    cust_id, cust_email = await _seed_user(db_rollback_session, roles=("customer",))
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    target_id, _ = await _seed_user(db_rollback_session, roles=("customer",))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Customer denied on admin ops
        r_cust = await client.get(
            "/api/v1/admin/sellers/verification-queue",
            headers=_auth_headers(local_es256_keys, cust_id, cust_email),
        )
        assert r_cust.status_code == 403
        assert r_cust.json()["error"]["code"] == "FORBIDDEN_ROLE"

        op_hdrs = _auth_headers(local_es256_keys, op_id, op_email)

        # Operational admin denied on super_admin moderation actions
        for action_type in ("INDEFINITE_SUSPENSION", "PERMANENT_BAN"):
            r_mod = await client.post(
                "/api/v1/admin/moderation/actions",
                headers=op_hdrs,
                json={
                    "target_user_id": str(target_id),
                    "trigger_source": "MANUAL",
                    "action_type": action_type,
                    "reason": "Escalated abuse",
                },
            )
            assert r_mod.status_code == 403
            assert r_mod.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Operational admin denied on super_admin-only governance routes
        super_only_calls = [
            ("GET", "/api/v1/admin/users", None),
            ("POST", "/api/v1/admin/users", {"email": "newop@example.com", "password": "Password123!", "full_name": "New Op"}),
            ("DELETE", f"/api/v1/admin/users/{target_id}", None),
            ("GET", "/api/v1/admin/platform-settings", None),
            ("PATCH", "/api/v1/admin/platform-settings", {"default_commission_rate_bps": 100}),
            ("POST", "/api/v1/admin/cities", {"slug": f"city-{uuid.uuid4().hex[:6]}", "name_en": "Lahore", "name_ur": "لاہور", "center_lat": 31.5, "center_lng": 74.3}),
            ("GET", "/api/v1/admin/audit-logs", None),
        ]
        for method, path, body in super_only_calls:
            resp = await client.request(method, path, headers=op_hdrs, json=body)
            assert resp.status_code == 403, f"Expected 403 for {method} {path}, got {resp.status_code}"
            assert resp.json()["error"]["code"] == "FORBIDDEN_ROLE"


# ---------------------------------------------------------------------------
# 2. Seller Verification Queue, Signed Docs & Decisions (Endpoints 1-3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seller_verification_queue_detail_and_decision(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, _ = _build_app(db_rollback_session, local_es256_keys)
    city_id, area_id, _ = await _get_seeded_city_area_cat(db_rollback_session)
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    seller_id, seller_uid, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="PENDING_VERIFICATION",
    )

    req_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.seller_verification_requests (seller_id, verification_tier, status)
                VALUES (:seller_id, 'BASIC', 'PENDING')
                RETURNING id
                """
            ),
            {"seller_id": seller_id},
        )
    ).scalar_one()
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_verification_documents (
                verification_request_id, seller_id, doc_type, storage_path, mime_type, file_size_bytes
            )
            VALUES (:req_id, :seller_id, 'CNIC_FRONT', :path, 'image/jpeg', 102400)
            """
        ),
        {"req_id": req_id, "seller_id": seller_id, "path": f"sellers/{seller_uid}/cnic_front/doc.jpg"},
    )

    hdrs = _auth_headers(local_es256_keys, op_id, op_email)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. Queue
        r_q = await client.get("/api/v1/admin/sellers/verification-queue", headers=hdrs)
        assert r_q.status_code == 200
        queue_ids = [item["seller_id"] for item in r_q.json()["items"]]
        assert str(seller_id) in queue_ids

        # 2. Detail with 5-min signed URL
        r_det = await client.get(f"/api/v1/admin/sellers/verification-requests/{req_id}", headers=hdrs)
        assert r_det.status_code == 200
        det = r_det.json()
        assert len(det["documents"]) == 1
        assert det["documents"][0]["signed_url"].startswith("https://storage.test/signed/verification-docs/")
        assert det["documents"][0]["expires_in_seconds"] == 300

        # 3. Approve decision
        r_dec = await client.post(
            f"/api/v1/admin/sellers/verification-requests/{req_id}/decision",
            headers=hdrs,
            json={"decision": "APPROVE", "reason": "CNIC and shopfront verified"},
        )
        assert r_dec.status_code == 200
        dec = r_dec.json()
        assert dec["request_status"] == "APPROVED"
        assert dec["seller_verification_status"] == "VERIFIED_ACTIVE"

        # Notification & audit log created
        notif_cnt = (
            await db_rollback_session.execute(
                text("SELECT COUNT(*) FROM public.notifications WHERE user_id = :uid AND target_role = 'seller'"),
                {"uid": seller_uid},
            )
        ).scalar_one()
        assert notif_cnt == 1

        # Second decision -> 409 INVALID_STATE_TRANSITION
        r_dup = await client.post(
            f"/api/v1/admin/sellers/verification-requests/{req_id}/decision",
            headers=hdrs,
            json={"decision": "REJECT", "reason": "Duplicate decision"},
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


# ---------------------------------------------------------------------------
# 3. Order Escalations & Prep-Cancel Resolve (Endpoints 4-5)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_prep_cancel_escalations_approve_and_deny(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, _ = _build_app(db_rollback_session, local_es256_keys)
    city_id, area_id, cat_id = await _get_seeded_city_area_cat(db_rollback_session)
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    cust_id, _ = await _seed_user(db_rollback_session, roles=("customer",))
    seller_id, seller_uid, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    listing_id = await _seed_listing(
        db_rollback_session,
        seller_id=seller_id,
        marketplace_category_id=cat_id,
        stock_qty=Decimal("8.000"),
    )

    # Order A: ADMIN_ESCALATED with reserved stock (to test APPROVE_CANCEL + 1-to-1 restore)
    order_a = await _seed_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        area_id=area_id,
        order_status="ADMIN_ESCALATED",
        payment_status="COD_PENDING",
        delivery_status="NOT_STARTED",
        extra_cols={
            "prep_cancel_origin_state": "PREPARING",
            "prep_cancel_used": True,
            "prep_cancel_requested_at": FIXED_NOW - timedelta(minutes=10),
            "stock_reserved_at": FIXED_NOW - timedelta(minutes=20),
        },
    )
    snap_a = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.order_item_snapshots (
                    order_id, seller_id, listing_id, snapshot_name_en, snapshot_name_ur,
                    snapshot_unit_type, snapshot_unit_price_pkr, original_quantity,
                    original_line_total_pkr, active_quantity, active_line_total_pkr
                )
                VALUES (
                    :oid, :sid, :lid, 'Fresh Tomatoes', 'تازہ ٹماٹر',
                    'kg', 100.00, 2.000, 200.00, 2.000, 200.00
                )
                RETURNING id
                """
            ),
            {"oid": order_a, "sid": seller_id, "lid": listing_id},
        )
    ).scalar_one()
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.stock_movements (
                order_id, seller_id, listing_id, order_item_snapshot_id,
                movement_type, quantity_delta
            )
            VALUES (:oid, :sid, :lid, :snap_id, 'RESERVE', -2.000)
            """
        ),
        {"oid": order_a, "sid": seller_id, "lid": listing_id, "snap_id": snap_a},
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.scheduled_jobs (order_id, job_type, status, run_at, next_retry_at)
            VALUES (:oid, 'OP03_PREP_CANCEL_ADMIN', 'PENDING', :run_at, :run_at)
            """
        ),
        {"oid": order_a, "run_at": FIXED_NOW + timedelta(minutes=10)},
    )

    # Order B: ADMIN_ESCALATED with monitor pause (to test DENY_CANCEL + pause accounting + AC-6.3 both notified)
    order_b = await _seed_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        area_id=area_id,
        order_status="ADMIN_ESCALATED",
        payment_status="COD_PENDING",
        delivery_status="NOT_STARTED",
        extra_cols={
            "prep_cancel_origin_state": "PREPARING",
            "prep_cancel_used": True,
            "prep_cancel_requested_at": FIXED_NOW - timedelta(minutes=8),
        },
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.order_monitor_states (order_id, escalation_paused_at, preparing_paused_seconds)
            VALUES (:oid, :paused_at, 30)
            """
        ),
        {"oid": order_b, "paused_at": FIXED_NOW - timedelta(seconds=120)},
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.scheduled_jobs (order_id, job_type, status, run_at, next_retry_at)
            VALUES (:oid, 'OP03_PREP_CANCEL_ADMIN', 'PENDING', :run_at, :run_at)
            """
        ),
        {"oid": order_b, "run_at": FIXED_NOW + timedelta(minutes=5)},
    )

    hdrs = _auth_headers(local_es256_keys, op_id, op_email)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 4. Escalations list ordered by OP03_PREP_CANCEL_ADMIN.run_at ASC (order_b before order_a)
        r_esc = await client.get("/api/v1/admin/orders/escalations", headers=hdrs)
        assert r_esc.status_code == 200
        esc_ids = [i["order_id"] for i in r_esc.json()["items"]]
        assert esc_ids.index(str(order_b)) < esc_ids.index(str(order_a))

        # 5a. APPROVE_CANCEL on order_a
        r_app = await client.post(
            f"/api/v1/admin/orders/{order_a}/prep-cancel/resolve",
            headers=hdrs,
            json={"decision": "APPROVE_CANCEL", "reason": "Seller had not packed items"},
        )
        assert r_app.status_code == 200
        body_a = r_app.json()
        assert body_a["order_status"] == "CANCELLED"
        assert body_a["cancellation_reason_code"] == "CUS_PREP_CANCEL_APPROVED"
        assert body_a["stock_restored"] is True

        # Verify stock restored 8.000 -> 10.000 and OP03 job cancelled
        new_qty = (
            await db_rollback_session.execute(
                text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                {"lid": listing_id},
            )
        ).scalar_one()
        assert Decimal(new_qty) == Decimal("10.000")

        job_a_status = (
            await db_rollback_session.execute(
                text("SELECT status FROM public.scheduled_jobs WHERE order_id = :oid AND job_type = 'OP03_PREP_CANCEL_ADMIN'"),
                {"oid": order_a},
            )
        ).scalar_one()
        assert job_a_status == "CANCELLED"

        # 5b. DENY_CANCEL on order_b
        r_den = await client.post(
            f"/api/v1/admin/orders/{order_b}/prep-cancel/resolve",
            headers=hdrs,
            json={"decision": "DENY_CANCEL", "reason": "Items already packed fresh"},
        )
        assert r_den.status_code == 200
        body_b = r_den.json()
        assert body_b["order_status"] == "PREPARING"
        assert body_b["paused_seconds_added"] == 120

        mon = (
            await db_rollback_session.execute(
                text("SELECT escalation_paused_at, preparing_paused_seconds FROM public.order_monitor_states WHERE order_id = :oid"),
                {"oid": order_b},
            )
        ).mappings().one()
        assert mon["escalation_paused_at"] is None
        assert mon["preparing_paused_seconds"] == 150

        # AC-6.3: BOTH customer and seller notified for order_b
        roles_notified = set(
            (
                await db_rollback_session.execute(
                    text("SELECT target_role FROM public.notifications WHERE order_id = :oid"),
                    {"oid": order_b},
                )
            ).scalars().all()
        )
        assert roles_notified == {"customer", "seller"}

        # Re-resolving order_b -> 409 INVALID_STATE_TRANSITION
        r_again = await client.post(
            f"/api/v1/admin/orders/{order_b}/prep-cancel/resolve",
            headers=hdrs,
            json={"decision": "APPROVE_CANCEL", "reason": "Duplicate"},
        )
        assert r_again.status_code == 409


# ---------------------------------------------------------------------------
# 4. Complaints & COD Discrepancies (Endpoints 6-9)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complaints_and_cod_discrepancies_resolution(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, _ = _build_app(db_rollback_session, local_es256_keys)
    city_id, area_id, _ = await _get_seeded_city_area_cat(db_rollback_session)
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    cust_id, _ = await _seed_user(db_rollback_session, roles=("customer",))
    seller_id, _, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)

    order_id = await _seed_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        area_id=area_id,
        order_status="COMPLETED",
        payment_status="DISCREPANCY_REPORTED",
        delivery_status="HANDED_OVER",
        total_pkr=Decimal("500.00"),
        extra_cols={"complaint_open": True, "collected_cash_pkr": Decimal("400.00")},
    )
    complaint_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.order_complaints (order_id, customer_id, seller_id, complaint_type, description)
                VALUES (:oid, :cid, :sid, 'SPOILED_ITEM', 'Tomatoes were bruised')
                RETURNING id
                """
            ),
            {"oid": order_id, "cid": cust_id, "sid": seller_id},
        )
    ).scalar_one()
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.dispute_evidence_files (complaint_id, uploaded_by, storage_path, mime_type, file_size_bytes)
            VALUES (:comp_id, :uid, :path, 'image/jpeg', 20480)
            """
        ),
        {"comp_id": complaint_id, "uid": cust_id, "path": f"disputes/{cust_id}/ev1.jpg"},
    )
    disc_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.cod_discrepancies (
                    order_id, reported_by, reported_by_role, expected_cash_pkr, claimed_cash_pkr, description
                )
                VALUES (:oid, :cid, 'customer', 500.00, 400.00, 'Short change given')
                RETURNING id
                """
            ),
            {"oid": order_id, "cid": cust_id},
        )
    ).scalar_one()

    hdrs = _auth_headers(local_es256_keys, op_id, op_email)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 6. List complaints with signed evidence
        r_c = await client.get("/api/v1/admin/complaints?status=OPEN", headers=hdrs)
        assert r_c.status_code == 200
        matched = [c for c in r_c.json()["items"] if c["id"] == str(complaint_id)]
        assert len(matched) == 1
        assert matched[0]["evidence_files"][0]["signed_url"].startswith("https://storage.test/signed/dispute-evidence/")

        # 7. Resolve complaint with RESOLVED_SELLER_HOLD -> clears complaint_open, holds seller, logs moderation_action
        r_cr = await client.post(
            f"/api/v1/admin/complaints/{complaint_id}/resolve",
            headers=hdrs,
            json={"verdict": "RESOLVED_SELLER_HOLD", "notes": "Repeated quality issue"},
        )
        assert r_cr.status_code == 200
        cr = r_cr.json()
        assert cr["order_complaint_open"] is False
        assert cr["seller_verification_status"] == "ON_HOLD"
        assert cr["moderation_action_id"] is not None

        # 8. List COD discrepancies
        r_d = await client.get("/api/v1/admin/cod-discrepancies", headers=hdrs)
        assert r_d.status_code == 200
        assert any(d["id"] == str(disc_id) for d in r_d.json()["items"])

        # 9a. Missing admin_adjusted_cash_pkr on RESOLVED_ADJUSTED -> 422
        r_bad = await client.post(
            f"/api/v1/admin/cod-discrepancies/{disc_id}/resolve",
            headers=hdrs,
            json={"verdict": "RESOLVED_ADJUSTED", "notes": "Missing amount"},
        )
        assert r_bad.status_code == 422

        # 9b. Valid RESOLVED_ADJUSTED -> updates cod_discrepancies + orders.payment_status + collected_cash_pkr
        r_dr = await client.post(
            f"/api/v1/admin/cod-discrepancies/{disc_id}/resolve",
            headers=hdrs,
            json={
                "verdict": "RESOLVED_ADJUSTED",
                "admin_adjusted_cash_pkr": "450.00",
                "notes": "Verified partial cash receipt",
            },
        )
        assert r_dr.status_code == 200
        dr = r_dr.json()
        assert dr["order_payment_status"] == "RESOLVED_ADJUSTED"
        assert Decimal(dr["collected_cash_pkr"]) == Decimal("450.00")


# ---------------------------------------------------------------------------
# 5. Failed Handovers OP-09 & Account Moderation (Endpoints 10-12)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_failed_handovers_op09_and_moderation_lifecycle(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, fake_auth = _build_app(db_rollback_session, local_es256_keys)
    city_id, area_id, _ = await _get_seeded_city_area_cat(db_rollback_session)
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    sa_id, sa_email = await _seed_user(db_rollback_session, roles=("super_admin",))
    cust_id, _ = await _seed_user(db_rollback_session, roles=("customer",))
    seller_id, _, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)

    # Seed 2 already-verified failed handovers within 30d + 1 pending review
    for i in range(2):
        await _seed_order(
            db_rollback_session,
            customer_id=cust_id,
            seller_id=seller_id,
            city_id=city_id,
            area_id=area_id,
            order_status="FAILED_HANDOVER",
            payment_status="NOT_APPLICABLE_CANCELLED",
            delivery_status="FAILED_ATTEMPT",
            extra_cols={
                "failed_handover_at": FIXED_NOW - timedelta(days=i + 1),
                "failed_handover_reason": "CUS_UNREACHABLE",
                "failed_handover_admin_status": "VERIFIED_CUSTOMER_CAUSED",
            },
        )
    pending_fh = await _seed_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=seller_id,
        city_id=city_id,
        area_id=area_id,
        order_status="FAILED_HANDOVER",
        payment_status="NOT_APPLICABLE_CANCELLED",
        delivery_status="FAILED_ATTEMPT",
        extra_cols={
            "failed_handover_at": FIXED_NOW - timedelta(hours=2),
            "failed_handover_reason": "CUS_REFUSED_COD",
            "failed_handover_image_path": f"disputes/{seller_id}/fh.jpg",
            "failed_handover_admin_status": "PENDING_REVIEW",
        },
    )

    op_hdrs = _auth_headers(local_es256_keys, op_id, op_email)
    sa_hdrs = _auth_headers(local_es256_keys, sa_id, sa_email)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 10. Pending failed handovers list + signed URL
        r_fh = await client.get("/api/v1/admin/failed-handovers/pending", headers=op_hdrs)
        assert r_fh.status_code == 200
        matched = [i for i in r_fh.json()["items"] if i["order_id"] == str(pending_fh)]
        assert len(matched) == 1
        assert matched[0]["failed_handover_image_signed_url"].startswith("https://storage.test/signed/dispute-evidence/")

        # 11. Verify 3rd failed handover -> flags failed_handover_review_needed = TRUE, auto-restricts (M2), NEVER auto-bans
        r_ver = await client.post(
            f"/api/v1/admin/failed-handovers/{pending_fh}/verify",
            headers=op_hdrs,
            json={"verdict": "VERIFIED_CUSTOMER_CAUSED", "notes": "Confirmed refusal"},
        )
        assert r_ver.status_code == 200
        ver = r_ver.json()
        assert ver["rolling_30d_verified_count"] == 3
        assert ver["failed_handover_review_needed"] is True
        assert ver["auto_restricted"] is True

        prof = (
            await db_rollback_session.execute(
                text("SELECT is_banned, is_restricted, failed_handover_review_needed FROM public.user_profiles WHERE id = :uid"),
                {"uid": cust_id},
            )
        ).mappings().one()
        assert prof["failed_handover_review_needed"] is True
        assert prof["is_banned"] is False
        assert prof["is_restricted"] is True

        # 12a. Operational admin applies TEMP_CUSTOMER_RESTRICTION (7d) from OP09 -> clears flag & logs security event
        r_res = await client.post(
            "/api/v1/admin/moderation/actions",
            headers=op_hdrs,
            json={
                "target_user_id": str(cust_id),
                "trigger_source": "OP09_3_FAILED_HANDOVERS",
                "action_type": "TEMP_CUSTOMER_RESTRICTION",
                "duration_days": 7,
                "reason": "3 verified failed handovers in 30 days",
            },
        )
        assert r_res.status_code == 201
        res_id = r_res.json()["id"]

        prof2 = (
            await db_rollback_session.execute(
                text("SELECT is_restricted, failed_handover_review_needed FROM public.user_profiles WHERE id = :uid"),
                {"uid": cust_id},
            )
        ).mappings().one()
        assert prof2["is_restricted"] is True
        assert prof2["failed_handover_review_needed"] is False

        # 12b. Operational admin reinstates -> Tier 6 column update lifts active moderation_actions row
        r_rein = await client.post(
            "/api/v1/admin/moderation/actions",
            headers=op_hdrs,
            json={
                "target_user_id": str(cust_id),
                "trigger_source": "MANUAL",
                "action_type": "REINSTATED",
                "reason": "Appeal accepted",
            },
        )
        assert r_rein.status_code == 201
        lifted = (
            await db_rollback_session.execute(
                text("SELECT is_active, lifted_by FROM public.moderation_actions WHERE id = :id"),
                {"id": res_id},
            )
        ).mappings().one()
        assert lifted["is_active"] is False
        assert lifted["lifted_by"] == op_id

        # 12c. Super-admin PERMANENT_BAN -> sets is_banned=TRUE, logs ACCOUNT_BANNED, calls AuthAdminClient.disable_user
        r_ban = await client.post(
            "/api/v1/admin/moderation/actions",
            headers=sa_hdrs,
            json={
                "target_user_id": str(cust_id),
                "trigger_source": "MANUAL",
                "action_type": "PERMANENT_BAN",
                "reason": "Severe fraud",
            },
        )
        assert r_ban.status_code == 201
        assert cust_id in fake_auth.disabled_user_ids

        sec_events = set(
            (
                await db_rollback_session.execute(
                    text("SELECT event_type FROM public.user_security_events WHERE user_id = :uid"),
                    {"uid": cust_id},
                )
            ).scalars().all()
        )
        assert {"ACCOUNT_RESTRICTED", "ACCOUNT_BANNED"}.issubset(sec_events)


# ---------------------------------------------------------------------------
# 6. Listing/Review Moderation & Global Catalogue (Endpoints 13-16)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_listing_review_moderation_and_global_catalogue(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, _ = _build_app(db_rollback_session, local_es256_keys)
    city_id, area_id, cat_id = await _get_seeded_city_area_cat(db_rollback_session)
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    cust_id, _ = await _seed_user(db_rollback_session, roles=("customer",))
    seller_id, _, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)

    hdrs = _auth_headers(local_es256_keys, op_id, op_email)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 16a. Create global product (v1)
        r_gp = await client.post(
            "/api/v1/admin/global-products",
            headers=hdrs,
            json={
                "marketplace_category_id": str(cat_id),
                "canonical_name_en": f"Red Onion {uuid.uuid4().hex[:6]}",
                "canonical_name_ur": "سرخ پیاز",
                "roman_urdu_aliases": "pyaz",
                "default_unit_type": "kg",
                "change_summary": "Initial seed",
            },
        )
        assert r_gp.status_code == 201
        gp_id = uuid.UUID(r_gp.json()["id"])
        assert r_gp.json()["current_version"] == 1

        # Link a seller listing to gp_id
        listing_id = await _seed_listing(
            db_rollback_session,
            seller_id=seller_id,
            marketplace_category_id=cat_id,
            global_product_id=gp_id,
            price_pkr=Decimal("135.00"),
        )

        # 16b. Patch global product (v2) -> appends version, NEVER alters seller_listings price/title
        r_gp2 = await client.patch(
            f"/api/v1/admin/global-products/{gp_id}",
            headers=hdrs,
            json={"canonical_name_en": "Desi Red Onion", "change_summary": "Clarified naming"},
        )
        assert r_gp2.status_code == 200
        assert r_gp2.json()["current_version"] == 2

        ver_cnt = (
            await db_rollback_session.execute(
                text("SELECT COUNT(*) FROM public.global_product_versions WHERE global_product_id = :id"),
                {"id": gp_id},
            )
        ).scalar_one()
        assert ver_cnt == 2

        listing_after = (
            await db_rollback_session.execute(
                text("SELECT title_en, price_pkr FROM public.seller_listings WHERE id = :id"),
                {"id": listing_id},
            )
        ).mappings().one()
        assert listing_after["title_en"] == "Fresh Tomatoes"
        assert Decimal(listing_after["price_pkr"]) == Decimal("135.00")

        # 13. Moderate listing
        r_lm = await client.post(
            f"/api/v1/admin/listings/{listing_id}/moderate",
            headers=hdrs,
            json={"moderation_status": "HIDDEN_BY_ADMIN", "reason": "Misleading photo"},
        )
        assert r_lm.status_code == 200
        assert r_lm.json()["moderation_status"] == "HIDDEN_BY_ADMIN"

        # 14. Moderate review -> recalculates seller_profiles.rating_count / rating_sum atomically
        order_id = await _seed_order(
            db_rollback_session,
            customer_id=cust_id,
            seller_id=seller_id,
            city_id=city_id,
            area_id=area_id,
        )
        review_id = (
            await db_rollback_session.execute(
                text(
                    """
                    INSERT INTO public.reviews (order_id, customer_id, seller_id, rating, comment_text)
                    VALUES (:oid, :cid, :sid, 5, 'Great produce')
                    RETURNING id
                    """
                ),
                {"oid": order_id, "cid": cust_id, "sid": seller_id},
            )
        ).scalar_one()
        await db_rollback_session.execute(
            text("UPDATE public.seller_profiles SET rating_count = 1, rating_sum = 5 WHERE id = :sid"),
            {"sid": seller_id},
        )

        r_rm = await client.post(
            f"/api/v1/admin/reviews/{review_id}/moderate",
            headers=hdrs,
            json={"moderation_status": "HIDDEN_BY_ADMIN", "reason": "Abusive language"},
        )
        assert r_rm.status_code == 200
        assert r_rm.json()["seller_rating_count"] == 0
        assert r_rm.json()["seller_rating_sum"] == 0

        # 15. Global product suggestion with 'custom' unit -> 422 without override, 200 with override
        sugg_id = (
            await db_rollback_session.execute(
                text(
                    """
                    INSERT INTO public.global_product_suggestions (
                        seller_id, suggested_marketplace_category_id,
                        suggested_name_en, suggested_name_ur, suggested_unit_type
                    )
                    VALUES (:sid, :cid, 'Desi Bhindi', 'دیسی بھنڈی', 'custom')
                    RETURNING id
                    """
                ),
                {"sid": seller_id, "cid": cat_id},
            )
        ).scalar_one()

        r_sugg_list = await client.get("/api/v1/admin/global-product-suggestions", headers=hdrs)
        assert r_sugg_list.status_code == 200
        assert any(s["id"] == str(sugg_id) for s in r_sugg_list.json()["items"])

        r_sugg_422 = await client.post(
            f"/api/v1/admin/global-product-suggestions/{sugg_id}/decision",
            headers=hdrs,
            json={"decision": "APPROVE"},
        )
        assert r_sugg_422.status_code == 422

        r_sugg_ok = await client.post(
            f"/api/v1/admin/global-product-suggestions/{sugg_id}/decision",
            headers=hdrs,
            json={"decision": "APPROVE", "default_unit_type": "kg", "review_notes": "Standardized to kg"},
        )
        assert r_sugg_ok.status_code == 200
        assert r_sugg_ok.json()["status"] == "APPROVED"
        assert r_sugg_ok.json()["approved_global_product_id"] is not None


# ---------------------------------------------------------------------------
# 7. Super-Admin Governance & seed_super_admin.py (Endpoints 17-20 & Item 21)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_super_admin_governance_and_seed_script(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, fake_auth = _build_app(db_rollback_session, local_es256_keys)
    sa_id, sa_email = await _seed_user(db_rollback_session, roles=("super_admin",))
    hdrs = _auth_headers(local_es256_keys, sa_id, sa_email)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 17. Create, list, and revoke operational_admin
        new_op_email = f"op-{uuid.uuid4().hex[:10]}@sabziwala.pk"
        r_create = await client.post(
            "/api/v1/admin/users",
            headers=hdrs,
            json={"email": new_op_email, "password": "StrongPassword123!", "full_name": "Ops Lead"},
        )
        assert r_create.status_code == 201
        created_uid = r_create.json()["user_id"]
        assert len(fake_auth.created_users) == 1

        r_list = await client.get("/api/v1/admin/users", headers=hdrs)
        assert r_list.status_code == 200
        assert any(u["user_id"] == created_uid and u["role"] == "operational_admin" for u in r_list.json()["items"])

        r_del = await client.delete(f"/api/v1/admin/users/{created_uid}", headers=hdrs)
        assert r_del.status_code == 200
        assert r_del.json()["revoked_by"] == str(sa_id)

        # 18. Platform settings (inside db_rollback_session -> singleton never permanently mutated!)
        r_ps_get = await client.get("/api/v1/admin/platform-settings", headers=hdrs)
        assert r_ps_get.status_code == 200

        r_ps_bad = await client.patch(
            "/api/v1/admin/platform-settings",
            headers=hdrs,
            json={"weight_distance": "0.500", "weight_rating": "0.500", "weight_reliability": "0.500"},
        )
        assert r_ps_bad.status_code == 422
        assert r_ps_bad.json()["error"]["details"]["reason"] == "INVALID_WEIGHT_SUM"

        r_ps_ok = await client.patch(
            "/api/v1/admin/platform-settings",
            headers=hdrs,
            json={
                "weight_distance": "0.500",
                "weight_rating": "0.300",
                "weight_reliability": "0.200",
                "default_commission_rate_bps": 250,
                "default_platform_fee_pkr": "15.00",
                "reason": "Test weight adjustment",
            },
        )
        assert r_ps_ok.status_code == 200
        assert r_ps_ok.json()["default_commission_rate_bps"] == 250
        assert Decimal(r_ps_ok.json()["default_platform_fee_pkr"]) == Decimal("15.00")

        # 19. Cities, Areas, Marketplace Categories
        city_slug = f"multan-{uuid.uuid4().hex[:6]}"
        r_city = await client.post(
            "/api/v1/admin/cities",
            headers=hdrs,
            json={
                "slug": city_slug,
                "name_en": "Multan",
                "name_ur": "ملتان",
                "center_lat": 30.1575,
                "center_lng": 71.5249,
                "is_active": False,
            },
        )
        assert r_city.status_code == 201
        new_city_id = r_city.json()["id"]

        r_city_p = await client.patch(
            f"/api/v1/admin/cities/{new_city_id}",
            headers=hdrs,
            json={"is_active": True},
        )
        assert r_city_p.status_code == 200
        assert r_city_p.json()["is_active"] is True

        r_area = await client.post(
            "/api/v1/admin/areas",
            headers=hdrs,
            json={
                "city_id": new_city_id,
                "name_en": f"Cantt {uuid.uuid4().hex[:4]}",
                "name_ur": "کینٹ",
                "centroid_lat": 30.19,
                "centroid_lng": 71.45,
            },
        )
        assert r_area.status_code == 201
        new_area_id = r_area.json()["id"]

        r_area_p = await client.patch(
            f"/api/v1/admin/areas/{new_area_id}",
            headers=hdrs,
            json={"is_active": False},
        )
        assert r_area_p.status_code == 200
        assert r_area_p.json()["is_active"] is False

        cat_slug = f"herbs-{uuid.uuid4().hex[:6]}"
        r_cat = await client.post(
            "/api/v1/admin/marketplace-categories",
            headers=hdrs,
            json={"slug": cat_slug, "name_en": "Fresh Herbs", "name_ur": "تازہ جڑی بوٹیاں", "display_order": 5},
        )
        assert r_cat.status_code == 201
        new_cat_id = r_cat.json()["id"]

        r_cat_p = await client.patch(
            f"/api/v1/admin/marketplace-categories/{new_cat_id}",
            headers=hdrs,
            json={"display_order": 2},
        )
        assert r_cat_p.status_code == 200
        assert r_cat_p.json()["display_order"] == 2

        # 20. Audit logs feed
        r_logs = await client.get("/api/v1/admin/audit-logs?limit=10", headers=hdrs)
        assert r_logs.status_code == 200
        action_types = {row["action_type"] for row in r_logs.json()["items"]}
        assert "MARKETPLACE_CATEGORY_UPDATED" in action_types

    # 21. seed_super_admin.py idempotency
    boot_uid = uuid.uuid4()
    boot_email = f"boot-{boot_uid.hex[:8]}@sabziwala.pk"
    res1 = await seed_super_admin_in_session(db_rollback_session, user_id=boot_uid, email=boot_email)
    res2 = await seed_super_admin_in_session(db_rollback_session, user_id=boot_uid, email=boot_email)
    assert res1["role_created"] is True
    assert res2["role_created"] is False


# ---------------------------------------------------------------------------
# 8. Extended RBAC Matrix, Account-Status Gates & Admin-Protection Guards
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_extended_rbac_status_gates_and_moderation_guards(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, _ = _build_app(db_rollback_session, local_es256_keys)
    city_id, area_id, cat_id = await _get_seeded_city_area_cat(db_rollback_session)

    seller_only_uid, seller_only_email = await _seed_user(db_rollback_session, roles=("seller",))
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    op2_id, _ = await _seed_user(db_rollback_session, roles=("operational_admin",))
    sa_id, sa_email = await _seed_user(db_rollback_session, roles=("super_admin",))
    sa2_id, _ = await _seed_user(db_rollback_session, roles=("super_admin",))
    dual_id, dual_email = await _seed_user(db_rollback_session, roles=("operational_admin", "super_admin"))

    # Banned, restricted, and anonymized admin accounts
    banned_admin_id, banned_admin_email = await _seed_user(db_rollback_session, roles=("super_admin",))
    await db_rollback_session.execute(
        text("UPDATE public.user_profiles SET is_banned = TRUE, ban_reason = 'test' WHERE id = :uid"),
        {"uid": banned_admin_id},
    )
    restricted_admin_id, restricted_admin_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    await db_rollback_session.execute(
        text("UPDATE public.user_profiles SET is_restricted = TRUE, restriction_until = NULL WHERE id = :uid"),
        {"uid": restricted_admin_id},
    )
    anon_admin_id, anon_admin_email = await _seed_user(db_rollback_session, roles=("super_admin",))
    await db_rollback_session.execute(
        text("UPDATE public.user_profiles SET anonymized_at = NOW() WHERE id = :uid"),
        {"uid": anon_admin_id},
    )

    # Target customer & seller under active super_admin INDEFINITE_SUSPENSION
    susp_seller_id, susp_uid, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="SUSPENDED",
    )
    await db_rollback_session.execute(
        text("UPDATE public.user_profiles SET is_restricted = TRUE, restriction_until = NULL WHERE id = :uid"),
        {"uid": susp_uid},
    )

    op_hdrs = _auth_headers(local_es256_keys, op_id, op_email)
    sa_hdrs = _auth_headers(local_es256_keys, sa_id, sa_email)
    seller_hdrs = _auth_headers(local_es256_keys, seller_only_uid, seller_only_email)
    dual_hdrs = _auth_headers(local_es256_keys, dual_id, dual_email)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Seller-only rejected across ops, catalogue, governance routers
        for path in (
            "/api/v1/admin/sellers/verification-queue",
            "/api/v1/admin/global-product-suggestions",
            "/api/v1/admin/audit-logs",
        ):
            r = await client.get(path, headers=seller_hdrs)
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Account status gates for banned, restricted, anonymized admins
        r_ban = await client.get(
            "/api/v1/admin/audit-logs",
            headers=_auth_headers(local_es256_keys, banned_admin_id, banned_admin_email),
        )
        assert r_ban.status_code == 403
        assert r_ban.json()["error"]["code"] == "ACCOUNT_BANNED"

        r_res = await client.get(
            "/api/v1/admin/sellers/verification-queue",
            headers=_auth_headers(local_es256_keys, restricted_admin_id, restricted_admin_email),
        )
        assert r_res.status_code == 403
        assert r_res.json()["error"]["code"] == "ACCOUNT_RESTRICTED"

        r_anon = await client.get(
            "/api/v1/admin/audit-logs",
            headers=_auth_headers(local_es256_keys, anon_admin_id, anon_admin_email),
        )
        assert r_anon.status_code == 403
        assert r_anon.json()["error"]["code"] == "ACCOUNT_ANONYMIZED"

        # Operational admin rejected on ALL remaining super_admin-only geography/category endpoints
        remaining_super_calls = [
            ("PATCH", f"/api/v1/admin/cities/{city_id}", {"is_active": True}),
            ("POST", "/api/v1/admin/areas", {"city_id": str(city_id), "name_en": "Area X", "name_ur": "ایریا", "centroid_lat": 31.4, "centroid_lng": 73.1}),
            ("PATCH", f"/api/v1/admin/areas/{area_id}", {"is_active": True}),
            ("POST", "/api/v1/admin/marketplace-categories", {"slug": f"c-{uuid.uuid4().hex[:6]}", "name_en": "Cat", "name_ur": "کیٹیگری"}),
            ("PATCH", f"/api/v1/admin/marketplace-categories/{cat_id}", {"display_order": 1}),
        ]
        for method, path, body in remaining_super_calls:
            r = await client.request(method, path, headers=op_hdrs, json=body)
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Operational admin cannot self-moderate or moderate another operational_admin or super_admin
        for target in (op_id, op2_id, sa_id):
            r = await client.post(
                "/api/v1/admin/moderation/actions",
                headers=op_hdrs,
                json={
                    "target_user_id": str(target),
                    "trigger_source": "MANUAL",
                    "action_type": "TEMP_CUSTOMER_RESTRICTION",
                    "duration_days": 3,
                    "reason": "Unauthorized attempt",
                },
            )
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Super-admin cannot ban/restrict another super_admin
        r_sa_mod = await client.post(
            "/api/v1/admin/moderation/actions",
            headers=sa_hdrs,
            json={
                "target_user_id": str(sa2_id),
                "trigger_source": "MANUAL",
                "action_type": "PERMANENT_BAN",
                "reason": "Blocked",
            },
        )
        assert r_sa_mod.status_code == 403
        assert r_sa_mod.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Operational admin cannot downgrade INDEFINITE_SUSPENSION or SUSPENDED seller via TEMP_* or REINSTATED
        for action_payload in (
            {"action_type": "TEMP_CUSTOMER_RESTRICTION", "duration_days": 1},
            {"action_type": "TEMP_SELLER_HOLD", "target_seller_id": str(susp_seller_id)},
            {"action_type": "REINSTATED"},
        ):
            r = await client.post(
                "/api/v1/admin/moderation/actions",
                headers=op_hdrs,
                json={
                    "target_user_id": str(susp_uid),
                    "trigger_source": "MANUAL",
                    "reason": "Downgrade attempt",
                    **action_payload,
                },
            )
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Even super_admin cannot weaken active suspension to TEMP_* without reinstating first (409)
        r_sa_weak = await client.post(
            "/api/v1/admin/moderation/actions",
            headers=sa_hdrs,
            json={
                "target_user_id": str(susp_uid),
                "trigger_source": "MANUAL",
                "action_type": "TEMP_CUSTOMER_RESTRICTION",
                "duration_days": 5,
                "reason": "Must reinstate first",
            },
        )
        assert r_sa_weak.status_code == 409
        assert r_sa_weak.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Super-admin self-revoke -> 409; revoking another super_admin -> 404
        r_self_del = await client.delete(f"/api/v1/admin/users/{sa_id}", headers=sa_hdrs)
        assert r_self_del.status_code == 409
        r_other_sa = await client.delete(f"/api/v1/admin/users/{sa2_id}", headers=sa_hdrs)
        assert r_other_sa.status_code == 404

        # Dual-role (operational_admin + super_admin) records admin_role='super_admin' in audit logs
        r_dual_gp = await client.post(
            "/api/v1/admin/global-products",
            headers=dual_hdrs,
            json={
                "marketplace_category_id": str(cat_id),
                "canonical_name_en": f"Dual Role Herb {uuid.uuid4().hex[:6]}",
                "canonical_name_ur": "پودینہ",
                "default_unit_type": "bundle",
            },
        )
        assert r_dual_gp.status_code == 201
        audit_role = (
            await db_rollback_session.execute(
                text("SELECT admin_role FROM public.admin_audit_logs WHERE id = :id"),
                {"id": uuid.UUID(r_dual_gp.json()["audit_log_id"])},
            )
        ).scalar_one()
        assert audit_role == "super_admin"


# ---------------------------------------------------------------------------
# 9. Schema Precision, Overflow, Empty PATCH, ZoneInfo & Anonymized/Unverified Edge Cases
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validation_boundaries_and_anonymized_unverified_edge_cases(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app, _ = _build_app(db_rollback_session, local_es256_keys)
    city_id, area_id, cat_id = await _get_seeded_city_area_cat(db_rollback_session)
    op_id, op_email = await _seed_user(db_rollback_session, roles=("operational_admin",))
    sa_id, sa_email = await _seed_user(db_rollback_session, roles=("super_admin",))
    cust_id, _ = await _seed_user(db_rollback_session, roles=("customer",))

    # Unverified seller placed ON_HOLD (never had APPROVED verification request)
    unver_seller_id, unver_uid, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="ON_HOLD",
    )

    # Anonymized seller + complaint to test RESOLVED_SELLER_HOLD without crashing chk_seller_profiles_pii_active
    anon_seller_id, anon_seller_uid, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="VERIFIED_ACTIVE",
    )
    anon_order_id = await _seed_order(
        db_rollback_session,
        customer_id=cust_id,
        seller_id=anon_seller_id,
        city_id=city_id,
        area_id=area_id,
        order_status="COMPLETED",
        payment_status="COD_COLLECTED",
        delivery_status="HANDED_OVER",
        extra_cols={"complaint_open": True},
    )
    anon_comp_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.order_complaints (order_id, customer_id, seller_id, complaint_type, description)
                VALUES (:oid, :cid, :sid, 'MISSING_ITEM', 'Missing item')
                RETURNING id
                """
            ),
            {"oid": anon_order_id, "cid": cust_id, "sid": anon_seller_id},
        )
    ).scalar_one()
    await db_rollback_session.execute(
        text(
            """
            UPDATE public.seller_profiles
            SET owner_full_name = NULL,
                contact_phone = NULL,
                shop_address = NULL,
                lat = NULL,
                lng = NULL,
                verification_status = 'SUSPENDED',
                is_manually_open = FALSE,
                deleted_at = NOW(),
                anonymized_at = NOW()
            WHERE id = :sid
            """
        ),
        {"sid": anon_seller_id},
    )

    # Discrepancy for NaN / sub-precision tests
    disc_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.cod_discrepancies (
                    order_id, reported_by, reported_by_role, expected_cash_pkr, claimed_cash_pkr, description
                )
                VALUES (:oid, :cid, 'customer', 200.00, 150.00, 'Discrepancy')
                RETURNING id
                """
            ),
            {"oid": anon_order_id, "cid": cust_id},
        )
    ).scalar_one()

    # Global product for empty PATCH test
    gp_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.global_products (
                    marketplace_category_id, canonical_name_en, canonical_name_ur, default_unit_type
                )
                VALUES (:cid, 'Carrot', 'گاجر', 'kg')
                RETURNING id
                """
            ),
            {"cid": cat_id},
        )
    ).scalar_one()

    # OP-09 >30d exclusion test: 2 orders > 30 days ago + 1 pending today -> rolling count == 1, NOT flagged
    old_cust_id, _ = await _seed_user(db_rollback_session, roles=("customer",))
    active_seller_id, _, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    for d in (31, 40):
        await _seed_order(
            db_rollback_session,
            customer_id=old_cust_id,
            seller_id=active_seller_id,
            city_id=city_id,
            area_id=area_id,
            order_status="FAILED_HANDOVER",
            payment_status="NOT_APPLICABLE_CANCELLED",
            delivery_status="FAILED_ATTEMPT",
            extra_cols={
                "failed_handover_at": FIXED_NOW - timedelta(days=d),
                "failed_handover_reason": "CUS_UNREACHABLE",
                "failed_handover_admin_status": "VERIFIED_CUSTOMER_CAUSED",
            },
        )
    recent_fh = await _seed_order(
        db_rollback_session,
        customer_id=old_cust_id,
        seller_id=active_seller_id,
        city_id=city_id,
        area_id=area_id,
        order_status="FAILED_HANDOVER",
        payment_status="NOT_APPLICABLE_CANCELLED",
        delivery_status="FAILED_ATTEMPT",
        extra_cols={
            "failed_handover_at": FIXED_NOW - timedelta(hours=1),
            "failed_handover_reason": "CUS_REFUSED_COD",
            "failed_handover_admin_status": "PENDING_REVIEW",
        },
    )

    op_hdrs = _auth_headers(local_es256_keys, op_id, op_email)
    sa_hdrs = _auth_headers(local_es256_keys, sa_id, sa_email)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # duration_days 0, 15, None, overflow 1000000000 -> 422
        for bad_days in (0, 15, None, 1000000000):
            r = await client.post(
                "/api/v1/admin/moderation/actions",
                headers=op_hdrs,
                json={
                    "target_user_id": str(cust_id),
                    "trigger_source": "MANUAL",
                    "action_type": "TEMP_CUSTOMER_RESTRICTION",
                    "duration_days": bad_days,
                    "reason": "Invalid duration",
                },
            )
            assert r.status_code == 422

        # NaN and sub-precision "450.001" on COD discrepancy -> 422
        for bad_cash in ("NaN", "Infinity", "450.001"):
            r = await client.post(
                f"/api/v1/admin/cod-discrepancies/{disc_id}/resolve",
                headers=op_hdrs,
                json={"verdict": "RESOLVED_ADJUSTED", "admin_adjusted_cash_pkr": bad_cash, "notes": "Bad cash"},
            )
            assert r.status_code == 422

        # Sub-precision "0.001" km, INT4 overflow, and empty {} on platform-settings -> 422
        for bad_ps in (
            {"gps_snap_threshold_km": "0.001"},
            {"rating_smoothing_m": 3000000000},
            {},
            {"reason": "No fields"},
        ):
            r = await client.patch("/api/v1/admin/platform-settings", headers=sa_hdrs, json=bad_ps)
            assert r.status_code == 422

        # Empty {} PATCH on global-products, cities, areas, marketplace-categories -> 422
        for path in (
            f"/api/v1/admin/global-products/{gp_id}",
            f"/api/v1/admin/cities/{city_id}",
            f"/api/v1/admin/areas/{area_id}",
            f"/api/v1/admin/marketplace-categories/{cat_id}",
        ):
            r = await client.patch(path, headers=sa_hdrs, json={})
            assert r.status_code == 422

        # Invalid IANA timezone -> 422
        r_tz = await client.post(
            "/api/v1/admin/cities",
            headers=sa_hdrs,
            json={
                "slug": f"tz-{uuid.uuid4().hex[:6]}",
                "name_en": "BadTZ",
                "name_ur": "ٹیسٹ",
                "timezone": "Not/A_Zone",
                "center_lat": 31.4,
                "center_lng": 73.1,
            },
        )
        assert r_tz.status_code == 422

        # Duplicate city slug -> 409
        dup_slug = f"dup-{uuid.uuid4().hex[:6]}"
        r_c1 = await client.post(
            "/api/v1/admin/cities",
            headers=sa_hdrs,
            json={"slug": dup_slug, "name_en": "CityOne", "name_ur": "شہر", "center_lat": 31.4, "center_lng": 73.1},
        )
        assert r_c1.status_code == 201
        r_c2 = await client.post(
            "/api/v1/admin/cities",
            headers=sa_hdrs,
            json={"slug": dup_slug, "name_en": "CityTwo", "name_ur": "شہر", "center_lat": 31.4, "center_lng": 73.1},
        )
        assert r_c2.status_code == 409

        # RESOLVED_SELLER_HOLD on anonymized seller -> 200, preserves SUSPENDED, unlocks complaint_open=False
        r_ac = await client.post(
            f"/api/v1/admin/complaints/{anon_comp_id}/resolve",
            headers=op_hdrs,
            json={"verdict": "RESOLVED_SELLER_HOLD", "notes": "Seller already anonymized"},
        )
        assert r_ac.status_code == 200
        assert r_ac.json()["order_complaint_open"] is False
        assert r_ac.json()["seller_verification_status"] == "SUSPENDED"

        # Double-resolve complaint -> 409
        r_ac2 = await client.post(
            f"/api/v1/admin/complaints/{anon_comp_id}/resolve",
            headers=op_hdrs,
            json={"verdict": "RESOLVED_DISMISSED", "notes": "Duplicate"},
        )
        assert r_ac2.status_code == 409

        # REINSTATED on unverified ON_HOLD seller -> restores to PENDING_VERIFICATION (NEVER VERIFIED_ACTIVE)
        r_unver = await client.post(
            "/api/v1/admin/moderation/actions",
            headers=op_hdrs,
            json={
                "target_user_id": str(unver_uid),
                "target_seller_id": str(unver_seller_id),
                "trigger_source": "MANUAL",
                "action_type": "REINSTATED",
                "reason": "Lift temporary hold",
            },
        )
        assert r_unver.status_code == 201
        unver_status = (
            await db_rollback_session.execute(
                text("SELECT verification_status FROM public.seller_profiles WHERE id = :sid"),
                {"sid": unver_seller_id},
            )
        ).scalar_one()
        assert unver_status == "PENDING_VERIFICATION"

        # OP-09 >30d window exclusion: rolling count == 1, review_needed == False; double-verify -> 409
        r_fh1 = await client.post(
            f"/api/v1/admin/failed-handovers/{recent_fh}/verify",
            headers=op_hdrs,
            json={"verdict": "VERIFIED_CUSTOMER_CAUSED"},
        )
        assert r_fh1.status_code == 200
        assert r_fh1.json()["rolling_30d_verified_count"] == 1
        assert r_fh1.json()["failed_handover_review_needed"] is False

        r_fh2 = await client.post(
            f"/api/v1/admin/failed-handovers/{recent_fh}/verify",
            headers=op_hdrs,
            json={"verdict": "DISMISSED"},
        )
        assert r_fh2.status_code == 409


# ---------------------------------------------------------------------------
# 10. Real-DB Concurrency & Post-Commit Verification (-n 4 safe + full cleanup)
# ---------------------------------------------------------------------------


def _read_migration_url() -> str:
    env_val = os.getenv("MIGRATION_DATABASE_URL", "").strip()
    if env_val:
        return env_val
    env_file = REPO_ROOT / ".env"
    for line in env_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        if k.strip() == "MIGRATION_DATABASE_URL":
            return v.strip().strip('"').strip("'")
    raise RuntimeError("MIGRATION_DATABASE_URL not found in environment or .env")


@pytest.mark.asyncio
async def test_real_db_concurrent_prep_cancel_and_post_commit_ban(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Real multi-connection DB test:
    1. Two concurrent `POST /admin/orders/{id}/prep-cancel/resolve` (`APPROVE_CANCEL`):
       exactly one returns 200 and one returns 409; stock is restored strictly once (1-to-1).
    2. Real `get_db` post-commit check on `PERMANENT_BAN`:
       `AuthAdminClient.disable_user` observes committed `is_banned = TRUE` from a second DB connection.
    """
    settings = get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    mig_url = _read_migration_url()

    op_id = uuid.uuid4()
    sa_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    seller_uid = uuid.uuid4()
    op_email = f"conc-op-{op_id.hex[:10]}@example.com"
    sa_email = f"conc-sa-{sa_id.hex[:10]}@example.com"
    cust_email = f"conc-cu-{cust_id.hex[:10]}@example.com"
    seller_email = f"conc-se-{seller_uid.hex[:10]}@example.com"

    seller_id: uuid.UUID | None = None
    listing_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    seller_cat_id: uuid.UUID | None = None

    observed_committed_ban: list[bool] = []

    class PostCommitCheckingAuthClient(FakeAuthAdminClient):
        async def disable_user(self, *, user_id: uuid.UUID) -> None:
            await super().disable_user(user_id=user_id)
            async with session_factory() as verify_sess:
                is_banned = (
                    await verify_sess.execute(
                        text("SELECT is_banned FROM public.user_profiles WHERE id = :uid"),
                        {"uid": user_id},
                    )
                ).scalar_one()
                observed_committed_ban.append(bool(is_banned))

    auth_client = PostCommitCheckingAuthClient()
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    app.state.session_factory = session_factory
    app.dependency_overrides[get_auth_admin_client] = lambda: auth_client
    app.dependency_overrides[get_ops_utc_now] = lambda: FIXED_NOW

    try:
        async with session_factory() as seed_sess:
            async with seed_sess.begin():
                city_id, area_id, cat_id = await _get_seeded_city_area_cat(seed_sess)
                for uid, email, role in (
                    (op_id, op_email, "operational_admin"),
                    (sa_id, sa_email, "super_admin"),
                    (cust_id, cust_email, "customer"),
                    (seller_uid, seller_email, "seller"),
                ):
                    await seed_sess.execute(
                        text(
                            """
                            INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
                            VALUES (:uid, 'Conc User', :email, '+923001112233', 'en')
                            """
                        ),
                        {"uid": uid, "email": email},
                    )
                    await seed_sess.execute(
                        text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, :role)"),
                        {"uid": uid, "role": role},
                    )

                seller_id = (
                    await seed_sess.execute(
                        text(
                            """
                            INSERT INTO public.seller_profiles (
                                user_id, city_id, area_id, shop_name_en, shop_name_ur,
                                owner_full_name, contact_phone, shop_address, lat, lng,
                                verification_status
                            )
                            VALUES (
                                :uid, :city_id, :area_id, :shop, 'دکان',
                                'Owner', '+923009990000', 'Bazaar', 31.418, 73.079,
                                'VERIFIED_ACTIVE'
                            )
                            RETURNING id
                            """
                        ),
                        {"uid": seller_uid, "city_id": city_id, "area_id": area_id, "shop": f"ConcShop-{seller_uid.hex[:6]}"},
                    )
                ).scalar_one()

                seller_cat_id = (
                    await seed_sess.execute(
                        text("INSERT INTO public.seller_categories (seller_id, name_en, name_ur) VALUES (:sid, 'Veg', 'سبزی') RETURNING id"),
                        {"sid": seller_id},
                    )
                ).scalar_one()
                listing_id = (
                    await seed_sess.execute(
                        text(
                            """
                            INSERT INTO public.seller_listings (
                                seller_id, seller_category_id, marketplace_category_id,
                                title_en, title_ur, price_pkr, unit_type, stock_mode, stock_qty
                            )
                            VALUES (:sid, :scid, :mcid, 'Potato', 'آلو', 80.00, 'kg', 'NUMERICAL', 5.000)
                            RETURNING id
                            """
                        ),
                        {"sid": seller_id, "scid": seller_cat_id, "mcid": cat_id},
                    )
                ).scalar_one()

                order_id = await _seed_order(
                    seed_sess,
                    customer_id=cust_id,
                    seller_id=seller_id,
                    city_id=city_id,
                    area_id=area_id,
                    order_status="ADMIN_ESCALATED",
                    payment_status="COD_PENDING",
                    delivery_status="NOT_STARTED",
                    total_pkr=Decimal("240.00"),
                    extra_cols={
                        "prep_cancel_origin_state": "PREPARING",
                        "prep_cancel_used": True,
                        "prep_cancel_requested_at": FIXED_NOW - timedelta(minutes=5),
                        "stock_reserved_at": FIXED_NOW - timedelta(minutes=15),
                    },
                )
                snap_id = (
                    await seed_sess.execute(
                        text(
                            """
                            INSERT INTO public.order_item_snapshots (
                                order_id, seller_id, listing_id, snapshot_name_en, snapshot_name_ur,
                                snapshot_unit_type, snapshot_unit_price_pkr, original_quantity,
                                original_line_total_pkr, active_quantity, active_line_total_pkr
                            )
                            VALUES (:oid, :sid, :lid, 'Potato', 'آلو', 'kg', 80.00, 3.000, 240.00, 3.000, 240.00)
                            RETURNING id
                            """
                        ),
                        {"oid": order_id, "sid": seller_id, "lid": listing_id},
                    )
                ).scalar_one()
                await seed_sess.execute(
                    text(
                        """
                        INSERT INTO public.stock_movements (
                            order_id, seller_id, listing_id, order_item_snapshot_id,
                            movement_type, quantity_delta
                        )
                        VALUES (:oid, :sid, :lid, :snap_id, 'RESERVE', -3.000)
                        """
                    ),
                    {"oid": order_id, "sid": seller_id, "lid": listing_id, "snap_id": snap_id},
                )

        op_hdrs = _auth_headers(local_es256_keys, op_id, op_email)
        sa_hdrs = _auth_headers(local_es256_keys, sa_id, sa_email)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 1. Concurrent prep-cancel resolve -> exactly one 200 and one 409, single stock restore (5 -> 8)
            r1, r2 = await asyncio.gather(
                client.post(
                    f"/api/v1/admin/orders/{order_id}/prep-cancel/resolve",
                    headers=op_hdrs,
                    json={"decision": "APPROVE_CANCEL", "reason": "Race 1"},
                ),
                client.post(
                    f"/api/v1/admin/orders/{order_id}/prep-cancel/resolve",
                    headers=op_hdrs,
                    json={"decision": "APPROVE_CANCEL", "reason": "Race 2"},
                ),
            )
            statuses = sorted([r1.status_code, r2.status_code])
            assert statuses == [200, 409], f"Expected [200, 409], got {statuses}"

            async with session_factory() as check_sess:
                qty = (
                    await check_sess.execute(
                        text("SELECT stock_qty FROM public.seller_listings WHERE id = :lid"),
                        {"lid": listing_id},
                    )
                ).scalar_one()
                restore_cnt = (
                    await check_sess.execute(
                        text("SELECT COUNT(*) FROM public.stock_movements WHERE order_id = :oid AND movement_type = 'RESTORE'"),
                        {"oid": order_id},
                    )
                ).scalar_one()
                assert Decimal(qty) == Decimal("8.000")
                assert restore_cnt == 1

            # 2. Real post-commit PERMANENT_BAN -> disable_user observes committed is_banned=TRUE on second connection
            r_ban = await client.post(
                "/api/v1/admin/moderation/actions",
                headers=sa_hdrs,
                json={
                    "target_user_id": str(cust_id),
                    "trigger_source": "MANUAL",
                    "action_type": "PERMANENT_BAN",
                    "reason": "Post-commit verification",
                },
            )
            assert r_ban.status_code == 201
            assert observed_committed_ban == [True]
    finally:
        await engine.dispose()
        # Deterministic superuser cleanup of all test rows
        user_ids = [op_id, sa_id, cust_id, seller_uid]
        with psycopg.connect(mig_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM public.admin_audit_logs WHERE admin_user_id = ANY(%s)", (user_ids,))
                cur.execute("DELETE FROM public.notification_outbox WHERE target_user_id = ANY(%s)", (user_ids,))
                cur.execute("DELETE FROM public.notifications WHERE user_id = ANY(%s)", (user_ids,))
                cur.execute("DELETE FROM public.user_security_events WHERE user_id = ANY(%s)", (user_ids,))
                cur.execute("DELETE FROM public.moderation_actions WHERE target_user_id = ANY(%s)", (user_ids,))
                if order_id is not None:
                    cur.execute("DELETE FROM public.scheduled_jobs WHERE order_id = %s", (order_id,))
                    cur.execute("DELETE FROM public.order_monitor_states WHERE order_id = %s", (order_id,))
                    cur.execute("DELETE FROM public.order_status_history WHERE order_id = %s", (order_id,))
                    cur.execute("DELETE FROM public.stock_movements WHERE order_id = %s", (order_id,))
                    cur.execute("DELETE FROM public.order_item_snapshots WHERE order_id = %s", (order_id,))
                    cur.execute("DELETE FROM public.orders WHERE id = %s", (order_id,))
                if listing_id is not None:
                    cur.execute("DELETE FROM public.seller_listings WHERE id = %s", (listing_id,))
                if seller_cat_id is not None:
                    cur.execute("DELETE FROM public.seller_categories WHERE id = %s", (seller_cat_id,))
                if seller_id is not None:
                    cur.execute("DELETE FROM public.seller_profiles WHERE id = %s", (seller_id,))
                cur.execute("DELETE FROM public.user_roles WHERE user_id = ANY(%s)", (user_ids,))
                cur.execute("DELETE FROM public.user_profiles WHERE id = ANY(%s)", (user_ids,))
