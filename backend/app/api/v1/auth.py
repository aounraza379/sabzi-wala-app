"""Auth endpoints (`06` §3.1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import enforce_account_status, get_verified_jwt, load_user_record
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import RATE_LIMIT_AUTH_ACCOUNT, limiter
from app.core.security import VerifiedJWT
from app.schemas.auth import AuthMeResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me", response_model=AuthMeResponse)
@limiter.limit(RATE_LIMIT_AUTH_ACCOUNT)
async def get_auth_me(
    request: Request,
    response: Response,
    session_login: bool = Query(default=False),
    verified_jwt: VerifiedJWT = Depends(get_verified_jwt),
    session: AsyncSession = Depends(get_db),
) -> AuthMeResponse:
    """Hydrate or fetch the caller's profile, active roles, and seller status."""
    tx_ctx = session.begin_nested() if session.in_transaction() else session.begin()
    async with tx_ctx:
        record = await load_user_record(session, verified_jwt.sub)
        if record is None:
            await session.execute(
                text(
                    """
                    INSERT INTO public.user_profiles (id, email)
                    VALUES (:user_id, :email)
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                {"user_id": verified_jwt.sub, "email": verified_jwt.email},
            )
            await session.execute(
                text(
                    """
                    INSERT INTO public.user_roles (user_id, role, granted_by)
                    VALUES (:user_id, 'customer', NULL)
                    ON CONFLICT (user_id, role) WHERE revoked_at IS NULL DO NOTHING
                    """
                ),
                {"user_id": verified_jwt.sub},
            )
            record = await load_user_record(session, verified_jwt.sub)
            if record is None:
                raise AppError(500, "INTERNAL_ERROR", "Failed to initialize user profile.")

        enforce_account_status(record)
        request.state.user_id = str(record.id)

        if session_login:
            await session.execute(
                text(
                    """
                    INSERT INTO public.user_security_events (user_id, event_type)
                    VALUES (:user_id, 'LOGIN_SUCCESS')
                    """
                ),
                {"user_id": record.id},
            )

    return AuthMeResponse(
        user_id=record.id,
        full_name=record.full_name,
        email=record.email,
        contact_phone=record.contact_phone,
        preferred_language=record.preferred_language,
        roles=sorted(record.roles),
        seller_status=record.seller_status,
        seller_id=record.seller_id,
        is_restricted=record.is_restricted,
        restriction_until=record.restriction_until,
        is_banned=record.is_banned,
    )
