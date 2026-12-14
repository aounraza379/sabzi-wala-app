"""Integration & unit tests for Milestone M2: Seller Setup (`06` §5)."""

from __future__ import annotations

import uuid
from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.seller import get_signed_upload_url_creator
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.main import create_app
from app.services.storage import (
    MAX_VERIFICATION_DOC_BYTES,
    SIGNED_UPLOAD_EXPIRES_SECONDS,
    VERIFICATION_DOCS_BUCKET,
    SignedUploadUrlResult,
    create_signed_verification_upload_url,
    validate_owned_verification_path,
    validate_verification_doc_meta,
)
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


def _build_app(session: AsyncSession, keys: LocalES256Keys) -> FastAPI:
    app = create_app()
    app.state.jwks_client = make_mock_jwks_client(keys.jwks_payload)

    async def _override_get_db():
        yield session

    async def _fake_signed_upload_creator(storage_path: str, settings: Settings) -> SignedUploadUrlResult:
        return SignedUploadUrlResult(
            bucket=VERIFICATION_DOCS_BUCKET,
            storage_path=storage_path,
            upload_url=f"https://mock.supabase.local/storage/v1/object/upload/sign/{VERIFICATION_DOCS_BUCKET}/{storage_path}?token=tok123",
            token="tok123",
            expires_in_seconds=SIGNED_UPLOAD_EXPIRES_SECONDS,
        )

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_signed_upload_url_creator] = lambda: _fake_signed_upload_creator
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
                LIMIT 3
                """
            )
        )
    ).mappings().all()
    assert len(rows) >= 2
    return rows[0]["city_id"], [r["area_id"] for r in rows]


async def _get_veg_marketplace_category_id(session: AsyncSession) -> uuid.UUID:
    row = (
        await session.execute(
            text("SELECT id FROM public.marketplace_categories WHERE slug = 'vegetables' LIMIT 1")
        )
    ).mappings().one()
    return row["id"]


async def _seed_seller(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
    verification_status: str = "VERIFIED_ACTIVE",
    shop_name_en: str = "Fresh Sabzi",
) -> tuple[uuid.UUID, uuid.UUID]:
    uid = await _seed_user(session, roles=("customer", "seller"), full_name="Seller Owner")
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
    return uid, sid


# ---------------------------------------------------------------------------
# 1. Storage service unit tests (MockTransport, zero live HTTP)
# ---------------------------------------------------------------------------


async def test_storage_service_mock_transport_and_validation() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["apikey"] = request.headers.get("apikey")
        captured["auth"] = request.headers.get("Authorization")
        captured["x_upsert"] = request.headers.get("x-upsert")
        return httpx.Response(
            200,
            json={"url": "/object/upload/sign/verification-docs/sellers/u1/cnic_front/a.jpg?token=abc", "token": "abc"},
        )

    settings = Settings(
        APP_ENV="test",
        DATABASE_URL="postgresql+psycopg://u:p@localhost:5432/db",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_JWKS_URL="https://example.supabase.co/auth/v1/.well-known/jwks.json",
        SUPABASE_SERVICE_ROLE_KEY="test-service-role-key",
        ADMIN_WEB_URL="http://localhost:5173",
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        res = await create_signed_verification_upload_url(
            storage_path="sellers/u1/cnic_front/a.jpg",
            settings=settings,
            http_client=mock_client,
        )

    assert captured["method"] == "POST"
    assert captured["url"] == "https://example.supabase.co/storage/v1/object/upload/sign/verification-docs/sellers/u1/cnic_front/a.jpg"
    assert captured["apikey"] == "test-service-role-key"
    assert captured["auth"] == "Bearer test-service-role-key"
    assert captured["x_upsert"] == "false"
    assert res.bucket == VERIFICATION_DOCS_BUCKET
    assert res.expires_in_seconds == SIGNED_UPLOAD_EXPIRES_SECONDS
    assert res.token == "abc"
    assert res.upload_url == "https://example.supabase.co/storage/v1/object/upload/sign/verification-docs/sellers/u1/cnic_front/a.jpg?token=abc"

    # Missing service-role key -> 500 INTERNAL_ERROR
    no_key_settings = settings.model_copy(update={"SUPABASE_SERVICE_ROLE_KEY": None})
    with pytest.raises(AppError) as exc_info:
        await create_signed_verification_upload_url(
            storage_path="sellers/u1/cnic_front/a.jpg",
            settings=no_key_settings,
        )
    assert exc_info.value.status_code == 500
    assert exc_info.value.code == "INTERNAL_ERROR"

    # Non-2xx from Supabase -> 500 INTERNAL_ERROR
    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"error": "upstream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(error_handler)) as err_client:
        with pytest.raises(AppError) as err_exc:
            await create_signed_verification_upload_url(
                storage_path="sellers/u1/cnic_front/a.jpg",
                settings=settings,
                http_client=err_client,
            )
    assert err_exc.value.status_code == 500

    # Validation helper checks
    assert validate_verification_doc_meta(" IMAGE/JPEG ", 1024) == "image/jpeg"
    with pytest.raises(AppError) as e_mime:
        validate_verification_doc_meta("application/pdf", 1024)
    assert e_mime.value.status_code == 413
    assert e_mime.value.code == "UNSUPPORTED_MEDIA_TYPE"

    with pytest.raises(AppError) as e_size:
        validate_verification_doc_meta("image/png", MAX_VERIFICATION_DOC_BYTES + 1)
    assert e_size.value.status_code == 413
    assert e_size.value.code == "FILE_TOO_LARGE"

    with pytest.raises(AppError) as e_zero:
        validate_verification_doc_meta("image/webp", 0)
    assert e_zero.value.status_code == 422
    assert e_zero.value.code == "VALIDATION_ERROR"

    uid = uuid.uuid4()
    with pytest.raises(AppError) as e_path:
        validate_owned_verification_path(uid, f"sellers/{uuid.uuid4()}/cnic_front/a.jpg")
    assert e_path.value.status_code == 422
    with pytest.raises(AppError):
        validate_owned_verification_path(uid, f"sellers/{uid}/../other/a.jpg")


# ---------------------------------------------------------------------------
# 2. Upload URL endpoint + MIME/size 413 + rate limit 429
# ---------------------------------------------------------------------------


async def test_onboarding_upload_url_validation_and_rate_limit(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    uid = await _seed_user(db_rollback_session)
    token = local_es256_keys.mint_token(sub=str(uid))
    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Bad MIME -> 413 UNSUPPORTED_MEDIA_TYPE
        r_mime = await client.post(
            "/api/v1/seller/onboarding/upload-url",
            headers={"Authorization": f"Bearer {token}"},
            json={"doc_type": "CNIC_FRONT", "mime_type": "application/pdf", "file_size_bytes": 1000},
        )
        assert r_mime.status_code == 413
        assert r_mime.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

        # File too large -> 413 FILE_TOO_LARGE
        r_big = await client.post(
            "/api/v1/seller/onboarding/upload-url",
            headers={"Authorization": f"Bearer {token}"},
            json={"doc_type": "CNIC_FRONT", "mime_type": "image/jpeg", "file_size_bytes": MAX_VERIFICATION_DOC_BYTES + 1},
        )
        assert r_big.status_code == 413
        assert r_big.json()["error"]["code"] == "FILE_TOO_LARGE"

        # Zero size -> 422 VALIDATION_ERROR
        r_zero = await client.post(
            "/api/v1/seller/onboarding/upload-url",
            headers={"Authorization": f"Bearer {token}"},
            json={"doc_type": "CNIC_FRONT", "mime_type": "image/jpeg", "file_size_bytes": 0},
        )
        assert r_zero.status_code == 422
        assert r_zero.json()["error"]["code"] == "VALIDATION_ERROR"

        # Happy path (4th request of 20/min window)
        r_ok = await client.post(
            "/api/v1/seller/onboarding/upload-url",
            headers={"Authorization": f"Bearer {token}"},
            json={"doc_type": "SHOPFRONT_PHOTO", "mime_type": "image/webp", "file_size_bytes": 512_000},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["bucket"] == VERIFICATION_DOCS_BUCKET
        assert body["storage_path"].startswith(f"sellers/{uid}/shopfront_photo/")
        assert body["storage_path"].endswith(".webp")
        assert body["expires_in_seconds"] == 300

        # Exhaust remaining 16 requests in the 20/min window, then 21st must return 429
        for _ in range(16):
            r_more = await client.post(
                "/api/v1/seller/onboarding/upload-url",
                headers={"Authorization": f"Bearer {token}"},
                json={"doc_type": "CNIC_BACK", "mime_type": "image/png", "file_size_bytes": 1000},
            )
            assert r_more.status_code == 200

        r_429 = await client.post(
            "/api/v1/seller/onboarding/upload-url",
            headers={"Authorization": f"Bearer {token}"},
            json={"doc_type": "CNIC_BACK", "mime_type": "image/png", "file_size_bytes": 1000},
        )
        assert r_429.status_code == 429
        assert r_429.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in r_429.headers


# ---------------------------------------------------------------------------
# 3. Seller onboarding & additional verification
# ---------------------------------------------------------------------------


async def test_seller_onboarding_and_additional_verification(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    uid = await _seed_user(db_rollback_session)
    token = local_es256_keys.mint_token(sub=str(uid))
    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Validation failure: both pickup & delivery disabled -> 422
        r_bad_fulfil = await client.post(
            "/api/v1/seller/onboarding",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "city_id": str(city_id),
                "area_id": str(areas[0]),
                "shop_name_en": "Ali Sabzi",
                "shop_name_ur": "علی سبزی",
                "owner_full_name": "Ali Raza",
                "contact_phone": "+923001234567",
                "shop_address": "Shop 12",
                "lat": 31.41,
                "lng": 73.10,
                "pickup_enabled": False,
                "delivery_enabled": False,
                "documents": [
                    {
                        "doc_type": "CNIC_FRONT",
                        "storage_path": f"sellers/{uid}/cnic_front/1.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 50000,
                    }
                ],
            },
        )
        assert r_bad_fulfil.status_code == 422

        # Validation failure: cross-user storage path -> 422
        r_bad_path = await client.post(
            "/api/v1/seller/onboarding",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "city_id": str(city_id),
                "area_id": str(areas[0]),
                "shop_name_en": "Ali Sabzi",
                "shop_name_ur": "علی سبزی",
                "owner_full_name": "Ali Raza",
                "contact_phone": "+923001234567",
                "shop_address": "Shop 12",
                "lat": 31.41,
                "lng": 73.10,
                "documents": [
                    {
                        "doc_type": "CNIC_FRONT",
                        "storage_path": f"sellers/{uuid.uuid4()}/cnic_front/1.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 50000,
                    }
                ],
            },
        )
        assert r_bad_path.status_code == 422

        # Happy path onboarding -> 201
        r_onboard = await client.post(
            "/api/v1/seller/onboarding",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "city_id": str(city_id),
                "area_id": str(areas[0]),
                "shop_name_en": "Ali Sabzi",
                "shop_name_ur": "علی سبزی",
                "owner_full_name": "Ali Raza",
                "contact_phone": "+923001234567",
                "shop_address": "Shop 12, D-Ground",
                "lat": 31.4102,
                "lng": 73.1086,
                "default_delivery_fee_pkr": "50.00",
                "min_order_amount_pkr": "200.00",
                "documents": [
                    {
                        "doc_type": "CNIC_FRONT",
                        "storage_path": f"sellers/{uid}/cnic_front/front.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 120000,
                    },
                    {
                        "doc_type": "SHOPFRONT_PHOTO",
                        "storage_path": f"sellers/{uid}/shopfront_photo/shop.png",
                        "mime_type": "image/png",
                        "file_size_bytes": 240000,
                    },
                ],
            },
        )
        assert r_onboard.status_code == 201
        ob = r_onboard.json()
        seller_id = ob["seller_id"]
        assert ob["verification_status"] == "PENDING_VERIFICATION"
        assert ob["verification_request"]["verification_tier"] == "BASIC"
        assert ob["verification_request"]["status"] == "PENDING"
        assert len(ob["verification_request"]["documents"]) == 2

        # Verify seller role granted & SELLER_MODE_ACTIVATED event logged in DB
        role_row = (
            await db_rollback_session.execute(
                text("SELECT role FROM public.user_roles WHERE user_id = :uid AND role = 'seller' AND revoked_at IS NULL"),
                {"uid": uid},
            )
        ).first()
        assert role_row is not None

        sec_row = (
            await db_rollback_session.execute(
                text(
                    """
                    SELECT event_type, metadata_json
                    FROM public.user_security_events
                    WHERE user_id = :uid AND event_type = 'SELLER_MODE_ACTIVATED'
                    """
                ),
                {"uid": uid},
            )
        ).mappings().first()
        assert sec_row is not None
        assert sec_row["metadata_json"]["seller_id"] == seller_id

        # Duplicate onboarding -> 409 INVALID_STATE_TRANSITION
        r_dup = await client.post(
            "/api/v1/seller/onboarding",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "city_id": str(city_id),
                "area_id": str(areas[0]),
                "shop_name_en": "Ali Sabzi 2",
                "shop_name_ur": "علی سبزی 2",
                "owner_full_name": "Ali Raza",
                "contact_phone": "+923001234567",
                "shop_address": "Shop 13",
                "lat": 31.41,
                "lng": 73.10,
                "documents": [
                    {
                        "doc_type": "CNIC_FRONT",
                        "storage_path": f"sellers/{uid}/cnic_front/front2.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 10000,
                    }
                ],
            },
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Additional verification while PENDING_VERIFICATION -> 409
        r_add_409 = await client.post(
            "/api/v1/seller/verification/additional",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "documents": [
                    {
                        "doc_type": "UTILITY_BILL",
                        "storage_path": f"sellers/{uid}/utility_bill/bill.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 50000,
                    }
                ]
            },
        )
        assert r_add_409.status_code == 409
        assert r_add_409.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Move seller to ADDITIONAL_VERIFICATION_REQUIRED while BASIC request is still PENDING -> 409
        await db_rollback_session.execute(
            text(
                "UPDATE public.seller_profiles SET verification_status = 'ADDITIONAL_VERIFICATION_REQUIRED' WHERE id = :sid"
            ),
            {"sid": seller_id},
        )
        r_add_pending_conflict = await client.post(
            "/api/v1/seller/verification/additional",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "documents": [
                    {
                        "doc_type": "UTILITY_BILL",
                        "storage_path": f"sellers/{uid}/utility_bill/bill.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 50000,
                    }
                ]
            },
        )
        assert r_add_pending_conflict.status_code == 409

        # Mark prior BASIC request REJECTED so ADDITIONAL submission succeeds -> 201
        await db_rollback_session.execute(
            text(
                "UPDATE public.seller_verification_requests SET status = 'REJECTED' WHERE seller_id = :sid"
            ),
            {"sid": seller_id},
        )
        r_add_ok = await client.post(
            "/api/v1/seller/verification/additional",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "request_reason": "Uploaded utility bill as requested",
                "documents": [
                    {
                        "doc_type": "UTILITY_BILL",
                        "storage_path": f"sellers/{uid}/utility_bill/bill.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 50000,
                    }
                ],
            },
        )
        assert r_add_ok.status_code == 201
        add_body = r_add_ok.json()
        assert add_body["verification_status"] == "PENDING_VERIFICATION"
        assert add_body["verification_request"]["verification_tier"] == "ADDITIONAL"
        assert add_body["verification_request"]["status"] == "PENDING"
        assert len(add_body["verification_request"]["documents"]) == 1


# ---------------------------------------------------------------------------
# 4. Seller profile GET/PATCH, availability PATCH, opening hours & service areas
# ---------------------------------------------------------------------------


async def test_profile_availability_hours_and_service_areas(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    uid, seller_id = await _seed_seller(db_rollback_session, city_id=city_id, area_id=areas[0])
    token = local_es256_keys.mint_token(sub=str(uid))

    # Seed another city + area for cross-city service-area rejection test
    other_city_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.cities (slug, name_en, name_ur, center_lat, center_lng, is_active)
                VALUES (:slug, 'Lahore Test', 'لاہور', 31.5204, 74.3587, TRUE)
                RETURNING id
                """
            ),
            {"slug": f"lahore-{uuid.uuid4().hex[:8]}"},
        )
    ).scalar_one()
    other_area_id = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.faisalabad_areas (city_id, name_en, name_ur, centroid_lat, centroid_lng, is_active)
                VALUES (:cid, 'Gulberg LHR', 'گلبرگ', 31.51, 74.35, TRUE)
                RETURNING id
                """
            ),
            {"cid": other_city_id},
        )
    ).scalar_one()

    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Empty PATCH /seller/profile -> 422
        r_empty_prof = await client.patch(
            "/api/v1/seller/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={},
        )
        assert r_empty_prof.status_code == 422

        # Disabling both pickup & delivery -> 422
        r_no_fulfil = await client.patch(
            "/api/v1/seller/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"pickup_enabled": False, "delivery_enabled": False},
        )
        assert r_no_fulfil.status_code == 422

        # Radius that rounds to 0.00 after 2-decimal quantization -> 422 (not 500 CheckViolation)
        r_tiny_radius = await client.patch(
            "/api/v1/seller/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"max_delivery_radius_km": "0.001"},
        )
        assert r_tiny_radius.status_code == 422
        assert r_tiny_radius.json()["error"]["code"] == "VALIDATION_ERROR"

        # Valid profile PATCH setting fees + nullable fields, then clearing nullable fields with explicit null
        r_prof1 = await client.patch(
            "/api/v1/seller/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "shop_name_en": "Updated Sabzi",
                "default_delivery_fee_pkr": "75.50",
                "max_delivery_radius_km": "8.50",
                "min_order_amount_pkr": "300.00",
            },
        )
        assert r_prof1.status_code == 200
        assert r_prof1.json()["shop_name_en"] == "Updated Sabzi"
        assert Decimal(r_prof1.json()["default_delivery_fee_pkr"]) == Decimal("75.50")
        assert Decimal(r_prof1.json()["min_order_amount_pkr"]) == Decimal("300.00")

        r_prof_clear = await client.patch(
            "/api/v1/seller/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"min_order_amount_pkr": None, "max_delivery_radius_km": None},
        )
        assert r_prof_clear.status_code == 200
        assert r_prof_clear.json()["min_order_amount_pkr"] is None
        assert r_prof_clear.json()["max_delivery_radius_km"] is None

        # Availability PATCH validation & null clearing
        r_empty_avail = await client.patch(
            "/api/v1/seller/availability",
            headers={"Authorization": f"Bearer {token}"},
            json={},
        )
        assert r_empty_avail.status_code == 422

        r_half_vac = await client.patch(
            "/api/v1/seller/availability",
            headers={"Authorization": f"Bearer {token}"},
            json={"vacation_start_date": "2027-01-10"},
        )
        assert r_half_vac.status_code == 422

        r_bad_vac = await client.patch(
            "/api/v1/seller/availability",
            headers={"Authorization": f"Bearer {token}"},
            json={"vacation_start_date": "2027-01-15", "vacation_end_date": "2027-01-10"},
        )
        assert r_bad_vac.status_code == 422

        r_avail_set = await client.patch(
            "/api/v1/seller/availability",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "is_manually_open": False,
                "temp_closed_until": "2027-01-01T12:00:00Z",
                "temp_close_reason": "Lunch break",
                "vacation_start_date": "2027-01-10",
                "vacation_end_date": "2027-01-15",
            },
        )
        assert r_avail_set.status_code == 200
        assert r_avail_set.json()["is_manually_open"] is False
        assert r_avail_set.json()["vacation_start_date"] == "2027-01-10"

        r_avail_clear = await client.patch(
            "/api/v1/seller/availability",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "is_manually_open": True,
                "temp_closed_until": None,
                "temp_close_reason": None,
                "vacation_start_date": None,
                "vacation_end_date": None,
            },
        )
        assert r_avail_clear.status_code == 200
        assert r_avail_clear.json()["temp_closed_until"] is None
        assert r_avail_clear.json()["vacation_start_date"] is None
        assert r_avail_clear.json()["vacation_end_date"] is None

        # Opening hours: close <= open -> 422; tz-aware time -> 422; overlap -> 422; valid adjacent slots -> 200
        r_bad_range = await client.put(
            "/api/v1/seller/opening-hours",
            headers={"Authorization": f"Bearer {token}"},
            json={"slots": [{"day_of_week": 1, "open_time": "14:00:00", "close_time": "14:00:00"}]},
        )
        assert r_bad_range.status_code == 422

        r_tz_aware = await client.put(
            "/api/v1/seller/opening-hours",
            headers={"Authorization": f"Bearer {token}"},
            json={"slots": [{"day_of_week": 1, "open_time": "08:00:00Z", "close_time": "17:00:00"}]},
        )
        assert r_tz_aware.status_code == 422
        assert r_tz_aware.json()["error"]["code"] == "VALIDATION_ERROR"

        r_overlap = await client.put(
            "/api/v1/seller/opening-hours",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "slots": [
                    {"day_of_week": 1, "open_time": "08:00:00", "close_time": "13:00:00"},
                    {"day_of_week": 1, "open_time": "12:30:00", "close_time": "18:00:00"},
                ]
            },
        )
        assert r_overlap.status_code == 422

        r_hours_ok = await client.put(
            "/api/v1/seller/opening-hours",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "slots": [
                    {"day_of_week": 1, "open_time": "08:00:00", "close_time": "12:00:00"},
                    {"day_of_week": 1, "open_time": "12:00:00", "close_time": "20:00:00"},
                ]
            },
        )
        assert r_hours_ok.status_code == 200
        assert len(r_hours_ok.json()["slots"]) == 2

        # Service areas: duplicate -> 422; cross-city -> 422; valid -> 200
        r_dup_area = await client.put(
            "/api/v1/seller/service-areas",
            headers={"Authorization": f"Bearer {token}"},
            json={"areas": [{"area_id": str(areas[0])}, {"area_id": str(areas[0])}]},
        )
        assert r_dup_area.status_code == 422

        r_cross_city = await client.put(
            "/api/v1/seller/service-areas",
            headers={"Authorization": f"Bearer {token}"},
            json={"areas": [{"area_id": str(other_area_id)}]},
        )
        assert r_cross_city.status_code == 422
        assert str(other_area_id) in r_cross_city.json()["error"]["details"]["invalid_area_ids"]

        r_areas_ok = await client.put(
            "/api/v1/seller/service-areas",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "areas": [
                    {"area_id": str(areas[0]), "delivery_fee_override_pkr": "40.00"},
                    {"area_id": str(areas[1]), "delivery_fee_override_pkr": None},
                ]
            },
        )
        assert r_areas_ok.status_code == 200
        assert len(r_areas_ok.json()["areas"]) == 2

        # GET /seller/profile returns updated hours and service areas
        r_get_prof = await client.get(
            "/api/v1/seller/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_get_prof.status_code == 200
        prof_data = r_get_prof.json()
        assert prof_data["seller_id"] == str(seller_id)
        assert len(prof_data["opening_hours"]) == 2
        assert len(prof_data["service_areas"]) == 2

        # SUSPENDED seller blocked with 403 SELLER_NOT_VERIFIED_ACTIVE on mutations
        await db_rollback_session.execute(
            text("UPDATE public.seller_profiles SET verification_status = 'SUSPENDED' WHERE id = :sid"),
            {"sid": seller_id},
        )
        for method, path, body in (
            ("PATCH", "/api/v1/seller/profile", {"shop_name_en": "Blocked"}),
            ("PATCH", "/api/v1/seller/availability", {"is_manually_open": False}),
            ("PUT", "/api/v1/seller/opening-hours", {"slots": []}),
            ("PUT", "/api/v1/seller/service-areas", {"areas": []}),
        ):
            r_susp = await client.request(
                method,
                path,
                headers={"Authorization": f"Bearer {token}"},
                json=body,
            )
            assert r_susp.status_code == 403
            assert r_susp.json()["error"]["code"] == "SELLER_NOT_VERIFIED_ACTIVE"


# ---------------------------------------------------------------------------
# 5. Categories CRUD, ownership 403, active-listing delete blocker 409, soft-delete
# ---------------------------------------------------------------------------


async def test_seller_categories_crud_ownership_and_delete_blocker(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    uid1, sid1 = await _seed_seller(db_rollback_session, city_id=city_id, area_id=areas[0], shop_name_en="Shop 1")
    uid2, _ = await _seed_seller(db_rollback_session, city_id=city_id, area_id=areas[1], shop_name_en="Shop 2")
    token1 = local_es256_keys.mint_token(sub=str(uid1))
    token2 = local_es256_keys.mint_token(sub=str(uid2))
    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Create category -> 201
        r_create = await client.post(
            "/api/v1/seller/categories",
            headers={"Authorization": f"Bearer {token1}"},
            json={"name_en": "Leafy Greens", "name_ur": "پتوں والی سبزیاں", "display_order": 1},
        )
        assert r_create.status_code == 201
        cat_id = r_create.json()["id"]

        # Duplicate case-insensitive name_en -> 422
        r_dup = await client.post(
            "/api/v1/seller/categories",
            headers={"Authorization": f"Bearer {token1}"},
            json={"name_en": "leafy greens", "name_ur": "سبزیاں"},
        )
        assert r_dup.status_code == 422

        # List categories
        r_list = await client.get(
            "/api/v1/seller/categories",
            headers={"Authorization": f"Bearer {token1}"},
        )
        assert r_list.status_code == 200
        assert len(r_list.json()["items"]) == 1

        # Cross-seller PATCH -> 403 RESOURCE_OWNERSHIP_DENIED
        r_cross_patch = await client.patch(
            f"/api/v1/seller/categories/{cat_id}",
            headers={"Authorization": f"Bearer {token2}"},
            json={"name_en": "Hijacked"},
        )
        assert r_cross_patch.status_code == 403
        assert r_cross_patch.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Cross-seller DELETE -> 403 RESOURCE_OWNERSHIP_DENIED
        r_cross_del = await client.delete(
            f"/api/v1/seller/categories/{cat_id}",
            headers={"Authorization": f"Bearer {token2}"},
        )
        assert r_cross_del.status_code == 403
        assert r_cross_del.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Owner PATCH empty {} -> 422; valid rename -> 200
        r_empty_patch = await client.patch(
            f"/api/v1/seller/categories/{cat_id}",
            headers={"Authorization": f"Bearer {token1}"},
            json={},
        )
        assert r_empty_patch.status_code == 422

        r_patch_ok = await client.patch(
            f"/api/v1/seller/categories/{cat_id}",
            headers={"Authorization": f"Bearer {token1}"},
            json={"name_en": "Fresh Greens", "display_order": 2},
        )
        assert r_patch_ok.status_code == 200
        assert r_patch_ok.json()["name_en"] == "Fresh Greens"

        # Seed an active listing referencing this category -> DELETE must return 409
        listing_id = (
            await db_rollback_session.execute(
                text(
                    """
                    INSERT INTO public.seller_listings (
                        seller_id, seller_category_id, title_en, title_ur,
                        price_pkr, unit_type, stock_mode, stock_qty
                    )
                    VALUES (:sid, :cid, 'Spinach', 'پالک', 60.00, 'bundle', 'TOGGLE', NULL)
                    RETURNING id
                    """
                ),
                {"sid": sid1, "cid": cat_id},
            )
        ).scalar_one()

        r_del_blocked = await client.delete(
            f"/api/v1/seller/categories/{cat_id}",
            headers={"Authorization": f"Bearer {token1}"},
        )
        assert r_del_blocked.status_code == 409
        assert r_del_blocked.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

        # Soft-delete the listing, then category DELETE succeeds (soft-delete, row preserved!)
        await db_rollback_session.execute(
            text("UPDATE public.seller_listings SET deleted_at = NOW() WHERE id = :lid"),
            {"lid": listing_id},
        )
        r_del_ok = await client.delete(
            f"/api/v1/seller/categories/{cat_id}",
            headers={"Authorization": f"Bearer {token1}"},
        )
        assert r_del_ok.status_code == 200
        assert r_del_ok.json()["is_active"] is False
        assert r_del_ok.json()["deleted_at"] is not None

        # Verify soft-deleted row still exists in PostgreSQL
        still_there = (
            await db_rollback_session.execute(
                text("SELECT deleted_at, is_active FROM public.seller_categories WHERE id = :cid"),
                {"cid": cat_id},
            )
        ).mappings().first()
        assert still_there is not None
        assert still_there["deleted_at"] is not None
        assert still_there["is_active"] is False


# ---------------------------------------------------------------------------
# 6. Global products & global product suggestions (with source_listing_id 403)
# ---------------------------------------------------------------------------


async def test_global_products_and_suggestions(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    city_id, areas = await _get_fsd_city_and_areas(db_rollback_session)
    veg_cat_id = await _get_veg_marketplace_category_id(db_rollback_session)
    uid1, sid1 = await _seed_seller(db_rollback_session, city_id=city_id, area_id=areas[0])
    uid2, sid2 = await _seed_seller(db_rollback_session, city_id=city_id, area_id=areas[1])
    token1 = local_es256_keys.mint_token(sub=str(uid1))

    # Seed a category + listing for seller 1 and seller 2
    cat1 = (
        await db_rollback_session.execute(
            text(
                "INSERT INTO public.seller_categories (seller_id, name_en, name_ur) VALUES (:sid, 'Cat1', 'کیٹ1') RETURNING id"
            ),
            {"sid": sid1},
        )
    ).scalar_one()
    listing1 = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id, title_en, title_ur,
                    price_pkr, unit_type, stock_mode, stock_qty
                )
                VALUES (:sid, :cid, 'Desi Turnip', 'دیسی شلجم', 80.00, 'kg', 'TOGGLE', NULL)
                RETURNING id
                """
            ),
            {"sid": sid1, "cid": cat1},
        )
    ).scalar_one()

    cat2 = (
        await db_rollback_session.execute(
            text(
                "INSERT INTO public.seller_categories (seller_id, name_en, name_ur) VALUES (:sid, 'Cat2', 'کیٹ2') RETURNING id"
            ),
            {"sid": sid2},
        )
    ).scalar_one()
    listing2 = (
        await db_rollback_session.execute(
            text(
                """
                INSERT INTO public.seller_listings (
                    seller_id, seller_category_id, title_en, title_ur,
                    price_pkr, unit_type, stock_mode, stock_qty
                )
                VALUES (:sid, :cid, 'Seller2 Item', 'آئٹم', 90.00, 'kg', 'TOGGLE', NULL)
                RETURNING id
                """
            ),
            {"sid": sid2, "cid": cat2},
        )
    ).scalar_one()

    app = _build_app(db_rollback_session, local_es256_keys)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Search by Roman Urdu alias "aloo" -> finds Potato
        r_gp = await client.get(
            "/api/v1/seller/global-products",
            headers={"Authorization": f"Bearer {token1}"},
            params={"q": "aloo", "marketplace_category_id": str(veg_cat_id), "limit": 10, "offset": 0},
        )
        assert r_gp.status_code == 200
        gp_body = r_gp.json()
        assert gp_body["total"] >= 1
        assert any(item["canonical_name_en"] == "Potato" for item in gp_body["items"])

        # Pagination cap limit > 30 -> 422
        r_cap = await client.get(
            "/api/v1/seller/global-products",
            headers={"Authorization": f"Bearer {token1}"},
            params={"limit": 31},
        )
        assert r_cap.status_code == 422

        # Suggestion with another seller's source_listing_id -> 403 RESOURCE_OWNERSHIP_DENIED
        r_sug_403 = await client.post(
            "/api/v1/seller/global-product-suggestions",
            headers={"Authorization": f"Bearer {token1}"},
            json={
                "source_listing_id": str(listing2),
                "suggested_marketplace_category_id": str(veg_cat_id),
                "suggested_name_en": "Turnip",
                "suggested_name_ur": "شلجم",
                "suggested_unit_type": "kg",
            },
        )
        assert r_sug_403.status_code == 403
        assert r_sug_403.json()["error"]["code"] == "RESOURCE_OWNERSHIP_DENIED"

        # Suggestion with invalid marketplace category -> 422
        r_sug_422 = await client.post(
            "/api/v1/seller/global-product-suggestions",
            headers={"Authorization": f"Bearer {token1}"},
            json={
                "suggested_marketplace_category_id": str(uuid.uuid4()),
                "suggested_name_en": "Turnip",
                "suggested_name_ur": "شلجم",
                "suggested_unit_type": "kg",
            },
        )
        assert r_sug_422.status_code == 422

        # Happy path suggestion with own source_listing_id -> 201
        r_sug_ok = await client.post(
            "/api/v1/seller/global-product-suggestions",
            headers={"Authorization": f"Bearer {token1}"},
            json={
                "source_listing_id": str(listing1),
                "suggested_marketplace_category_id": str(veg_cat_id),
                "suggested_name_en": "Desi Turnip",
                "suggested_name_ur": "دیسی شلجم",
                "suggested_unit_type": "kg",
                "notes": "Very popular in winter",
            },
        )
        assert r_sug_ok.status_code == 201
        sug = r_sug_ok.json()
        assert sug["status"] == "PENDING"
        assert sug["seller_id"] == str(sid1)
        assert sug["source_listing_id"] == str(listing1)


