"""Seller onboarding, verification, profile, hours, service areas, categories & global catalogue (`06` §5)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, assert_owner, get_current_user, require_seller
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import (
    RATE_LIMIT_AUTH_ACCOUNT,
    RATE_LIMIT_SIGNED_UPLOAD,
    get_client_ip,
    limiter,
)
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.schemas.seller import (
    AdditionalVerificationRequest,
    AdditionalVerificationResponse,
    GlobalProductItem,
    GlobalProductSuggestionCreateRequest,
    GlobalProductSuggestionResponse,
    OpeningHourItem,
    OpeningHoursPutRequest,
    OpeningHoursResponse,
    SellerAvailabilityResponse,
    SellerAvailabilityState,
    SellerAvailabilityUpdateRequest,
    SellerCategoryCreateRequest,
    SellerCategoryDeleteResponse,
    SellerCategoryItem,
    SellerCategoryListResponse,
    SellerCategoryUpdateRequest,
    SellerOnboardingRequest,
    SellerOnboardingResponse,
    SellerProfilePatchResponse,
    SellerProfileResponse,
    SellerProfileUpdateRequest,
    ServiceAreaItem,
    ServiceAreasPutRequest,
    ServiceAreasResponse,
    ShopImageUploadUrlRequest,
    ShopImageUploadUrlResponse,
    VerificationDocumentInput,
    VerificationDocumentItem,
    VerificationRequestSummary,
    VerificationUploadUrlRequest,
    VerificationUploadUrlResponse,
)
from app.services.storage import (
    SignedUploadUrlResult,
    build_public_shop_image_url,
    build_shop_image_path,
    build_verification_doc_path,
    create_signed_shop_image_upload_url,
    create_signed_verification_upload_url,
    validate_owned_shop_image_path,
    validate_owned_verification_path,
    validate_verification_doc_meta,
)

router = APIRouter(prefix="/seller", tags=["seller"])


def get_signed_upload_url_creator() -> Callable[[str, Settings], Awaitable[SignedUploadUrlResult]]:
    """Injectable signed upload URL creator (override in tests to avoid live Supabase Storage calls)."""

    async def _creator(storage_path: str, settings: Settings) -> SignedUploadUrlResult:
        return await create_signed_verification_upload_url(
            storage_path=storage_path,
            settings=settings,
        )

    return _creator


def get_shop_image_upload_url_creator() -> Callable[[str, Settings], Awaitable[SignedUploadUrlResult]]:
    """Injectable shop image signed upload URL creator (override in tests)."""

    async def _creator(storage_path: str, settings: Settings) -> SignedUploadUrlResult:
        return await create_signed_shop_image_upload_url(
            storage_path=storage_path,
            settings=settings,
        )

    return _creator


async def _validate_active_area_city(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
) -> None:
    row = (
        await session.execute(
            text(
                """
                SELECT 1
                FROM public.faisalabad_areas a
                JOIN public.cities c ON c.id = a.city_id
                WHERE a.id = :area_id
                  AND a.city_id = :city_id
                  AND a.is_active = TRUE
                  AND c.is_active = TRUE
                """
            ),
            {"area_id": area_id, "city_id": city_id},
        )
    ).first()
    if row is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Invalid or inactive (area_id, city_id) combination.",
            details={"city_id": str(city_id), "area_id": str(area_id)},
        )


def _validate_submitted_documents(
    user_id: uuid.UUID,
    documents: list[VerificationDocumentInput],
) -> list[tuple[str, str, str, int]]:
    """Validate MIME, size, and user-scoped storage path for every submitted document."""
    validated: list[tuple[str, str, str, int]] = []
    for doc in documents:
        normalized_mime = validate_verification_doc_meta(doc.mime_type, doc.file_size_bytes)
        cleaned_path = validate_owned_verification_path(user_id, doc.storage_path)
        validated.append((doc.doc_type, cleaned_path, normalized_mime, doc.file_size_bytes))
    return validated


async def _lock_seller_for_mutation(
    session: AsyncSession,
    *,
    current_user: CurrentUser,
    allow_suspended: bool = False,
) -> dict[str, object]:
    """Lock seller_profiles FOR UPDATE (Rank 2), verify non-deleted, ownership, and suspension."""
    assert current_user.seller_id is not None
    row = (
        await session.execute(
            text(
                """
                SELECT id, user_id, city_id, area_id, verification_status,
                       pickup_enabled, delivery_enabled,
                       is_manually_open, temp_closed_until, temp_close_reason,
                       vacation_start_date, vacation_end_date,
                       deleted_at
                FROM public.seller_profiles
                WHERE id = :sid
                FOR UPDATE
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().first()

    if row is None or row["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller profile not found.")
    assert_owner(row["user_id"], current_user.id)
    if not allow_suspended and row["verification_status"] == "SUSPENDED":
        raise AppError(
            403,
            "SELLER_NOT_VERIFIED_ACTIVE",
            "Suspended seller accounts cannot modify shop settings.",
            details={"verification_status": "SUSPENDED"},
        )
    return dict(row)


# ---------------------------------------------------------------------------
# 1. POST /api/v1/seller/onboarding/upload-url
# ---------------------------------------------------------------------------


@router.post("/onboarding/upload-url", response_model=VerificationUploadUrlResponse)
@limiter.limit(RATE_LIMIT_SIGNED_UPLOAD)
async def create_onboarding_upload_url(
    request: Request,
    response: Response,
    payload: VerificationUploadUrlRequest,
    current_user: CurrentUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    signed_url_creator: Callable[[str, Settings], Awaitable[SignedUploadUrlResult]] = Depends(
        get_signed_upload_url_creator
    ),
) -> VerificationUploadUrlResponse:
    """Validate MIME & size (<= 2 MB) and return a 5-min signed upload URL (`06` §5)."""
    normalized_mime = validate_verification_doc_meta(payload.mime_type, payload.file_size_bytes)
    storage_path = build_verification_doc_path(current_user.id, payload.doc_type, normalized_mime)
    result = await signed_url_creator(storage_path, settings)
    return VerificationUploadUrlResponse(
        bucket=result.bucket,
        storage_path=result.storage_path,
        upload_url=result.upload_url,
        token=result.token,
        expires_in_seconds=result.expires_in_seconds,
    )


