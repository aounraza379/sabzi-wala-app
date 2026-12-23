"""Super-Admin governance services: Admin Users, Platform Settings, Cities/Areas/Categories, Audit Logs (`06` §10)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.errors import AppError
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
    AdminUserCreateResponse,
    AdminUserItem,
    AdminUserRevokeResponse,
    PlatformSettingsResponse,
    PlatformSettingsUpdateRequest,
)
from app.schemas.common import PaginatedResponse, build_paginated_response
from app.services.admin.audit import record_admin_audit_log
from app.services.order_events import NotificationSpec, emit_entity_notification

_TWO_DP = Decimal("0.01")
_THREE_DP = Decimal("0.001")
_WEIGHT_TOLERANCE = Decimal("0.001")


def _q2(val: Decimal | str | int) -> Decimal:
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _q3(val: Decimal | str | int) -> Decimal:
    return Decimal(val).quantize(_THREE_DP, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# 17. GET / POST / DELETE /api/v1/admin/users (super_admin ONLY)
# ---------------------------------------------------------------------------


async def list_admin_users(
    session: AsyncSession,
    *,
    include_revoked: bool = False,
    limit: int = 30,
    offset: int = 0,
) -> PaginatedResponse[AdminUserItem]:
    """List operational_admin and super_admin accounts."""
    revoked_clause = "" if include_revoked else "AND ur.revoked_at IS NULL"

    total = int(
        (
            await session.execute(
                text(
                    f"""
                    SELECT COUNT(*)
                    FROM public.user_roles ur
                    WHERE ur.role IN ('operational_admin', 'super_admin')
                      {revoked_clause}
                    """
                )
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT
                    ur.user_id,
                    up.email,
                    up.full_name,
                    ur.role,
                    (ur.revoked_at IS NULL) AS is_active,
                    ur.granted_by,
                    ur.created_at,
                    ur.revoked_at,
                    ur.revoked_by
                FROM public.user_roles ur
                JOIN public.user_profiles up ON up.id = ur.user_id
                WHERE ur.role IN ('operational_admin', 'super_admin')
                  {revoked_clause}
                ORDER BY ur.created_at DESC, ur.id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"limit": limit, "offset": offset},
        )
    ).mappings().all()

    items = [AdminUserItem(**dict(r)) for r in rows]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)


async def check_admin_email_available(
    session: AsyncSession,
    *,
    email: str,
) -> None:
    """Unlocked pre-check before calling Supabase Auth Admin create_user."""
    existing = (
        await session.execute(
            text(
                """
                SELECT id
                FROM public.user_profiles
                WHERE LOWER(email) = LOWER(:email)
                  AND anonymized_at IS NULL
                """
            ),
            {"email": email},
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "An active user profile with this email already exists.",
            details={"email": email},
        )


async def provision_operational_admin_in_db(
    session: AsyncSession,
    *,
    new_user_id: uuid.UUID,
    email: str,
    full_name: str,
    super_admin: CurrentUser,
    now_utc: datetime | None = None,
) -> AdminUserCreateResponse:
    """Insert `user_profiles` + active `operational_admin` `user_roles` + `admin_audit_logs`."""
    ts = now_utc or datetime.now(timezone.utc)

    await session.execute(
        text(
            """
            INSERT INTO public.user_profiles (
                id, full_name, email, preferred_language, created_at, updated_at
            )
            VALUES (
                :uid, :full_name, :email, 'en', :ts, :ts
            )
            ON CONFLICT (id) DO UPDATE
            SET full_name = EXCLUDED.full_name,
                email = EXCLUDED.email,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {"uid": new_user_id, "full_name": full_name, "email": email, "ts": ts},
    )

    await session.execute(
        text(
            """
            INSERT INTO public.user_roles (user_id, role, granted_by, created_at)
            VALUES (:uid, 'operational_admin', :granted_by, :ts)
            ON CONFLICT (user_id, role) WHERE revoked_at IS NULL DO NOTHING
            """
        ),
        {"uid": new_user_id, "granted_by": super_admin.id, "ts": ts},
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="ADMIN_USER_CREATED",
        target_entity_type="user_roles",
        target_entity_id=new_user_id,
        before_json=None,
        after_json={"user_id": new_user_id, "email": email, "role": "operational_admin"},
        reason="Provisioned operational_admin account",
        now_utc=ts,
    )

    return AdminUserCreateResponse(
        user_id=new_user_id,
        email=email,
        full_name=full_name,
        role="operational_admin",
        created_at=ts,
        audit_log_id=audit_log_id,
    )


