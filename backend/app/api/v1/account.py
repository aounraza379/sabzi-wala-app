"""Account profile, device tokens, security events, addresses & deletion endpoints (`06` §3)."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, assert_owner, get_current_user, require_roles
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, get_client_ip, limiter
from app.schemas.account import (
    AccountDeletionResponse,
    AddressCreateRequest,
    AddressDeleteResponse,
    AddressItem,
    AddressListResponse,
    AddressUpdateRequest,
    DeviceTokenDeleteResponse,
    DeviceTokenResponse,
    DeviceTokenUpsertRequest,
    PasswordChangedEventResponse,
    ProfileResponse,
    ProfileUpdateRequest,
    SecurityEventItem,
)
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.services.anonymization import (
    AnonymizationTxResult,
    execute_anonymization_tx,
    run_post_commit_external_cleanup,
)

router = APIRouter(prefix="/account", tags=["account"])


def get_external_cleanup_runner() -> Callable[[AnonymizationTxResult, Settings], Awaitable[str]]:
    """Injectable external cleanup runner (override in tests to avoid live HTTP/sleep)."""

    async def _runner(result: AnonymizationTxResult, settings: Settings) -> str:
        return await run_post_commit_external_cleanup(result, settings=settings)

    return _runner


async def _validate_active_area_city(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    area_id: uuid.UUID,
) -> tuple[str, str]:
    row = (
        await session.execute(
            text(
                """
                SELECT a.name_en, a.name_ur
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
    ).mappings().first()
    if row is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Invalid or inactive (area_id, city_id) combination.",
            details={"city_id": str(city_id), "area_id": str(area_id)},
        )
    return (str(row["name_en"]), str(row["name_ur"]))


@router.patch("/profile", response_model=ProfileResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def update_profile(
    request: Request,
    response: Response,
    payload: ProfileUpdateRequest,
    current_user: CurrentUser = Depends(require_roles("customer", "seller")),
    session: AsyncSession = Depends(get_db),
) -> ProfileResponse:
    """Update full_name, contact_phone, and/or preferred_language (`06` §3)."""
    set_clauses: list[str] = ["updated_at = NOW()"]
    params: dict[str, object] = {"uid": current_user.id}

    if payload.full_name is not None:
        set_clauses.append("full_name = :full_name")
        params["full_name"] = payload.full_name.strip()
    if payload.contact_phone is not None:
        set_clauses.append("contact_phone = :contact_phone")
        params["contact_phone"] = payload.contact_phone.strip()
    if payload.preferred_language is not None:
        set_clauses.append("preferred_language = :preferred_language")
        params["preferred_language"] = payload.preferred_language

    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        row = (
            await session.execute(
                text(
                    f"""
                    UPDATE public.user_profiles
                    SET {", ".join(set_clauses)}
                    WHERE id = :uid
                    RETURNING id, full_name, email, contact_phone, preferred_language, updated_at
                    """
                ),
                params,
            )
        ).mappings().first()

    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "User profile not found.")

    return ProfileResponse(
        user_id=row["id"],
        full_name=row["full_name"],
        email=row["email"],
        contact_phone=row["contact_phone"],
        preferred_language=row["preferred_language"],
        updated_at=row["updated_at"],
    )