# ---------------------------------------------------------------------------
# 2. POST /api/v1/seller/onboarding
# ---------------------------------------------------------------------------


@router.post(
    "/onboarding",
    response_model=SellerOnboardingResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def onboard_seller(
    request: Request,
    response: Response,
    payload: SellerOnboardingRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SellerOnboardingResponse:
    """Create seller_profiles, grant seller role, create BASIC verification request & docs (`06` §5)."""
    validated_docs = _validate_submitted_documents(current_user.id, payload.documents)

    # Rank 1 lock on user_profiles to serialize onboarding per user.
    user_row = (
        await session.execute(
            text(
                """
                SELECT id, anonymized_at, is_banned, is_restricted, restriction_until
                FROM public.user_profiles
                WHERE id = :uid
                FOR UPDATE
                """
            ),
            {"uid": current_user.id},
        )
    ).mappings().first()
    if user_row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "User profile not found.")
    if user_row["anonymized_at"] is not None:
        raise AppError(403, "ACCOUNT_ANONYMIZED", "This account has been anonymized.")
    if user_row["is_banned"]:
        raise AppError(403, "ACCOUNT_BANNED", "This account has been banned.")
    if user_row["is_restricted"]:
        restriction_until = user_row["restriction_until"]
        if restriction_until is None or restriction_until > datetime.now(timezone.utc):
            raise AppError(403, "ACCOUNT_RESTRICTED", "This account is currently restricted.")

    existing_seller = (
        await session.execute(
            text("SELECT id FROM public.seller_profiles WHERE user_id = :uid"),
            {"uid": current_user.id},
        )
    ).first()
    if existing_seller is not None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Seller profile already exists for this user.",
        )

    await _validate_active_area_city(session, city_id=payload.city_id, area_id=payload.area_id)

    sp_row = (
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
                    max_delivery_radius_km, default_delivery_fee_pkr, min_order_amount_pkr
                )
                VALUES (
                    :uid, :city_id, :area_id,
                    :shop_name_en, :shop_name_ur,
                    :owner_full_name, :contact_phone, :shop_address,
                    :lat, :lng,
                    'PENDING_VERIFICATION',
                    :pickup_enabled, :delivery_enabled,
                    :max_delivery_radius_km, :default_delivery_fee_pkr, :min_order_amount_pkr
                )
                RETURNING id, user_id, verification_status
                """
            ),
            {
                "uid": current_user.id,
                "city_id": payload.city_id,
                "area_id": payload.area_id,
                "shop_name_en": payload.shop_name_en.strip(),
                "shop_name_ur": payload.shop_name_ur.strip(),
                "owner_full_name": payload.owner_full_name.strip(),
                "contact_phone": payload.contact_phone.strip(),
                "shop_address": payload.shop_address.strip(),
                "lat": payload.lat,
                "lng": payload.lng,
                "pickup_enabled": payload.pickup_enabled,
                "delivery_enabled": payload.delivery_enabled,
                "max_delivery_radius_km": payload.max_delivery_radius_km,
                "default_delivery_fee_pkr": payload.default_delivery_fee_pkr,
                "min_order_amount_pkr": payload.min_order_amount_pkr,
            },
        )
    ).mappings().one()

    seller_id: uuid.UUID = sp_row["id"]

    await session.execute(
        text(
            """
            INSERT INTO public.user_roles (user_id, role)
            VALUES (:uid, 'seller')
            ON CONFLICT (user_id, role) WHERE revoked_at IS NULL DO NOTHING
            """
        ),
        {"uid": current_user.id},
    )

    verif_row = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_verification_requests (
                    seller_id, verification_tier, status, request_reason
                )
                VALUES (:sid, 'BASIC', 'PENDING', :request_reason)
                RETURNING id, verification_tier, status, request_reason, admin_notes, reviewed_at, created_at
                """
            ),
            {
                "sid": seller_id,
                "request_reason": payload.request_reason.strip() if payload.request_reason else None,
            },
        )
    ).mappings().one()

    req_id: uuid.UUID = verif_row["id"]
    doc_items: list[VerificationDocumentItem] = []
    for doc_type, storage_path, mime_type, file_size_bytes in validated_docs:
        doc_row = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_verification_documents (
                        verification_request_id, seller_id, doc_type,
                        storage_path, mime_type, file_size_bytes
                    )
                    VALUES (:req_id, :sid, :doc_type, :storage_path, :mime_type, :file_size_bytes)
                    RETURNING id, doc_type, storage_path, mime_type, file_size_bytes, created_at
                    """
                ),
                {
                    "req_id": req_id,
                    "sid": seller_id,
                    "doc_type": doc_type,
                    "storage_path": storage_path,
                    "mime_type": mime_type,
                    "file_size_bytes": file_size_bytes,
                },
            )
        ).mappings().one()
        doc_items.append(
            VerificationDocumentItem(
                id=doc_row["id"],
                doc_type=doc_row["doc_type"],
                storage_path=doc_row["storage_path"],
                mime_type=doc_row["mime_type"],
                file_size_bytes=doc_row["file_size_bytes"],
                created_at=doc_row["created_at"],
            )
        )

    await session.execute(
        text(
            """
            INSERT INTO public.user_security_events (
                user_id, event_type, ip_address, user_agent, metadata_json
            )
            VALUES (
                :uid, 'SELLER_MODE_ACTIVATED', :ip_address, :user_agent,
                CAST(:metadata_json AS jsonb)
            )
            """
        ),
        {
            "uid": current_user.id,
            "ip_address": get_client_ip(request),
            "user_agent": request.headers.get("User-Agent"),
            "metadata_json": json.dumps(
                {"seller_id": str(seller_id), "verification_request_id": str(req_id)}
            ),
        },
    )

    return SellerOnboardingResponse(
        seller_id=seller_id,
        user_id=sp_row["user_id"],
        verification_status=sp_row["verification_status"],
        verification_request=VerificationRequestSummary(
            id=req_id,
            verification_tier=verif_row["verification_tier"],
            status=verif_row["status"],
            request_reason=verif_row["request_reason"],
            admin_notes=verif_row["admin_notes"],
            reviewed_at=verif_row["reviewed_at"],
            created_at=verif_row["created_at"],
            documents=doc_items,
        ),
    )


# ---------------------------------------------------------------------------
# 3. POST /api/v1/seller/verification/additional
# ---------------------------------------------------------------------------


@router.post(
    "/verification/additional",
    response_model=AdditionalVerificationResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def submit_additional_verification(
    request: Request,
    response: Response,
    payload: AdditionalVerificationRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> AdditionalVerificationResponse:
    """Submit ADDITIONAL verification docs when status is ADDITIONAL_VERIFICATION_REQUIRED, ON_HOLD, or REJECTED (`06` §5)."""
    validated_docs = _validate_submitted_documents(current_user.id, payload.documents)

    sp = await _lock_seller_for_mutation(session, current_user=current_user, allow_suspended=True)
    if sp["verification_status"] not in ("ADDITIONAL_VERIFICATION_REQUIRED", "ON_HOLD", "REJECTED"):
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Additional verification can only be submitted when status is ADDITIONAL_VERIFICATION_REQUIRED, ON_HOLD, or REJECTED.",
            details={"verification_status": sp["verification_status"]},
        )

    pending_row = (
        await session.execute(
            text(
                """
                SELECT id
                FROM public.seller_verification_requests
                WHERE seller_id = :sid AND status = 'PENDING'
                LIMIT 1
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).first()
    if pending_row is not None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "A pending verification request already exists for this seller.",
        )

    verif_row = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_verification_requests (
                    seller_id, verification_tier, status, request_reason
                )
                VALUES (:sid, 'ADDITIONAL', 'PENDING', :request_reason)
                RETURNING id, verification_tier, status, request_reason, admin_notes, reviewed_at, created_at
                """
            ),
            {
                "sid": current_user.seller_id,
                "request_reason": payload.request_reason.strip() if payload.request_reason else None,
            },
        )
    ).mappings().one()

    req_id: uuid.UUID = verif_row["id"]
    doc_items: list[VerificationDocumentItem] = []
    for doc_type, storage_path, mime_type, file_size_bytes in validated_docs:
        doc_row = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_verification_documents (
                        verification_request_id, seller_id, doc_type,
                        storage_path, mime_type, file_size_bytes
                    )
                    VALUES (:req_id, :sid, :doc_type, :storage_path, :mime_type, :file_size_bytes)
                    RETURNING id, doc_type, storage_path, mime_type, file_size_bytes, created_at
                    """
                ),
                {
                    "req_id": req_id,
                    "sid": current_user.seller_id,
                    "doc_type": doc_type,
                    "storage_path": storage_path,
                    "mime_type": mime_type,
                    "file_size_bytes": file_size_bytes,
                },
            )
        ).mappings().one()
        doc_items.append(
            VerificationDocumentItem(
                id=doc_row["id"],
                doc_type=doc_row["doc_type"],
                storage_path=doc_row["storage_path"],
                mime_type=doc_row["mime_type"],
                file_size_bytes=doc_row["file_size_bytes"],
                created_at=doc_row["created_at"],
            )
        )

    await session.execute(
        text(
            """
            UPDATE public.seller_profiles
            SET verification_status = 'PENDING_VERIFICATION',
                updated_at = NOW()
            WHERE id = :sid
            """
        ),
        {"sid": current_user.seller_id},
    )

    assert current_user.seller_id is not None
    return AdditionalVerificationResponse(
        seller_id=current_user.seller_id,
        verification_status="PENDING_VERIFICATION",
        verification_request=VerificationRequestSummary(
            id=req_id,
            verification_tier=verif_row["verification_tier"],
            status=verif_row["status"],
            request_reason=verif_row["request_reason"],
            admin_notes=verif_row["admin_notes"],
            reviewed_at=verif_row["reviewed_at"],
            created_at=verif_row["created_at"],
            documents=doc_items,
        ),
    )


