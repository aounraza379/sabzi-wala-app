"""Integration & real-DB concurrency tests for Milestone M9:
Disputes, Evidence Files, Verified Reviews, and Notifications Feed (`06` §9, §9.1).

All tests are `-n 4`-safe (fresh `uuid.uuid4()` per test, zero real-time sleeps,
and full real-DB cleanup via `DATABASE_MIGRATION_URL`).
"""

from __future__ import annotations

import asyncio
import os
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

from app.api.deps import get_download_url_signer
from app.api.v1.disputes import (
    get_dispute_upload_url_creator,
    get_utc_now as get_disputes_utc_now,
)
from app.api.v1.notifications import get_utc_now as get_notifications_utc_now
from app.api.v1.orders import get_utc_now as get_orders_utc_now
from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.core.rate_limit import limiter
from app.main import create_app
from app.services.storage import (
    DISPUTE_EVIDENCE_BUCKET,
    MAX_DISPUTE_EVIDENCE_BYTES,
    SIGNED_UPLOAD_EXPIRES_SECONDS,
    SignedUploadUrlResult,
)
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

FIXED_NOW = datetime(2026, 12, 16, 10, 0, 0, tzinfo=timezone.utc)


def _read_migration_url() -> str:
    env_val = os.getenv("MIGRATION_DATABASE_URL", "").strip()
    if env_val:
        return env_val
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        if k.strip() == "MIGRATION_DATABASE_URL":
            return v.strip().strip('"').strip("'")
    raise RuntimeError("MIGRATION_DATABASE_URL not found in environment or .env")


def _build_app(
    session: AsyncSession,
    keys: LocalES256Keys,
    *,
    fixed_now: datetime = FIXED_NOW,
    download_signer_result: str | None = "https://storage.test/signed-download",
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    async def _fake_upload_creator(
        storage_path: str,
        _settings: Settings,
    ) -> SignedUploadUrlResult:
        return SignedUploadUrlResult(
            bucket=DISPUTE_EVIDENCE_BUCKET,
            storage_path=storage_path,
            upload_url=f"https://storage.test/upload/{DISPUTE_EVIDENCE_BUCKET}/{storage_path}",
            token="mock-upload-token",
            expires_in_seconds=SIGNED_UPLOAD_EXPIRES_SECONDS,
        )

    async def _fake_download_signer(bucket: str, storage_path: str) -> str | None:
        if download_signer_result is None:
            return None
        return f"{download_signer_result}/{bucket}/{storage_path}"

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_disputes_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_notifications_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_orders_utc_now] = lambda: fixed_now
    app.dependency_overrides[get_dispute_upload_url_creator] = lambda: _fake_upload_creator
    app.dependency_overrides[get_download_url_signer] = lambda: _fake_download_signer
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Test User",
) -> uuid.UUID:
    uid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (
                id, full_name, email, contact_phone, preferred_language
            )
            VALUES (:uid, :full_name, :email, '+923001234567', 'en')
            """
        ),
        {"uid": uid, "full_name": full_name, "email": f"{uid}@test.local"},
    )
    for role in roles:
        await session.execute(
            text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, :role)"),
            {"uid": uid, "role": role},
        )
    return uid


async def _get_fsd_city_and_area(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
    row = (
        await session.execute(
            text(
                """
                SELECT c.id AS city_id, a.id AS area_id
                FROM public.cities c
                JOIN public.faisalabad_areas a ON a.city_id = c.id
                WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
                ORDER BY a.name_en ASC
                LIMIT 1
                """
            )
        )
    ).mappings().first()
    assert row is not None
    return row["city_id"], row["area_id"]


async def _seed_seller(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
) -> tuple[uuid.UUID, uuid.UUID]:
    seller_uid = await _seed_user(session, roles=("customer", "seller"), full_name="Seller User")
    seller_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_profiles (
                    user_id, city_id, area_id,
                    shop_name_en, shop_name_ur, owner_full_name,
                    contact_phone, shop_address,
                    lat, lng, verification_status,
                    pickup_enabled, delivery_enabled, is_manually_open
                )
                VALUES (
                    :uid, :city_id, :area_id,
                    'Fresh Sabzi Shop', 'تازہ سبزی شاپ', 'Seller User',
                    '+923009998877', 'Main Bazar Faisalabad',
                    31.4102, 73.1086, 'VERIFIED_ACTIVE',
                    TRUE, TRUE, TRUE
                )
                RETURNING id
                """
            ),
            {"uid": seller_uid, "city_id": city_id, "area_id": area_id},
        )
    ).scalar_one()
    return seller_uid, seller_id


