"""Integration tests for Geography & Public Guest Discovery endpoints (`06` §4)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.discovery import get_utc_now
from app.core.db import get_db
from app.main import create_app
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client

# Deterministic Monday 10:00 Asia/Karachi = Monday 05:00 UTC (2026-12-14 is a Monday)
FIXED_MONDAY_10AM_PKT_UTC = datetime(2026, 12, 14, 5, 0, 0, tzinfo=timezone.utc)


def _build_app(
    session: AsyncSession,
    keys: LocalES256Keys,
    *,
    now_utc: datetime = FIXED_MONDAY_10AM_PKT_UTC,
) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_utc_now] = lambda: now_utc
    return app


async def _get_fsd_seed(session: AsyncSession) -> tuple[uuid.UUID, dict[str, uuid.UUID], uuid.UUID, uuid.UUID]:
    """Fetch seeded Faisalabad city_id, areas by name_en, Vegetables category, and Potato global product."""
    city_id = (
        await session.execute(text("SELECT id FROM public.cities WHERE slug = 'faisalabad' LIMIT 1"))
    ).scalar_one()
    area_rows = (
        await session.execute(
            text("SELECT id, name_en FROM public.faisalabad_areas WHERE city_id = :cid AND is_active = TRUE"),
            {"cid": city_id},
        )
    ).mappings().all()
    areas = {str(r["name_en"]): r["id"] for r in area_rows}
    veg_cat_id = (
        await session.execute(
            text("SELECT id FROM public.marketplace_categories WHERE slug = 'vegetables' LIMIT 1")
        )
    ).scalar_one()
    potato_gp_id = (
        await session.execute(
            text("SELECT id FROM public.global_products WHERE canonical_name_en = 'Potato' LIMIT 1")
        )
    ).scalar_one()
    return city_id, areas, veg_cat_id, potato_gp_id


async def _seed_seller(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    shop_name_en: str,
    shop_name_ur: str,
    lat: float,
    lng: float,
    verification_status: str = "VERIFIED_ACTIVE",
    is_manually_open: bool = True,
    vacation_start_date: date | None = None,
    vacation_end_date: date | None = None,
    pickup_enabled: bool = True,
    delivery_enabled: bool = True,
    max_delivery_radius_km: float | None = None,
    default_delivery_fee_pkr: Decimal = Decimal("50.00"),
    min_order_amount_pkr: Decimal | None = Decimal("200.00"),
    open_monday: bool = True,
    service_area_ids: list[tuple[uuid.UUID, Decimal | None]] | None = None,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Insert a user_profile + seller_profile + seller_category + optional hours/service areas."""
    user_id = uuid.uuid4()
    seller_id = uuid.uuid4()
    cat_id = uuid.uuid4()

    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (id, full_name, email, contact_phone)
            VALUES (:uid, :name, :email, '+923001112222')
            """
        ),
        {"uid": user_id, "name": f"Owner {shop_name_en}", "email": f"{user_id}@test.local"},
    )
    await session.execute(
        text(
            """
            INSERT INTO public.seller_profiles (
                id, user_id, city_id, area_id, shop_name_en, shop_name_ur,
                owner_full_name, contact_phone, shop_address, lat, lng,
                verification_status, is_manually_open,
                vacation_start_date, vacation_end_date,
                pickup_enabled, delivery_enabled, max_delivery_radius_km,
                default_delivery_fee_pkr, min_order_amount_pkr
            )
            VALUES (
                :sid, :uid, :cid, :aid, :name_en, :name_ur,
                'Shop Owner', '+923001112222', 'Main Bazar Street 1', :lat, :lng,
                :vstatus, :manual_open,
                :vac_start, :vac_end,
                :pickup, :delivery, :max_rad,
                :def_fee, :min_ord
            )
            """
        ),
        {
            "sid": seller_id,
            "uid": user_id,
            "cid": city_id,
            "aid": area_id,
            "name_en": shop_name_en,
            "name_ur": shop_name_ur,
            "lat": lat,
            "lng": lng,
            "vstatus": verification_status,
            "manual_open": is_manually_open,
            "vac_start": vacation_start_date,
            "vac_end": vacation_end_date,
            "pickup": pickup_enabled,
            "delivery": delivery_enabled,
            "max_rad": max_delivery_radius_km,
            "def_fee": default_delivery_fee_pkr,
            "min_ord": min_order_amount_pkr,
        },
    )
    await session.execute(
        text(
            """
            INSERT INTO public.seller_categories (id, seller_id, name_en, name_ur, display_order)
            VALUES (:cat_id, :sid, 'Fresh Vegetables', 'تازہ سبزیاں', 1)
            """
        ),
        {"cat_id": cat_id, "sid": seller_id},
    )
    if open_monday:
        await session.execute(
            text(
                """
                INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time)
                VALUES (:sid, 0, :open_t, :close_t)
                """
            ),
            {"sid": seller_id, "open_t": time(8, 0), "close_t": time(20, 0)},
        )
    for sa_id, fee_override in service_area_ids or []:
        await session.execute(
            text(
                """
                INSERT INTO public.seller_service_areas (seller_id, area_id, delivery_fee_override_pkr)
                VALUES (:sid, :aid, :fee)
                """
            ),
            {"sid": seller_id, "aid": sa_id, "fee": fee_override},
        )
    return user_id, seller_id, cat_id


async def test_cities_and_areas_list_seeded_faisalabad(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r_cities = await client.get("/api/v1/cities")
        assert r_cities.status_code == 200
        cities = r_cities.json()["items"]
        fsd = next((c for c in cities if c["slug"] == "faisalabad"), None)
        assert fsd is not None
        assert fsd["timezone"] == "Asia/Karachi"

        r_areas = await client.get(f"/api/v1/cities/{fsd['id']}/areas")
        assert r_areas.status_code == 200
        areas = r_areas.json()["items"]
        assert len(areas) >= 8
        assert any(a["name_en"] == "D-Ground" for a in areas)

        r_missing = await client.get(f"/api/v1/cities/{uuid.uuid4()}/areas")
        assert r_missing.status_code == 404
        assert r_missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


async def test_locations_snap_within_and_outside_threshold(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    app = _build_app(db_rollback_session, local_es256_keys)
    city_id, _, _, _ = await _get_fsd_seed(db_rollback_session)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Right next to Madina Town (31.4227, 73.1180)
        r_near = await client.post(
            "/api/v1/locations/snap",
            json={"city_id": str(city_id), "lat": 31.4230, "lng": 73.1182},
        )
        assert r_near.status_code == 200
        body_near = r_near.json()
        assert body_near["snapped"] is True
        assert body_near["area"]["name_en"] == "Madina Town"
        assert body_near["area"]["distance_km"] < 1.0

        # Far away (Lahore ~120 km away) -> snapped=False, nearest_area still reported
        r_far = await client.post(
            "/api/v1/locations/snap",
            json={"city_id": str(city_id), "lat": 31.5204, "lng": 74.3587},
        )
        assert r_far.status_code == 200
        body_far = r_far.json()
        assert body_far["snapped"] is False
        assert body_far["area"] is None
        assert body_far["nearest_area"] is not None
        assert body_far["nearest_area"]["distance_km"] > body_far["threshold_km"]


async def test_discovery_shops_two_tier_open_first_haversine_and_pickup_radius(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas, _, _ = await _get_fsd_seed(db_rollback_session)
    d_ground = areas["D-Ground"]
    madina = areas["Madina Town"]

    # Reference customer location: D-Ground (31.4102, 73.1086)
    # 1. Closed shop very close (0.05 km) -> Tier 2
    _, closed_near_id, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=d_ground,
        shop_name_en="Closed Near Sabzi",
        shop_name_ur="بند قریب سبزی",
        lat=31.4105,
        lng=73.1088,
        is_manually_open=False,
        service_area_ids=[(d_ground, Decimal("40.00"))],
    )
    # 2. Open shop slightly further (1.5 km) -> Tier 1 (must rank ABOVE Closed Near!)
    _, open_farther_id, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=madina,
        shop_name_en="Open Madina Sabzi",
        shop_name_ur="کھلی مدینہ سبزی",
        lat=31.4227,
        lng=73.1180,
        is_manually_open=True,
        service_area_ids=[(d_ground, Decimal("60.00"))],
    )
    # 3. Unverified shop right next door -> MUST NOT APPEAR
    await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=d_ground,
        shop_name_en="Pending Unverified Shop",
        shop_name_ur="زیر التواء دکان",
        lat=31.4102,
        lng=73.1086,
        verification_status="PENDING_VERIFICATION",
        service_area_ids=[(d_ground, None)],
    )
    # 4. Pickup shop 14 km away (outside 10km default, inside 25km city_wide)
    _, far_pickup_id, _ = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=madina,
        shop_name_en="Far Pickup Farm",
        shop_name_ur="دور فارم",
        lat=31.5350,
        lng=73.1086,
        delivery_enabled=False,
        pickup_enabled=True,
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Missing area_id for DELIVERY -> 422
        r_bad = await client.get(
            "/api/v1/discovery/shops",
            params={"city_id": str(city_id), "fulfilment_type": "DELIVERY", "lat": 31.4102, "lng": 73.1086},
        )
        assert r_bad.status_code == 422
        assert r_bad.json()["error"]["code"] == "VALIDATION_ERROR"

        # Limit > 20 rejected
        r_cap = await client.get(
            "/api/v1/discovery/shops",
            params={
                "city_id": str(city_id),
                "fulfilment_type": "DELIVERY",
                "area_id": str(d_ground),
                "lat": 31.4102,
                "lng": 73.1086,
                "limit": 21,
            },
        )
        assert r_cap.status_code == 422

        # DELIVERY discovery: Open shop first, Closed Near second, Pending excluded
        r_deliv = await client.get(
            "/api/v1/discovery/shops",
            params={
                "city_id": str(city_id),
                "fulfilment_type": "DELIVERY",
                "area_id": str(d_ground),
                "lat": 31.4102,
                "lng": 73.1086,
            },
        )
        assert r_deliv.status_code == 200
        body = r_deliv.json()
        ids = [item["seller_id"] for item in body["items"]]
        assert ids == [str(open_farther_id), str(closed_near_id)]
        assert body["items"][0]["is_currently_open"] is True
        assert body["items"][0]["closed_reason_badge"] is None
        assert Decimal(body["items"][0]["delivery_fee_pkr"]) == Decimal("60.00")
        assert body["items"][1]["is_currently_open"] is False
        assert body["items"][1]["closed_reason_badge"] == "MANUALLY_CLOSED"

        # PICKUP default (10 km): excludes far_pickup_id (~13.9 km)
        r_pick_default = await client.get(
            "/api/v1/discovery/shops",
            params={"city_id": str(city_id), "fulfilment_type": "PICKUP", "lat": 31.4102, "lng": 73.1086},
        )
        assert r_pick_default.status_code == 200
        default_ids = [item["seller_id"] for item in r_pick_default.json()["items"]]
        assert str(far_pickup_id) not in default_ids

        # PICKUP city_wide=true (25 km): includes far_pickup_id
        r_pick_wide = await client.get(
            "/api/v1/discovery/shops",
            params={
                "city_id": str(city_id),
                "fulfilment_type": "PICKUP",
                "lat": 31.4102,
                "lng": 73.1086,
                "city_wide": "true",
            },
        )
        assert r_pick_wide.status_code == 200
        wide_ids = [item["seller_id"] for item in r_pick_wide.json()["items"]]
        assert str(far_pickup_id) in wide_ids


async def test_shop_detail_listings_search_compare_and_reviews(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas, veg_cat_id, potato_gp_id = await _get_fsd_seed(db_rollback_session)
    d_ground = areas["D-Ground"]

    _, seller_a_id, cat_a_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=d_ground,
        shop_name_en="Bismillah Sabzi",
        shop_name_ur="بسم اللہ سبزی",
        lat=31.4105,
        lng=73.1088,
        service_area_ids=[(d_ground, Decimal("30.00"))],
    )
    _, seller_b_id, cat_b_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=d_ground,
        shop_name_en="Madina Fresh Mart",
        shop_name_ur="مدینہ فریش مارٹ",
        lat=31.4120,
        lng=73.1100,
        service_area_ids=[(d_ground, Decimal("50.00"))],
    )

    # Seller A: Potato 500g @ 80 PKR -> normalized 160/kg (available, numerical stock=5)
    listing_a_id = uuid.uuid4()
    # Seller A: Zero-stock Potato (must have effective_is_available=False and be excluded from compare)
    listing_a_oos_id = uuid.uuid4()
    # Seller A: Custom-unit Potato (excluded from compare because normalized_base_unit IS NULL)
    listing_a_custom_id = uuid.uuid4()
    # Seller B: Potato 1kg @ 140 PKR -> normalized 140/kg (cheaper than Seller A!)
    listing_b_id = uuid.uuid4()

    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.seller_listings (
                id, seller_id, global_product_id, seller_category_id, marketplace_category_id,
                title_en, title_ur, price_pkr, unit_type, custom_unit_label,
                stock_mode, stock_qty, seller_is_available
            )
            VALUES
                (:la, :sa, :gp, :ca, :mc, 'Fresh Potato 500g', 'تازہ آلو 500 گرام', 80.00, '500g', NULL, 'NUMERICAL', 5.000, TRUE),
                (:la_oos, :sa, :gp, :ca, :mc, 'Old Potato', 'پرانا آلو', 50.00, 'kg', NULL, 'NUMERICAL', 0.000, TRUE),
                (:la_cust, :sa, :gp, :ca, :mc, 'Potato Basket', 'آلو ٹوکری', 200.00, 'custom', 'basket', 'TOGGLE', NULL, TRUE),
                (:lb, :sb, :gp, :cb, :mc, 'Farm Potato 1kg', 'فارم آلو 1 کلو', 140.00, 'kg', NULL, 'TOGGLE', NULL, TRUE)
            """
        ),
        {
            "la": listing_a_id,
            "la_oos": listing_a_oos_id,
            "la_cust": listing_a_custom_id,
            "lb": listing_b_id,
            "sa": seller_a_id,
            "sb": seller_b_id,
            "gp": potato_gp_id,
            "ca": cat_a_id,
            "cb": cat_b_id,
            "mc": veg_cat_id,
        },
    )

    # Seed one PUBLISHED review and one HIDDEN_BY_ADMIN review for Seller A
    cust_id = uuid.uuid4()
    order_pub_id = uuid.uuid4()
    order_hid_id = uuid.uuid4()
    await db_rollback_session.execute(
        text("INSERT INTO public.user_profiles (id, full_name, email) VALUES (:uid, 'Ali Reviewer', :em)"),
        {"uid": cust_id, "em": f"{cust_id}@test.local"},
    )
    for oid, onum in ((order_pub_id, f"ORD-{uuid.uuid4().hex[:8]}"), (order_hid_id, f"ORD-{uuid.uuid4().hex[:8]}")):
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.orders (
                    id, order_number, customer_id, seller_id, city_id, idempotency_key,
                    order_status, payment_status, delivery_status,
                    fulfilment_type, schedule_type,
                    items_subtotal_pkr, delivery_fee_pkr, platform_fee_pkr, total_cod_due_pkr
                )
                VALUES (
                    :oid, :onum, :cid, :sid, :city_id, :ikey,
                    'COMPLETED', 'COD_COLLECTED', 'HANDED_OVER',
                    'PICKUP', 'IMMEDIATE',
                    140.00, 0.00, 0.00, 140.00
                )
                """
            ),
            {"oid": oid, "onum": onum, "cid": cust_id, "sid": seller_a_id, "city_id": city_id, "ikey": str(oid)},
        )
    await db_rollback_session.execute(
        text(
            """
            INSERT INTO public.reviews (order_id, customer_id, seller_id, rating, comment_text, moderation_status)
            VALUES
                (:opub, :cid, :sid, 5, 'Very fresh!', 'PUBLISHED'),
                (:ohid, :cid, :sid, 1, 'Hidden spam', 'HIDDEN_BY_ADMIN')
            """
        ),
        {"opub": order_pub_id, "ohid": order_hid_id, "cid": cust_id, "sid": seller_a_id},
    )
    await db_rollback_session.execute(
        text("UPDATE public.seller_profiles SET rating_count = 1, rating_sum = 5 WHERE id = :sid"),
        {"sid": seller_a_id},
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. Shop detail
        r_detail = await client.get(
            f"/api/v1/discovery/shops/{seller_a_id}",
            params={"lat": 31.4102, "lng": 73.1086, "area_id": str(d_ground)},
        )
        assert r_detail.status_code == 200
        detail = r_detail.json()
        assert detail["shop_name_en"] == "Bismillah Sabzi"
        assert detail["is_currently_open"] is True
        assert Decimal(detail["effective_delivery_fee_pkr"]) == Decimal("30.00")
        assert len(detail["opening_hours"]) == 1
        assert len(detail["service_areas"]) == 1
        assert len(detail["seller_categories"]) == 1
        assert "contact_phone" not in detail  # Phone privacy on public discovery

        # 2. Shop listings
        r_list = await client.get(f"/api/v1/discovery/shops/{seller_a_id}/listings")
        assert r_list.status_code == 200
        listings = r_list.json()["items"]
        assert len(listings) == 3
        by_id = {item["id"]: item for item in listings}
        assert by_id[str(listing_a_id)]["effective_is_available"] is True
        assert by_id[str(listing_a_oos_id)]["effective_is_available"] is False

        # 3. Bilingual search using Roman Urdu alias ("aloo")
        r_search = await client.get(
            "/api/v1/discovery/search",
            params={
                "q": "aloo",
                "city_id": str(city_id),
                "fulfilment_type": "DELIVERY",
                "area_id": str(d_ground),
                "lat": 31.4102,
                "lng": 73.1086,
            },
        )
        assert r_search.status_code == 200
        search_listing_ids = {item["id"] for item in r_search.json()["listings"]["items"]}
        assert str(listing_a_id) in search_listing_ids
        assert str(listing_b_id) in search_listing_ids

        # 4. Global product price compare: Seller B (140/kg) before Seller A (160/kg), OOS & custom excluded
        r_cmp = await client.get(
            f"/api/v1/discovery/global-products/{potato_gp_id}/compare",
            params={
                "city_id": str(city_id),
                "fulfilment_type": "DELIVERY",
                "area_id": str(d_ground),
                "lat": 31.4102,
                "lng": 73.1086,
            },
        )
        assert r_cmp.status_code == 200
        cmp_items = r_cmp.json()["items"]
        assert [i["listing_id"] for i in cmp_items] == [str(listing_b_id), str(listing_a_id)]
        assert Decimal(cmp_items[0]["normalized_unit_price_pkr"]) == Decimal("140.0000")
        assert Decimal(cmp_items[1]["normalized_unit_price_pkr"]) == Decimal("160.0000")

        # 5. Shop reviews: PUBLISHED only + rating summary
        r_rev = await client.get(f"/api/v1/discovery/shops/{seller_a_id}/reviews")
        assert r_rev.status_code == 200
        rev_body = r_rev.json()
        assert rev_body["total"] == 1
        assert rev_body["rating_count"] == 1
        assert rev_body["avg_rating"] == 5.0
        assert rev_body["items"][0]["comment_text"] == "Very fresh!"
        assert rev_body["items"][0]["reviewer_display_name"] == "Ali Reviewer"


async def test_guest_discovery_rate_limit_60_per_minute(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, _, _, _ = await _get_fsd_seed(db_rollback_session)
    app = _build_app(db_rollback_session, local_es256_keys)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for _ in range(60):
            r = await client.post(
                "/api/v1/locations/snap",
                json={"city_id": str(city_id), "lat": 31.4227, "lng": 73.1180},
            )
            assert r.status_code == 200
        r_61 = await client.post(
            "/api/v1/locations/snap",
            json={"city_id": str(city_id), "lat": 31.4227, "lng": 73.1180},
        )
        assert r_61.status_code == 429
        assert r_61.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in r_61.headers
