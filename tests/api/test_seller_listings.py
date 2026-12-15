"""Integration tests for Milestone M3: Seller Listings & stock_mode reservation lock (`06` §5, §5.1)."""

from __future__ import annotations

import uuid
from decimal import Decimal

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
    full_name: str = "Test User",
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


async def _get_fsd_city_area(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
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


async def _seed_seller_with_category(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    verification_status: str = "VERIFIED_ACTIVE",
    shop_name_en: str = "Fresh Sabzi",
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    uid = await _seed_user(session, roles=("customer", "seller"), full_name=f"Owner {shop_name_en}")
    sid = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_profiles (
                    user_id, city_id, area_id,
                    shop_name_en, shop_name_ur,
                    owner_full_name, contact_phone, shop_address,
                    lat, lng, verification_status
                )
                VALUES (
                    :uid, :city_id, :area_id,
                    :shop_name_en, 'تازہ سبزی',
                    'Seller Owner', '+923001112233', 'Main Bazaar',
                    31.4102, 73.1086, :status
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

    cid = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_categories (seller_id, name_en, name_ur, display_order)
                VALUES (:sid, 'Vegetables', 'سبزیاں', 1)
                RETURNING id
                """
            ),
            {"sid": sid},
        )
    ).scalar_one()
    return uid, sid, cid


async def _seed_global_product(session: AsyncSession) -> uuid.UUID:
    mc_id = (
        await session.execute(
            text("SELECT id FROM public.marketplace_categories WHERE is_active = TRUE LIMIT 1")
        )
    ).scalar_one()
    gp_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.global_products (
                    marketplace_category_id, canonical_name_en, canonical_name_ur,
                    default_unit_type, reference_image_path, current_version, is_active
                )
                VALUES (:mc_id, 'Red Tomato', 'لال ٹماٹر', 'kg', 'global/tomato.jpg', 1, TRUE)
                RETURNING id
                """
            ),
            {"mc_id": mc_id},
        )
    ).scalar_one()
    return gp_id


async def _seed_order_with_snapshot(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    seller_id: uuid.UUID,
    city_id: uuid.UUID,
    listing_id: uuid.UUID,
    order_status: str = "ACCEPTED",
    payment_status: str = "COD_PENDING",
    delivery_status: str = "NOT_STARTED",
    stock_reserved: bool = True,
    stock_restored: bool = False,
) -> tuple[uuid.UUID, uuid.UUID]:
    order_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.orders (
                    order_number, customer_id, seller_id, city_id, idempotency_key,
                    order_status, payment_status, delivery_status,
                    fulfilment_type, schedule_type,
                    items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr, total_cod_due_pkr,
                    stock_reserved_at, stock_restored_at
                )
                VALUES (
                    :order_number, :cid, :sid, :city_id, :idem,
                    :ostatus, :pstatus, :dstatus,
                    'PICKUP', 'IMMEDIATE',
                    200.00, 0.00, 0.00, 200.00,
                    CASE WHEN :reserved THEN NOW() ELSE NULL END,
                    CASE WHEN :restored THEN NOW() ELSE NULL END
                )
                RETURNING id
                """
            ),
            {
                "order_number": f"SW-{uuid.uuid4().hex[:10].upper()}",
                "cid": customer_id,
                "sid": seller_id,
                "city_id": city_id,
                "idem": f"idem-{uuid.uuid4().hex}",
                "ostatus": order_status,
                "pstatus": payment_status,
                "dstatus": delivery_status,
                "reserved": stock_reserved,
                "restored": stock_restored,
            },
        )
    ).scalar_one()

    snap_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.order_item_snapshots (
                    order_id, seller_id, listing_id,
                    snapshot_name_en, snapshot_name_ur, snapshot_unit_type,
                    snapshot_unit_price_pkr, original_quantity, original_line_total_pkr,
                    active_quantity, active_line_total_pkr
                )
                VALUES (
                    :oid, :sid, :lid,
                    'Potato', 'آلو', 'kg',
                    100.00, 2.000, 200.00,
                    2.000, 200.00
                )
                RETURNING id
                """
            ),
            {"oid": order_id, "sid": seller_id, "lid": listing_id},
        )
    ).scalar_one()

    return order_id, snap_id


