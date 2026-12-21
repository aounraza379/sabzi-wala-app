"""Integration & unit tests for Seller Shop Photo (`shop_image_path` / `shop_image_url`)."""

from __future__ import annotations

import uuid

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.seller import get_shop_image_upload_url_creator
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.main import create_app
from app.services.anonymization import execute_anonymization_tx
from app.services.storage import (
    MAX_VERIFICATION_DOC_BYTES,
    SHOP_IMAGES_BUCKET,
    SIGNED_UPLOAD_EXPIRES_SECONDS,
    SignedUploadUrlResult,
    build_public_shop_image_url,
    build_shop_image_path,
    validate_owned_shop_image_path,
)
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


def _build_app(session: AsyncSession, keys: LocalES256Keys) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    async def _fake_shop_image_upload_creator(
        storage_path: str, settings: Settings
    ) -> SignedUploadUrlResult:
        base_url = (settings.SUPABASE_URL or "https://mock.supabase.local").strip().rstrip("/")
        return SignedUploadUrlResult(
            bucket=SHOP_IMAGES_BUCKET,
            storage_path=storage_path,
            upload_url=f"{base_url}/storage/v1/object/upload/sign/{SHOP_IMAGES_BUCKET}/{storage_path}?token=shoptok",
            token="shoptok",
            expires_in_seconds=SIGNED_UPLOAD_EXPIRES_SECONDS,
        )

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_shop_image_upload_url_creator] = (
        lambda: _fake_shop_image_upload_creator
    )
    return app


async def _seed_user(
    session: AsyncSession,
    *,
    roles: tuple[str, ...] = ("customer",),
    full_name: str = "Shop Image User",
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


async def _get_fsd_city_and_area(session: AsyncSession) -> tuple[uuid.UUID, uuid.UUID, float, float]:
    row = (
        await session.execute(
            text(
                """
                SELECT c.id AS city_id, a.id AS area_id, a.centroid_lat, a.centroid_lng
                FROM public.cities c
                JOIN public.faisalabad_areas a ON a.city_id = c.id
                WHERE c.slug = 'faisalabad' AND a.is_active = TRUE
                ORDER BY a.name_en ASC
                LIMIT 1
                """
            )
        )
    ).mappings().one()
    return (
        row["city_id"],
        row["area_id"],
        float(row["centroid_lat"]),
        float(row["centroid_lng"]),
    )


async def _seed_seller(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    lat: float,
    lng: float,
    shop_name_en: str | None = None,
    verification_status: str = "VERIFIED_ACTIVE",
) -> tuple[uuid.UUID, uuid.UUID]:
    uid = await _seed_user(session, roles=("customer", "seller"), full_name="Shop Photo Seller")
    unique_shop = shop_name_en or f"PhotoShop-{uuid.uuid4().hex[:8]}"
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
                    is_manually_open,
                    pickup_enabled, delivery_enabled,
                    default_delivery_fee_pkr
                )
                VALUES (
                    :uid, :city_id, :area_id,
                    :shop_name_en, 'فوٹو شاپ',
                    'Shop Owner', '+923001234567', 'Street 1, Faisalabad',
                    :lat, :lng,
                    :status,
                    TRUE,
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
                "shop_name_en": unique_shop,
                "lat": lat,
                "lng": lng,
                "status": verification_status,
            },
        )
    ).scalar_one()

    await session.execute(
        text(
            """
            INSERT INTO public.seller_service_areas (seller_id, area_id)
            VALUES (:sid, :area_id)
            ON CONFLICT DO NOTHING
            """
        ),
        {"sid": sid, "area_id": area_id},
    )
    return uid, sid


# ---------------------------------------------------------------------------
# Unit tests for storage helpers
# ---------------------------------------------------------------------------