# ---------------------------------------------------------------------------
# 4a. POST /api/v1/seller/profile/image-upload-url
# ---------------------------------------------------------------------------


@router.post("/profile/image-upload-url", response_model=ShopImageUploadUrlResponse)
@limiter.limit(RATE_LIMIT_SIGNED_UPLOAD)
async def create_shop_image_upload_url(
    request: Request,
    response: Response,
    payload: ShopImageUploadUrlRequest,
    current_user: CurrentUser = Depends(require_seller),
    settings: Settings = Depends(get_settings),
    signed_url_creator: Callable[[str, Settings], Awaitable[SignedUploadUrlResult]] = Depends(
        get_shop_image_upload_url_creator
    ),
) -> ShopImageUploadUrlResponse:
    """Validate MIME & size (<= 2 MB) and return a 5-min signed upload URL in `shop-images`."""
    normalized_mime = validate_verification_doc_meta(payload.mime_type, payload.file_size_bytes)
    storage_path = build_shop_image_path(current_user.id, normalized_mime)
    result = await signed_url_creator(storage_path, settings)
    return ShopImageUploadUrlResponse(
        bucket=result.bucket,
        storage_path=result.storage_path,
        upload_url=result.upload_url,
        token=result.token,
        expires_in_seconds=result.expires_in_seconds,
    )


# ---------------------------------------------------------------------------
# 4. GET /api/v1/seller/profile
# ---------------------------------------------------------------------------