async def _seed_order(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    seller_id: uuid.UUID,
    city_id: uuid.UUID,
    order_status: str = "COMPLETED",
    payment_status: str = "COD_COLLECTED",
    delivery_status: str = "HANDED_OVER",
    total_cod_due_pkr: Decimal = Decimal("450.00"),
    collected_cash_pkr: Decimal | None = Decimal("450.00"),
    issue_window_ends_at: datetime | None = FIXED_NOW + timedelta(hours=1),
    complaint_open: bool = False,
) -> uuid.UUID:
    order_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.orders (
                    order_number, customer_id, seller_id, city_id, idempotency_key,
                    order_status, payment_status, delivery_status,
                    fulfilment_type, schedule_type,
                    items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr,
                    total_cod_due_pkr, collected_cash_pkr,
                    handed_over_at, issue_window_ends_at, completed_at,
                    complaint_open
                )
                VALUES (
                    :order_number, :customer_id, :seller_id, :city_id, :idem_key,
                    :order_status, :payment_status, :delivery_status,
                    'PICKUP', 'IMMEDIATE',
                    :total_cod_due_pkr, 0.00, 0.00,
                    :total_cod_due_pkr, :collected_cash_pkr,
                    :handed_over_at, :issue_window_ends_at, :completed_at,
                    :complaint_open
                )
                RETURNING id
                """
            ),
            {
                "order_number": f"SW-{uuid.uuid4().hex[:10].upper()}",
                "customer_id": customer_id,
                "seller_id": seller_id,
                "city_id": city_id,
                "idem_key": f"m9-{uuid.uuid4()}",
                "order_status": order_status,
                "payment_status": payment_status,
                "delivery_status": delivery_status,
                "total_cod_due_pkr": total_cod_due_pkr,
                "collected_cash_pkr": collected_cash_pkr,
                "handed_over_at": FIXED_NOW - timedelta(hours=1)
                if order_status in ("DELIVERED_PENDING_CONFIRM", "COMPLETED")
                else None,
                "issue_window_ends_at": issue_window_ends_at,
                "completed_at": FIXED_NOW - timedelta(minutes=30)
                if order_status == "COMPLETED"
                else None,
                "complaint_open": complaint_open,
            },
        )
    ).scalar_one()
    return order_id


# ---------------------------------------------------------------------------
# 1. POST /api/v1/disputes/evidence/upload-url
# ---------------------------------------------------------------------------


async def test_dispute_evidence_upload_url_validation_roles_and_rate_limit(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    seller_uid = await _seed_user(db_rollback_session, roles=("seller",))
    admin_uid = await _seed_user(db_rollback_session, roles=("operational_admin",))

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))
    admin_tok = local_es256_keys.mint_token(sub=str(admin_uid))
    order_id = uuid.uuid4()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        limiter.reset()
        # Happy path: customer with PDF & order_id
        r1 = await client.post(
            "/api/v1/disputes/evidence/upload-url",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={
                "mime_type": "application/pdf",
                "file_size_bytes": MAX_DISPUTE_EVIDENCE_BYTES,
                "order_id": str(order_id),
            },
        )
        assert r1.status_code == 200, r1.text
        b1 = r1.json()
        assert b1["bucket"] == DISPUTE_EVIDENCE_BUCKET
        assert b1["storage_path"].startswith(f"orders/{order_id}/{customer_id}/")
        assert b1["storage_path"].endswith(".pdf")
        assert b1["expires_in_seconds"] == SIGNED_UPLOAD_EXPIRES_SECONDS

        # Happy path: seller with image/webp without order_id
        r2 = await client.post(
            "/api/v1/disputes/evidence/upload-url",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"mime_type": "image/webp", "file_size_bytes": 1024},
        )
        assert r2.status_code == 200, r2.text
        assert r2.json()["storage_path"].startswith(f"disputes/{seller_uid}/")
        assert r2.json()["storage_path"].endswith(".webp")

        # 413 FILE_TOO_LARGE (> 5 MB)
        r_big = await client.post(
            "/api/v1/disputes/evidence/upload-url",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"mime_type": "image/jpeg", "file_size_bytes": MAX_DISPUTE_EVIDENCE_BYTES + 1},
        )
        assert r_big.status_code == 413
        assert r_big.json()["error"]["code"] == "FILE_TOO_LARGE"

        # 413 UNSUPPORTED_MEDIA_TYPE
        r_mime = await client.post(
            "/api/v1/disputes/evidence/upload-url",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"mime_type": "text/plain", "file_size_bytes": 100},
        )
        assert r_mime.status_code == 413
        assert r_mime.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

        # 422 VALIDATION_ERROR (file_size_bytes <= 0)
        r_zero = await client.post(
            "/api/v1/disputes/evidence/upload-url",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"mime_type": "image/png", "file_size_bytes": 0},
        )
        assert r_zero.status_code == 422
        assert r_zero.json()["error"]["code"] == "VALIDATION_ERROR"

        # 403 FORBIDDEN_ROLE (admin-only cannot use customer|seller upload endpoint)
        r_adm = await client.post(
            "/api/v1/disputes/evidence/upload-url",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"mime_type": "image/png", "file_size_bytes": 500},
        )
        assert r_adm.status_code == 403
        assert r_adm.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # 429 RATE_LIMIT_EXCEEDED (RATE_LIMIT_SIGNED_UPLOAD = 20/minute)
        limiter.reset()
        for _ in range(20):
            r_ok = await client.post(
                "/api/v1/disputes/evidence/upload-url",
                headers={"Authorization": f"Bearer {cust_tok}"},
                json={"mime_type": "image/jpeg", "file_size_bytes": 500},
            )
            assert r_ok.status_code == 200
        r_429 = await client.post(
            "/api/v1/disputes/evidence/upload-url",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"mime_type": "image/jpeg", "file_size_bytes": 500},
        )
        assert r_429.status_code == 429
        assert r_429.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in r_429.headers


# ---------------------------------------------------------------------------
# 2. Complaints, Seller Response, Evidence Signed URL & Delete
# ---------------------------------------------------------------------------


async def test_complaints_seller_response_and_evidence_lifecycle(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    other_customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    seller_uid, seller_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    other_seller_uid, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    admin_uid = await _seed_user(db_rollback_session, roles=("operational_admin",))

    order_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="DELIVERED_PENDING_CONFIRM",
        issue_window_ends_at=FIXED_NOW + timedelta(hours=1),
    )
    expired_order_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="COMPLETED",
        issue_window_ends_at=FIXED_NOW - timedelta(minutes=1),
    )
    placed_order_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="PLACED",
        payment_status="COD_PENDING",
        delivery_status="NOT_STARTED",
        collected_cash_pkr=None,
        issue_window_ends_at=None,
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    other_cust_tok = local_es256_keys.mint_token(sub=str(other_customer_id))
    seller_tok = local_es256_keys.mint_token(sub=str(seller_uid))
    other_seller_tok = local_es256_keys.mint_token(sub=str(other_seller_uid))
    admin_tok = local_es256_keys.mint_token(sub=str(admin_uid))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        limiter.reset()
        # 403 ownership denial on complaint create
        r_forbid = await client.post(
            f"/api/v1/orders/{order_id}/complaints",
            headers={"Authorization": f"Bearer {other_cust_tok}"},
            json={"complaint_type": "SPOILED_ITEM", "description": "Not my order"},
        )
        assert r_forbid.status_code == 403
        assert r_forbid.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # 409 ISSUE_WINDOW_CLOSED (expired & before handover)
        r_exp = await client.post(
            f"/api/v1/orders/{expired_order_id}/complaints",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"complaint_type": "SPOILED_ITEM", "description": "Too late"},
        )
        assert r_exp.status_code == 409
        assert r_exp.json()["error"]["code"] == "ISSUE_WINDOW_CLOSED"

        r_pre = await client.post(
            f"/api/v1/orders/{placed_order_id}/complaints",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"complaint_type": "SPOILED_ITEM", "description": "Not handed over yet"},
        )
        assert r_pre.status_code == 409
        assert r_pre.json()["error"]["code"] == "ISSUE_WINDOW_CLOSED"

        # 422 cross-user storage path theft rejected
        r_theft = await client.post(
            f"/api/v1/orders/{order_id}/complaints",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={
                "complaint_type": "SPOILED_ITEM",
                "description": "Tomatoes spoiled",
                "evidence_files": [
                    {
                        "storage_path": f"disputes/{other_customer_id}/stolen.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 1000,
                    }
                ],
            },
        )
        assert r_theft.status_code == 422
        assert r_theft.json()["error"]["code"] == "VALIDATION_ERROR"

        # Happy path: create complaint with evidence
        cust_ev_path = f"orders/{order_id}/{customer_id}/{uuid.uuid4()}.jpg"
        r_create = await client.post(
            f"/api/v1/orders/{order_id}/complaints",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={
                "complaint_type": "SPOILED_ITEM",
                "description": "Half kg tomatoes were spoiled.",
                "evidence_files": [
                    {
                        "storage_path": cust_ev_path,
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 24000,
                    }
                ],
            },
        )
        assert r_create.status_code == 201, r_create.text
        c_body = r_create.json()
        complaint_id = c_body["id"]
        assert c_body["status"] == "OPEN"
        assert len(c_body["evidence_files"]) == 1
        cust_ev_id = c_body["evidence_files"][0]["id"]

        # Verify orders.complaint_open = TRUE and notifications + outbox for seller & admin
        complaint_open = (
            await db_rollback_session.execute(
                text("SELECT complaint_open FROM public.orders WHERE id = :oid"),
                {"oid": order_id},
            )
        ).scalar_one()
        assert complaint_open is True

        notif_roles = set(
            (
                await db_rollback_session.execute(
                    text(
                        """
                        SELECT target_role FROM public.notifications
                        WHERE order_id = :oid AND user_id = ANY(:uids)
                        """
                    ),
                    {"oid": order_id, "uids": [seller_uid, admin_uid]},
                )
            ).scalars().all()
        )
        assert "seller" in notif_roles
        assert "operational_admin" in notif_roles

        # Seller response: 403 FORBIDDEN_ROLE for customer-only caller
        r_s_role = await client.post(
            f"/api/v1/complaints/{complaint_id}/seller-response",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"seller_response": "Customer cannot post seller response"},
        )
        assert r_s_role.status_code == 403
        assert r_s_role.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Seller response: 403 for wrong seller
        r_s_forbid = await client.post(
            f"/api/v1/complaints/{complaint_id}/seller-response",
            headers={"Authorization": f"Bearer {other_seller_tok}"},
            json={"seller_response": "Not my shop"},
        )
        assert r_s_forbid.status_code == 403
        assert r_s_forbid.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Seller response: happy path with seller evidence
        seller_ev_path = f"disputes/{seller_uid}/{uuid.uuid4()}.png"
        r_s_ok = await client.post(
            f"/api/v1/complaints/{complaint_id}/seller-response",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={
                "seller_response": "Packed fresh in the morning, photo attached.",
                "evidence_files": [
                    {
                        "storage_path": seller_ev_path,
                        "mime_type": "image/png",
                        "file_size_bytes": 15000,
                    }
                ],
            },
        )
        assert r_s_ok.status_code == 200, r_s_ok.text
        s_body = r_s_ok.json()
        assert s_body["seller_response"] == "Packed fresh in the morning, photo attached."
        assert len(s_body["evidence_files"]) == 2
        seller_ev_id = [e["id"] for e in s_body["evidence_files"] if e["uploaded_by"] == str(seller_uid)][0]

        # Signed download URL: customer, seller, admin allowed; other customer/seller -> 403
        for tok in (cust_tok, seller_tok, admin_tok):
            r_url = await client.get(
                f"/api/v1/disputes/evidence/{cust_ev_id}/signed-url",
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert r_url.status_code == 200, r_url.text
            assert r_url.json()["signed_url"].endswith(cust_ev_path)

        for tok in (other_cust_tok, other_seller_tok):
            r_url_403 = await client.get(
                f"/api/v1/disputes/evidence/{cust_ev_id}/signed-url",
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert r_url_403.status_code == 403
            assert r_url_403.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Delete evidence: non-uploader (seller or admin) -> 403
        for tok in (seller_tok, admin_tok):
            r_del_403 = await client.delete(
                f"/api/v1/disputes/evidence/{cust_ev_id}",
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert r_del_403.status_code == 403
            assert r_del_403.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Delete evidence: uploader while OPEN -> 200
        r_del_ok = await client.delete(
            f"/api/v1/disputes/evidence/{cust_ev_id}",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_del_ok.status_code == 200, r_del_ok.text
        assert r_del_ok.json()["deleted"] is True

        # Transition complaint to UNDER_ADMIN_REVIEW -> delete blocked (409), seller-response still allowed (200)
        await db_rollback_session.execute(
            text("UPDATE public.order_complaints SET status = 'UNDER_ADMIN_REVIEW' WHERE id = :cid"),
            {"cid": complaint_id},
        )
        r_del_locked = await client.delete(
            f"/api/v1/disputes/evidence/{seller_ev_id}",
            headers={"Authorization": f"Bearer {seller_tok}"},
        )
        assert r_del_locked.status_code == 409
        assert r_del_locked.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Transition complaint to RESOLVED_DISMISSED -> seller-response blocked (409)
        await db_rollback_session.execute(
            text("UPDATE public.order_complaints SET status = 'RESOLVED_DISMISSED' WHERE id = :cid"),
            {"cid": complaint_id},
        )
        r_s_closed = await client.post(
            f"/api/v1/complaints/{complaint_id}/seller-response",
            headers={"Authorization": f"Bearer {seller_tok}"},
            json={"seller_response": "Too late"},
        )
        assert r_s_closed.status_code == 409
        assert r_s_closed.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


async def test_evidence_signed_url_returns_500_when_signer_fails(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    _, seller_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    order_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
    )
    app = _build_app(db_rollback_session, local_es256_keys, download_signer_result=None)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        limiter.reset()
        r_c = await client.post(
            f"/api/v1/orders/{order_id}/complaints",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={
                "complaint_type": "OTHER",
                "description": "Issue with package",
                "evidence_files": [
                    {
                        "storage_path": f"disputes/{customer_id}/pic.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 1000,
                    }
                ],
            },
        )
        assert r_c.status_code == 201
        ev_id = r_c.json()["evidence_files"][0]["id"]

        r_500 = await client.get(
            f"/api/v1/disputes/evidence/{ev_id}/signed-url",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_500.status_code == 500
        assert r_500.json()["error"]["code"] == "INTERNAL_ERROR"


# ---------------------------------------------------------------------------
# 3 & 4. COD Discrepancy & Customer Note on Seller-Filed COD Discrepancy
# ---------------------------------------------------------------------------


async def test_cod_discrepancy_create_duplicate_and_customer_note(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    other_customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    seller_uid, seller_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)
    admin_uid = await _seed_user(db_rollback_session, roles=("super_admin",))

    # Order 1: customer files COD discrepancy
    order1_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="COMPLETED",
        payment_status="COD_COLLECTED",
        total_cod_due_pkr=Decimal("500.00"),
        collected_cash_pkr=Decimal("500.00"),
    )

    # Order 2: seller already filed COD discrepancy at handover
    order2_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="DELIVERED_PENDING_CONFIRM",
        payment_status="DISCREPANCY_REPORTED",
        total_cod_due_pkr=Decimal("600.00"),
        collected_cash_pkr=Decimal("550.00"),
    )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.cod_discrepancies (
                order_id, reported_by, reported_by_role,
                expected_cash_pkr, claimed_cash_pkr, description, status
            )
            VALUES (
                :oid, :seller_uid, 'seller',
                600.00, 550.00, 'Customer paid 50 PKR short', 'DISCREPANCY_REPORTED'
            )
            """
        ),
        {"oid": order2_id, "seller_uid": seller_uid},
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    other_cust_tok = local_es256_keys.mint_token(sub=str(other_customer_id))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        limiter.reset()
        # 422 VALIDATION_ERROR for invalid claimed_cash_pkr inputs (NaN, Infinity, negative, >2dp, overflow)
        for bad_cash in ("NaN", "Infinity", "-1.00", "0.001", "100.123", "100000000.00", "1e30"):
            limiter.reset()
            r_bad_cash = await client.post(
                f"/api/v1/orders/{order1_id}/cod-discrepancy",
                headers={"Authorization": f"Bearer {cust_tok}"},
                json={"claimed_cash_pkr": bad_cash, "description": "Bad cash test"},
            )
            assert r_bad_cash.status_code == 422, f"Expected 422 for {bad_cash}, got {r_bad_cash.status_code}: {r_bad_cash.text}"
            assert r_bad_cash.json()["error"]["code"] == "VALIDATION_ERROR"

        # 403 ownership denial on COD discrepancy
        limiter.reset()
        r_403 = await client.post(
            f"/api/v1/orders/{order1_id}/cod-discrepancy",
            headers={"Authorization": f"Bearer {other_cust_tok}"},
            json={"claimed_cash_pkr": "400.00", "description": "Wrong amount"},
        )
        assert r_403.status_code == 403
        assert r_403.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Happy path: create customer COD discrepancy
        r_cod = await client.post(
            f"/api/v1/orders/{order1_id}/cod-discrepancy",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={
                "claimed_cash_pkr": "550.00",
                "description": "Rider charged 50 PKR extra.",
                "evidence_files": [
                    {
                        "storage_path": f"disputes/{customer_id}/receipt.pdf",
                        "mime_type": "application/pdf",
                        "file_size_bytes": 12000,
                    }
                ],
            },
        )
        assert r_cod.status_code == 201, r_cod.text
        cod_body = r_cod.json()
        assert cod_body["reported_by_role"] == "customer"
        assert Decimal(cod_body["expected_cash_pkr"]) == Decimal("500.00")
        assert Decimal(cod_body["claimed_cash_pkr"]) == Decimal("550.00")
        assert len(cod_body["evidence_files"]) == 1

        # Verify orders.payment_status updated and status_history appended
        pay_status = (
            await db_rollback_session.execute(
                text("SELECT payment_status FROM public.orders WHERE id = :oid"),
                {"oid": order1_id},
            )
        ).scalar_one()
        assert pay_status == "DISCREPANCY_REPORTED"

        hist_cnt = int(
            (
                await db_rollback_session.execute(
                    text(
                        """
                        SELECT COUNT(*) FROM public.order_status_history
                        WHERE order_id = :oid AND to_payment_status = 'DISCREPANCY_REPORTED'
                        """
                    ),
                    {"oid": order1_id},
                )
            ).scalar_one()
        )
        assert hist_cnt == 1

        # Duplicate COD discrepancy -> 409 COD_DISCREPANCY_ALREADY_EXISTS
        r_dup = await client.post(
            f"/api/v1/orders/{order1_id}/cod-discrepancy",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"claimed_cash_pkr": "550.00", "description": "Duplicate"},
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] == "COD_DISCREPANCY_ALREADY_EXISTS"

        # Customer note on customer-filed discrepancy -> 409 INVALID_STATE_TRANSITION
        r_note_wrong_role = await client.post(
            f"/api/v1/orders/{order1_id}/cod-discrepancy/customer-note",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"note": "Adding note to my own discrepancy"},
        )
        assert r_note_wrong_role.status_code == 409
        assert r_note_wrong_role.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Customer note on seller-filed discrepancy: 403 for other customer
        r_note_403 = await client.post(
            f"/api/v1/orders/{order2_id}/cod-discrepancy/customer-note",
            headers={"Authorization": f"Bearer {other_cust_tok}"},
            json={"note": "Not my order"},
        )
        assert r_note_403.status_code == 403
        assert r_note_403.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Customer note on seller-filed discrepancy: happy path with 2 evidence files
        r_note_ok = await client.post(
            f"/api/v1/orders/{order2_id}/cod-discrepancy/customer-note",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={
                "note": "I gave full 600 PKR in cash.",
                "evidence_files": [
                    {
                        "storage_path": f"orders/{order2_id}/{customer_id}/proof1.png",
                        "mime_type": "image/png",
                        "file_size_bytes": 8000,
                    },
                    {
                        "storage_path": f"orders/{order2_id}/{customer_id}/proof2.png",
                        "mime_type": "image/png",
                        "file_size_bytes": 9000,
                    },
                ],
            },
        )
        assert r_note_ok.status_code == 200, r_note_ok.text
        note_body = r_note_ok.json()
        assert "[Customer Note]: I gave full 600 PKR in cash." in note_body["description"]
        assert len(note_body["evidence_files"]) == 2
        cod_ev1_id = note_body["evidence_files"][0]["id"]
        cod_ev2_id = note_body["evidence_files"][1]["id"]

        # DELETE COD discrepancy evidence succeeds while DISCREPANCY_REPORTED
        r_cod_del_ok = await client.delete(
            f"/api/v1/disputes/evidence/{cod_ev1_id}",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_cod_del_ok.status_code == 200, r_cod_del_ok.text
        assert r_cod_del_ok.json()["deleted"] is True

        # Transition COD discrepancy to UNDER_ADMIN_INVESTIGATION -> DELETE blocked (409 INVALID_STATE_TRANSITION)
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.cod_discrepancies
                SET status = 'UNDER_ADMIN_INVESTIGATION'
                WHERE order_id = :oid
                """
            ),
            {"oid": order2_id},
        )
        r_cod_del_409 = await client.delete(
            f"/api/v1/disputes/evidence/{cod_ev2_id}",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_cod_del_409.status_code == 409
        assert r_cod_del_409.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Expire issue_window_ends_at on order2 -> customer-note returns 409 ISSUE_WINDOW_CLOSED
        await db_rollback_session.execute(
            text("UPDATE public.orders SET issue_window_ends_at = :expired WHERE id = :oid"),
            {"expired": FIXED_NOW - timedelta(minutes=1), "oid": order2_id},
        )
        r_note_exp = await client.post(
            f"/api/v1/orders/{order2_id}/cod-discrepancy/customer-note",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"note": "Late note after issue window closed"},
        )
        assert r_note_exp.status_code == 409
        assert r_note_exp.json()["error"]["code"] == "ISSUE_WINDOW_CLOSED"

        # Verify super_admin & seller were notified
        notif_cnt = int(
            (
                await db_rollback_session.execute(
                    text(
                        """
                        SELECT COUNT(*) FROM public.notifications
                        WHERE order_id = :oid AND user_id = ANY(:uids)
                        """
                    ),
                    {"oid": order2_id, "uids": [seller_uid, admin_uid]},
                )
            ).scalar_one()
        )
        assert notif_cnt >= 2


# ---------------------------------------------------------------------------
# 5. Verified Reviews & `can_review` in GET /api/v1/orders/{order_id}
# ---------------------------------------------------------------------------


async def test_verified_review_gates_and_can_review_flag(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_and_area(db_rollback_session)
    customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    other_customer_id = await _seed_user(db_rollback_session, roles=("customer",))
    _, seller_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=area_id)

    completed_order_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="COMPLETED",
        complaint_open=False,
    )
    complaint_order_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="COMPLETED",
        complaint_open=True,
    )
    pending_order_id = await _seed_order(
        db_rollback_session,
        customer_id=customer_id,
        seller_id=seller_id,
        city_id=city_id,
        order_status="DELIVERED_PENDING_CONFIRM",
        complaint_open=False,
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    cust_tok = local_es256_keys.mint_token(sub=str(customer_id))
    other_cust_tok = local_es256_keys.mint_token(sub=str(other_customer_id))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        limiter.reset()
        # 422 VALIDATION_ERROR on ReviewCreateRequest: rating=0, rating=6, and path-traversal image_paths
        for bad_rev in (
            {"rating": 0, "comment_text": "Too low"},
            {"rating": 6, "comment_text": "Too high"},
            {"rating": 5, "image_paths": ["../secrets/passwd"]},
        ):
            r_bad_rev = await client.post(
                f"/api/v1/orders/{completed_order_id}/review",
                headers={"Authorization": f"Bearer {cust_tok}"},
                json=bad_rev,
            )
            assert r_bad_rev.status_code == 422, f"Expected 422 for {bad_rev}, got {r_bad_rev.status_code}"
            assert r_bad_rev.json()["error"]["code"] == "VALIDATION_ERROR"

        # 403 ownership denial
        r_403 = await client.post(
            f"/api/v1/orders/{completed_order_id}/review",
            headers={"Authorization": f"Bearer {other_cust_tok}"},
            json={"rating": 5, "comment_text": "Great"},
        )
        assert r_403.status_code == 403
        assert r_403.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # 409 INVALID_STATE_TRANSITION (not COMPLETED)
        r_pending = await client.post(
            f"/api/v1/orders/{pending_order_id}/review",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"rating": 4},
        )
        assert r_pending.status_code == 409
        assert r_pending.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # 409 REVIEW_BLOCKED_COMPLAINT_OPEN
        r_blocked = await client.post(
            f"/api/v1/orders/{complaint_order_id}/review",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"rating": 2},
        )
        assert r_blocked.status_code == 409
        assert r_blocked.json()["error"]["code"] == "REVIEW_BLOCKED_COMPLAINT_OPEN"

        # Before review: can_review is True
        r_detail_before = await client.get(
            f"/api/v1/orders/{completed_order_id}",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_detail_before.status_code == 200
        assert r_detail_before.json()["can_review"] is True

        # Happy path: submit review -> 201 Created
        r_rev = await client.post(
            f"/api/v1/orders/{completed_order_id}/review",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"rating": 5, "comment_text": "Fresh vegetables and fast pickup!"},
        )
        assert r_rev.status_code == 201, r_rev.text
        rev_body = r_rev.json()
        assert rev_body["rating"] == 5
        assert rev_body["moderation_status"] == "PUBLISHED"

        # Verify seller rating_count and rating_sum incremented
        sp_row = (
            await db_rollback_session.execute(
                text("SELECT rating_count, rating_sum FROM public.seller_profiles WHERE id = :sid"),
                {"sid": seller_id},
            )
        ).mappings().one()
        assert int(sp_row["rating_count"]) == 1
        assert int(sp_row["rating_sum"]) == 5

        # After review: can_review is False
        r_detail_after = await client.get(
            f"/api/v1/orders/{completed_order_id}",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert r_detail_after.status_code == 200
        assert r_detail_after.json()["can_review"] is False

        # Duplicate review -> 409 REVIEW_ALREADY_SUBMITTED
        r_dup = await client.post(
            f"/api/v1/orders/{completed_order_id}/review",
            headers={"Authorization": f"Bearer {cust_tok}"},
            json={"rating": 4},
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] == "REVIEW_ALREADY_SUBMITTED"


# ---------------------------------------------------------------------------
# 6. Notifications Feed, Single Read & Read-All
# ---------------------------------------------------------------------------


async def test_notifications_feed_single_read_and_read_all(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    user_a = await _seed_user(db_rollback_session, roles=("customer", "seller"))
    user_b = await _seed_user(db_rollback_session, roles=("customer",))

    # Seed 2 customer + 1 seller notifications for user_a, and 1 customer notification for user_b
    n_ids_a_cust: list[uuid.UUID] = []
    for idx in range(2):
        nid = (
            await db_rollback_session.execute(
                text(
                    """
                    INSERT INTO public.notifications (
                        user_id, target_role, idempotency_key,
                        title_en, title_ur, body_en, body_ur, deep_link_route, created_at
                    )
                    VALUES (
                        :uid, 'customer', :idem,
                        :ten, 'عنوان', :ben, 'تفصیل', '/orders', :ts
                    )
                    RETURNING id
                    """
                ),
                {
                    "uid": user_a,
                    "idem": f"test-m9-notif-a-c-{uuid.uuid4()}",
                    "ten": f"Customer Notif {idx}",
                    "ben": f"Body {idx}",
                    "ts": FIXED_NOW + timedelta(seconds=idx),
                },
            )
        ).scalar_one()
        n_ids_a_cust.append(nid)

    n_id_a_seller = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.notifications (
                    user_id, target_role, idempotency_key,
                    title_en, title_ur, body_en, body_ur, deep_link_route, created_at
                )
                VALUES (
                    :uid, 'seller', :idem,
                    'Seller Notif', 'دکاندار اطلاع', 'Seller body', 'تفصیل', '/seller/orders', :ts
                )
                RETURNING id
                """
            ),
            {
                "uid": user_a,
                "idem": f"test-m9-notif-a-s-{uuid.uuid4()}",
                "ts": FIXED_NOW + timedelta(seconds=10),
            },
        )
    ).scalar_one()

    n_id_b = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.notifications (
                    user_id, target_role, idempotency_key,
                    title_en, title_ur, body_en, body_ur, deep_link_route, created_at
                )
                VALUES (
                    :uid, 'customer', :idem,
                    'User B Notif', 'اطلاع', 'Body B', 'تفصیل', '/orders', :ts
                )
                RETURNING id
                """
            ),
            {
                "uid": user_b,
                "idem": f"test-m9-notif-b-{uuid.uuid4()}",
                "ts": FIXED_NOW,
            },
        )
    ).scalar_one()

    app = _build_app(db_rollback_session, local_es256_keys)
    tok_a = local_es256_keys.mint_token(sub=str(user_a))
    tok_b = local_es256_keys.mint_token(sub=str(user_b))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        limiter.reset()
        # Limit > 30 rejected with 422
        r_bad_lim = await client.get(
            "/api/v1/notifications?limit=31",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_bad_lim.status_code == 422

        # All notifications for user_a (total=3, unread=3)
        r_all = await client.get(
            "/api/v1/notifications?limit=2&offset=0",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_all.status_code == 200, r_all.text
        b_all = r_all.json()
        assert b_all["total"] == 3
        assert b_all["unread_count"] == 3
        assert b_all["has_more"] is True
        assert len(b_all["items"]) == 2

        # Filtered by target_role=customer (total=2, unread=2)
        r_cust = await client.get(
            "/api/v1/notifications?target_role=customer",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_cust.status_code == 200
        assert r_cust.json()["total"] == 2
        assert r_cust.json()["unread_count"] == 2

        # 403 ownership denial when user_b tries to mark user_a's notification read
        r_403 = await client.patch(
            f"/api/v1/notifications/{n_ids_a_cust[0]}/read",
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        assert r_403.status_code == 403
        assert r_403.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # 404 for nonexistent notification
        r_404 = await client.patch(
            f"/api/v1/notifications/{uuid.uuid4()}/read",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_404.status_code == 404
        assert r_404.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

        # Mark single notification read (and verify idempotency)
        r_read1 = await client.patch(
            f"/api/v1/notifications/{n_ids_a_cust[0]}/read",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_read1.status_code == 200, r_read1.text
        assert r_read1.json()["is_read"] is True
        assert r_read1.json()["read_at"] is not None

        r_read1_again = await client.patch(
            f"/api/v1/notifications/{n_ids_a_cust[0]}/read",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_read1_again.status_code == 200
        assert r_read1_again.json()["read_at"] == r_read1.json()["read_at"]

        # Read-all scoped to target_role=customer -> marks remaining 1 customer notification, leaves seller unread
        r_read_all_c = await client.post(
            "/api/v1/notifications/read-all?target_role=customer",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_read_all_c.status_code == 200, r_read_all_c.text
        assert r_read_all_c.json()["marked_count"] == 1
        assert r_read_all_c.json()["target_role"] == "customer"

        # Seller notification still unread (unread_count=1 total, 1 for seller)
        r_after = await client.get(
            "/api/v1/notifications",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_after.json()["unread_count"] == 1

        # User B's notification untouched
        r_b = await client.get(
            "/api/v1/notifications",
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        assert r_b.json()["total"] == 1
        assert r_b.json()["unread_count"] == 1
        assert r_b.json()["items"][0]["id"] == str(n_id_b)

        # Read-all without target_role marks remaining seller notification
        r_read_all = await client.post(
            "/api/v1/notifications/read-all",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_read_all.status_code == 200
        assert r_read_all.json()["marked_count"] == 1
        assert n_id_a_seller is not None


# ---------------------------------------------------------------------------
# 7. Real-DB Concurrency Tests for Verified Reviews (`06` §9.1)
# ---------------------------------------------------------------------------


def _seed_real_db_review_fixture() -> dict[str, uuid.UUID]:
    """Commit fresh users, seller, and two COMPLETED orders via migration role for real concurrency tests."""
    mig_url = _read_migration_url()
    cust1_id = uuid.uuid4()
    cust2_id = uuid.uuid4()
    seller_uid = uuid.uuid4()

    with psycopg.connect(mig_url, autocommit=True) as conn:
        row = conn.execute(
            """
            SELECT c.id, a.id
            FROM public.cities c
            JOIN public.faisalabad_areas a ON a.city_id = c.id
            WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
            ORDER BY a.name_en ASC
            LIMIT 1
            """
        ).fetchone()
        assert row is not None
        city_id, area_id = row[0], row[1]

        for uid, roles in (
            (cust1_id, ("customer",)),
            (cust2_id, ("customer",)),
            (seller_uid, ("customer", "seller")),
        ):
            conn.execute(
                """
                INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
                VALUES (%s, 'Real DB User', %s, '+923001234567', 'en')
                """,
                (uid, f"{uid}@test.local"),
            )
            for role in roles:
                conn.execute(
                    "INSERT INTO public.user_roles (user_id, role) VALUES (%s, %s)",
                    (uid, role),
                )

        seller_row = conn.execute(
            """
            INSERT INTO public.seller_profiles (
                user_id, city_id, area_id,
                shop_name_en, shop_name_ur, owner_full_name,
                contact_phone, shop_address,
                lat, lng, verification_status,
                pickup_enabled, delivery_enabled, is_manually_open
            )
            VALUES (
                %s, %s, %s,
                'Concurrent Review Shop', 'شاپ', 'Owner',
                '+923009998877', 'Main Bazar',
                31.4102, 73.1086, 'VERIFIED_ACTIVE',
                TRUE, TRUE, TRUE
            )
            RETURNING id
            """,
            (seller_uid, city_id, area_id),
        ).fetchone()
        assert seller_row is not None
        seller_id = seller_row[0]

        order_ids: list[uuid.UUID] = []
        for cid in (cust1_id, cust2_id):
            o_row = conn.execute(
                """
                INSERT INTO public.orders (
                    order_number, customer_id, seller_id, city_id, idempotency_key,
                    order_status, payment_status, delivery_status,
                    fulfilment_type, schedule_type,
                    items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr,
                    total_cod_due_pkr, collected_cash_pkr,
                    handed_over_at, issue_window_ends_at, completed_at,
                    complaint_open
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    'COMPLETED', 'COD_COLLECTED', 'HANDED_OVER',
                    'PICKUP', 'IMMEDIATE',
                    300.00, 0.00, 0.00,
                    300.00, 300.00,
                    NOW() - INTERVAL '1 hour', NOW() + INTERVAL '1 hour', NOW() - INTERVAL '30 minutes',
                    FALSE
                )
                RETURNING id
                """,
                (f"SW-REV-{uuid.uuid4().hex[:8].upper()}", cid, seller_id, city_id, f"rev-{uuid.uuid4()}"),
            ).fetchone()
            assert o_row is not None
            order_ids.append(o_row[0])

    return {
        "cust1_id": cust1_id,
        "cust2_id": cust2_id,
        "seller_uid": seller_uid,
        "seller_id": seller_id,
        "order1_id": order_ids[0],
        "order2_id": order_ids[1],
    }


def _purge_real_db_review_fixture(ids: dict[str, uuid.UUID]) -> None:
    mig_url = _read_migration_url()
    oids = [ids["order1_id"], ids["order2_id"]]
    uids = [ids["cust1_id"], ids["cust2_id"], ids["seller_uid"]]
    with psycopg.connect(mig_url, autocommit=True) as conn:
        conn.execute("DELETE FROM public.reviews WHERE order_id = ANY(%s)", (oids,))
        conn.execute("DELETE FROM public.orders WHERE id = ANY(%s)", (oids,))
        conn.execute("DELETE FROM public.seller_profiles WHERE id = %s", (ids["seller_id"],))
        conn.execute("DELETE FROM public.user_roles WHERE user_id = ANY(%s)", (uids,))
        conn.execute("DELETE FROM public.user_profiles WHERE id = ANY(%s)", (uids,))


async def test_real_db_concurrent_reviews_same_order_and_same_seller(
    local_es256_keys: LocalES256Keys,
) -> None:
    """Real-DB concurrency proof for §9.1 lock order `seller_profiles (2) -> orders (3)`:
    1. Two simultaneous reviews on the SAME order -> 1x 201 + 1x 409 REVIEW_ALREADY_SUBMITTED.
    2. Simultaneous reviews on two DIFFERENT orders for the SAME seller -> 2x 201, exact rating_count & rating_sum.
    """
    settings = get_settings()
    ids = _seed_real_db_review_fixture()
    app_engine = create_db_engine(settings)
    verify_engine = create_db_engine(settings)

    app = create_app()
    app.state.engine = app_engine
    app.state.session_factory = create_session_factory(app_engine)
    app.state.jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    app.dependency_overrides[get_disputes_utc_now] = lambda: FIXED_NOW
    assert get_db not in app.dependency_overrides

    tok1 = local_es256_keys.mint_token(sub=str(ids["cust1_id"]))
    tok2 = local_es256_keys.mint_token(sub=str(ids["cust2_id"]))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            limiter.reset()
            # Fire 3 concurrent requests: 2x duplicate on order1 (rating=5) + 1x on order2 (rating=4)
            r1a, r1b, r2 = await asyncio.gather(
                client.post(
                    f"/api/v1/orders/{ids['order1_id']}/review",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={"rating": 5, "comment_text": "Attempt A"},
                ),
                client.post(
                    f"/api/v1/orders/{ids['order1_id']}/review",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={"rating": 5, "comment_text": "Attempt B"},
                ),
                client.post(
                    f"/api/v1/orders/{ids['order2_id']}/review",
                    headers={"Authorization": f"Bearer {tok2}"},
                    json={"rating": 4, "comment_text": "Second customer"},
                ),
            )

        statuses_order1 = sorted([r1a.status_code, r1b.status_code])
        assert statuses_order1 == [201, 409], f"Order1: {r1a.status_code}/{r1b.status_code}: {r1a.text} | {r1b.text}"
        conflict_resp = r1a if r1a.status_code == 409 else r1b
        assert conflict_resp.json()["error"]["code"] == "REVIEW_ALREADY_SUBMITTED"
        assert r2.status_code == 201, r2.text

        # Verify on independent DB connection: 2 reviews total, rating_count == 2, rating_sum == 9
        async with verify_engine.connect() as conn:
            rev_count = int(
                (
                    await conn.execute(
                        text("SELECT COUNT(*) FROM public.reviews WHERE seller_id = :sid"),
                        {"sid": ids["seller_id"]},
                    )
                ).scalar_one()
            )
            sp = (
                await conn.execute(
                    text("SELECT rating_count, rating_sum FROM public.seller_profiles WHERE id = :sid"),
                    {"sid": ids["seller_id"]},
                )
            ).mappings().one()
            assert rev_count == 2
            assert int(sp["rating_count"]) == 2
            assert int(sp["rating_sum"]) == 9
    finally:
        await app_engine.dispose()
        await verify_engine.dispose()
        _purge_real_db_review_fixture(ids)
