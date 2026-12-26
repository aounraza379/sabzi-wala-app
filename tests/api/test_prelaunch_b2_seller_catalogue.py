"""Integration tests for Batch 2: Seller Verification Loop, Global Product Suggestions & Pakistani Sabzi Catalogue."""

from __future__ import annotations

import uuid

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.main import create_app
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


def _build_app(session: AsyncSession, keys: LocalES256Keys) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Batch2 Test User",
) -> uuid.UUID:
    uid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
            VALUES (:uid, :name, :email, '+923001234567', 'en')
            """
        ),
        {"uid": uid, "name": full_name, "email": f"{uid}@test.local"},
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
    ).mappings().one()
    return row["city_id"], row["area_id"]


async def _seed_seller(
    session: AsyncSession,
    *,
    verification_status: str = "VERIFIED_ACTIVE",
    shop_name_en: str = "Faisalabad Fresh Sabzi",
) -> tuple[uuid.UUID, uuid.UUID]:
    uid = await _seed_user(session, roles=("customer", "seller"))
    city_id, area_id = await _get_fsd_city_and_area(session)
    sid = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_profiles (
                    user_id, city_id, area_id,
                    shop_name_en, shop_name_ur,
                    owner_full_name, contact_phone, shop_address,
                    lat, lng,
                    verification_status,
                    pickup_enabled, delivery_enabled,
                    default_delivery_fee_pkr
                )
                VALUES (
                    :uid, :city_id, :area_id,
                    :shop_name_en, 'فیصل آباد فریش سبزی',
                    'Test Owner', '+923001234567', 'Shop 10, Sabzi Mandi',
                    31.4504, 73.1350,
                    :status,
                    TRUE, TRUE,
                    50.00
                )
                RETURNING id
                """
            ),
            {
                "uid": uid,
                "city_id": city_id,
                "area_id": area_id,
                "shop_name_en": shop_name_en,
                "status": verification_status,
            },
        )
    ).scalar_one()
    return uid, sid


