"""Idempotent DEMO data seeder: test accounts for every role + sample shops/items.

Creates Supabase Auth users (service-role key, Auth admin only) and the matching
PostgreSQL rows (as `sabziwala_api_role`). Safe to re-run.

Usage (from repo root):
    python scripts/seed_demo_accounts.py
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path

import httpx
from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.db import create_db_engine, create_session_factory  # noqa: E402

PASSWORD = "Demo@12345"

# (email, full name, roles, seller shop spec or None)
USERS = [
    ("customer1@sabziwala.demo", "Demo Customer One", ["customer"], None),
    ("customer2@sabziwala.demo", "Demo Customer Two", ["customer"], None),
    ("seller1@sabziwala.demo", "Ali Raza", ["customer", "seller"],
     dict(en="Ali Fresh Sabzi", ur="علی فریش سبزی", area="Peoples Colony No. 1",
          status="VERIFIED_ACTIVE", phone="03001234501", fee=50,
          items=[("Potato", 80), ("Onion", 120), ("Tomato", 150), ("Spinach", 40)])),
    ("seller2@sabziwala.demo", "Bilal Ahmed", ["customer", "seller"],
     dict(en="Bilal Vegetable Mart", ur="بلال ویجیٹیبل مارٹ", area="Madina Town",
          status="VERIFIED_ACTIVE", phone="03001234502", fee=30,
          items=[("Potato", 85), ("Onion", 110), ("Carrot", 90), ("Okra", 200)])),
    ("seller3@sabziwala.demo", "Chaudhry Pending", ["customer", "seller"],
     dict(en="Pending Sabzi Corner", ur="پینڈنگ سبزی کارنر", area="Gulberg",
          status="PENDING_VERIFICATION", phone="03001234503", fee=0,
          items=[("Cabbage", 70)])),
    ("admin1@sabziwala.demo", "Demo Operational Admin", ["operational_admin"], None),
    ("superadmin@sabziwala.demo", "Demo Super Admin", ["super_admin"], None),
]


async def ensure_auth_user(client: httpx.AsyncClient, base: str, email: str, name: str) -> uuid.UUID:
    r = await client.post(
        f"{base}/auth/v1/admin/users",
        json={"email": email, "password": PASSWORD, "email_confirm": True,
              "user_metadata": {"full_name": name}},
    )
    if r.status_code in (200, 201):
        return uuid.UUID(r.json()["id"])
    # Already exists: find it and reset the password so credentials always match.
    page = 1
    while True:
        lr = await client.get(f"{base}/auth/v1/admin/users", params={"page": page, "per_page": 200})
        lr.raise_for_status()
        users = lr.json().get("users", [])
        for u in users:
            if (u.get("email") or "").lower() == email:
                uid = uuid.UUID(u["id"])
                await client.put(f"{base}/auth/v1/admin/users/{uid}",
                                 json={"password": PASSWORD, "email_confirm": True})
                return uid
        if len(users) < 200:
            break
        page += 1
    raise RuntimeError(f"Could not create or find auth user {email}: {r.status_code} {r.text}")


async def main() -> None:
    s = get_settings()
    key = s.SUPABASE_SERVICE_ROLE_KEY
    key = key.get_secret_value() if hasattr(key, "get_secret_value") else key
    base = s.SUPABASE_URL.rstrip("/")
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}

    ids: dict[str, uuid.UUID] = {}
    async with httpx.AsyncClient(headers=headers, timeout=30) as client:
        for email, name, _, _ in USERS:
            ids[email] = await ensure_auth_user(client, base, email, name)

    engine = create_db_engine(s)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            async with session.begin():
                city_id = (await session.execute(text(
                    "SELECT id FROM public.cities WHERE slug='faisalabad'"))).scalar_one()
                for email, name, roles, shop in USERS:
                    uid = ids[email]
                    await session.execute(text("""
                        INSERT INTO public.user_profiles (id, full_name, email, contact_phone, preferred_language)
                        VALUES (:uid, :name, :email, :phone, 'en')
                        ON CONFLICT (id) DO UPDATE SET full_name = EXCLUDED.full_name,
                            email = EXCLUDED.email, updated_at = NOW()"""),
                        {"uid": uid, "name": name, "email": email,
                         "phone": (shop or {}).get("phone", "03009990000")})
                    for role in roles:
                        await session.execute(text("""
                            INSERT INTO public.user_roles (user_id, role, granted_by)
                            VALUES (:uid, :role, :uid)
                            ON CONFLICT (user_id, role) WHERE revoked_at IS NULL DO NOTHING"""),
                            {"uid": uid, "role": role})
                    if shop:
                        await seed_shop(session, uid, city_id, shop)
                # A saved address for customer1
                area = (await session.execute(text(
                    "SELECT id, centroid_lat, centroid_lng FROM public.faisalabad_areas "
                    "WHERE city_id=:c AND name_en='Peoples Colony No. 1'"), {"c": city_id})).one()
                cid = ids["customer1@sabziwala.demo"]
                exists = (await session.execute(text(
                    "SELECT 1 FROM public.user_addresses WHERE user_id=:u AND deleted_at IS NULL"),
                    {"u": cid})).first()
                if not exists:
                    await session.execute(text("""
                        INSERT INTO public.user_addresses
                          (user_id, city_id, area_id, label, street_address, lat, lng, is_default)
                        VALUES (:u, :c, :a, 'Home', 'House 12, Street 4', :lat, :lng, TRUE)"""),
                        {"u": cid, "c": city_id, "a": area.id, "lat": area.centroid_lat,
                         "lng": area.centroid_lng})
    finally:
        await engine.dispose()

    print("\nDEMO ACCOUNTS (password for all):", PASSWORD)
    for email, name, roles, _ in USERS:
        print(f"  {email:30} {'+'.join(roles)}")


async def seed_shop(session, uid, city_id, shop) -> None:
    area = (await session.execute(text(
        "SELECT id, centroid_lat, centroid_lng FROM public.faisalabad_areas "
        "WHERE city_id=:c AND name_en=:n"), {"c": city_id, "n": shop["area"]})).one()
    sid = (await session.execute(text("""
        INSERT INTO public.seller_profiles
          (user_id, city_id, area_id, shop_name_en, shop_name_ur, owner_full_name, contact_phone,
           shop_address, lat, lng, verification_status, default_delivery_fee_pkr, min_order_amount_pkr)
        VALUES (:u, :c, :a, :en, :ur, :owner, :phone, :addr, :lat, :lng, :st, :fee, 100)
        ON CONFLICT (user_id) DO UPDATE SET verification_status = EXCLUDED.verification_status,
            shop_name_en = EXCLUDED.shop_name_en, updated_at = NOW()
        RETURNING id"""),
        {"u": uid, "c": city_id, "a": area.id, "en": shop["en"], "ur": shop["ur"],
         "owner": shop["en"] + " Owner", "phone": shop["phone"],
         "addr": f"Shop 1, Main Bazaar, {shop['area']}", "lat": area.centroid_lat,
         "lng": area.centroid_lng, "st": shop["status"], "fee": shop["fee"]})).scalar_one()

    if not (await session.execute(text(
            "SELECT 1 FROM public.seller_opening_hours WHERE seller_id=:s LIMIT 1"), {"s": sid})).first():
        for dow in range(7):
            await session.execute(text(
                "INSERT INTO public.seller_opening_hours (seller_id, day_of_week, open_time, close_time) "
                "VALUES (:s, :d, '00:00', '23:59')"), {"s": sid, "d": dow})
    await session.execute(text(
        "INSERT INTO public.seller_service_areas (seller_id, area_id) "
        "SELECT :s, id FROM public.faisalabad_areas WHERE city_id=:c "
        "ON CONFLICT DO NOTHING"), {"s": sid, "c": city_id})

    cat = (await session.execute(text(
        "SELECT id FROM public.seller_categories WHERE seller_id=:s AND LOWER(name_en)='vegetables' "
        "AND deleted_at IS NULL"), {"s": sid})).scalar_one_or_none()
    if cat is None:
        cat = (await session.execute(text(
            "INSERT INTO public.seller_categories (seller_id, name_en, name_ur) "
            "VALUES (:s, 'Vegetables', 'سبزیاں') RETURNING id"), {"s": sid})).scalar_one()
    mk = (await session.execute(text(
        "SELECT id FROM public.marketplace_categories WHERE slug='vegetables'"))).scalar_one()

    for name, price in shop["items"]:
        gp = (await session.execute(text(
            "SELECT id, canonical_name_ur, default_unit_type, current_version "
            "FROM public.global_products WHERE canonical_name_en=:n"), {"n": name})).one()
        if (await session.execute(text(
                "SELECT 1 FROM public.seller_listings WHERE seller_id=:s AND global_product_id=:g "
                "AND deleted_at IS NULL"), {"s": sid, "g": gp.id})).first():
            continue
        await session.execute(text("""
            INSERT INTO public.seller_listings
              (seller_id, global_product_id, acknowledged_global_version, seller_category_id,
               marketplace_category_id, title_en, title_ur, price_pkr, unit_type,
               stock_mode, stock_qty)
            VALUES (:s, :g, :v, :cat, :mk, :en, :ur, :p, :unit, 'NUMERICAL', 50)"""),
            {"s": sid, "g": gp.id, "v": gp.current_version, "cat": cat, "mk": mk, "en": name,
             "ur": gp.canonical_name_ur, "p": price, "unit": gp.default_unit_type})


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