def test_shop_image_storage_helpers() -> None:
    uid = uuid.uuid4()
    other_uid = uuid.uuid4()
    path = build_shop_image_path(uid, "image/webp")
    assert path.startswith(f"shops/{uid}/")
    assert path.endswith(".webp")
    assert validate_owned_shop_image_path(uid, f"  {path}  ") == path

    for bad_path in (
        f"shops/{other_uid}/photo.jpg",
        f"shops/{uid}/../{other_uid}/photo.jpg",
        f"shops/{uid}/nested/photo.jpg",
        f"shops\\{uid}\\photo.jpg",
        f"/shops/{uid}/photo.jpg",
        "sellers/foo/photo.jpg",
    ):
        with pytest.raises(AppError) as exc_info:
            validate_owned_shop_image_path(uid, bad_path)
        assert exc_info.value.status_code == 422
        assert exc_info.value.code == "VALIDATION_ERROR"

    cfg = get_settings().model_copy(update={"SUPABASE_URL": "https://proj.supabase.co/"})
    assert (
        build_public_shop_image_url(path, settings=cfg)
        == f"https://proj.supabase.co/storage/v1/object/public/shop-images/{path}"
    )
    assert build_public_shop_image_url(None, settings=cfg) is None
    assert build_public_shop_image_url("  ", settings=cfg) is None
    assert build_public_shop_image_url("../etc/passwd", settings=cfg) is None

    empty_cfg = get_settings().model_copy(update={"SUPABASE_URL": ""})
    assert build_public_shop_image_url(path, settings=empty_cfg) is None


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_shop_image_upload_url_happy_and_validation_and_role_gate(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id, lat, lng = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, _ = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, lat=lat, lng=lng
    )
    customer_uid = await _seed_user(db_rollback_session, roles=("customer",))

    app = _build_app(db_rollback_session, local_es256_keys)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        seller_headers = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(seller_uid))}"}
        customer_headers = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(customer_uid))}"}

        # Happy path
        resp = await client.post(
            "/api/v1/seller/profile/image-upload-url",
            headers=seller_headers,
            json={"mime_type": "image/jpeg", "file_size_bytes": 120_000},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["bucket"] == SHOP_IMAGES_BUCKET
        assert data["storage_path"].startswith(f"shops/{seller_uid}/")
        assert data["storage_path"].endswith(".jpg")
        assert data["token"] == "shoptok"
        assert data["expires_in_seconds"] == SIGNED_UPLOAD_EXPIRES_SECONDS

        # Invalid MIME -> 413
        bad_mime = await client.post(
            "/api/v1/seller/profile/image-upload-url",
            headers=seller_headers,
            json={"mime_type": "application/pdf", "file_size_bytes": 1000},
        )
        assert bad_mime.status_code == 413
        assert bad_mime.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

        # > 2 MB -> 413
        too_big = await client.post(
            "/api/v1/seller/profile/image-upload-url",
            headers=seller_headers,
            json={
                "mime_type": "image/png",
                "file_size_bytes": MAX_VERIFICATION_DOC_BYTES + 1,
            },
        )
        assert too_big.status_code == 413
        assert too_big.json()["error"]["code"] == "FILE_TOO_LARGE"

        # Customer (non-seller) -> 403
        cust_resp = await client.post(
            "/api/v1/seller/profile/image-upload-url",
            headers=customer_headers,
            json={"mime_type": "image/jpeg", "file_size_bytes": 1000},
        )
        assert cust_resp.status_code == 403


@pytest.mark.asyncio
async def test_patch_and_get_shop_image_and_discovery_surfaces(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, area_id, lat, lng = await _get_fsd_city_and_area(db_rollback_session)
    unique_shop_name = f"SabziPhotoShop-{uuid.uuid4().hex[:8]}"
    seller_uid, seller_id = await _seed_seller(
        db_rollback_session,
        city_id=city_id,
        area_id=area_id,
        lat=lat,
        lng=lng,
        shop_name_en=unique_shop_name,
    )
    other_seller_uid, _ = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, lat=lat, lng=lng
    )

    app = _build_app(db_rollback_session, local_es256_keys)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = {"Authorization": f"Bearer {local_es256_keys.mint_token(sub=str(seller_uid))}"}

        # Reject another seller's path
        other_resp = await client.patch(
            "/api/v1/seller/profile",
            headers=headers,
            json={"shop_image_path": f"shops/{other_seller_uid}/stolen.jpg"},
        )
        assert other_resp.status_code == 422
        assert other_resp.json()["error"]["code"] == "VALIDATION_ERROR"

        # Reject path traversal
        traversal_resp = await client.patch(
            "/api/v1/seller/profile",
            headers=headers,
            json={"shop_image_path": f"shops/{seller_uid}/../evil.jpg"},
        )
        assert traversal_resp.status_code == 422
        assert traversal_resp.json()["error"]["code"] == "VALIDATION_ERROR"

        # Save valid owned shop image path
        own_path = f"shops/{seller_uid}/{uuid.uuid4()}.jpg"
        expected_url = build_public_shop_image_url(own_path, settings=get_settings())
        assert expected_url is not None
        patch_resp = await client.patch(
            "/api/v1/seller/profile",
            headers=headers,
            json={"shop_image_path": own_path},
        )
        assert patch_resp.status_code == 200, patch_resp.text
        patch_data = patch_resp.json()
        assert patch_data["shop_image_path"] == own_path
        assert patch_data["shop_image_url"] == expected_url

        # GET /api/v1/seller/profile returns both path and URL
        profile_resp = await client.get("/api/v1/seller/profile", headers=headers)
        assert profile_resp.status_code == 200, profile_resp.text
        profile_data = profile_resp.json()
        assert profile_data["shop_image_path"] == own_path
        assert profile_data["shop_image_url"] == expected_url

        # GET /api/v1/discovery/shops/{seller_id} returns shop_image_url
        detail_resp = await client.get(f"/api/v1/discovery/shops/{seller_id}")
        assert detail_resp.status_code == 200, detail_resp.text
        assert detail_resp.json()["shop_image_url"] == expected_url

        # GET /api/v1/discovery/shops returns shop_image_url
        list_resp = await client.get(
            "/api/v1/discovery/shops",
            params={
                "city_id": str(city_id),
                "fulfilment_type": "DELIVERY",
                "area_id": str(area_id),
                "lat": lat,
                "lng": lng,
                "limit": 20,
            },
        )
        assert list_resp.status_code == 200, list_resp.text
        matching = [
            item for item in list_resp.json()["items"] if item["seller_id"] == str(seller_id)
        ]
        assert len(matching) == 1
        assert matching[0]["shop_image_url"] == expected_url

        # GET /api/v1/discovery/search returns shop_image_url on matching shop summary
        search_resp = await client.get(
            "/api/v1/discovery/search",
            params={
                "q": unique_shop_name,
                "city_id": str(city_id),
                "fulfilment_type": "DELIVERY",
                "area_id": str(area_id),
                "lat": lat,
                "lng": lng,
            },
        )
        assert search_resp.status_code == 200, search_resp.text
        search_shops = [
            s for s in search_resp.json()["shops"] if s["seller_id"] == str(seller_id)
        ]
        assert len(search_shops) == 1
        assert search_shops[0]["shop_image_url"] == expected_url

        # Explicit null clears shop_image_path & shop_image_url
        clear_resp = await client.patch(
            "/api/v1/seller/profile",
            headers=headers,
            json={"shop_image_path": None},
        )
        assert clear_resp.status_code == 200, clear_resp.text
        assert clear_resp.json()["shop_image_path"] is None
        assert clear_resp.json()["shop_image_url"] is None

        detail_after = await client.get(f"/api/v1/discovery/shops/{seller_id}")
        assert detail_after.status_code == 200
        assert detail_after.json()["shop_image_url"] is None


@pytest.mark.asyncio
async def test_anonymization_clears_shop_image_path(
    db_rollback_session: AsyncSession,
) -> None:
    city_id, area_id, lat, lng = await _get_fsd_city_and_area(db_rollback_session)
    seller_uid, seller_id = await _seed_seller(
        db_rollback_session, city_id=city_id, area_id=area_id, lat=lat, lng=lng
    )
    own_path = f"shops/{seller_uid}/{uuid.uuid4()}.jpg"
    await db_rollback_session.execute(
        text("UPDATE public.seller_profiles SET shop_image_path = :p WHERE id = :sid"),
        {"p": own_path, "sid": seller_id},
    )

    await execute_anonymization_tx(db_rollback_session, user_id=seller_uid)

    remaining = (
        await db_rollback_session.execute(
            text("SELECT shop_image_path FROM public.seller_profiles WHERE id = :sid"),
            {"sid": seller_id},
        )
    ).scalar_one()
    assert remaining is None
