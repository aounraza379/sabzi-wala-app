"""FastAPI authentication, DB-backed status checks, and RBAC dependencies (`06` §2.3)."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import JWKSClient, VerifiedJWT, verify_supabase_jwt
from app.services.storage import create_signed_download_url
from app.services.supabase_auth_admin import AuthAdminClient, SupabaseAuthAdminClient

DownloadUrlSigner = Callable[[str, str], Awaitable[str | None]]


@dataclass(frozen=True, slots=True)
class CurrentUser:
    """Immutable authenticated caller hydrated from PostgreSQL as sabziwala_api_role."""

    id: uuid.UUID
    email: str | None
    roles: frozenset[str]
    seller_id: uuid.UUID | None
    seller_status: str


@dataclass(frozen=True, slots=True)
class LoadedUserRecord:
    """Raw user status + roles + seller row loaded from PostgreSQL."""

    id: uuid.UUID
    full_name: str | None
    email: str | None
    contact_phone: str | None
    preferred_language: str
    is_restricted: bool
    restriction_until: datetime | None
    is_banned: bool
    anonymized_at: datetime | None
    roles: frozenset[str]
    seller_id: uuid.UUID | None
    seller_status: str


def extract_bearer_token(request: Request) -> str:
    """Extract Bearer token from Authorization header or raise 401 UNAUTHENTICATED."""
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise AppError(401, "UNAUTHENTICATED", "Missing Authorization header.")
    parts = auth_header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AppError(401, "UNAUTHENTICATED", "Malformed Authorization header.")
    return parts[1].strip()


async def get_verified_jwt(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> VerifiedJWT:
    """Verify incoming Bearer JWT against cached Supabase JWKS and set user_id for rate limiting."""
    token = extract_bearer_token(request)
    jwks_client: JWKSClient = request.app.state.jwks_client
    verified = await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    request.state.user_id = str(verified.sub)
    return verified


def enforce_account_status(record: LoadedUserRecord) -> None:
    """Check anonymized -> banned -> active restriction in exact canonical order (`06` §2.3)."""
    if record.anonymized_at is not None:
        raise AppError(403, "ACCOUNT_ANONYMIZED", "This account has been anonymized.")
    if record.is_banned:
        raise AppError(403, "ACCOUNT_BANNED", "This account has been banned.")
    now_utc = datetime.now(timezone.utc)
    if record.is_restricted and (record.restriction_until is None or record.restriction_until > now_utc):
        details = (
            {"restriction_until": record.restriction_until.isoformat()}
            if record.restriction_until is not None
            else {}
        )
        raise AppError(403, "ACCOUNT_RESTRICTED", "This account is currently restricted.", details=details)


async def load_user_record(session: AsyncSession, user_id: uuid.UUID) -> LoadedUserRecord | None:
    """Load user_profiles, active user_roles, and optional seller_profiles inside DB session."""
    profile_row = (
        await session.execute(
            text(
                """
                SELECT id, full_name, email, contact_phone, preferred_language,
                       is_restricted, restriction_until, is_banned, anonymized_at
                FROM public.user_profiles
                WHERE id = :user_id
                """
            ),
            {"user_id": user_id},
        )
    ).mappings().first()

    if profile_row is None:
        return None

    role_rows = (
        await session.execute(
            text(
                """
                SELECT role
                FROM public.user_roles
                WHERE user_id = :user_id AND revoked_at IS NULL
                """
            ),
            {"user_id": user_id},
        )
    ).scalars().all()

    seller_row = (
        await session.execute(
            text(
                """
                SELECT id, verification_status
                FROM public.seller_profiles
                WHERE user_id = :user_id
                """
            ),
            {"user_id": user_id},
        )
    ).mappings().first()

    return LoadedUserRecord(
        id=profile_row["id"],
        full_name=profile_row["full_name"],
        email=profile_row["email"],
        contact_phone=profile_row["contact_phone"],
        preferred_language=profile_row["preferred_language"],
        is_restricted=bool(profile_row["is_restricted"]),
        restriction_until=profile_row["restriction_until"],
        is_banned=bool(profile_row["is_banned"]),
        anonymized_at=profile_row["anonymized_at"],
        roles=frozenset(role_rows),
        seller_id=seller_row["id"] if seller_row is not None else None,
        seller_status=seller_row["verification_status"] if seller_row is not None else "NONE",
    )


async def get_current_user(
    request: Request,
    verified_jwt: VerifiedJWT = Depends(get_verified_jwt),
    session: AsyncSession = Depends(get_db),
) -> CurrentUser:
    """Load authoritative DB roles & status for the verified JWT caller."""
    record = await load_user_record(session, verified_jwt.sub)
    if record is None:
        raise AppError(401, "UNAUTHENTICATED", "User profile not initialized.")

    enforce_account_status(record)
    request.state.user_id = str(record.id)
    return CurrentUser(
        id=record.id,
        email=record.email,
        roles=record.roles,
        seller_id=record.seller_id,
        seller_status=record.seller_status,
    )


def require_roles(*allowed_roles: str) -> Callable[..., CurrentUser]:
    """Require caller to hold at least one active role in `allowed_roles`."""
    allowed_set = frozenset(allowed_roles)

    async def _dependency(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not (current_user.roles & allowed_set):
            raise AppError(403, "FORBIDDEN_ROLE", "Insufficient role permissions.")
        return current_user

    return _dependency


async def require_seller(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Require active `seller` role AND an owned `seller_profiles` row."""
    if "seller" not in current_user.roles or current_user.seller_id is None:
        raise AppError(403, "FORBIDDEN_ROLE", "Seller role and profile are required.")
    return current_user


async def require_admin(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Require `operational_admin` or `super_admin` active role."""
    if not (current_user.roles & {"operational_admin", "super_admin"}):
        raise AppError(403, "FORBIDDEN_ROLE", "Admin role is required.")
    return current_user


async def require_super_admin(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Require `super_admin` active role."""
    if "super_admin" not in current_user.roles:
        raise AppError(403, "FORBIDDEN_ROLE", "Super-admin role is required.")
    return current_user


def assert_owner(owner_id: uuid.UUID, caller_id: uuid.UUID, message: str = "Resource ownership denied.") -> None:
    """Raise 403 RESOURCE_OWNERSHIP_DENIED if caller does not own the target resource."""
    if owner_id != caller_id:
        raise AppError(403, "RESOURCE_OWNERSHIP_DENIED", message)


def get_download_url_signer() -> DownloadUrlSigner:
    """Injectable signed download URL generator (override in tests to avoid live Storage calls)."""

    async def _signer(bucket: str, storage_path: str) -> str | None:
        return await create_signed_download_url(bucket=bucket, storage_path=storage_path)

    return _signer


def get_auth_admin_client(settings: Settings = Depends(get_settings)) -> AuthAdminClient:
    """Injectable Supabase Auth Admin client (override in tests to avoid live Auth calls)."""
    return SupabaseAuthAdminClient(settings=settings)
