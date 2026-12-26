"""Integration tests for Milestone M3: Customer Single-Seller Cart (`06` §6, §6.1)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.cart import get_utc_now
from app.core.db import get_db
from app.core.rate_limit import RATE_LIMIT_CART_WRITE
from app.main import create_app
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


def _build_app(
    session: AsyncSession,
    keys: LocalES256Keys,
    *,
    fixed_now: datetime | None = None,
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    if fixed_now is not None:
        app.dependency_overrides[get_utc_now] = lambda: fixed_now
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
) -> uuid.UUID:
    uid = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
            VALUES (:uid, 'Test User', :email, '+923001234567', 'en')
            """
        ),
        {"uid": uid, "email": f"{uid}@test.local"},
    )
    for role in roles:
        await session.execute(
            text("INSERT INTO public.user_roles (user_id, role) VALUES (:uid, :role)"),
            {"uid": uid, "role": role},
        )
    return uid


async def _get_fsd_city_and_areas(session: AsyncSession) -> tuple[uuid.UUID, list[uuid.UUID]]:
    rows = (
        await session.execute(
            text(
                """
                SELECT c.id AS city_id, a.id AS area_id
                FROM public.cities c
                JOIN public.faisalabad_areas a ON a.city_id = c.id
                WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
                ORDER BY a.name_en ASC
                LIMIT 2
                """
            )
        )
    ).mappings().all()
    assert len(rows) >= 2
    return rows[0]["city_id"], [r["area_id"] for r in rows]


async def _seed_seller_with_listing(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    shop_name_en: str = "Green Mart",
    verification_status: str = "VERIFIED_ACTIVE",
    delivery_enabled: bool = True,
    pickup_enabled: bool = True,
    default_delivery_fee_pkr: Decimal = Decimal("50.00"),
    min_order_amount_pkr: Decimal | None = Decimal("200.00"),
    max_delivery_radius_km: Decimal | None = Decimal("5.00"),
    lat: float = 31.4102,
    lng: float = 73.1086,
    price_pkr: Decimal = Decimal("100.00"),
    stock_mode: str = "NUMERICAL",
    stock_qty: Decimal | None = Decimal("10.000"),
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    owner_uid = await _seed_user(session, roles=("customer", "seller"))
    sid = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_profiles (
                    user_id, city_id, area_id,
                    shop_name_en, shop_name_ur,
                    owner_full_name, contact_phone, shop_address,
                    lat, lng, verification_status,
                    delivery_enabled, pickup_enabled,
                    default_delivery_fee_pkr, min_order_amount_pkr, max_delivery_radius_km
                )
                VALUES (
                    :uid, :city_id, :area_id,
                    :shop_name_en, 'گرین مارٹ',
                    'Owner', '+923001112233', 'Main Road',
                    :lat, :lng, :status,
                    :delivery_enabled, :pickup_enabled,
                    :delivery_fee, :min_order, :max_radius
                )
                RETURNING id
                """
            ),
            {
                "uid": owner_uid,
                "city_id": city_id,
                "area_id": area_id,
                "shop_name_en": shop_name_en,
                "lat": lat,
                "lng": lng,
                "status": verification_status,
                "delivery_enabled": delivery_enabled,
                "pickup_enabled": pickup_enabled,
                "delivery_fee": default_delivery_fee_pkr,
                "min_order": min_order_amount_pkr,
                "max_radius": max_delivery_radius_km,
            },
        )
    ).scalar_one()

    cat_id = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_categories (seller_id, name_en, name_ur)
                VALUES (:sid, 'Vegetables', 'سبزیاں')
                RETURNING id
                """
            ),
            {"sid": sid},
        )
    ).scalar_one()

    lid = await _add_listing(
        session,
        seller_id=sid,
        category_id=cat_id,
        title_en="Tomato",
        price_pkr=price_pkr,
        stock_mode=stock_mode,
        stock_qty=stock_qty,
    )
    return sid, cat_id, lid