@router.get("/profile", response_model=SellerProfileResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_seller_profile(
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(require_seller),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_db),
) -> SellerProfileResponse:
    """Return seller profile, latest verification status, availability, hours, and service areas (`06` §5)."""
    assert current_user.seller_id is not None
    sp = (
        await session.execute(
            text(
                """
                SELECT id, user_id, city_id, area_id,
                       shop_name_en, shop_name_ur, owner_full_name,
                       contact_phone, shop_address, shop_image_path, lat, lng,
                       verification_status,
                       is_manually_open, temp_closed_until, temp_close_reason,
                       vacation_start_date, vacation_end_date,
                       pickup_enabled, delivery_enabled,
                       max_delivery_radius_km, default_delivery_fee_pkr, min_order_amount_pkr,
                       rating_count, rating_sum,
                       deleted_at, created_at, updated_at
                FROM public.seller_profiles
                WHERE id = :sid
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().first()

    if sp is None or sp["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Seller profile not found.")
    assert_owner(sp["user_id"], current_user.id)

    verif_row = (
        await session.execute(
            text(
                """
                SELECT id, verification_tier, status, request_reason, admin_notes, reviewed_at, created_at
                FROM public.seller_verification_requests
                WHERE seller_id = :sid
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().first()

    latest_verif: VerificationRequestSummary | None = None
    if verif_row is not None:
        doc_rows = (
            await session.execute(
                text(
                    """
                    SELECT id, doc_type, storage_path, mime_type, file_size_bytes, created_at
                    FROM public.seller_verification_documents
                    WHERE verification_request_id = :req_id
                    ORDER BY created_at ASC, id ASC
                    """
                ),
                {"req_id": verif_row["id"]},
            )
        ).mappings().all()
        latest_verif = VerificationRequestSummary(
            id=verif_row["id"],
            verification_tier=verif_row["verification_tier"],
            status=verif_row["status"],
            request_reason=verif_row["request_reason"],
            admin_notes=verif_row["admin_notes"],
            reviewed_at=verif_row["reviewed_at"],
            created_at=verif_row["created_at"],
            documents=[
                VerificationDocumentItem(
                    id=d["id"],
                    doc_type=d["doc_type"],
                    storage_path=d["storage_path"],
                    mime_type=d["mime_type"],
                    file_size_bytes=d["file_size_bytes"],
                    created_at=d["created_at"],
                )
                for d in doc_rows
            ],
        )

    hour_rows = (
        await session.execute(
            text(
                """
                SELECT id, day_of_week, open_time, close_time
                FROM public.seller_opening_hours
                WHERE seller_id = :sid
                ORDER BY day_of_week ASC, open_time ASC
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().all()

    area_rows = (
        await session.execute(
            text(
                """
                SELECT sa.area_id, a.name_en AS area_name_en, a.name_ur AS area_name_ur,
                       sa.delivery_fee_override_pkr, sa.created_at
                FROM public.seller_service_areas sa
                JOIN public.faisalabad_areas a ON a.id = sa.area_id
                WHERE sa.seller_id = :sid
                ORDER BY a.name_en ASC
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().all()

    return SellerProfileResponse(
        seller_id=sp["id"],
        user_id=sp["user_id"],
        city_id=sp["city_id"],
        area_id=sp["area_id"],
        shop_name_en=sp["shop_name_en"],
        shop_name_ur=sp["shop_name_ur"],
        owner_full_name=sp["owner_full_name"],
        contact_phone=sp["contact_phone"],
        shop_address=sp["shop_address"],
        shop_image_path=sp["shop_image_path"],
        shop_image_url=build_public_shop_image_url(sp["shop_image_path"], settings=settings),
        lat=sp["lat"],
        lng=sp["lng"],
        verification_status=sp["verification_status"],
        pickup_enabled=sp["pickup_enabled"],
        delivery_enabled=sp["delivery_enabled"],
        max_delivery_radius_km=sp["max_delivery_radius_km"],
        default_delivery_fee_pkr=sp["default_delivery_fee_pkr"],
        min_order_amount_pkr=sp["min_order_amount_pkr"],
        rating_count=sp["rating_count"],
        rating_sum=sp["rating_sum"],
        availability=SellerAvailabilityState(
            is_manually_open=sp["is_manually_open"],
            temp_closed_until=sp["temp_closed_until"],
            temp_close_reason=sp["temp_close_reason"],
            vacation_start_date=sp["vacation_start_date"],
            vacation_end_date=sp["vacation_end_date"],
        ),
        latest_verification_request=latest_verif,
        opening_hours=[
            OpeningHourItem(
                id=h["id"],
                day_of_week=h["day_of_week"],
                open_time=h["open_time"],
                close_time=h["close_time"],
            )
            for h in hour_rows
        ],
        service_areas=[
            ServiceAreaItem(
                area_id=a["area_id"],
                area_name_en=a["area_name_en"],
                area_name_ur=a["area_name_ur"],
                delivery_fee_override_pkr=a["delivery_fee_override_pkr"],
                created_at=a["created_at"],
            )
            for a in area_rows
        ],
        created_at=sp["created_at"],
        updated_at=sp["updated_at"],
    )


# ---------------------------------------------------------------------------
# 5. PATCH /api/v1/seller/profile
# ---------------------------------------------------------------------------


@router.patch("/profile", response_model=SellerProfilePatchResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def update_seller_profile(
    request: Request,
    response: Response,
    payload: SellerProfileUpdateRequest,
    current_user: CurrentUser = Depends(require_seller),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_db),
) -> SellerProfilePatchResponse:
    """Update seller shop names, phone, fulfilment toggles, delivery fee/radius, min order (`06` §5)."""
    sp = await _lock_seller_for_mutation(session, current_user=current_user)

    effective_pickup = (
        payload.pickup_enabled if "pickup_enabled" in payload.model_fields_set else bool(sp["pickup_enabled"])
    )
    effective_delivery = (
        payload.delivery_enabled if "delivery_enabled" in payload.model_fields_set else bool(sp["delivery_enabled"])
    )
    if not effective_pickup and not effective_delivery:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "At least one of pickup_enabled or delivery_enabled must remain true.",
        )

    set_clauses: list[str] = ["updated_at = NOW()"]
    params: dict[str, object] = {"sid": current_user.seller_id}

    if "shop_name_en" in payload.model_fields_set and payload.shop_name_en is not None:
        set_clauses.append("shop_name_en = :shop_name_en")
        params["shop_name_en"] = payload.shop_name_en.strip()
    if "shop_name_ur" in payload.model_fields_set and payload.shop_name_ur is not None:
        set_clauses.append("shop_name_ur = :shop_name_ur")
        params["shop_name_ur"] = payload.shop_name_ur.strip()
    if "contact_phone" in payload.model_fields_set and payload.contact_phone is not None:
        set_clauses.append("contact_phone = :contact_phone")
        params["contact_phone"] = payload.contact_phone.strip()
    if "pickup_enabled" in payload.model_fields_set:
        set_clauses.append("pickup_enabled = :pickup_enabled")
        params["pickup_enabled"] = payload.pickup_enabled
    if "delivery_enabled" in payload.model_fields_set:
        set_clauses.append("delivery_enabled = :delivery_enabled")
        params["delivery_enabled"] = payload.delivery_enabled
    if "default_delivery_fee_pkr" in payload.model_fields_set:
        set_clauses.append("default_delivery_fee_pkr = :default_delivery_fee_pkr")
        params["default_delivery_fee_pkr"] = payload.default_delivery_fee_pkr
    if "max_delivery_radius_km" in payload.model_fields_set:
        set_clauses.append("max_delivery_radius_km = :max_delivery_radius_km")
        params["max_delivery_radius_km"] = payload.max_delivery_radius_km
    if "min_order_amount_pkr" in payload.model_fields_set:
        set_clauses.append("min_order_amount_pkr = :min_order_amount_pkr")
        params["min_order_amount_pkr"] = payload.min_order_amount_pkr
    if "shop_image_path" in payload.model_fields_set:
        if payload.shop_image_path is not None:
            cleaned_image_path = validate_owned_shop_image_path(
                current_user.id,
                payload.shop_image_path,
            )
            params["shop_image_path"] = cleaned_image_path
        else:
            params["shop_image_path"] = None
        set_clauses.append("shop_image_path = :shop_image_path")

    updated = (
        await session.execute(
            text(
                f"""
                UPDATE public.seller_profiles
                SET {", ".join(set_clauses)}
                WHERE id = :sid
                RETURNING id, shop_name_en, shop_name_ur, contact_phone,
                          pickup_enabled, delivery_enabled,
                          default_delivery_fee_pkr, max_delivery_radius_km,
                          min_order_amount_pkr, shop_image_path, updated_at
                """
            ),
            params,
        )
    ).mappings().one()

    return SellerProfilePatchResponse(
        seller_id=updated["id"],
        shop_name_en=updated["shop_name_en"],
        shop_name_ur=updated["shop_name_ur"],
        contact_phone=updated["contact_phone"],
        pickup_enabled=updated["pickup_enabled"],
        delivery_enabled=updated["delivery_enabled"],
        default_delivery_fee_pkr=updated["default_delivery_fee_pkr"],
        max_delivery_radius_km=updated["max_delivery_radius_km"],
        min_order_amount_pkr=updated["min_order_amount_pkr"],
        shop_image_path=updated["shop_image_path"],
        shop_image_url=build_public_shop_image_url(updated["shop_image_path"], settings=settings),
        updated_at=updated["updated_at"],
    )


# ---------------------------------------------------------------------------
# 6. PATCH /api/v1/seller/availability
# ---------------------------------------------------------------------------


@router.patch("/availability", response_model=SellerAvailabilityResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def update_seller_availability(
    request: Request,
    response: Response,
    payload: SellerAvailabilityUpdateRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerAvailabilityResponse:
    """Update seller availability controls (manual open, temp close, vacation dates) (`06` §5)."""
    sp = await _lock_seller_for_mutation(session, current_user=current_user)

    effective_vac_start = (
        payload.vacation_start_date
        if "vacation_start_date" in payload.model_fields_set
        else sp["vacation_start_date"]
    )
    effective_vac_end = (
        payload.vacation_end_date
        if "vacation_end_date" in payload.model_fields_set
        else sp["vacation_end_date"]
    )

    if (effective_vac_start is None) != (effective_vac_end is None):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "vacation_start_date and vacation_end_date must both be set or both be null.",
        )
    if (
        effective_vac_start is not None
        and effective_vac_end is not None
        and effective_vac_end < effective_vac_start
    ):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "vacation_end_date must be on or after vacation_start_date.",
        )

    set_clauses: list[str] = ["updated_at = NOW()"]
    params: dict[str, object] = {"sid": current_user.seller_id}

    if "is_manually_open" in payload.model_fields_set:
        set_clauses.append("is_manually_open = :is_manually_open")
        params["is_manually_open"] = payload.is_manually_open
    if "temp_closed_until" in payload.model_fields_set:
        set_clauses.append("temp_closed_until = :temp_closed_until")
        params["temp_closed_until"] = payload.temp_closed_until
    if "temp_close_reason" in payload.model_fields_set:
        set_clauses.append("temp_close_reason = :temp_close_reason")
        params["temp_close_reason"] = (
            payload.temp_close_reason.strip() if payload.temp_close_reason is not None else None
        )
    if "vacation_start_date" in payload.model_fields_set:
        set_clauses.append("vacation_start_date = :vacation_start_date")
        params["vacation_start_date"] = payload.vacation_start_date
    if "vacation_end_date" in payload.model_fields_set:
        set_clauses.append("vacation_end_date = :vacation_end_date")
        params["vacation_end_date"] = payload.vacation_end_date

    updated = (
        await session.execute(
            text(
                f"""
                UPDATE public.seller_profiles
                SET {", ".join(set_clauses)}
                WHERE id = :sid
                RETURNING id, is_manually_open, temp_closed_until, temp_close_reason,
                          vacation_start_date, vacation_end_date, updated_at
                """
            ),
            params,
        )
    ).mappings().one()

    return SellerAvailabilityResponse(
        seller_id=updated["id"],
        is_manually_open=updated["is_manually_open"],
        temp_closed_until=updated["temp_closed_until"],
        temp_close_reason=updated["temp_close_reason"],
        vacation_start_date=updated["vacation_start_date"],
        vacation_end_date=updated["vacation_end_date"],
        updated_at=updated["updated_at"],
    )


# ---------------------------------------------------------------------------
# 7. PUT /api/v1/seller/opening-hours
# ---------------------------------------------------------------------------


@router.put("/opening-hours", response_model=OpeningHoursResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def replace_opening_hours(
    request: Request,
    response: Response,
    payload: OpeningHoursPutRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> OpeningHoursResponse:
    """Atomically replace weekly seller_opening_hours (`06` §5)."""
    await _lock_seller_for_mutation(session, current_user=current_user)
    assert current_user.seller_id is not None

    await session.execute(
        text("DELETE FROM public.seller_opening_hours WHERE seller_id = :sid"),
        {"sid": current_user.seller_id},
    )

    ordered_slots = sorted(payload.slots, key=lambda s: (s.day_of_week, s.open_time))
    inserted_items: list[OpeningHourItem] = []
    for slot in ordered_slots:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.seller_opening_hours (
                        seller_id, day_of_week, open_time, close_time
                    )
                    VALUES (:sid, :dow, :open_time, :close_time)
                    RETURNING id, day_of_week, open_time, close_time
                    """
                ),
                {
                    "sid": current_user.seller_id,
                    "dow": slot.day_of_week,
                    "open_time": slot.open_time,
                    "close_time": slot.close_time,
                },
            )
        ).mappings().one()
        inserted_items.append(
            OpeningHourItem(
                id=row["id"],
                day_of_week=row["day_of_week"],
                open_time=row["open_time"],
                close_time=row["close_time"],
            )
        )

    return OpeningHoursResponse(seller_id=current_user.seller_id, slots=inserted_items)


# ---------------------------------------------------------------------------
# 8. PUT /api/v1/seller/service-areas
# ---------------------------------------------------------------------------


@router.put("/service-areas", response_model=ServiceAreasResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def replace_service_areas(
    request: Request,
    response: Response,
    payload: ServiceAreasPutRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> ServiceAreasResponse:
    """Atomically replace seller_service_areas, enforcing same-city active areas (`06` §5)."""
    sp = await _lock_seller_for_mutation(session, current_user=current_user)
    assert current_user.seller_id is not None

    area_ids = [item.area_id for item in payload.areas]
    if area_ids:
        valid_rows = (
            await session.execute(
                text(
                    """
                    SELECT id
                    FROM public.faisalabad_areas
                    WHERE id = ANY(CAST(:area_ids AS uuid[]))
                      AND city_id = :city_id
                      AND is_active = TRUE
                    """
                ),
                {"area_ids": area_ids, "city_id": sp["city_id"]},
            )
        ).scalars().all()
        valid_set = set(valid_rows)
        invalid_ids = [str(aid) for aid in area_ids if aid not in valid_set]
        if invalid_ids:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "One or more service areas are inactive or do not belong to the seller's city.",
                details={"invalid_area_ids": invalid_ids},
            )

    await session.execute(
        text("DELETE FROM public.seller_service_areas WHERE seller_id = :sid"),
        {"sid": current_user.seller_id},
    )

    for item in payload.areas:
        await session.execute(
            text(
                """
                INSERT INTO public.seller_service_areas (
                    seller_id, area_id, delivery_fee_override_pkr
                )
                VALUES (:sid, :area_id, :fee_override)
                """
            ),
            {
                "sid": current_user.seller_id,
                "area_id": item.area_id,
                "fee_override": item.delivery_fee_override_pkr,
            },
        )

    rows = (
        await session.execute(
            text(
                """
                SELECT sa.area_id, a.name_en AS area_name_en, a.name_ur AS area_name_ur,
                       sa.delivery_fee_override_pkr, sa.created_at
                FROM public.seller_service_areas sa
                JOIN public.faisalabad_areas a ON a.id = sa.area_id
                WHERE sa.seller_id = :sid
                ORDER BY a.name_en ASC
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().all()

    return ServiceAreasResponse(
        seller_id=current_user.seller_id,
        areas=[
            ServiceAreaItem(
                area_id=r["area_id"],
                area_name_en=r["area_name_en"],
                area_name_ur=r["area_name_ur"],
                delivery_fee_override_pkr=r["delivery_fee_override_pkr"],
                created_at=r["created_at"],
            )
            for r in rows
        ],
    )


# ---------------------------------------------------------------------------
# 9. GET /api/v1/seller/categories
# ---------------------------------------------------------------------------


@router.get("/categories", response_model=SellerCategoryListResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def list_seller_categories(
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerCategoryListResponse:
    """List the authenticated seller's non-deleted categories (`06` §5)."""
    rows = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, name_en, name_ur, display_order, is_active, created_at
                FROM public.seller_categories
                WHERE seller_id = :sid AND deleted_at IS NULL
                ORDER BY display_order ASC, created_at ASC, id ASC
                """
            ),
            {"sid": current_user.seller_id},
        )
    ).mappings().all()

    return SellerCategoryListResponse(
        items=[
            SellerCategoryItem(
                id=r["id"],
                seller_id=r["seller_id"],
                name_en=r["name_en"],
                name_ur=r["name_ur"],
                display_order=r["display_order"],
                is_active=r["is_active"],
                created_at=r["created_at"],
            )
            for r in rows
        ]
    )


# ---------------------------------------------------------------------------
# 10. POST /api/v1/seller/categories
# ---------------------------------------------------------------------------


@router.post(
    "/categories",
    response_model=SellerCategoryItem,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def create_seller_category(
    request: Request,
    response: Response,
    payload: SellerCategoryCreateRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerCategoryItem:
    """Create a seller shop category enforcing unique active LOWER(name_en) (`06` §5)."""
    name_en = payload.name_en.strip()
    name_ur = payload.name_ur.strip()

    dup = (
        await session.execute(
            text(
                """
                SELECT 1
                FROM public.seller_categories
                WHERE seller_id = :sid
                  AND deleted_at IS NULL
                  AND LOWER(name_en) = LOWER(:name_en)
                LIMIT 1
                """
            ),
            {"sid": current_user.seller_id, "name_en": name_en},
        )
    ).first()
    if dup is not None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "A category with this English name already exists for this shop.",
            details={"name_en": name_en},
        )

    row = (
        await session.execute(
            text(
                """
                INSERT INTO public.seller_categories (
                    seller_id, name_en, name_ur, display_order
                )
                VALUES (:sid, :name_en, :name_ur, :display_order)
                RETURNING id, seller_id, name_en, name_ur, display_order, is_active, created_at
                """
            ),
            {
                "sid": current_user.seller_id,
                "name_en": name_en,
                "name_ur": name_ur,
                "display_order": payload.display_order,
            },
        )
    ).mappings().one()

    return SellerCategoryItem(
        id=row["id"],
        seller_id=row["seller_id"],
        name_en=row["name_en"],
        name_ur=row["name_ur"],
        display_order=row["display_order"],
        is_active=row["is_active"],
        created_at=row["created_at"],
    )


# ---------------------------------------------------------------------------
# 11. PATCH /api/v1/seller/categories/{category_id}
# ---------------------------------------------------------------------------


@router.patch("/categories/{category_id}", response_model=SellerCategoryItem)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def update_seller_category(
    category_id: uuid.UUID,
    request: Request,
    response: Response,
    payload: SellerCategoryUpdateRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerCategoryItem:
    """Update a seller category with explicit ownership check (`06` §5)."""
    assert current_user.seller_id is not None
    existing = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, name_en, name_ur, display_order, is_active, deleted_at
                FROM public.seller_categories
                WHERE id = :cid
                FOR UPDATE
                """
            ),
            {"cid": category_id},
        )
    ).mappings().first()

    if existing is None or existing["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Category not found.")
    assert_owner(existing["seller_id"], current_user.seller_id)

    set_clauses: list[str] = []
    params: dict[str, object] = {"cid": category_id}

    if "name_en" in payload.model_fields_set and payload.name_en is not None:
        new_name_en = payload.name_en.strip()
        dup = (
            await session.execute(
                text(
                    """
                    SELECT 1
                    FROM public.seller_categories
                    WHERE seller_id = :sid
                      AND deleted_at IS NULL
                      AND id <> :cid
                      AND LOWER(name_en) = LOWER(:name_en)
                    LIMIT 1
                    """
                ),
                {"sid": current_user.seller_id, "cid": category_id, "name_en": new_name_en},
            )
        ).first()
        if dup is not None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "A category with this English name already exists for this shop.",
                details={"name_en": new_name_en},
            )
        set_clauses.append("name_en = :name_en")
        params["name_en"] = new_name_en

    if "name_ur" in payload.model_fields_set and payload.name_ur is not None:
        set_clauses.append("name_ur = :name_ur")
        params["name_ur"] = payload.name_ur.strip()
    if "display_order" in payload.model_fields_set:
        set_clauses.append("display_order = :display_order")
        params["display_order"] = payload.display_order
    if "is_active" in payload.model_fields_set:
        set_clauses.append("is_active = :is_active")
        params["is_active"] = payload.is_active

    row = (
        await session.execute(
            text(
                f"""
                UPDATE public.seller_categories
                SET {", ".join(set_clauses)}
                WHERE id = :cid
                RETURNING id, seller_id, name_en, name_ur, display_order, is_active, created_at
                """
            ),
            params,
        )
    ).mappings().one()

    return SellerCategoryItem(
        id=row["id"],
        seller_id=row["seller_id"],
        name_en=row["name_en"],
        name_ur=row["name_ur"],
        display_order=row["display_order"],
        is_active=row["is_active"],
        created_at=row["created_at"],
    )


# ---------------------------------------------------------------------------
# 12. DELETE /api/v1/seller/categories/{category_id}
# ---------------------------------------------------------------------------


@router.delete("/categories/{category_id}", response_model=SellerCategoryDeleteResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def delete_seller_category(
    category_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> SellerCategoryDeleteResponse:
    """Soft-delete a seller category unless active non-deleted listings reference it (`06` §5)."""
    assert current_user.seller_id is not None
    existing = (
        await session.execute(
            text(
                """
                SELECT id, seller_id, deleted_at
                FROM public.seller_categories
                WHERE id = :cid
                FOR UPDATE
                """
            ),
            {"cid": category_id},
        )
    ).mappings().first()

    if existing is None or existing["deleted_at"] is not None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Category not found.")
    assert_owner(existing["seller_id"], current_user.seller_id)

    in_use = (
        await session.execute(
            text(
                """
                SELECT 1
                FROM public.seller_listings
                WHERE seller_category_id = :cid
                  AND seller_id = :sid
                  AND deleted_at IS NULL
                LIMIT 1
                """
            ),
            {"cid": category_id, "sid": current_user.seller_id},
        )
    ).first()
    if in_use is not None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Cannot delete category while active listings reference it.",
            details={"category_id": str(category_id)},
        )

    row = (
        await session.execute(
            text(
                """
                UPDATE public.seller_categories
                SET deleted_at = NOW(),
                    is_active = FALSE
                WHERE id = :cid
                RETURNING id, is_active, deleted_at
                """
            ),
            {"cid": category_id},
        )
    ).mappings().one()

    return SellerCategoryDeleteResponse(
        id=row["id"],
        is_active=row["is_active"],
        deleted_at=row["deleted_at"],
    )


# ---------------------------------------------------------------------------
# 13. GET /api/v1/seller/global-products
# ---------------------------------------------------------------------------


@router.get("/global-products", response_model=PaginatedResponse[GlobalProductItem])
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def list_seller_global_products(
    request: Request,
    response: Response,
    q: str | None = Query(default=None, max_length=120),
    marketplace_category_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[GlobalProductItem]:
    """List active global products for 1-tap import into shop listings (`06` §5)."""
    where_clauses = ["gp.is_active = TRUE"]
    params: dict[str, object] = {"limit": limit, "offset": offset}

    if marketplace_category_id is not None:
        where_clauses.append("gp.marketplace_category_id = :mcat_id")
        params["mcat_id"] = marketplace_category_id

    if q is not None and q.strip():
        where_clauses.append(
            "(gp.canonical_name_en ILIKE :pattern "
            "OR gp.canonical_name_ur ILIKE :pattern "
            "OR gp.roman_urdu_aliases ILIKE :pattern)"
        )
        params["pattern"] = f"%{q.strip()}%"

    where_sql = " AND ".join(where_clauses)

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.global_products gp WHERE {where_sql}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT gp.id, gp.marketplace_category_id,
                       mc.name_en AS marketplace_category_name_en,
                       mc.name_ur AS marketplace_category_name_ur,
                       gp.canonical_name_en, gp.canonical_name_ur,
                       gp.roman_urdu_aliases, gp.default_unit_type,
                       gp.reference_image_path, gp.current_version, gp.updated_at
                FROM public.global_products gp
                JOIN public.marketplace_categories mc ON mc.id = gp.marketplace_category_id
                WHERE {where_sql}
                ORDER BY gp.canonical_name_en ASC, gp.id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items = [
        GlobalProductItem(
            id=r["id"],
            marketplace_category_id=r["marketplace_category_id"],
            marketplace_category_name_en=r["marketplace_category_name_en"],
            marketplace_category_name_ur=r["marketplace_category_name_ur"],
            canonical_name_en=r["canonical_name_en"],
            canonical_name_ur=r["canonical_name_ur"],
            roman_urdu_aliases=r["roman_urdu_aliases"],
            default_unit_type=r["default_unit_type"],
            reference_image_path=r["reference_image_path"],
            current_version=r["current_version"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


# ---------------------------------------------------------------------------
# 14. POST /api/v1/seller/global-product-suggestions
# ---------------------------------------------------------------------------


@router.post(
    "/global-product-suggestions",
    response_model=GlobalProductSuggestionResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def create_global_product_suggestion(
    request: Request,
    response: Response,
    payload: GlobalProductSuggestionCreateRequest,
    current_user: CurrentUser = Depends(require_seller),
    session: AsyncSession = Depends(get_db),
) -> GlobalProductSuggestionResponse:
    """Suggest a custom item for the Global Library, verifying source_listing_id ownership (`06` §5)."""
    assert current_user.seller_id is not None

    if payload.suggested_marketplace_category_id is not None:
        cat_row = (
            await session.execute(
                text(
                    """
                    SELECT id
                    FROM public.marketplace_categories
                    WHERE id = :mcat_id AND is_active = TRUE
                    """
                ),
                {"mcat_id": payload.suggested_marketplace_category_id},
            )
        ).mappings().first()
        if cat_row is None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Invalid or inactive suggested_marketplace_category_id.",
                details={"suggested_marketplace_category_id": str(payload.suggested_marketplace_category_id)},
            )
        resolved_mcat_id: uuid.UUID = cat_row["id"]
    else:
        default_cat_row = (
            await session.execute(
                text(
                    """
                    SELECT id
                    FROM public.marketplace_categories
                    WHERE is_active = TRUE
                    ORDER BY (CASE WHEN slug = 'vegetables' THEN 0 ELSE 1 END) ASC,
                             display_order ASC,
                             name_en ASC
                    LIMIT 1
                    """
                )
            )
        ).mappings().first()
        if default_cat_row is None:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "No active marketplace category is available.",
            )
        resolved_mcat_id = default_cat_row["id"]

    if payload.source_listing_id is not None:
        listing_row = (
            await session.execute(
                text(
                    """
                    SELECT id, seller_id, deleted_at
                    FROM public.seller_listings
                    WHERE id = :lid
                    """
                ),
                {"lid": payload.source_listing_id},
            )
        ).mappings().first()
        if listing_row is None or listing_row["deleted_at"] is not None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Source listing not found.")
        assert_owner(listing_row["seller_id"], current_user.seller_id)

    row = (
        await session.execute(
            text(
                """
                INSERT INTO public.global_product_suggestions (
                    seller_id, source_listing_id, suggested_marketplace_category_id,
                    suggested_name_en, suggested_name_ur, suggested_unit_type,
                    notes, reference_image_path, status
                )
                VALUES (
                    :sid, :source_listing_id, :mcat_id,
                    :name_en, :name_ur, :unit_type,
                    :notes, :reference_image_path, 'PENDING'
                )
                RETURNING id, seller_id, source_listing_id, suggested_marketplace_category_id,
                          suggested_name_en, suggested_name_ur, suggested_unit_type,
                          notes, reference_image_path, status, created_at
                """
            ),
            {
                "sid": current_user.seller_id,
                "source_listing_id": payload.source_listing_id,
                "mcat_id": resolved_mcat_id,
                "name_en": payload.suggested_name_en.strip(),
                "name_ur": payload.suggested_name_ur.strip(),
                "unit_type": payload.suggested_unit_type,
                "notes": payload.notes.strip() if payload.notes else None,
                "reference_image_path": (
                    payload.reference_image_path.strip() if payload.reference_image_path else None
                ),
            },
        )
    ).mappings().one()

    return GlobalProductSuggestionResponse(
        id=row["id"],
        seller_id=row["seller_id"],
        source_listing_id=row["source_listing_id"],
        suggested_marketplace_category_id=row["suggested_marketplace_category_id"],
        suggested_name_en=row["suggested_name_en"],
        suggested_name_ur=row["suggested_name_ur"],
        suggested_unit_type=row["suggested_unit_type"],
        notes=row["notes"],
        reference_image_path=row["reference_image_path"],
        status=row["status"],
        created_at=row["created_at"],
    )