async def revoke_operational_admin(
    session: AsyncSession,
    *,
    target_user_id: uuid.UUID,
    super_admin: CurrentUser,
    now_utc: datetime | None = None,
) -> AdminUserRevokeResponse:
    """Revoke active `operational_admin` role (`revoked_at = NOW(), revoked_by = super_admin.id`)."""
    ts = now_utc or datetime.now(timezone.utc)

    if target_user_id == super_admin.id:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "Super-admin cannot revoke their own account via this endpoint.",
        )

    # Lock Rank 1: user_profiles FOR UPDATE
    profile = (
        await session.execute(
            text("SELECT id FROM public.user_profiles WHERE id = :uid FOR UPDATE"),
            {"uid": target_user_id},
        )
    ).mappings().first()

    if profile is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Admin user not found.")

    role_row = (
        await session.execute(
            text(
                """
                SELECT id, role
                FROM public.user_roles
                WHERE user_id = :uid
                  AND role = 'operational_admin'
                  AND revoked_at IS NULL
                FOR UPDATE
                """
            ),
            {"uid": target_user_id},
        )
    ).mappings().first()

    if role_row is None:
        raise AppError(
            404,
            "RESOURCE_NOT_FOUND",
            "Active operational_admin role not found for this user.",
        )

    await session.execute(
        text(
            """
            UPDATE public.user_roles
            SET revoked_at = :ts,
                revoked_by = :revoked_by
            WHERE id = :role_id
            """
        ),
        {"ts": ts, "revoked_by": super_admin.id, "role_id": role_row["id"]},
    )

    await emit_entity_notification(
        session,
        entity_type="user_role",
        entity_id=role_row["id"],
        spec=NotificationSpec(
            user_id=target_user_id,
            target_role="operational_admin",
            event_type="ADMIN_ROLE_REVOKED",
            event_seq=1,
            title_en="Admin Access Revoked",
            title_ur="ایڈمن رسائی منسوخ کر دی گئی",
            body_en="Your operational_admin access has been revoked by a super-admin.",
            body_ur="آپ کی آپریشنل ایڈمن رسائی سپر ایڈمن کی جانب سے منسوخ کر دی گئی ہے۔",
            deep_link_route="/",
        ),
        now_utc=ts,
    )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="ADMIN_USER_REVOKED",
        target_entity_type="user_roles",
        target_entity_id=target_user_id,
        before_json={"role": "operational_admin", "revoked_at": None},
        after_json={"role": "operational_admin", "revoked_at": ts},
        reason="Revoked operational_admin role",
        now_utc=ts,
    )

    return AdminUserRevokeResponse(
        user_id=target_user_id,
        role="operational_admin",
        revoked_at=ts,
        revoked_by=super_admin.id,
        audit_log_id=audit_log_id,
    )


# ---------------------------------------------------------------------------
# 18. GET / PATCH /api/v1/admin/platform-settings (super_admin ONLY)
# ---------------------------------------------------------------------------