@pytest.mark.asyncio
async def test_create_and_list_seller_listings_and_duplicate_warnings(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_area(db_rollback_session)
    # PENDING_VERIFICATION seller is allowed to create draft listings
    uid, sid, cat_id = await _seed_seller_with_category(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="PENDING_VERIFICATION",
    )
    gp_id = await _seed_global_product(db_rollback_session)
    token = local_es256_keys.mint_token(sub=str(uid))
    headers = {"Authorization": f"Bearer {token}"}

    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. Invalid payloads -> 422
        r = await client.post(
            "/api/v1/seller/listings",
            headers=headers,
            json={
                "seller_category_id": str(cat_id),
                "title_en": "Tomato",
                "title_ur": "ٹماٹر",
                "price_pkr": "0.004",  # rounds to 0.00
                "unit_type": "kg",
                "stock_mode": "TOGGLE",
            },
        )
        assert r.status_code == 422

        r = await client.post(
            "/api/v1/seller/listings",
            headers=headers,
            json={
                "seller_category_id": str(cat_id),
                "title_en": "Tomato",
                "title_ur": "ٹماٹر",
                "price_pkr": "120.00",
                "unit_type": "kg",
                "stock_mode": "TOGGLE",
                "stock_qty": "5.000",  # forbidden for TOGGLE
            },
        )
        assert r.status_code == 422

        r = await client.post(
            "/api/v1/seller/listings",
            headers=headers,
            json={
                "seller_category_id": str(cat_id),
                "title_en": "Tomato",
                "title_ur": "ٹماٹر",
                "price_pkr": "120.00",
                "unit_type": "kg",
                "stock_mode": "NUMERICAL",  # missing stock_qty
            },
        )
        assert r.status_code == 422

        r = await client.post(
            "/api/v1/seller/listings",
            headers=headers,
            json={
                "seller_category_id": str(cat_id),
                "title_en": "Special Pack",
                "title_ur": "پیک",
                "price_pkr": "200.00",
                "unit_type": "custom",  # missing custom_unit_label
                "stock_mode": "TOGGLE",
            },
        )
        assert r.status_code == 422

        # 2. Valid NUMERICAL listing linked to global product (500g -> normalized PER_KG = 2x price)
        r = await client.post(
            "/api/v1/seller/listings",
            headers=headers,
            json={
                "seller_category_id": str(cat_id),
                "global_product_id": str(gp_id),
                "title_en": "Fresh Tomato",
                "title_ur": "تازہ ٹماٹر",
                "price_pkr": "75.555",  # ROUND_HALF_UP -> 75.56
                "unit_type": "500g",
                "stock_mode": "NUMERICAL",
                "stock_qty": "10.1235",  # ROUND_HALF_UP -> 10.124
            },
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["warnings"] == []
        l1 = body["listing"]
        assert Decimal(l1["price_pkr"]) == Decimal("75.56")
        assert Decimal(l1["stock_qty"]) == Decimal("10.124")
        assert l1["normalized_base_unit"] == "PER_KG"
        assert Decimal(l1["normalized_unit_price_pkr"]) == Decimal("151.1200")
        assert l1["acknowledged_global_version"] == 1
        assert l1["has_newer_global_version"] is False
        assert l1["effective_is_available"] is True

        # 3. Duplicate title -> still 201 with non-blocking DUPLICATE_LISTING_TITLE warning
        r = await client.post(
            "/api/v1/seller/listings",
            headers=headers,
            json={
                "seller_category_id": str(cat_id),
                "title_en": "  fresh tomato ",
                "title_ur": "دوسرا ٹماٹر",
                "price_pkr": "80.00",
                "unit_type": "custom",
                "custom_unit_label": "Basket",
                "stock_mode": "TOGGLE",
                "seller_is_available": False,
            },
        )
        assert r.status_code == 201, r.text
        dup_body = r.json()
        assert len(dup_body["warnings"]) == 1
        assert dup_body["warnings"][0]["code"] == "DUPLICATE_LISTING_TITLE"
        assert dup_body["warnings"][0]["existing_listing_id"] == l1["id"]
        assert dup_body["listing"]["effective_is_available"] is False

        # Bump global product version to 2 and verify has_newer_global_version flips True
        await db_rollback_session.execute(
            text("UPDATE public.global_products SET current_version = 2 WHERE id = :gpid"),
            {"gpid": gp_id},
        )

        # 4. GET /api/v1/seller/listings with filters & pagination
        r = await client.get("/api/v1/seller/listings?limit=1&offset=0", headers=headers)
        assert r.status_code == 200
        page = r.json()
        assert page["total"] == 2
        assert len(page["items"]) == 1
        assert page["has_more"] is True

        r = await client.get(
            f"/api/v1/seller/listings?seller_category_id={cat_id}&stock_mode=NUMERICAL&available_only=true&q=Tomato",
            headers=headers,
        )
        assert r.status_code == 200
        filtered = r.json()
        assert filtered["total"] == 1
        assert filtered["items"][0]["id"] == l1["id"]
        assert filtered["items"][0]["has_newer_global_version"] is True


@pytest.mark.asyncio
async def test_patch_listing_validation_ownership_and_invariants(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_area(db_rollback_session)
    uid1, sid1, cat1 = await _seed_seller_with_category(
        db_rollback_session, city_id=city_id, area_id=area_id, shop_name_en="Shop One"
    )
    uid2, sid2, cat2 = await _seed_seller_with_category(
        db_rollback_session, city_id=city_id, area_id=area_id, shop_name_en="Shop Two"
    )
    uid_susp, _, cat_susp = await _seed_seller_with_category(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        verification_status="SUSPENDED",
        shop_name_en="Suspended Shop",
    )
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    gp_id = await _seed_global_product(db_rollback_session)

    h1 = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(uid1))}"}
    h2 = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(uid2))}"}
    h_susp = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(uid_susp))}"}
    h_cust = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(cust_uid))}"}

    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Customer without seller role -> 403 FORBIDDEN_ROLE on GET and POST
        r = await client.get("/api/v1/seller/listings", headers=h_cust)
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        r = await client.post(
            "/api/v1/seller/listings",
            headers=h_cust,
            json={
                "seller_category_id": str(cat1),
                "title_en": "Carrot",
                "title_ur": "گاجر",
                "price_pkr": "80.00",
                "unit_type": "kg",
                "stock_mode": "TOGGLE",
            },
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # POST with another seller's category -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.post(
            "/api/v1/seller/listings",
            headers=h1,
            json={
                "seller_category_id": str(cat2),
                "title_en": "Carrot",
                "title_ur": "گاجر",
                "price_pkr": "80.00",
                "unit_type": "kg",
                "stock_mode": "TOGGLE",
            },
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # POST with unit-aware normalized price overflow (100g max is 9999999.99) -> 422
        r = await client.post(
            "/api/v1/seller/listings",
            headers=h1,
            json={
                "seller_category_id": str(cat1),
                "title_en": "Gold Saffron",
                "title_ur": "زعفران",
                "price_pkr": "10000000.00",
                "unit_type": "100g",
                "stock_mode": "TOGGLE",
            },
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"

        # Suspended seller blocked on POST -> 403 SELLER_NOT_VERIFIED_ACTIVE
        r = await client.post(
            "/api/v1/seller/listings",
            headers=h_susp,
            json={
                "seller_category_id": str(cat_susp),
                "title_en": "Onion",
                "title_ur": "پیاز",
                "price_pkr": "90.00",
                "unit_type": "kg",
                "stock_mode": "TOGGLE",
            },
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "SELLER_NOT_VERIFIED_ACTIVE"

        # Seller 1 creates a custom-unit TOGGLE listing linked to gp_id
        r = await client.post(
            "/api/v1/seller/listings",
            headers=h1,
            json={
                "seller_category_id": str(cat1),
                "global_product_id": str(gp_id),
                "title_en": "Special Potato",
                "title_ur": "آلو",
                "price_pkr": "100.00",
                "unit_type": "custom",
                "custom_unit_label": "Bag",
                "stock_mode": "TOGGLE",
            },
        )
        assert r.status_code == 201
        lid = r.json()["listing"]["id"]

        # Cross-seller PATCH -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=h2,
            json={"price_pkr": "150.00"},
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Using Seller 2's category -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=h1,
            json={"seller_category_id": str(cat2)},
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Empty body -> 422; null on non-nullable -> 422
        assert (await client.patch(f"/api/v1/seller/listings/{lid}", headers=h1, json={})).status_code == 422
        assert (
            await client.patch(f"/api/v1/seller/listings/{lid}", headers=h1, json={"price_pkr": None})
        ).status_code == 422

        # TOGGLE -> NUMERICAL without stock_qty -> 422
        assert (
            await client.patch(f"/api/v1/seller/listings/{lid}", headers=h1, json={"stock_mode": "NUMERICAL"})
        ).status_code == 422

        # Bump global_products.current_version to 2 and resend SAME global_product_id on PATCH:
        # must NOT silently bump acknowledged_global_version or clear has_newer_global_version
        await db_rollback_session.execute(
            text("UPDATE public.global_products SET current_version = 2 WHERE id = :gpid"),
            {"gpid": gp_id},
        )
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=h1,
            json={"global_product_id": str(gp_id), "price_pkr": "50000000.00"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["acknowledged_global_version"] == 1
        assert r.json()["has_newer_global_version"] is True

        # PATCH changing unit_type to 100g while price_pkr=50000000.00 overflows NUMERIC(12,4) -> 422
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=h1,
            json={"unit_type": "100g"},
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"

        # Switch custom -> kg (auto-clears custom_unit_label), TOGGLE -> NUMERICAL with qty=5, clear global_product_id
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=h1,
            json={
                "unit_type": "kg",
                "price_pkr": "100.00",
                "stock_mode": "NUMERICAL",
                "stock_qty": "5.000",
                "global_product_id": None,
            },
        )
        assert r.status_code == 200, r.text
        updated = r.json()
        assert updated["unit_type"] == "kg"
        assert updated["custom_unit_label"] is None
        assert updated["stock_mode"] == "NUMERICAL"
        assert Decimal(updated["stock_qty"]) == Decimal("5.000")
        assert updated["global_product_id"] is None
        assert updated["acknowledged_global_version"] is None

        # NUMERICAL -> TOGGLE auto-clears stock_qty = None
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=h1,
            json={"stock_mode": "TOGGLE"},
        )
        assert r.status_code == 200
        assert r.json()["stock_mode"] == "TOGGLE"
        assert r.json()["stock_qty"] is None


@pytest.mark.asyncio
async def test_patch_listing_stock_mode_unresolved_reservation_lock(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    """HIGH-RISK verification of 06 §5.1 unresolved reservation lock on stock_mode changes."""
    city_id, area_id = await _get_fsd_city_area(db_rollback_session)
    uid, sid, cat_id = await _seed_seller_with_category(
        db_rollback_session, city_id=city_id, area_id=area_id
    )
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    headers = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(uid))}"}

    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/v1/seller/listings",
            headers=headers,
            json={
                "seller_category_id": str(cat_id),
                "title_en": "Potato",
                "title_ur": "آلو",
                "price_pkr": "100.00",
                "unit_type": "kg",
                "stock_mode": "NUMERICAL",
                "stock_qty": "20.000",
            },
        )
        assert r.status_code == 201
        lid = uuid.UUID(r.json()["listing"]["id"])

        # Seed active ACCEPTED order with an unresolved RESERVE movement
        order_id, snap_id = await _seed_order_with_snapshot(
            db_rollback_session,
            customer_id=cust_uid,
            seller_id=sid,
            city_id=city_id,
            listing_id=lid,
            order_status="ACCEPTED",
        )
        reserve_id = (
            await db_rollback_session.execute(
                text(
                    """
                    INSERT INTO public.stock_movements (
                        order_id, seller_id, listing_id, order_item_snapshot_id,
                        movement_type, quantity_delta
                    )
                    VALUES (:oid, :sid, :lid, :snap_id, 'RESERVE', -2.000)
                    RETURNING id
                    """
                ),
                {"oid": order_id, "sid": sid, "lid": lid, "snap_id": snap_id},
            )
        ).scalar_one()

        # 1. stock_mode change blocked -> 409 UNRESOLVED_RESERVATIONS_EXIST
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=headers,
            json={"stock_mode": "TOGGLE"},
        )
        assert r.status_code == 409, r.text
        assert r.json()["error"]["code"] == "UNRESOLVED_RESERVATIONS_EXIST"

        # 2. Updating seller_is_available or stock_qty WITHOUT changing stock_mode is NOT blocked
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=headers,
            json={"seller_is_available": False, "stock_qty": "15.000"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["seller_is_available"] is False
        assert Decimal(r.json()["stock_qty"]) == Decimal("15.000")

        # 3. Reverse RESERVE with RESTORE, but add an unresolved RESERVE_ADJUST -> still 409
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.stock_movements (
                    order_id, seller_id, listing_id, order_item_snapshot_id,
                    movement_type, quantity_delta, reversed_movement_id
                )
                VALUES (:oid, :sid, :lid, :snap_id, 'RESTORE', 2.000, :rev_id)
                """
            ),
            {"oid": order_id, "sid": sid, "lid": lid, "snap_id": snap_id, "rev_id": reserve_id},
        )
        op_id = uuid.uuid4()
        adj_id = (
            await db_rollback_session.execute(
                text(
                    """
                    INSERT INTO public.stock_movements (
                        order_id, seller_id, listing_id, order_item_snapshot_id,
                        movement_type, operation_id, quantity_delta
                    )
                    VALUES (:oid, :sid, :lid, :snap_id, 'RESERVE_ADJUST', :op_id, -1.000)
                    RETURNING id
                    """
                ),
                {"oid": order_id, "sid": sid, "lid": lid, "snap_id": snap_id, "op_id": op_id},
            )
        ).scalar_one()

        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=headers,
            json={"stock_mode": "TOGGLE"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "UNRESOLVED_RESERVATIONS_EXIST"

        # 4. Unblock via RESTORE_ADJUST -> stock_mode change succeeds
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.stock_movements (
                    order_id, seller_id, listing_id, order_item_snapshot_id,
                    movement_type, operation_id, quantity_delta, reversed_movement_id
                )
                VALUES (:oid, :sid, :lid, :snap_id, 'RESTORE_ADJUST', :op_id, 1.000, :rev_id)
                """
            ),
            {"oid": order_id, "sid": sid, "lid": lid, "snap_id": snap_id, "op_id": op_id, "rev_id": adj_id},
        )
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=headers,
            json={"stock_mode": "TOGGLE"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["stock_mode"] == "TOGGLE"
        assert r.json()["stock_qty"] is None

        # 5. Seed a second order that is DELIVERED_PENDING_CONFIRM (and then COMPLETED) -> never blocks
        order2_id, snap2_id = await _seed_order_with_snapshot(
            db_rollback_session,
            customer_id=cust_uid,
            seller_id=sid,
            city_id=city_id,
            listing_id=lid,
            order_status="DELIVERED_PENDING_CONFIRM",
            payment_status="COD_COLLECTED",
            delivery_status="HANDED_OVER",
        )
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.stock_movements (
                    order_id, seller_id, listing_id, order_item_snapshot_id,
                    movement_type, quantity_delta
                )
                VALUES (:oid, :sid, :lid, :snap_id, 'RESERVE', -1.000)
                """
            ),
            {"oid": order2_id, "sid": sid, "lid": lid, "snap_id": snap2_id},
        )
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=headers,
            json={"stock_mode": "NUMERICAL", "stock_qty": "10.000"},
        )
        assert r.status_code == 200, r.text

        # 6. Seed a third order with stock_restored_at IS NOT NULL -> never blocks
        order3_id, snap3_id = await _seed_order_with_snapshot(
            db_rollback_session,
            customer_id=cust_uid,
            seller_id=sid,
            city_id=city_id,
            listing_id=lid,
            order_status="CANCELLED",
            payment_status="NOT_APPLICABLE_CANCELLED",
            delivery_status="NOT_FULFILLED_CANCELLED",
            stock_reserved=True,
            stock_restored=True,
        )
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.stock_movements (
                    order_id, seller_id, listing_id, order_item_snapshot_id,
                    movement_type, quantity_delta
                )
                VALUES (:oid, :sid, :lid, :snap_id, 'RESERVE', -1.000)
                """
            ),
            {"oid": order3_id, "sid": sid, "lid": lid, "snap_id": snap3_id},
        )
        r = await client.patch(
            f"/api/v1/seller/listings/{lid}",
            headers=headers,
            json={"stock_mode": "TOGGLE"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["stock_mode"] == "TOGGLE"


@pytest.mark.asyncio
async def test_soft_delete_and_acknowledge_global_version(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id = await _get_fsd_city_area(db_rollback_session)
    uid1, sid1, cat1 = await _seed_seller_with_category(
        db_rollback_session, city_id=city_id, area_id=area_id, shop_name_en="Shop A"
    )
    uid2, _, _ = await _seed_seller_with_category(
        db_rollback_session, city_id=city_id, area_id=area_id, shop_name_en="Shop B"
    )
    gp_id = await _seed_global_product(db_rollback_session)

    h1 = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(uid1))}"}
    h2 = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(uid2))}"}

    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Create custom listing (no global_product_id) and global-linked listing
        r_custom = await client.post(
            "/api/v1/seller/listings",
            headers=h1,
            json={
                "seller_category_id": str(cat1),
                "title_en": "Desi Ghee",
                "title_ur": "دیسی گھی",
                "price_pkr": "2500.00",
                "unit_type": "kg",
                "stock_mode": "TOGGLE",
            },
        )
        assert r_custom.status_code == 201
        custom_lid = r_custom.json()["listing"]["id"]

        r_global = await client.post(
            "/api/v1/seller/listings",
            headers=h1,
            json={
                "seller_category_id": str(cat1),
                "global_product_id": str(gp_id),
                "title_en": "My Tomato",
                "title_ur": "میرا ٹماٹر",
                "price_pkr": "120.00",
                "unit_type": "custom",
                "custom_unit_label": "Crate",
                "stock_mode": "NUMERICAL",
                "stock_qty": "8.000",
            },
        )
        assert r_global.status_code == 201
        global_lid = r_global.json()["listing"]["id"]

        # Acknowledge on non-global listing -> 409 INVALID_STATE_TRANSITION
        r = await client.post(
            f"/api/v1/seller/listings/{custom_lid}/acknowledge-global-version",
            headers=h1,
            json={},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Cross-seller acknowledge -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.post(
            f"/api/v1/seller/listings/{global_lid}/acknowledge-global-version",
            headers=h2,
            json={},
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Update global product to v2 with new canonical name/unit/image
        await db_rollback_session.execute(
            text(
                """
                UPDATE public.global_products
                SET current_version = 2,
                    canonical_name_en = 'Organic Red Tomato',
                    canonical_name_ur = 'آرگینک لال ٹماٹر',
                    default_unit_type = '500g',
                    reference_image_path = 'global/tomato_v2.jpg'
                WHERE id = :gpid
                """
            ),
            {"gpid": gp_id},
        )

        # Acknowledge with default flags (False) -> does not overwrite seller fields
        r = await client.post(
            f"/api/v1/seller/listings/{global_lid}/acknowledge-global-version",
            headers=h1,
            json={},
        )
        assert r.status_code == 200
        ack1 = r.json()
        assert ack1["applied_fields"] == []
        assert ack1["listing"]["acknowledged_global_version"] == 2
        assert ack1["listing"]["has_newer_global_version"] is False
        assert ack1["listing"]["title_en"] == "My Tomato"
        assert ack1["listing"]["unit_type"] == "custom"

        # Acknowledge with explicit apply flags -> updates requested fields, preserves price/stock/availability
        r = await client.post(
            f"/api/v1/seller/listings/{global_lid}/acknowledge-global-version",
            headers=h1,
            json={
                "apply_title_en": True,
                "apply_title_ur": True,
                "apply_default_unit": True,
                "apply_reference_image": True,
            },
        )
        assert r.status_code == 200, r.text
        ack2 = r.json()
        assert set(ack2["applied_fields"]) == {"title_en", "title_ur", "unit_type", "image_path"}
        lst = ack2["listing"]
        assert lst["title_en"] == "Organic Red Tomato"
        assert lst["title_ur"] == "آرگینک لال ٹماٹر"
        assert lst["unit_type"] == "500g"
        assert lst["custom_unit_label"] is None
        assert lst["image_path"] == "global/tomato_v2.jpg"
        assert Decimal(lst["price_pkr"]) == Decimal("120.00")
        assert lst["stock_mode"] == "NUMERICAL"
        assert Decimal(lst["stock_qty"]) == Decimal("8.000")
        assert lst["seller_is_available"] is True

        # apply_default_unit=True when price_pkr overflows normalized_unit_price_pkr for new unit -> 422 (not 500)
        r_high = await client.post(
            "/api/v1/seller/listings",
            headers=h1,
            json={
                "seller_category_id": str(cat1),
                "global_product_id": str(gp_id),
                "title_en": "High Price Bulk Tomato",
                "title_ur": "مہنگا ٹماٹر",
                "price_pkr": "60000000.00",
                "unit_type": "kg",
                "stock_mode": "TOGGLE",
            },
        )
        assert r_high.status_code == 201, r_high.text
        high_lid = r_high.json()["listing"]["id"]
        r_overflow = await client.post(
            f"/api/v1/seller/listings/{high_lid}/acknowledge-global-version",
            headers=h1,
            json={"apply_default_unit": True},
        )
        assert r_overflow.status_code == 422
        assert r_overflow.json()["error"]["code"] == "VALIDATION_ERROR"

        # Cross-seller DELETE -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.delete(f"/api/v1/seller/listings/{custom_lid}", headers=h2)
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Owner soft-delete -> 200, row still exists in DB with deleted_at NOT NULL
        r = await client.delete(f"/api/v1/seller/listings/{custom_lid}", headers=h1)
        assert r.status_code == 200
        assert r.json()["deleted_at"] is not None
        assert r.json()["seller_is_available"] is False

        db_row = (
            await db_rollback_session.execute(
                text("SELECT deleted_at, seller_is_available FROM public.seller_listings WHERE id = :lid"),
                {"lid": custom_lid},
            )
        ).mappings().first()
        assert db_row is not None
        assert db_row["deleted_at"] is not None
        assert db_row["seller_is_available"] is False

        # Second delete -> 404 RESOURCE_NOT_FOUND
        r = await client.delete(f"/api/v1/seller/listings/{custom_lid}", headers=h1)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
