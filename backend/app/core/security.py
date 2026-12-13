"""Supabase asymmetric JWT verification via cached JWKS (`04` §4.1 item 5, `06` §2.3)."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from jwt import PyJWK

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger("sabziwala.security")

ALLOWED_JWT_ALGORITHMS = frozenset({"ES256", "RS256"})
JWKS_CACHE_TTL_SECONDS = 600.0
JWKS_UNKNOWN_KID_COOLDOWN_SECONDS = 60.0
JWKS_FETCH_FAILURE_COOLDOWN_SECONDS = 30.0
JWT_LEEWAY_SECONDS = 30


@dataclass(frozen=True, slots=True)
class VerifiedJWT:
    """Verified claims extracted from a Supabase user access token."""

    sub: uuid.UUID
    email: str | None


class JWKSClient:
    """Async-safe JWKS cache storing parsed keys with TTL, failure backoff, and unknown-kid cooldown."""

    def __init__(
        self,
        jwks_url: str,
        *,
        ttl_seconds: float = JWKS_CACHE_TTL_SECONDS,
        unknown_kid_cooldown_seconds: float = JWKS_UNKNOWN_KID_COOLDOWN_SECONDS,
        failure_cooldown_seconds: float = JWKS_FETCH_FAILURE_COOLDOWN_SECONDS,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._jwks_url = jwks_url
        self._ttl_seconds = ttl_seconds
        self._unknown_kid_cooldown = unknown_kid_cooldown_seconds
        self._failure_cooldown = failure_cooldown_seconds
        self._http_client = http_client
        self._keys_by_kid: dict[str, Any] = {}
        self._last_fetched_at: float = 0.0
        self._last_forced_refetch_at: float = 0.0
        self._last_fetch_failure_at: float | None = None
        self._lock = asyncio.Lock()

    def _can_retry_after_failure(self, now: float) -> bool:
        return (
            self._last_fetch_failure_at is None
            or (now - self._last_fetch_failure_at) >= self._failure_cooldown
        )

    async def _fetch_jwks(self) -> dict[str, Any]:
        if self._http_client is not None:
            resp = await self._http_client.get(self._jwks_url, timeout=5.0)
        else:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(self._jwks_url)
        resp.raise_for_status()
        payload = resp.json()
        keys = payload.get("keys", [])
        if not isinstance(keys, list):
            raise ValueError("Invalid JWKS payload: 'keys' must be a list")
        mapped: dict[str, Any] = {}
        for jwk in keys:
            if isinstance(jwk, dict) and isinstance(jwk.get("kid"), str) and jwk["kid"]:
                try:
                    mapped[jwk["kid"]] = PyJWK.from_dict(jwk).key
                except Exception as exc:
                    logger.warning(
                        "Skipping malformed JWK for kid=%s (%s).",
                        jwk["kid"],
                        type(exc).__name__,
                    )
        return mapped

    async def get_signing_key(self, kid: str) -> Any | None:
        """Return cached PyJWT signing key for `kid`, refreshing on TTL/unknown-kid with backoff."""
        now = time.monotonic()
        is_stale = (now - self._last_fetched_at) >= self._ttl_seconds

        if (not self._keys_by_kid or is_stale) and self._can_retry_after_failure(now):
            async with self._lock:
                now = time.monotonic()
                is_stale = (now - self._last_fetched_at) >= self._ttl_seconds
                if (not self._keys_by_kid or is_stale) and self._can_retry_after_failure(now):
                    try:
                        self._keys_by_kid = await self._fetch_jwks()
                        self._last_fetched_at = time.monotonic()
                        self._last_fetch_failure_at = None
                    except Exception as exc:
                        self._last_fetch_failure_at = time.monotonic()
                        logger.warning("JWKS fetch failed (%s); using cached keys if available.", type(exc).__name__)
                        if not self._keys_by_kid:
                            return None

        signing_key = self._keys_by_kid.get(kid)
        if signing_key is None:
            async with self._lock:
                signing_key = self._keys_by_kid.get(kid)
                if signing_key is None:
                    now = time.monotonic()
                    if (
                        (now - self._last_forced_refetch_at) >= self._unknown_kid_cooldown
                        and self._can_retry_after_failure(now)
                    ):
                        self._last_forced_refetch_at = now
                        try:
                            self._keys_by_kid = await self._fetch_jwks()
                            self._last_fetched_at = time.monotonic()
                            self._last_fetch_failure_at = None
                        except Exception as exc:
                            self._last_fetch_failure_at = time.monotonic()
                            logger.warning(
                                "JWKS forced refetch failed (%s); keeping cached keys.",
                                type(exc).__name__,
                            )
                        signing_key = self._keys_by_kid.get(kid)

        return signing_key


async def verify_supabase_jwt(
    token: str,
    *,
    settings: Settings,
    jwks_client: JWKSClient,
) -> VerifiedJWT:
    """Verify a Supabase Bearer JWT strictly against ES256/RS256 JWKS."""
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid authentication token.") from exc

    alg = header.get("alg")
    if not isinstance(alg, str) or alg not in ALLOWED_JWT_ALGORITHMS:
        raise AppError(401, "UNAUTHENTICATED", "Unsupported or disallowed token algorithm.")

    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise AppError(401, "UNAUTHENTICATED", "Token header missing key identifier.")

    signing_key = await jwks_client.get_signing_key(kid)
    if signing_key is None:
        raise AppError(401, "UNAUTHENTICATED", "Unknown signing key.")

    expected_issuer = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1"
    try:
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=[alg],
            audience="authenticated",
            issuer=expected_issuer,
            leeway=JWT_LEEWAY_SECONDS,
            options={"require": ["exp", "iss", "aud", "sub"], "verify_iat": True},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, "TOKEN_EXPIRED", "Authentication token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid authentication token.") from exc

    raw_sub = claims.get("sub")
    if not isinstance(raw_sub, str):
        raise AppError(401, "UNAUTHENTICATED", "Invalid token subject.")
    try:
        user_id = uuid.UUID(raw_sub)
    except ValueError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid token subject.") from exc

    raw_email = claims.get("email")
    email = raw_email.strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None

    return VerifiedJWT(sub=user_id, email=email)