def _row_to_platform_settings(row: dict[str, Any]) -> PlatformSettingsResponse:
    return PlatformSettingsResponse(
        singleton_key=row["singleton_key"],
        gps_snap_threshold_km=_q2(row["gps_snap_threshold_km"]),
        pickup_default_radius_km=_q2(row["pickup_default_radius_km"]),
        pickup_city_cap_km=_q2(row["pickup_city_cap_km"]),
        weight_distance=_q3(row["weight_distance"]),
        weight_rating=_q3(row["weight_rating"]),
        weight_reliability=_q3(row["weight_reliability"]),
        rating_prior=_q2(row["rating_prior"]),
        rating_smoothing_m=int(row["rating_smoothing_m"]),
        reliability_prior=_q3(row["reliability_prior"]),
        reliability_smoothing_m=int(row["reliability_smoothing_m"]),
        default_commission_rate_bps=int(row["default_commission_rate_bps"]),
        default_platform_fee_pkr=_q2(row["default_platform_fee_pkr"]),
        cod_new_user_cap_pkr=_q2(row["cod_new_user_cap_pkr"]),
        cod_trusted_cap_pkr=_q2(row["cod_trusted_cap_pkr"]),
        cod_watchlist_cap_pkr=_q2(row["cod_watchlist_cap_pkr"]),
        cod_trusted_min_orders=int(row["cod_trusted_min_orders"]),
        cod_pickup_only_strikes=int(row["cod_pickup_only_strikes"]),
        cod_auto_restrict_strikes=int(row["cod_auto_restrict_strikes"]),
        cod_auto_restrict_days=int(row["cod_auto_restrict_days"]),
        updated_by=row["updated_by"],
        updated_at=row["updated_at"],
    )


async def get_platform_settings(session: AsyncSession) -> PlatformSettingsResponse:
    """Read singleton `public.platform_settings` (`singleton_key = 'default'`)."""
    row = (
        await session.execute(
            text("SELECT * FROM public.platform_settings WHERE singleton_key = 'default'")
        )
    ).mappings().first()
    if row is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Platform settings row not initialized.")
    return _row_to_platform_settings(dict(row))