async def _add_listing(
    session: AsyncSession,
    *,
    seller_id: uuid.UUID,
    category_id: uuid.UUID,
    title_en: str = "Onion",
    price_pkr: Decimal = Decimal("80.00"),
    stock_mode: str = "NUMERICAL",
    stock_qty: Decimal | None = Decimal("5.000"),
    seller_is_available: bool = True,
    moderation_status: str = "ACTIVE",
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id,
                    title_en, title_ur, price_pkr, unit_type,
                    stock_mode, stock_qty, seller_is_available, moderation_status
                )
                VALUES (
                    :sid, :cid,
                    :title_en, 'سبزی', :price, 'kg',
                    :stock_mode, :stock_qty, :avail, :mod_status
                )
                RETURNING id
                """
            ),
            {
                "sid": seller_id,
                "cid": category_id,
                "title_en": title_en,
                "price": price_pkr,
                "stock_mode": stock_mode,
                "stock_qty": stock_qty,
                "avail": seller_is_available,
                "mod_status": moderation_status,
            },
        )
    ).scalar_one()


async def _seed_address(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    lat: float = 31.4110,
    lng: float = 73.1090,
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO public.user_addresses (
                    user_id, city_id, area_id, label, street_address, lat, lng
                )
                VALUES (:uid, :city_id, :area_id, 'Home', 'House 12', :lat, :lng)
                RETURNING id
                """
            ),
            {"uid": user_id, "city_id": city_id, "area_id": area_id, "lat": lat, "lng": lng},
        )
    ).scalar_one()