@router.post("/device-tokens", response_model=DeviceTokenResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def upsert_device_token(
    request: Request,
    response: Response,
    payload: DeviceTokenUpsertRequest,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DeviceTokenResponse:
    """Upsert caller's FCM device token (`is_active = TRUE, last_seen_at = NOW()`)."""
    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.user_device_tokens (user_id, fcm_token, platform, is_active, last_seen_at)
                    VALUES (:uid, :fcm_token, :platform, TRUE, NOW())
                    ON CONFLICT (fcm_token) DO UPDATE
                    SET user_id = EXCLUDED.user_id,
                        platform = EXCLUDED.platform,
                        is_active = TRUE,
                        last_seen_at = NOW()
                    RETURNING id, user_id, fcm_token, platform, is_active, last_seen_at, created_at
                    """
                ),
                {
                    "uid": current_user.id,
                    "fcm_token": payload.fcm_token,
                    "platform": payload.platform,
                },
            )
        ).mappings().one()

    return DeviceTokenResponse(
        id=row["id"],
        user_id=row["user_id"],
        fcm_token=row["fcm_token"],
        platform=row["platform"],
        is_active=bool(row["is_active"]),
        last_seen_at=row["last_seen_at"],
        created_at=row["created_at"],
    )


@router.delete("/device-tokens/{token_id}", response_model=DeviceTokenDeleteResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def deactivate_device_token(
    request: Request,
    response: Response,
    token_id: uuid.UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DeviceTokenDeleteResponse:
    """Deactivate caller's device FCM token on sign-out (owner only)."""
    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        existing = (
            await session.execute(
                text(
                    """
                    SELECT id, user_id
                    FROM public.user_device_tokens
                    WHERE id = :token_id
                    """
                ),
                {"token_id": token_id},
            )
        ).mappings().first()
        if existing is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Device token not found.")
        assert_owner(existing["user_id"], current_user.id, "You do not own this device token.")

        await session.execute(
            text(
                """
                UPDATE public.user_device_tokens
                SET is_active = FALSE
                WHERE id = :token_id
                """
            ),
            {"token_id": token_id},
        )

    return DeviceTokenDeleteResponse(id=token_id, is_active=False)


@router.get("/security-events", response_model=PaginatedResponse[SecurityEventItem])
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def list_security_events(
    request: Request,
    response: Response,
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_roles("customer", "seller")),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[SecurityEventItem]:
    """Paginated (<= 30) append-only security events for the authenticated caller."""
    total = int(
        (
            await session.execute(
                text("SELECT COUNT(*) FROM public.user_security_events WHERE user_id = :uid"),
                {"uid": current_user.id},
            )
        ).scalar_one()
    )
    rows = (
        await session.execute(
            text(
                """
                SELECT id, event_type, ip_address, user_agent, metadata_json, created_at
                FROM public.user_security_events
                WHERE user_id = :uid
                ORDER BY created_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"uid": current_user.id, "limit": limit, "offset": offset},
        )
    ).mappings().all()

    items = [
        SecurityEventItem(
            id=r["id"],
            event_type=r["event_type"],
            ip_address=r["ip_address"],
            user_agent=r["user_agent"],
            metadata_json=dict(r["metadata_json"] or {}),
            created_at=r["created_at"],
        )
        for r in rows
    ]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


@router.post("/security-events/password-changed", response_model=PasswordChangedEventResponse, status_code=201)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def record_password_changed(
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(require_roles("customer", "seller")),
    session: AsyncSession = Depends(get_db),
) -> PasswordChangedEventResponse:
    """Record PASSWORD_CHANGED audit row post Supabase Auth password update."""
    ip_address = get_client_ip(request)
    user_agent = request.headers.get("User-Agent")

    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.user_security_events (user_id, event_type, ip_address, user_agent)
                    VALUES (:uid, 'PASSWORD_CHANGED', :ip_address, :user_agent)
                    RETURNING id, event_type, created_at
                    """
                ),
                {"uid": current_user.id, "ip_address": ip_address, "user_agent": user_agent},
            )
        ).mappings().one()

    return PasswordChangedEventResponse(
        id=row["id"],
        event_type=row["event_type"],
        created_at=row["created_at"],
    )


@router.get("/addresses", response_model=AddressListResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def list_addresses(
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
) -> AddressListResponse:
    """List caller's non-deleted saved delivery addresses."""
    rows = (
        await session.execute(
            text(
                """
                SELECT
                    ua.id,
                    ua.user_id,
                    ua.city_id,
                    ua.area_id,
                    a.name_en AS area_name_en,
                    a.name_ur AS area_name_ur,
                    ua.label,
                    ua.street_address,
                    ua.landmark,
                    ua.lat,
                    ua.lng,
                    ua.is_default,
                    ua.created_at
                FROM public.user_addresses ua
                JOIN public.faisalabad_areas a ON a.id = ua.area_id
                WHERE ua.user_id = :uid
                  AND ua.deleted_at IS NULL
                ORDER BY ua.is_default DESC, ua.created_at DESC, ua.id DESC
                """
            ),
            {"uid": current_user.id},
        )
    ).mappings().all()

    return AddressListResponse(
        items=[
            AddressItem(
                id=r["id"],
                user_id=r["user_id"],
                city_id=r["city_id"],
                area_id=r["area_id"],
                area_name_en=r["area_name_en"],
                area_name_ur=r["area_name_ur"],
                label=r["label"],
                street_address=r["street_address"],
                landmark=r["landmark"],
                lat=float(r["lat"]),
                lng=float(r["lng"]),
                is_default=bool(r["is_default"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]
    )


@router.post("/addresses", response_model=AddressItem, status_code=201)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def create_address(
    request: Request,
    response: Response,
    payload: AddressCreateRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
) -> AddressItem:
    """Create a saved delivery address, atomically swapping default if requested."""
    area_name_en, area_name_ur = await _validate_active_area_city(
        session, city_id=payload.city_id, area_id=payload.area_id
    )

    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        if payload.is_default:
            await session.execute(
                text(
                    """
                    UPDATE public.user_addresses
                    SET is_default = FALSE
                    WHERE user_id = :uid AND is_default = TRUE AND deleted_at IS NULL
                    """
                ),
                {"uid": current_user.id},
            )

        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO public.user_addresses (
                        user_id, city_id, area_id, label, street_address, landmark, lat, lng, is_default
                    )
                    VALUES (
                        :uid, :city_id, :area_id, :label, :street_address, :landmark, :lat, :lng, :is_default
                    )
                    RETURNING id, user_id, city_id, area_id, label, street_address, landmark, lat, lng, is_default, created_at
                    """
                ),
                {
                    "uid": current_user.id,
                    "city_id": payload.city_id,
                    "area_id": payload.area_id,
                    "label": payload.label.strip(),
                    "street_address": payload.street_address.strip(),
                    "landmark": payload.landmark.strip() if payload.landmark is not None else None,
                    "lat": payload.lat,
                    "lng": payload.lng,
                    "is_default": payload.is_default,
                },
            )
        ).mappings().one()

    return AddressItem(
        id=row["id"],
        user_id=row["user_id"],
        city_id=row["city_id"],
        area_id=row["area_id"],
        area_name_en=area_name_en,
        area_name_ur=area_name_ur,
        label=row["label"],
        street_address=row["street_address"],
        landmark=row["landmark"],
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        is_default=bool(row["is_default"]),
        created_at=row["created_at"],
    )


@router.patch("/addresses/{address_id}", response_model=AddressItem)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def update_address(
    request: Request,
    response: Response,
    address_id: uuid.UUID,
    payload: AddressUpdateRequest,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
) -> AddressItem:
    """Update a saved address or atomically switch `is_default = TRUE` (owner only)."""
    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        existing = (
            await session.execute(
                text(
                    """
                    SELECT id, user_id, city_id, area_id, deleted_at
                    FROM public.user_addresses
                    WHERE id = :address_id
                    FOR UPDATE
                    """
                ),
                {"address_id": address_id},
            )
        ).mappings().first()

        if existing is None or existing["deleted_at"] is not None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Address not found.")
        assert_owner(existing["user_id"], current_user.id, "You do not own this address.")

        target_city_id = payload.city_id if payload.city_id is not None else existing["city_id"]
        target_area_id = payload.area_id if payload.area_id is not None else existing["area_id"]
        area_name_en, area_name_ur = await _validate_active_area_city(
            session, city_id=target_city_id, area_id=target_area_id
        )

        if payload.is_default is True:
            await session.execute(
                text(
                    """
                    UPDATE public.user_addresses
                    SET is_default = FALSE
                    WHERE user_id = :uid
                      AND is_default = TRUE
                      AND deleted_at IS NULL
                      AND id <> :address_id
                    """
                ),
                {"uid": current_user.id, "address_id": address_id},
            )

        set_clauses: list[str] = []
        params: dict[str, object] = {"address_id": address_id}
        if payload.city_id is not None:
            set_clauses.append("city_id = :city_id")
            params["city_id"] = payload.city_id
        if payload.area_id is not None:
            set_clauses.append("area_id = :area_id")
            params["area_id"] = payload.area_id
        if payload.label is not None:
            set_clauses.append("label = :label")
            params["label"] = payload.label.strip()
        if payload.street_address is not None:
            set_clauses.append("street_address = :street_address")
            params["street_address"] = payload.street_address.strip()
        if payload.landmark is not None:
            set_clauses.append("landmark = :landmark")
            params["landmark"] = payload.landmark.strip()
        if payload.lat is not None:
            set_clauses.append("lat = :lat")
            params["lat"] = payload.lat
        if payload.lng is not None:
            set_clauses.append("lng = :lng")
            params["lng"] = payload.lng
        if payload.is_default is not None:
            set_clauses.append("is_default = :is_default")
            params["is_default"] = payload.is_default

        row = (
            await session.execute(
                text(
                    f"""
                    UPDATE public.user_addresses
                    SET {", ".join(set_clauses)}
                    WHERE id = :address_id
                    RETURNING id, user_id, city_id, area_id, label, street_address, landmark, lat, lng, is_default, created_at
                    """
                ),
                params,
            )
        ).mappings().one()

    return AddressItem(
        id=row["id"],
        user_id=row["user_id"],
        city_id=row["city_id"],
        area_id=row["area_id"],
        area_name_en=area_name_en,
        area_name_ur=area_name_ur,
        label=row["label"],
        street_address=row["street_address"],
        landmark=row["landmark"],
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        is_default=bool(row["is_default"]),
        created_at=row["created_at"],
    )


@router.delete("/addresses/{address_id}", response_model=AddressDeleteResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def delete_address(
    request: Request,
    response: Response,
    address_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_roles("customer")),
    session: AsyncSession = Depends(get_db),
) -> AddressDeleteResponse:
    """Soft-delete caller's saved address (`deleted_at = NOW(), is_default = FALSE`)."""
    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        existing = (
            await session.execute(
                text(
                    """
                    SELECT id, user_id, deleted_at
                    FROM public.user_addresses
                    WHERE id = :address_id
                    FOR UPDATE
                    """
                ),
                {"address_id": address_id},
            )
        ).mappings().first()

        if existing is None or existing["deleted_at"] is not None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Address not found.")
        assert_owner(existing["user_id"], current_user.id, "You do not own this address.")

        deleted_at = (
            await session.execute(
                text(
                    """
                    UPDATE public.user_addresses
                    SET deleted_at = NOW(), is_default = FALSE
                    WHERE id = :address_id
                    RETURNING deleted_at
                    """
                ),
                {"address_id": address_id},
            )
        ).scalar_one()

    return AddressDeleteResponse(id=address_id, deleted_at=deleted_at)


@router.post("/deletion-request", response_model=AccountDeletionResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def request_account_deletion(
    request: Request,
    response: Response,
    current_user: CurrentUser = Depends(require_roles("customer", "seller")),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    cleanup_runner: Callable[[AnonymizationTxResult, Settings], Awaitable[str]] = Depends(
        get_external_cleanup_runner
    ),
) -> AccountDeletionResponse:
    """Atomic blocking check + full customer/seller PII anonymization (`05` §6, `06` §3.1)."""
    ip_address = get_client_ip(request)
    user_agent = request.headers.get("User-Agent")

    tx_result = await execute_anonymization_tx(
        session,
        user_id=current_user.id,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    cleanup_status = await cleanup_runner(tx_result, settings)
    return AccountDeletionResponse(
        status="ANONYMIZED",
        anonymized_at=tx_result.anonymized_at,
        cleanup_status=cleanup_status,  # type: ignore[arg-type]
    )