async def update_platform_settings(
    session: AsyncSession,
    *,
    super_admin: CurrentUser,
    payload: PlatformSettingsUpdateRequest,
    now_utc: datetime | None = None,
) -> PlatformSettingsResponse:
    """Update singleton `platform_settings`, validating weight sum == 1.000 (+/- 0.001) and auditing."""
    ts = now_utc or datetime.now(timezone.utc)

    current = (
        await session.execute(
            text(
                """
                SELECT *
                FROM public.platform_settings
                WHERE singleton_key = 'default'
                FOR UPDATE
                """
            )
        )
    ).mappings().first()

    if current is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Platform settings row not initialized.")

    new_w_dist = payload.weight_distance if payload.weight_distance is not None else _q3(current["weight_distance"])
    new_w_rat = payload.weight_rating if payload.weight_rating is not None else _q3(current["weight_rating"])
    new_w_rel = payload.weight_reliability if payload.weight_reliability is not None else _q3(current["weight_reliability"])

    weight_sum = (new_w_dist + new_w_rat + new_w_rel).quantize(_THREE_DP, rounding=ROUND_HALF_UP)
    if abs(weight_sum - Decimal("1.000")) > _WEIGHT_TOLERANCE:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Ranking weights must sum to 1.000 within 0.001 (INVALID_WEIGHT_SUM).",
            details={
                "reason": "INVALID_WEIGHT_SUM",
                "weight_distance": str(new_w_dist),
                "weight_rating": str(new_w_rat),
                "weight_reliability": str(new_w_rel),
                "sum": str(weight_sum),
            },
        )

    new_pickup_only_strikes = (
        payload.cod_pickup_only_strikes
        if payload.cod_pickup_only_strikes is not None
        else int(current["cod_pickup_only_strikes"])
    )
    new_auto_restrict_strikes = (
        payload.cod_auto_restrict_strikes
        if payload.cod_auto_restrict_strikes is not None
        else int(current["cod_auto_restrict_strikes"])
    )
    if new_auto_restrict_strikes < new_pickup_only_strikes:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "cod_auto_restrict_strikes must be greater than or equal to cod_pickup_only_strikes.",
            details={
                "reason": "INVALID_COD_STRIKE_THRESHOLDS",
                "cod_pickup_only_strikes": new_pickup_only_strikes,
                "cod_auto_restrict_strikes": new_auto_restrict_strikes,
            },
        )

    new_vals = {
        "gps_snap_threshold_km": payload.gps_snap_threshold_km if payload.gps_snap_threshold_km is not None else _q2(current["gps_snap_threshold_km"]),
        "pickup_default_radius_km": payload.pickup_default_radius_km if payload.pickup_default_radius_km is not None else _q2(current["pickup_default_radius_km"]),
        "pickup_city_cap_km": payload.pickup_city_cap_km if payload.pickup_city_cap_km is not None else _q2(current["pickup_city_cap_km"]),
        "weight_distance": new_w_dist,
        "weight_rating": new_w_rat,
        "weight_reliability": new_w_rel,
        "rating_prior": payload.rating_prior if payload.rating_prior is not None else _q2(current["rating_prior"]),
        "rating_smoothing_m": payload.rating_smoothing_m if payload.rating_smoothing_m is not None else int(current["rating_smoothing_m"]),
        "reliability_prior": payload.reliability_prior if payload.reliability_prior is not None else _q3(current["reliability_prior"]),
        "reliability_smoothing_m": payload.reliability_smoothing_m if payload.reliability_smoothing_m is not None else int(current["reliability_smoothing_m"]),
        "default_commission_rate_bps": payload.default_commission_rate_bps if payload.default_commission_rate_bps is not None else int(current["default_commission_rate_bps"]),
        "default_platform_fee_pkr": payload.default_platform_fee_pkr if payload.default_platform_fee_pkr is not None else _q2(current["default_platform_fee_pkr"]),
        "cod_new_user_cap_pkr": payload.cod_new_user_cap_pkr if payload.cod_new_user_cap_pkr is not None else _q2(current["cod_new_user_cap_pkr"]),
        "cod_trusted_cap_pkr": payload.cod_trusted_cap_pkr if payload.cod_trusted_cap_pkr is not None else _q2(current["cod_trusted_cap_pkr"]),
        "cod_watchlist_cap_pkr": payload.cod_watchlist_cap_pkr if payload.cod_watchlist_cap_pkr is not None else _q2(current["cod_watchlist_cap_pkr"]),
        "cod_trusted_min_orders": payload.cod_trusted_min_orders if payload.cod_trusted_min_orders is not None else int(current["cod_trusted_min_orders"]),
        "cod_pickup_only_strikes": new_pickup_only_strikes,
        "cod_auto_restrict_strikes": new_auto_restrict_strikes,
        "cod_auto_restrict_days": payload.cod_auto_restrict_days if payload.cod_auto_restrict_days is not None else int(current["cod_auto_restrict_days"]),
        "updated_by": super_admin.id,
        "updated_at": ts,
    }

    updated = (
        await session.execute(
            text(
                """
                UPDATE public.platform_settings
                SET gps_snap_threshold_km = :gps_snap_threshold_km,
                    pickup_default_radius_km = :pickup_default_radius_km,
                    pickup_city_cap_km = :pickup_city_cap_km,
                    weight_distance = :weight_distance,
                    weight_rating = :weight_rating,
                    weight_reliability = :weight_reliability,
                    rating_prior = :rating_prior,
                    rating_smoothing_m = :rating_smoothing_m,
                    reliability_prior = :reliability_prior,
                    reliability_smoothing_m = :reliability_smoothing_m,
                    default_commission_rate_bps = :default_commission_rate_bps,
                    default_platform_fee_pkr = :default_platform_fee_pkr,
                    cod_new_user_cap_pkr = :cod_new_user_cap_pkr,
                    cod_trusted_cap_pkr = :cod_trusted_cap_pkr,
                    cod_watchlist_cap_pkr = :cod_watchlist_cap_pkr,
                    cod_trusted_min_orders = :cod_trusted_min_orders,
                    cod_pickup_only_strikes = :cod_pickup_only_strikes,
                    cod_auto_restrict_strikes = :cod_auto_restrict_strikes,
                    cod_auto_restrict_days = :cod_auto_restrict_days,
                    updated_by = :updated_by,
                    updated_at = :updated_at
                WHERE singleton_key = 'default'
                RETURNING *
                """
            ),
            new_vals,
        )
    ).mappings().one()

    await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="PLATFORM_SETTINGS_UPDATED",
        target_entity_type="platform_settings",
        target_entity_id=None,
        before_json={
            "weight_distance": str(current["weight_distance"]),
            "weight_rating": str(current["weight_rating"]),
            "weight_reliability": str(current["weight_reliability"]),
            "default_commission_rate_bps": int(current["default_commission_rate_bps"]),
            "default_platform_fee_pkr": str(current["default_platform_fee_pkr"]),
            "cod_new_user_cap_pkr": str(current["cod_new_user_cap_pkr"]),
            "cod_trusted_cap_pkr": str(current["cod_trusted_cap_pkr"]),
            "cod_watchlist_cap_pkr": str(current["cod_watchlist_cap_pkr"]),
            "cod_trusted_min_orders": int(current["cod_trusted_min_orders"]),
            "cod_pickup_only_strikes": int(current["cod_pickup_only_strikes"]),
            "cod_auto_restrict_strikes": int(current["cod_auto_restrict_strikes"]),
            "cod_auto_restrict_days": int(current["cod_auto_restrict_days"]),
        },
        after_json={
            "weight_distance": str(updated["weight_distance"]),
            "weight_rating": str(updated["weight_rating"]),
            "weight_reliability": str(updated["weight_reliability"]),
            "default_commission_rate_bps": int(updated["default_commission_rate_bps"]),
            "default_platform_fee_pkr": str(updated["default_platform_fee_pkr"]),
            "cod_new_user_cap_pkr": str(updated["cod_new_user_cap_pkr"]),
            "cod_trusted_cap_pkr": str(updated["cod_trusted_cap_pkr"]),
            "cod_watchlist_cap_pkr": str(updated["cod_watchlist_cap_pkr"]),
            "cod_trusted_min_orders": int(updated["cod_trusted_min_orders"]),
            "cod_pickup_only_strikes": int(updated["cod_pickup_only_strikes"]),
            "cod_auto_restrict_strikes": int(updated["cod_auto_restrict_strikes"]),
            "cod_auto_restrict_days": int(updated["cod_auto_restrict_days"]),
        },
        reason=payload.reason,
        now_utc=ts,
    )

    return _row_to_platform_settings(dict(updated))


