"""Shared fixtures for tests/api/ (local ES256 JWKS + rollback-only DB sessions)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import create_db_engine
from app.core.rate_limit import limiter
from app.core.security import JWKSClient


class LocalES256Keys:
    """Ephemeral ES256 keypair + matching JWKS payload for offline JWT tests."""

    def __init__(self, kid: str = "test-kid-es256-1") -> None:
        self.kid = kid
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.public_key = self.private_key.public_key()
        jwk_dict = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(self.public_key))
        jwk_dict["kid"] = self.kid
        jwk_dict["alg"] = "ES256"
        jwk_dict["use"] = "sig"
        self.jwks_payload = {"keys": [jwk_dict]}

    def mint_token(
        self,
        *,
        sub: str | None = None,
        email: str | None = "testuser@example.com",
        iss: str | None = None,
        aud: str | None = "authenticated",
        exp_offset_seconds: int = 300,
        kid: str | None = None,
        alg: str = "ES256",
        extra_claims: dict[str, Any] | None = None,
        settings: Settings | None = None,
    ) -> str:
        active_settings = settings or get_settings()
        now = int(time.time())
        payload: dict[str, Any] = {
            "iat": now,
            "exp": now + exp_offset_seconds,
            "iss": iss if iss is not None else f"{active_settings.SUPABASE_URL.rstrip('/')}/auth/v1",
            "aud": aud,
        }
        if sub is not None:
            payload["sub"] = sub
        if email is not None:
            payload["email"] = email
        if extra_claims:
            payload.update(extra_claims)

        headers: dict[str, Any] = {"kid": kid if kid is not None else self.kid, "alg": alg}
        return jwt.encode(payload, self.private_key, algorithm="ES256", headers=headers)


@pytest.fixture(scope="session")
def local_es256_keys() -> LocalES256Keys:
    return LocalES256Keys()


def make_mock_jwks_client(jwks_payload: dict[str, Any], *, fail_requests: bool = False) -> JWKSClient:
    """Create a JWKSClient backed by an in-memory httpx MockTransport."""

    def handler(request: httpx.Request) -> httpx.Response:
        if fail_requests:
            raise httpx.ConnectError("Simulated network outage", request=request)
        return httpx.Response(200, json=jwks_payload)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return JWKSClient("https://mock.supabase.local/auth/v1/.well-known/jwks.json", http_client=client)


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    """Ensure in-memory rate-limit counters do not bleed across tests."""
    limiter.reset()


@pytest.fixture
async def db_rollback_session() -> AsyncIterator[AsyncSession]:
    """Open a sabziwala_api_role session inside a transaction that always rolls back."""
    settings = get_settings()
    engine = create_db_engine(settings)
    async with engine.connect() as conn:
        outer_tx = await conn.begin()
        session = AsyncSession(
            bind=conn,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            await outer_tx.rollback()
    await engine.dispose()


def new_test_user_id() -> str:
    return str(uuid.uuid4())
