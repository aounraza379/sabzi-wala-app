"""Post-commit Supabase Auth Admin HTTP client (`06` §10).

Used strictly for:
1. Provisioning new `operational_admin` users (`POST /api/v1/admin/users`) BEFORE DB write tx.
2. Disabling permanently banned users (`POST /api/v1/admin/moderation/actions`) AFTER DB commit.

Never uses the service-role key for PostgreSQL database access.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError

logger = logging.getLogger("sabziwala.auth_admin")

PERMANENT_BAN_DURATION = "876000h"  # 100 years in GoTrue Admin API


@dataclass(frozen=True, slots=True)
class CreatedAuthUser:
    """Minimal user identity returned by Supabase Auth Admin user creation."""

    id: uuid.UUID
    email: str


class AuthAdminClient(Protocol):
    """Injectable protocol for Supabase Auth Admin operations (mocked in tests)."""

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        full_name: str | None = None,
    ) -> CreatedAuthUser: ...

    async def disable_user(self, *, user_id: uuid.UUID) -> None: ...


class SupabaseAuthAdminClient:
    """HTTP client calling Supabase GoTrue Admin REST endpoints with service-role key."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._http_client = http_client

    def _require_config(self) -> tuple[str, str]:
        base_url = (self._settings.SUPABASE_URL or "").strip().rstrip("/")
        service_key = (self._settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
        if not base_url or not service_key:
            raise AppError(
                500,
                "INTERNAL_ERROR",
                "Supabase Auth Admin API is not configured on this server.",
            )
        return base_url, service_key

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        full_name: str | None = None,
    ) -> CreatedAuthUser:
        """Create a confirmed Supabase Auth user via `POST /auth/v1/admin/users`."""
        base_url, service_key = self._require_config()
        endpoint = f"{base_url}/auth/v1/admin/users"
        headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        }
        body: dict[str, object] = {
            "email": email,
            "password": password,
            "email_confirm": True,
        }
        if full_name:
            body["user_metadata"] = {"full_name": full_name}

        try:
            if self._http_client is not None:
                resp = await self._http_client.post(endpoint, headers=headers, json=body)
            else:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(endpoint, headers=headers, json=body)
        except httpx.HTTPError as exc:
            logger.warning("Supabase Auth Admin create_user request failed: %s", exc)
            raise AppError(
                500,
                "INTERNAL_ERROR",
                "Failed to provision admin user in Supabase Auth.",
            ) from exc

        if resp.status_code in (409, 422):
            raise AppError(
                409,
                "INVALID_STATE_TRANSITION",
                "An account with this email already exists in Supabase Auth.",
                details={"email": email},
            )
        if resp.status_code < 200 or resp.status_code >= 300:
            logger.warning("Supabase Auth Admin create_user returned HTTP %s", resp.status_code)
            raise AppError(
                500,
                "INTERNAL_ERROR",
                "Failed to provision admin user in Supabase Auth.",
            )

        try:
            payload = resp.json()
            raw_id = payload.get("id")
            parsed_id = uuid.UUID(str(raw_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise AppError(
                500,
                "INTERNAL_ERROR",
                "Invalid response from Supabase Auth Admin API.",
            ) from exc

        return CreatedAuthUser(id=parsed_id, email=str(payload.get("email") or email))

    async def disable_user(self, *, user_id: uuid.UUID) -> None:
        """Disable a Supabase Auth user via `PUT /auth/v1/admin/users/{id}` (`ban_duration`)."""
        base_url = (self._settings.SUPABASE_URL or "").strip().rstrip("/")
        service_key = (self._settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
        if not base_url or not service_key:
            logger.warning(
                "Supabase Auth Admin API is not configured; skipping post-commit disable_user for %s",
                user_id,
            )
            return
        endpoint = f"{base_url}/auth/v1/admin/users/{user_id}"
        headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        }
        body = {"ban_duration": PERMANENT_BAN_DURATION}

        try:
            if self._http_client is not None:
                resp = await self._http_client.put(endpoint, headers=headers, json=body)
            else:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.put(endpoint, headers=headers, json=body)
        except httpx.HTTPError as exc:
            logger.warning("Supabase Auth Admin disable_user failed for %s: %s", user_id, exc)
            return

        if resp.status_code == 404:
            return
        if resp.status_code < 200 or resp.status_code >= 300:
            logger.warning(
                "Supabase Auth Admin disable_user returned HTTP %s for %s",
                resp.status_code,
                user_id,
            )