# ---------------------------------------------------------------------------
# 19. Cities, Areas & Marketplace Categories (super_admin ONLY)
# ---------------------------------------------------------------------------


async def create_city(
    session: AsyncSession,
    *,
    super_admin: CurrentUser,
    payload: AdminCityCreateRequest,
    now_utc: datetime | None = None,
) -> AdminCityResponse:
    """Create a city row in `public.cities` + audit log."""
    ts = now_utc or datetime.now(timezone.utc)
    row = (
        await session.execute(
            text(
                """
                INSERT INTO public.cities (
                    slug, name_en, name_ur, timezone, center_lat, center_lng, is_active, created_at
                )
                VALUES (
                    :slug, :name_en, :name_ur, :timezone, :center_lat, :center_lng, :is_active, :ts
                )
                ON CONFLICT (slug) DO NOTHING
                RETURNING *
                """
            ),
            {
                "slug": payload.slug,
                "name_en": payload.name_en,
                "name_ur": payload.name_ur,
                "timezone": payload.timezone,
                "center_lat": payload.center_lat,
                "center_lng": payload.center_lng,
                "is_active": payload.is_active,
                "ts": ts,
            },
        )
    ).mappings().first()
    if row is None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "A city with this slug already exists.",
            details={"slug": payload.slug},
        )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="CITY_CREATED",
        target_entity_type="cities",
        target_entity_id=row["id"],
        before_json=None,
        after_json={"slug": row["slug"], "name_en": row["name_en"], "is_active": bool(row["is_active"])},
        now_utc=ts,
    )
    return AdminCityResponse(**dict(row), audit_log_id=audit_log_id)


