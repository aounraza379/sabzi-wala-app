"""Thin FastAPI routes for Super-Admin Governance: Users, Platform Settings, Geography, Categories, Audit Logs (`06` §10)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_auth_admin_client, require_super_admin
from app.api.v1.discovery import (
    invalidate_city_timezone_cache,
    invalidate_pickup_radii_cache,
)
from app.core.db import get_db
from app.schemas.admin import (
    AdminAreaCreateRequest,
    AdminAreaResponse,
    AdminAreaUpdateRequest,
    AdminAuditLogItem,
    AdminCityCreateRequest,
    AdminCityResponse,
    AdminCityUpdateRequest,
    AdminMarketplaceCategoryCreateRequest,
    AdminMarketplaceCategoryResponse,
    AdminMarketplaceCategoryUpdateRequest,
    AdminUserCreateRequest,
    AdminUserCreateResponse,
    AdminUserItem,
    AdminUserRevokeResponse,
    PlatformSettingsResponse,
    PlatformSettingsUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.admin.governance import (
    check_admin_email_available,
    create_area,
    create_city,
    create_marketplace_category,
    get_platform_settings,
    list_admin_audit_logs,
    list_admin_users,
    provision_operational_admin_in_db,
    revoke_operational_admin,
    update_area,
    update_city,
    update_marketplace_category,
    update_platform_settings,
)
from app.services.supabase_auth_admin import AuthAdminClient

router = APIRouter(prefix="/admin", tags=["admin-governance"])


def get_utc_now() -> datetime:
    """Injectable UTC clock dependency (override in tests instead of sleeping)."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# 17. Admin User Management (super_admin ONLY)
# ---------------------------------------------------------------------------


@router.get(
    "/users",
    response_model=PaginatedResponse[AdminUserItem],
)
async def get_admin_users(
    include_revoked: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AdminUserItem]:
    """List operational_admin & super_admin accounts (`super_admin` ONLY)."""
    return await list_admin_users(
        session,
        include_revoked=include_revoked,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/users",
    response_model=AdminUserCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_admin_user(
    payload: AdminUserCreateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    auth_admin_client: AuthAdminClient = Depends(get_auth_admin_client),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminUserCreateResponse:
    """Provision a new `operational_admin` account (`super_admin` ONLY).

    Commits the read-only pre-check BEFORE calling `AuthAdminClient.create_user`
    so zero DB locks are held across external HTTP calls, then persists DB rows
    and commits.
    """
    await check_admin_email_available(session, email=payload.email)
    await session.commit()

    created = await auth_admin_client.create_user(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
    )

    result = await provision_operational_admin_in_db(
        session,
        new_user_id=created.id,
        email=created.email,
        full_name=payload.full_name,
        super_admin=current_user,
        now_utc=now_utc,
    )
    await session.commit()
    return result


@router.delete(
    "/users/{user_id}",
    response_model=AdminUserRevokeResponse,
)
async def delete_admin_user(
    user_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminUserRevokeResponse:
    """Revoke an active `operational_admin` role (`super_admin` ONLY)."""
    return await revoke_operational_admin(
        session,
        target_user_id=user_id,
        super_admin=current_user,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 18. Platform Settings (super_admin ONLY)
# ---------------------------------------------------------------------------


@router.get(
    "/platform-settings",
    response_model=PlatformSettingsResponse,
)
async def get_admin_platform_settings(
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
) -> PlatformSettingsResponse:
    """Read singleton `platform_settings` (`super_admin` ONLY)."""
    return await get_platform_settings(session)


@router.patch(
    "/platform-settings",
    response_model=PlatformSettingsResponse,
)
async def patch_admin_platform_settings(
    payload: PlatformSettingsUpdateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> PlatformSettingsResponse:
    """Update singleton `platform_settings` (`super_admin` ONLY)."""
    result = await update_platform_settings(
        session,
        super_admin=current_user,
        payload=payload,
        now_utc=now_utc,
    )
    invalidate_pickup_radii_cache()
    return result


# ---------------------------------------------------------------------------
# 19. Cities, Areas & Marketplace Categories (super_admin ONLY)
# ---------------------------------------------------------------------------


@router.post(
    "/cities",
    response_model=AdminCityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_admin_city(
    payload: AdminCityCreateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminCityResponse:
    """Create a city (`super_admin` ONLY)."""
    result = await create_city(
        session,
        super_admin=current_user,
        payload=payload,
        now_utc=now_utc,
    )
    invalidate_city_timezone_cache(result.id)
    return result


@router.patch(
    "/cities/{city_id}",
    response_model=AdminCityResponse,
)
async def patch_admin_city(
    city_id: uuid.UUID,
    payload: AdminCityUpdateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminCityResponse:
    """Update a city (`super_admin` ONLY)."""
    result = await update_city(
        session,
        city_id=city_id,
        super_admin=current_user,
        payload=payload,
        now_utc=now_utc,
    )
    invalidate_city_timezone_cache(city_id)
    return result


@router.post(
    "/areas",
    response_model=AdminAreaResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_admin_area(
    payload: AdminAreaCreateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminAreaResponse:
    """Create a curated area (`super_admin` ONLY)."""
    return await create_area(session, super_admin=current_user, payload=payload, now_utc=now_utc)


@router.patch(
    "/areas/{area_id}",
    response_model=AdminAreaResponse,
)
async def patch_admin_area(
    area_id: uuid.UUID,
    payload: AdminAreaUpdateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminAreaResponse:
    """Update a curated area (`super_admin` ONLY)."""
    return await update_area(
        session,
        area_id=area_id,
        super_admin=current_user,
        payload=payload,
        now_utc=now_utc,
    )


@router.post(
    "/marketplace-categories",
    response_model=AdminMarketplaceCategoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_admin_marketplace_category(
    payload: AdminMarketplaceCategoryCreateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminMarketplaceCategoryResponse:
    """Create a marketplace category (`super_admin` ONLY)."""
    return await create_marketplace_category(
        session,
        super_admin=current_user,
        payload=payload,
        now_utc=now_utc,
    )


@router.patch(
    "/marketplace-categories/{category_id}",
    response_model=AdminMarketplaceCategoryResponse,
)
async def patch_admin_marketplace_category(
    category_id: uuid.UUID,
    payload: AdminMarketplaceCategoryUpdateRequest,
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
    now_utc: datetime = Depends(get_utc_now),
) -> AdminMarketplaceCategoryResponse:
    """Update a marketplace category (`super_admin` ONLY)."""
    return await update_marketplace_category(
        session,
        category_id=category_id,
        super_admin=current_user,
        payload=payload,
        now_utc=now_utc,
    )


# ---------------------------------------------------------------------------
# 20. Audit Logs (super_admin ONLY)
# ---------------------------------------------------------------------------


@router.get(
    "/audit-logs",
    response_model=PaginatedResponse[AdminAuditLogItem],
)
async def get_admin_audit_logs(
    action_type: str | None = Query(default=None),
    target_entity_type: str | None = Query(default=None),
    admin_user_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_super_admin),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AdminAuditLogItem]:
    """Paginated read-only `admin_audit_logs` feed (`super_admin` ONLY, `limit <= 30`)."""
    return await list_admin_audit_logs(
        session,
        action_type=action_type,
        target_entity_type=target_entity_type,
        admin_user_id=admin_user_id,
        limit=limit,
        offset=offset,
    )