# ---------------------------------------------------------------------------
# 7. require_seller 403 gate across all 12 post-onboarding routes
# ---------------------------------------------------------------------------


async def test_require_seller_gates_all_12_post_onboarding_routes(
    db_rollback_session: AsyncSession,
    local_es256_keys: LocalES256Keys,
) -> None:
    customer_uid = await _seed_user(db_rollback_session, roles=("customer",))
    customer_token = local_es256_keys.mint_token(sub=str(customer_uid))
    app = _build_app(db_rollback_session, local_es256_keys)

    dummy_id = str(uuid.uuid4())
    routes: list[tuple[str, str, dict[str, object] | None]] = [
        (
            "POST",
            "/api/v1/seller/verification/additional",
            {
                "documents": [
                    {
                        "doc_type": "UTILITY_BILL",
                        "storage_path": f"sellers/{customer_uid}/utility_bill/b.jpg",
                        "mime_type": "image/jpeg",
                        "file_size_bytes": 1000,
                    }
                ]
            },
        ),
        ("GET", "/api/v1/seller/profile", None),
        ("PATCH", "/api/v1/seller/profile", {"shop_name_en": "X"}),
        ("PATCH", "/api/v1/seller/availability", {"is_manually_open": False}),
        ("PUT", "/api/v1/seller/opening-hours", {"slots": []}),
        ("PUT", "/api/v1/seller/service-areas", {"areas": []}),
        ("GET", "/api/v1/seller/categories", None),
        ("POST", "/api/v1/seller/categories", {"name_en": "Veg", "name_ur": "سبزی"}),
        ("PATCH", f"/api/v1/seller/categories/{dummy_id}", {"name_en": "Veg2"}),
        ("DELETE", f"/api/v1/seller/categories/{dummy_id}", None),
        ("GET", "/api/v1/seller/global-products", None),
        (
            "POST",
            "/api/v1/seller/global-product-suggestions",
            {
                "suggested_marketplace_category_id": dummy_id,
                "suggested_name_en": "Radish",
                "suggested_name_ur": "مولی",
                "suggested_unit_type": "kg",
            },
        ),
    ]

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for method, path, payload in routes:
            resp = await client.request(
                method,
                path,
                headers={"Authorization": f"Bearer {customer_token}"},
                json=payload,
            )
            assert resp.status_code == 403, f"Expected 403 on {method} {path}, got {resp.status_code}: {resp.text}"
            assert resp.json()["error"]["code"] == "FORBIDDEN_ROLE"