async def update_city(
    session: AsyncSession,
    *,
    city_id: uuid.UUID,
    super_admin: CurrentUser,
    payload: AdminCityUpdateRequest,
    now_utc: datetime | None = None,
) -> AdminCityResponse:
    """Update a city row in `public.cities` + audit log."""
    ts = now_utc or datetime.now(timezone.utc)
    existing = (
        await session.execute(
            text("SELECT * FROM public.cities WHERE id = :id FOR UPDATE"),
            {"id": city_id},
        )
    ).mappings().first()
    if existing is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "City not found.")

    updated = (
        await session.execute(
            text(
                """
                UPDATE public.cities
                SET name_en = :name_en,
                    name_ur = :name_ur,
                    timezone = :timezone,
                    center_lat = :center_lat,
                    center_lng = :center_lng,
                    is_active = :is_active
                WHERE id = :id
                RETURNING *
                """
            ),
            {
                "id": city_id,
                "name_en": payload.name_en if payload.name_en is not None else existing["name_en"],
                "name_ur": payload.name_ur if payload.name_ur is not None else existing["name_ur"],
                "timezone": payload.timezone if payload.timezone is not None else existing["timezone"],
                "center_lat": payload.center_lat if payload.center_lat is not None else existing["center_lat"],
                "center_lng": payload.center_lng if payload.center_lng is not None else existing["center_lng"],
                "is_active": payload.is_active if payload.is_active is not None else existing["is_active"],
            },
        )
    ).mappings().one()

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="CITY_UPDATED",
        target_entity_type="cities",
        target_entity_id=city_id,
        before_json={"name_en": existing["name_en"], "is_active": bool(existing["is_active"])},
        after_json={"name_en": updated["name_en"], "is_active": bool(updated["is_active"])},
        now_utc=ts,
    )
    return AdminCityResponse(**dict(updated), audit_log_id=audit_log_id)


async def create_area(
    session: AsyncSession,
    *,
    super_admin: CurrentUser,
    payload: AdminAreaCreateRequest,
    now_utc: datetime | None = None,
) -> AdminAreaResponse:
    """Create a curated area in `public.faisalabad_areas` + audit log."""
    ts = now_utc or datetime.now(timezone.utc)
    city_locked = (
        await session.execute(
            text("SELECT id FROM public.cities WHERE id = :cid FOR UPDATE"),
            {"cid": payload.city_id},
        )
    ).scalar_one_or_none()
    if city_locked is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "City not found.")

    row = (
        await session.execute(
            text(
                """
                INSERT INTO public.faisalabad_areas (
                    city_id, name_en, name_ur, centroid_lat, centroid_lng, is_active, created_at
                )
                VALUES (
                    :city_id, :name_en, :name_ur, :centroid_lat, :centroid_lng, :is_active, :ts
                )
                ON CONFLICT (city_id, name_en) DO NOTHING
                RETURNING *
                """
            ),
            {
                "city_id": payload.city_id,
                "name_en": payload.name_en,
                "name_ur": payload.name_ur,
                "centroid_lat": payload.centroid_lat,
                "centroid_lng": payload.centroid_lng,
                "is_active": payload.is_active,
                "ts": ts,
            },
        )
    ).mappings().first()
    if row is None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "An area with this English name already exists in the city.",
            details={"city_id": str(payload.city_id), "name_en": payload.name_en},
        )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="AREA_CREATED",
        target_entity_type="faisalabad_areas",
        target_entity_id=row["id"],
        before_json=None,
        after_json={"city_id": row["city_id"], "name_en": row["name_en"], "is_active": bool(row["is_active"])},
        now_utc=ts,
    )
    return AdminAreaResponse(**dict(row), audit_log_id=audit_log_id)