@pytest.mark.asyncio
async def test_cart_crud_live_availability_totals_and_clock(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    other_cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    seller_only_uid = await _seed_user(db_rollback_session, roles=("seller",))
    sid, cat_id, lid = await _seed_seller_with_listing(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        price_pkr=Decimal("120.50"),
        stock_mode="NUMERICAL",
        stock_qty=Decimal("5.000"),
        default_delivery_fee_pkr=Decimal("40.00"),
        min_order_amount_pkr=Decimal("200.00"),
    )
    unavail_lid = await _add_listing(
        db_rollback_session,
        seller_id=sid,
        category_id=cat_id,
        title_en="Unavailable Spinach",
        seller_is_available=False,
    )
    # Seed opening hours for Monday (dow=0): 09:00..18:00 Asia/Karachi
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time)
            VALUES (:sid, 0, '09:00', '18:00')
            """
        ),
        {"sid": sid},
    )

    h_cust = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(cust_uid))}"}
    h_other_cust = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(other_cust_uid))}"}
    h_seller_only = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(seller_only_uid))}"}

    # Monday 2026-12-14 07:00 UTC == 12:00 Asia/Karachi (OPEN)
    open_utc = datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc)
    app = _build_app(db_rollback_session, local_es256_keys, fixed_now=open_utc)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Role gate: seller-only without customer role -> 403 FORBIDDEN_ROLE on all 5 cart endpoints
        for method, path, body in (
            ("GET", "/api/v1/cart", None),
            ("PUT", "/api/v1/cart/items", {"listing_id": str(lid), "quantity": "1.000"}),
            ("DELETE", f"/api/v1/cart/items/{lid}", None),
            ("DELETE", "/api/v1/cart", None),
            ("POST", "/api/v1/cart/merge", {"items": []}),
        ):
            r = await client.request(method, path, headers=h_seller_only, json=body)
            assert r.status_code == 403, f"{method} {path} returned {r.status_code}"
            assert r.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # Unavailable listing on PUT /api/v1/cart/items -> 409 ITEM_UNAVAILABLE
        r = await client.put(
            "/api/v1/cart/items",
            headers=h_cust,
            json={"listing_id": str(unavail_lid), "quantity": "1.000"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "ITEM_UNAVAILABLE"

        # Empty cart -> 200
        r = await client.get("/api/v1/cart", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["items"] == []
        assert Decimal(r.json()["items_subtotal_pkr"]) == Decimal("0.00")

        # Invalid qty -> 422; missing listing -> 404; exceeding stock -> 409 INSUFFICIENT_STOCK
        assert (
            await client.put("/api/v1/cart/items", headers=h_cust, json={"listing_id": str(lid), "quantity": "0.0004"})
        ).status_code == 422
        assert (
            await client.put(
                "/api/v1/cart/items", headers=h_cust, json={"listing_id": str(uuid.uuid4()), "quantity": "1.000"}
            )
        ).status_code == 404

        r = await client.put(
            "/api/v1/cart/items",
            headers=h_cust,
            json={"listing_id": str(lid), "quantity": "6.000"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "INSUFFICIENT_STOCK"

        # Add 1.500 kg @ 120.50 = 180.75 (< 200 min_order)
        r = await client.put(
            "/api/v1/cart/items",
            headers=h_cust,
            json={"listing_id": str(lid), "quantity": "1.500"},
        )
        assert r.status_code == 200, r.text
        c = r.json()
        assert c["seller"]["is_currently_open"] is True
        assert c["seller"]["closed_reason_badge"] is None
        assert Decimal(c["items_subtotal_pkr"]) == Decimal("180.75")
        assert c["meets_min_order"] is False
        assert c["has_unavailable_items"] is False

        # Update to 2.000 kg -> 241.00 (>= 200 min_order)
        r = await client.put(
            "/api/v1/cart/items",
            headers=h_cust,
            json={"listing_id": str(lid), "quantity": "2.000"},
        )
        assert r.status_code == 200
        assert Decimal(r.json()["items_subtotal_pkr"]) == Decimal("241.00")
        assert r.json()["meets_min_order"] is True

        # Drop stock below cart qty (1.000 < 2.000) -> live availability flags reflect it
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET stock_qty = 1.000 WHERE id = :lid"),
            {"lid": lid},
        )
        r = await client.get("/api/v1/cart", headers=h_cust)
        assert r.status_code == 200
        item = r.json()["items"][0]
        assert item["effective_is_available"] is True
        assert item["is_quantity_available"] is False
        assert item["unavailable_reason"] == "INSUFFICIENT_STOCK"
        assert r.json()["has_unavailable_items"] is True

        # Switch mocked clock to 15:00 UTC == 20:00 Asia/Karachi (CLOSED)
        closed_utc = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
        app.dependency_overrides[get_utc_now] = lambda: closed_utc
        r = await client.get("/api/v1/cart", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["seller"]["is_currently_open"] is False
        assert r.json()["seller"]["closed_reason_badge"] == "OUTSIDE_OPENING_HOURS"

        # Cross-customer cart isolation: Customer B cannot delete Customer A's item or cart
        r = await client.delete(f"/api/v1/cart/items/{lid}", headers=h_other_cust)
        assert r.status_code == 404
        r = await client.delete("/api/v1/cart", headers=h_other_cust)
        assert r.status_code == 200
        # Customer A's cart is still intact
        r = await client.get("/api/v1/cart", headers=h_cust)
        assert r.status_code == 200
        assert len(r.json()["items"]) == 1

        # Delete item -> deletes empty cart header
        r = await client.delete(f"/api/v1/cart/items/{lid}", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["cart_id"] is None
        assert r.json()["items"] == []

        # Deleting again -> 404
        r = await client.delete(f"/api/v1/cart/items/{lid}", headers=h_cust)
        assert r.status_code == 404

        # DELETE /api/v1/cart is idempotent 200
        r = await client.delete("/api/v1/cart", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["items"] == []


@pytest.mark.asyncio
async def test_cart_single_seller_conflict_and_switch(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    sid_a, _, lid_a = await _seed_seller_with_listing(
        db_rollback_session, city_id=city_id, area_id=areas[0], shop_name_en="Alpha Sabzi"
    )
    sid_b, _, lid_b = await _seed_seller_with_listing(
        db_rollback_session, city_id=city_id, area_id=areas[0], shop_name_en="Beta Sabzi"
    )
    h_cust = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(cust_uid))}"}

    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r = await client.put(
            "/api/v1/cart/items",
            headers=h_cust,
            json={"listing_id": str(lid_a), "quantity": "1.000"},
        )
        assert r.status_code == 200
        assert r.json()["seller"]["id"] == str(sid_a)

        # Conflict without confirm_seller_switch -> 409 CART_SELLER_CONFLICT
        r = await client.put(
            "/api/v1/cart/items",
            headers=h_cust,
            json={"listing_id": str(lid_b), "quantity": "2.000", "confirm_seller_switch": False},
        )
        assert r.status_code == 409
        err = r.json()["error"]
        assert err["code"] == "CART_SELLER_CONFLICT"
        assert err["details"]["current_seller_id"] == str(sid_a)
        assert err["details"]["current_shop_name_en"] == "Alpha Sabzi"
        assert err["details"]["incoming_seller_id"] == str(sid_b)

        # With confirm_seller_switch=True -> replaces cart atomically
        r = await client.put(
            "/api/v1/cart/items",
            headers=h_cust,
            json={"listing_id": str(lid_b), "quantity": "2.000", "confirm_seller_switch": True},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["seller"]["id"] == str(sid_b)
        assert len(body["items"]) == 1
        assert body["items"][0]["listing_id"] == str(lid_b)


@pytest.mark.asyncio
async def test_cart_delivery_eligibility_and_address_ownership(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    other_uid = await _seed_user(db_rollback_session, roles=("customer",))
    sid, _, lid = await _seed_seller_with_listing(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        default_delivery_fee_pkr=Decimal("60.00"),
        max_delivery_radius_km=Decimal("3.00"),
        lat=31.4102,
        lng=73.1086,
    )
    # Seller serves areas[0] with override fee 35.00
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_service_areas (seller_id, area_id, delivery_fee_override_pkr)
            VALUES (:sid, :area_id, 35.00)
            """
        ),
        {"sid": sid, "area_id": areas[0]},
    )

    addr_ok = await _seed_address(
        db_rollback_session, user_id=cust_uid, city_id=city_id, area_id=areas[0], lat=31.4110, lng=73.1090
    )
    addr_far = await _seed_address(
        db_rollback_session, user_id=cust_uid, city_id=city_id, area_id=areas[0], lat=31.5000, lng=73.2000
    )
    addr_unserved = await _seed_address(
        db_rollback_session, user_id=cust_uid, city_id=city_id, area_id=areas[1], lat=31.4110, lng=73.1090
    )
    addr_other = await _seed_address(
        db_rollback_session, user_id=other_uid, city_id=city_id, area_id=areas[0], lat=31.4110, lng=73.1090
    )

    h_cust = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(cust_uid))}"}
    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (
            await client.put("/api/v1/cart/items", headers=h_cust, json={"listing_id": str(lid), "quantity": "1.000"})
        ).status_code == 200

        # Another user's address -> 403 RESOURCE_OWNERSHIP_DENIED
        r = await client.get(f"/api/v1/cart?address_id={addr_other}", headers=h_cust)
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Missing address -> 404
        r = await client.get(f"/api/v1/cart?address_id={uuid.uuid4()}", headers=h_cust)
        assert r.status_code == 404

        # Eligible address -> uses override fee 35.00
        r = await client.get(f"/api/v1/cart?address_id={addr_ok}", headers=h_cust)
        assert r.status_code == 200
        elig = r.json()["delivery_eligibility"]
        assert elig["delivery_eligible"] is True
        assert elig["pickup_eligible"] is True
        assert Decimal(elig["delivery_fee_pkr"]) == Decimal("35.00")
        assert Decimal(r.json()["delivery_fee_pkr"]) == Decimal("35.00")

        # Unserved area -> delivery_eligible=False, cart intact
        r = await client.get(f"/api/v1/cart?address_id={addr_unserved}", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["delivery_eligibility"]["delivery_eligible"] is False
        assert r.json()["delivery_eligibility"]["ineligible_reason"] == "AREA_NOT_SERVED"
        assert len(r.json()["items"]) == 1

        # Outside delivery radius -> delivery_eligible=False
        r = await client.get(f"/api/v1/cart?address_id={addr_far}", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["delivery_eligibility"]["delivery_eligible"] is False
        assert r.json()["delivery_eligibility"]["ineligible_reason"] == "OUTSIDE_DELIVERY_RADIUS"

        # PICKUP cart with ?address_id= keeps delivery_fee_pkr == 0.00
        assert (
            await client.put(
                "/api/v1/cart/items",
                headers=h_cust,
                json={"listing_id": str(lid), "quantity": "1.000", "fulfilment_type": "PICKUP"},
            )
        ).status_code == 200
        r = await client.get(f"/api/v1/cart?address_id={addr_ok}", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["fulfilment_type"] == "PICKUP"
        assert Decimal(r.json()["delivery_fee_pkr"]) == Decimal("0.00")
        assert r.json()["delivery_eligibility"]["delivery_eligible"] is True

        # Suspended seller -> delivery_eligible=False, ineligible_reason="SELLER_INACTIVE"
        await db_rollback_session.execute(
            text("UPDATE public.seller_profiles SET verification_status = 'SUSPENDED' WHERE id = :sid"),
            {"sid": sid},
        )
        r = await client.get(f"/api/v1/cart?address_id={addr_ok}", headers=h_cust)
        assert r.status_code == 200
        assert r.json()["delivery_eligibility"]["delivery_eligible"] is False
        assert r.json()["delivery_eligibility"]["ineligible_reason"] == "SELLER_INACTIVE"


@pytest.mark.asyncio
async def test_cart_merge_dedup_clamp_skip_and_conflict(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    sid_a, cat_a, lid_a1 = await _seed_seller_with_listing(
        db_rollback_session, city_id=city_id, area_id=areas[0], shop_name_en="Shop A", stock_qty=Decimal("5.000")
    )
    lid_a_unavail = await _add_listing(
        db_rollback_session,
        seller_id=sid_a,
        category_id=cat_a,
        title_en="Paused Item",
        seller_is_available=False,
    )
    lid_a_toggle = await _add_listing(
        db_rollback_session,
        seller_id=sid_a,
        category_id=cat_a,
        title_en="Toggle Coriander",
        stock_mode="TOGGLE",
        stock_qty=None,
    )
    sid_b, _, lid_b1 = await _seed_seller_with_listing(
        db_rollback_session, city_id=city_id, area_id=areas[0], shop_name_en="Shop B", stock_qty=Decimal("4.000")
    )

    h_cust = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(cust_uid))}"}
    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. Empty merge returns empty cart
        r = await client.post("/api/v1/cart/merge", headers=h_cust, json={"items": []})
        assert r.status_code == 200
        assert r.json()["cart"]["items"] == []

        # 2. Multi-seller payload -> 422
        r = await client.post(
            "/api/v1/cart/merge",
            headers=h_cust,
            json={
                "items": [
                    {"listing_id": str(lid_a1), "quantity": "1.000"},
                    {"listing_id": str(lid_b1), "quantity": "1.000"},
                ]
            },
        )
        assert r.status_code == 422

        # 3. Only unavailable items -> skipped, no empty cart header created
        r = await client.post(
            "/api/v1/cart/merge",
            headers=h_cust,
            json={"items": [{"listing_id": str(lid_a_unavail), "quantity": "1.000"}]},
        )
        assert r.status_code == 200
        assert r.json()["cart"]["cart_id"] is None
        assert len(r.json()["skipped_items"]) == 1
        assert r.json()["skipped_items"][0]["reason"] == "LISTING_UNAVAILABLE"

        # 4. Seed existing qty 2.000, then merge duplicate lid_a1 (2.000 + 2.500 = 4.500 -> total 6.500 clamped to 5.000) + skipped item
        assert (
            await client.put("/api/v1/cart/items", headers=h_cust, json={"listing_id": str(lid_a1), "quantity": "2.000"})
        ).status_code == 200

        r = await client.post(
            "/api/v1/cart/merge",
            headers=h_cust,
            json={
                "items": [
                    {"listing_id": str(lid_a1), "quantity": "2.000"},
                    {"listing_id": str(lid_a1), "quantity": "2.500"},
                    {"listing_id": str(lid_a_unavail), "quantity": "1.000"},
                ]
            },
        )
        assert r.status_code == 200, r.text
        m = r.json()
        assert len(m["skipped_items"]) == 1
        assert len(m["warnings"]) == 1
        assert m["warnings"][0]["code"] == "QUANTITY_CLAMPED_TO_STOCK"
        assert Decimal(m["warnings"][0]["requested_quantity"]) == Decimal("6.500")
        assert Decimal(m["warnings"][0]["applied_quantity"]) == Decimal("5.000")
        assert Decimal(m["cart"]["items"][0]["quantity"]) == Decimal("5.000")

        # 4b. TOGGLE listing NUMERIC(10,3) overflow (> 9999999.999) returns 422 VALIDATION_ERROR (not 500)
        r = await client.post(
            "/api/v1/cart/merge",
            headers=h_cust,
            json={
                "items": [
                    {"listing_id": str(lid_a_toggle), "quantity": "6000000.000"},
                    {"listing_id": str(lid_a_toggle), "quantity": "5000000.000"},
                ]
            },
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"

        assert (
            await client.put(
                "/api/v1/cart/items",
                headers=h_cust,
                json={"listing_id": str(lid_a_toggle), "quantity": "6000000.000"},
            )
        ).status_code == 200
        r = await client.post(
            "/api/v1/cart/merge",
            headers=h_cust,
            json={"items": [{"listing_id": str(lid_a_toggle), "quantity": "5000000.000"}]},
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"

        # 5. Cross-seller merge: 409 without switch, 200 with confirm_seller_switch=True
        r = await client.post(
            "/api/v1/cart/merge",
            headers=h_cust,
            json={"items": [{"listing_id": str(lid_b1), "quantity": "1.000"}], "confirm_seller_switch": False},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "CART_SELLER_CONFLICT"

        r = await client.post(
            "/api/v1/cart/merge",
            headers=h_cust,
            json={
                "items": [{"listing_id": str(lid_b1), "quantity": "1.000"}],
                "confirm_seller_switch": True,
                "fulfilment_type": "PICKUP",
            },
        )
        assert r.status_code == 200
        assert r.json()["cart"]["seller"]["id"] == str(sid_b)
        assert r.json()["cart"]["fulfilment_type"] == "PICKUP"


@pytest.mark.asyncio
async def test_cart_write_rate_limit_allows_burst_edits(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    assert RATE_LIMIT_CART_WRITE == "120/minute"

    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    cust_uid = await _seed_user(db_rollback_session, roles=("customer",))
    _, _, lid = await _seed_seller_with_listing(
        db_rollback_session,
        city_id=city_id,
        area_id=areas[0],
        stock_mode="NUMERICAL",
        stock_qty=Decimal("50.000"),
    )
    h_cust = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(cust_uid))}"}
    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for step in range(1, 26):
            qty = f"{(step % 5) + 1}.000"
            r = await client.put(
                "/api/v1/cart/items",
                headers=h_cust,
                json={"listing_id": str(lid), "quantity": qty},
            )
            assert r.status_code == 200, f"Step {step} returned {r.status_code}: {r.text}"
            assert Decimal(r.json()["items"][0]["quantity"]) == Decimal(qty)