@pytest.mark.asyncio
@pytest.mark.parametrize("initial_status", ["ON_HOLD", "REJECTED"])
async def test_seller_resubmission_from_on_hold_and_rejected_then_admin_approves(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
    initial_status: str,
) -> None:
    app = _build_app(db_rollback_session, local_es256_keys)
    seller_uid, seller_id = await _seed_seller(
        db_rollback_session,
        verification_status=initial_status,
        shop_name_en=f"Sabzi Shop {initial_status} {uuid.uuid4().hex[:6]}",
    )
    # Seed a prior decided request (REJECTED) from 1 hour ago so no PENDING request exists.
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_verification_requests (
                seller_id, verification_tier, status, admin_notes, created_at
            )
            VALUES (:sid, 'BASIC', 'REJECTED', 'Please upload clearer CNIC photo', NOW() - INTERVAL '1 hour')
            """
        ),
        {"sid": seller_id},
    )
    admin_uid = await _seed_user(db_rollback_session, roles=("operational_admin",), full_name="Ops Admin")

    seller_token = local_es256_keys.mint_token(sub=str(seller_uid))
    admin_token = local_es256_keys.mint_token(sub=str(admin_uid))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        r_resubmit = await client.post(
            "/api/v1/seller/verification/additional",
            headers={"Authorization": f"Bearer {seller_token}"},
            json={
                "request_reason": "Uploaded clearer CNIC and utility bill",
                "documents": [
                    {
                        "doc_type": "CNIC_FRONT",
                        "storage_path": f"sellers/{seller_uid}/cnic_front/new_cnic.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 45000,
                    }
                ],
            },
        )
        assert r_resubmit.status_code == 201, r_resubmit.text
        body = r_resubmit.json()
        assert body["verification_status"] == "PENDING_VERIFICATION"
        assert body["verification_request"]["verification_tier"] == "ADDITIONAL"
        assert body["verification_request"]["status"] == "PENDING"
        new_req_id = body["verification_request"]["id"]

        # Verify seller appears in Admin verification queue under PENDING_VERIFICATION
        r_queue = await client.get(
            "/api/v1/admin/sellers/verification-queue",
            params={"status": "PENDING_VERIFICATION", "limit": 30},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r_queue.status_code == 200, r_queue.text
        queue_items = r_queue.json()["items"]
        matched = [item for item in queue_items if item["seller_id"] == str(seller_id)]
        assert len(matched) == 1
        assert matched[0]["latest_request_id"] == new_req_id
        assert matched[0]["latest_request_status"] == "PENDING"

        # Admin approves the re-submitted request -> VERIFIED_ACTIVE
        r_approve = await client.post(
            f"/api/v1/admin/sellers/verification-requests/{new_req_id}/decision",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"decision": "APPROVE", "reason": "Documents clear and valid"},
        )
        assert r_approve.status_code == 200, r_approve.text
        dec_body = r_approve.json()
        assert dec_body["request_status"] == "APPROVED"
        assert dec_body["seller_verification_status"] == "VERIFIED_ACTIVE"


@pytest.mark.asyncio
async def test_seller_resubmission_ownership_and_invalid_states(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_app(db_rollback_session, local_es256_keys)

    # 1. Non-seller (customer only) -> 403 FORBIDDEN_ROLE
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    cust_token = local_es256_keys.mint_token(sub=str(cust_uid))

    # 2. Disallowed statuses -> 409 INVALID_STATE_TRANSITION
    disallowed_sellers: list[tuple[str, uuid.UUID]] = []
    for st in ("VERIFIED_ACTIVE", "PENDING_VERIFICATION", "SUSPENDED"):
        uid, _ = await _seed_seller(db_rollback_session, verification_status=st)
        disallowed_sellers.append((st, uid))

    # 3. Foreign storage_path -> 403 / 422
    on_hold_uid, _ = await _seed_seller(db_rollback_session, verification_status="ON_HOLD")
    other_uid = uuid.uuid4()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        r_cust = await client.post(
            "/api/v1/seller/verification/additional",
            headers={"Authorization": f"Bearer {cust_token}"},
            json={
                "documents": [
                    {
                        "doc_type": "CNIC_FRONT",
                        "storage_path": f"sellers/{cust_uid}/cnic_front/a.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 12000,
                    }
                ]
            },
        )
        assert r_cust.status_code == 403
        assert r_cust.json()["error"]["code"] == "FORBIDDEN_ROLE"

        for st, uid in disallowed_sellers:
            tok = local_es256_keys.mint_token(sub=str(uid))
            r_409 = await client.post(
                "/api/v1/seller/verification/additional",
                headers={"Authorization": f"Bearer {tok}"},
                json={
                    "documents": [
                        {
                            "doc_type": "UTILITY_BILL",
                            "storage_path": f"sellers/{uid}/utility_bill/b.jpg",
                            "mime_type": "image/jpeg",
                            "file_size_bytes": 12000,
                        }
                    ]
                },
            )
            assert r_409.status_code == 409, f"Expected 409 for {st}, got {r_409.status_code}"
            assert r_409.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        r_foreign_path = await client.post(
            "/api/v1/seller/verification/additional",
            headers={"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(on_hold_uid))}"},
            json={
                "documents": [
                    {
                        "doc_type": "CNIC_FRONT",
                        "storage_path": f"sellers/{other_uid}/cnic_front/stolen.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 12000,
                    }
                ]
            },
        )
        assert r_foreign_path.status_code in (403, 422), r_foreign_path.text


@pytest.mark.asyncio
async def test_global_product_suggestion_auto_resolves_vegetables_and_checks_ownership(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_app(db_rollback_session, local_es256_keys)
    seller1_uid, seller1_id = await _seed_seller(db_rollback_session, verification_status="VERIFIED_ACTIVE")
    seller2_uid, seller2_id = await _seed_seller(db_rollback_session, verification_status="VERIFIED_ACTIVE")
    admin_uid = await _seed_user(db_rollback_session, roles=("operational_admin",), full_name="Catalogue Admin")

    veg_cat_id = (
        await db_rollback_session.execute(
            text("SELECT id FROM public.marketplace_categories WHERE slug = 'vegetables' AND is_active = TRUE LIMIT 1")
        )
    ).scalar_one()

    # Create a seller2 listing to test foreign source_listing_id ownership denial
    s2_cat_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.seller_categories (seller_id, name_en, name_ur, display_order)
                VALUES (:sid, 'Fresh', 'تازہ', 1)
                RETURNING id
                """
            ),
            {"sid": seller2_id},
        )
    ).scalar_one()
    s2_listing_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id, title_en, title_ur,
                    price_pkr, unit_type, stock_mode, stock_qty, seller_is_available
                )
                VALUES (:sid, :cid, 'Desi Bhindi', 'دیسی بھنڈی', 180.00, 'kg', 'NUMERICAL', 10.000, TRUE)
                RETURNING id
                """
            ),
            {"sid": seller2_id, "cid": s2_cat_id},
        )
    ).scalar_one()

    s1_token = local_es256_keys.mint_token(sub=str(seller1_uid))
    admin_token = local_es256_keys.mint_token(sub=str(admin_uid))
    unique_name = f"Desi Kachnar {uuid.uuid4().hex[:6]}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # 1. Omit suggested_marketplace_category_id -> auto-resolves to Vegetables
        r_create = await client.post(
            "/api/v1/seller/global-product-suggestions",
            headers={"Authorization": f"Bearer {s1_token}"},
            json={
                "suggested_name_en": unique_name,
                "suggested_name_ur": "دیسی کچنار",
                "suggested_unit_type": "500g",
                "notes": "Seasonal spring vegetable",
            },
        )
        assert r_create.status_code == 201, r_create.text
        created = r_create.json()
        assert created["suggested_marketplace_category_id"] == str(veg_cat_id)
        assert created["status"] == "PENDING"
        sugg_id = created["id"]

        # 2. Visible in Admin suggestions queue
        r_admin = await client.get(
            "/api/v1/admin/global-product-suggestions",
            params={"status": "PENDING", "limit": 30},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r_admin.status_code == 200, r_admin.text
        ids = [item["id"] for item in r_admin.json()["items"]]
        assert sugg_id in ids

        # 3. Foreign source_listing_id -> 403 FORBIDDEN_OWNERSHIP
        r_foreign = await client.post(
            "/api/v1/seller/global-product-suggestions",
            headers={"Authorization": f"Bearer {s1_token}"},
            json={
                "source_listing_id": str(s2_listing_id),
                "suggested_name_en": "Hijacked Item",
                "suggested_name_ur": "آئٹم",
                "suggested_unit_type": "kg",
            },
        )
        assert r_foreign.status_code == 403, r_foreign.text


@pytest.mark.asyncio
async def test_migration_010_pakistani_vegetables_catalogue_seeded_and_searchable(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_app(db_rollback_session, local_es256_keys)
    seller_uid, _ = await _seed_seller(db_rollback_session, verification_status="VERIFIED_ACTIVE")
    seller_token = local_es256_keys.mint_token(sub=str(seller_uid))

    # Verify DB has >= 50 active global_products with matching v1 global_product_versions rows
    counts = (
        await db_rollback_session.execute(
            text(
                """
                SELECT
                    COUNT(gp.id) AS total_active,
                    COUNT(gpv.id) AS total_with_v1
                FROM public.global_products gp
                JOIN public.marketplace_categories mc ON mc.id = gp.marketplace_category_id
                LEFT JOIN public.global_product_versions gpv
                  ON gpv.global_product_id = gp.id AND gpv.version_number = 1
                WHERE gp.is_active = TRUE AND mc.slug = 'vegetables'
                """
            )
        )
    ).mappings().one()
    assert counts["total_active"] >= 50
    assert counts["total_with_v1"] == counts["total_active"]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # Pagination across limit=30 returns all >= 50 products
        all_items: list[dict] = []
        offset = 0
        while True:
            r_page = await client.get(
                "/api/v1/seller/global-products",
                params={"limit": 30, "offset": offset},
                headers={"Authorization": f"Bearer {seller_token}"},
            )
            assert r_page.status_code == 200, r_page.text
            page = r_page.json()
            all_items.extend(page["items"])
            if not page["has_more"]:
                break
            offset += 30
        assert len(all_items) >= 50

        # Roman Urdu search queries return expected matches
        for roman_q, expected_en in [
            ("aloo", "Potato"),
            ("bhindi", "Okra"),
            ("palak", "Spinach"),
            ("gajar", "Carrot"),
            ("podina", "Fresh Mint"),
        ]:
            r_search = await client.get(
                "/api/v1/seller/global-products",
                params={"q": roman_q, "limit": 30},
                headers={"Authorization": f"Bearer {seller_token}"},
            )
            assert r_search.status_code == 200, r_search.text
            names = [item["canonical_name_en"] for item in r_search.json()["items"]]
            assert expected_en in names, f"Expected '{expected_en}' for q='{roman_q}', got {names}"