async def update_area(
    session: AsyncSession,
    *,
    area_id: uuid.UUID,
    super_admin: CurrentUser,
    payload: AdminAreaUpdateRequest,
    now_utc: datetime | None = None,
) -> AdminAreaResponse:
    """Update a curated area in `public.faisalabad_areas` + audit log."""
    ts = now_utc or datetime.now(timezone.utc)
    pre = (
        await session.execute(
            text("SELECT id, city_id FROM public.faisalabad_areas WHERE id = :id"),
            {"id": area_id},
        )
    ).mappings().first()
    if pre is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Area not found.")

    city_id: uuid.UUID = pre["city_id"]
    await session.execute(
        text("SELECT id FROM public.cities WHERE id = :cid FOR UPDATE"),
        {"cid": city_id},
    )

    existing = (
        await session.execute(
            text("SELECT * FROM public.faisalabad_areas WHERE id = :id FOR UPDATE"),
            {"id": area_id},
        )
    ).mappings().first()
    if existing is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Area not found.")

    if payload.name_en is not None:
        dup = (
            await session.execute(
                text(
                    """
                    SELECT 1
                    FROM public.faisalabad_areas
                    WHERE city_id = :cid
                      AND name_en = :name_en
                      AND id <> :id
                    LIMIT 1
                    """
                ),
                {"cid": city_id, "name_en": payload.name_en, "id": area_id},
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AppError(
                409,
                "INVALID_STATE_TRANSITION",
                "An area with this English name already exists in the city.",
                details={"city_id": str(city_id), "name_en": payload.name_en},
            )

    updated = (
        await session.execute(
            text(
                """
                UPDATE public.faisalabad_areas
                SET name_en = :name_en,
                    name_ur = :name_ur,
                    centroid_lat = :centroid_lat,
                    centroid_lng = :centroid_lng,
                    is_active = :is_active
                WHERE id = :id
                RETURNING *
                """
            ),
            {
                "id": area_id,
                "name_en": payload.name_en if payload.name_en is not None else existing["name_en"],
                "name_ur": payload.name_ur if payload.name_ur is not None else existing["name_ur"],
                "centroid_lat": payload.centroid_lat if payload.centroid_lat is not None else existing["centroid_lat"],
                "centroid_lng": payload.centroid_lng if payload.centroid_lng is not None else existing["centroid_lng"],
                "is_active": payload.is_active if payload.is_active is not None else existing["is_active"],
            },
        )
    ).mappings().one()

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="AREA_UPDATED",
        target_entity_type="faisalabad_areas",
        target_entity_id=area_id,
        before_json={"name_en": existing["name_en"], "is_active": bool(existing["is_active"])},
        after_json={"name_en": updated["name_en"], "is_active": bool(updated["is_active"])},
        now_utc=ts,
    )
    return AdminAreaResponse(**dict(updated), audit_log_id=audit_log_id)


async def create_marketplace_category(
    session: AsyncSession,
    *,
    super_admin: CurrentUser,
    payload: AdminMarketplaceCategoryCreateRequest,
    now_utc: datetime | None = None,
) -> AdminMarketplaceCategoryResponse:
    """Create a top-level or nested `public.marketplace_categories` row + audit log."""
    ts = now_utc or datetime.now(timezone.utc)
    if payload.parent_id is not None:
        parent_exists = (
            await session.execute(
                text("SELECT 1 FROM public.marketplace_categories WHERE id = :pid"),
                {"pid": payload.parent_id},
            )
        ).scalar_one_or_none()
        if parent_exists is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Parent marketplace category not found.")

    row = (
        await session.execute(
            text(
                """
                INSERT INTO public.marketplace_categories (
                    parent_id, slug, name_en, name_ur, display_order, is_active, created_at
                )
                VALUES (
                    :parent_id, :slug, :name_en, :name_ur, :display_order, :is_active, :ts
                )
                ON CONFLICT (slug) DO NOTHING
                RETURNING *
                """
            ),
            {
                "parent_id": payload.parent_id,
                "slug": payload.slug,
                "name_en": payload.name_en,
                "name_ur": payload.name_ur,
                "display_order": payload.display_order,
                "is_active": payload.is_active,
                "ts": ts,
            },
        )
    ).mappings().first()
    if row is None:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            "A marketplace category with this slug already exists.",
            details={"slug": payload.slug},
        )

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="MARKETPLACE_CATEGORY_CREATED",
        target_entity_type="marketplace_categories",
        target_entity_id=row["id"],
        before_json=None,
        after_json={"slug": row["slug"], "name_en": row["name_en"], "is_active": bool(row["is_active"])},
        now_utc=ts,
    )
    return AdminMarketplaceCategoryResponse(**dict(row), audit_log_id=audit_log_id)


async def update_marketplace_category(
    session: AsyncSession,
    *,
    category_id: uuid.UUID,
    super_admin: CurrentUser,
    payload: AdminMarketplaceCategoryUpdateRequest,
    now_utc: datetime | None = None,
) -> AdminMarketplaceCategoryResponse:
    """Update a `public.marketplace_categories` row + audit log."""
    ts = now_utc or datetime.now(timezone.utc)
    existing = (
        await session.execute(
            text("SELECT * FROM public.marketplace_categories WHERE id = :id FOR UPDATE"),
            {"id": category_id},
        )
    ).mappings().first()
    if existing is None:
        raise AppError(404, "RESOURCE_NOT_FOUND", "Marketplace category not found.")

    if "parent_id" in payload.model_fields_set and payload.parent_id is not None:
        if payload.parent_id == category_id:
            raise AppError(422, "VALIDATION_ERROR", "Category cannot be its own parent.")
        parent_exists = (
            await session.execute(
                text("SELECT 1 FROM public.marketplace_categories WHERE id = :pid"),
                {"pid": payload.parent_id},
            )
        ).scalar_one_or_none()
        if parent_exists is None:
            raise AppError(404, "RESOURCE_NOT_FOUND", "Parent marketplace category not found.")

    new_parent_id = (
        payload.parent_id
        if "parent_id" in payload.model_fields_set
        else existing["parent_id"]
    )

    updated = (
        await session.execute(
            text(
                """
                UPDATE public.marketplace_categories
                SET parent_id = :parent_id,
                    name_en = :name_en,
                    name_ur = :name_ur,
                    display_order = :display_order,
                    is_active = :is_active
                WHERE id = :id
                RETURNING *
                """
            ),
            {
                "id": category_id,
                "parent_id": new_parent_id,
                "name_en": payload.name_en if payload.name_en is not None else existing["name_en"],
                "name_ur": payload.name_ur if payload.name_ur is not None else existing["name_ur"],
                "display_order": payload.display_order if payload.display_order is not None else existing["display_order"],
                "is_active": payload.is_active if payload.is_active is not None else existing["is_active"],
            },
        )
    ).mappings().one()

    audit_log_id = await record_admin_audit_log(
        session,
        admin_user_id=super_admin.id,
        admin_role="super_admin",
        action_type="MARKETPLACE_CATEGORY_UPDATED",
        target_entity_type="marketplace_categories",
        target_entity_id=category_id,
        before_json={"name_en": existing["name_en"], "is_active": bool(existing["is_active"])},
        after_json={"name_en": updated["name_en"], "is_active": bool(updated["is_active"])},
        now_utc=ts,
    )
    return AdminMarketplaceCategoryResponse(**dict(updated), audit_log_id=audit_log_id)


# ---------------------------------------------------------------------------
# 20. GET /api/v1/admin/audit-logs (super_admin ONLY)
# ---------------------------------------------------------------------------


async def list_admin_audit_logs(
    session: AsyncSession,
    *,
    action_type: str | None = None,
    target_entity_type: str | None = None,
    admin_user_id: uuid.UUID | None = None,
    limit: int = 30,
    offset: int = 0,
) -> PaginatedResponse[AdminAuditLogItem]:
    """Paginated read-only `public.admin_audit_logs` feed (`limit <= 30`)."""
    clauses: list[str] = []
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if action_type:
        clauses.append("action_type = :action_type")
        params["action_type"] = action_type
    if target_entity_type:
        clauses.append("target_entity_type = :target_entity_type")
        params["target_entity_type"] = target_entity_type
    if admin_user_id is not None:
        clauses.append("admin_user_id = :admin_user_id")
        params["admin_user_id"] = admin_user_id

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    total = int(
        (
            await session.execute(
                text(f"SELECT COUNT(*) FROM public.admin_audit_logs {where_sql}"),
                params,
            )
        ).scalar_one()
    )

    rows = (
        await session.execute(
            text(
                f"""
                SELECT
                    id,
                    admin_user_id,
                    admin_role,
                    action_type,
                    target_entity_type,
                    target_entity_id,
                    before_json,
                    after_json,
                    reason,
                    created_at
                FROM public.admin_audit_logs
                {where_sql}
                ORDER BY created_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    ).mappings().all()

    items = [AdminAuditLogItem(**dict(r)) for r in rows]
    return build_paginated_response(items=items, total=total, limit=limit, offset=offset)
