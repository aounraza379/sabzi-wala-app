"""Offline unit tests for Supabase ES256/RS256 JWT verification (`04` §4.1 item 5)."""

from __future__ import annotations

import base64
import json
import time
import uuid

import httpx
import jwt
import pytest

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import JWKSClient, verify_supabase_jwt
from tests.api.conftest import LocalES256Keys, make_mock_jwks_client


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


async def test_valid_es256_jwt_succeeds(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    uid = str(uuid.uuid4())
    token = local_es256_keys.mint_token(sub=uid, email="Ali@Example.com", settings=settings)

    verified = await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert str(verified.sub) == uid
    assert verified.email == "ali@example.com"


async def test_expired_jwt_returns_token_expired(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    token = local_es256_keys.mint_token(
        sub=str(uuid.uuid4()),
        exp_offset_seconds=-60,
        settings=settings,
    )

    with pytest.raises(AppError) as exc_info:
        await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "TOKEN_EXPIRED"


@pytest.mark.parametrize(
    "case_name,kwargs",
    [
        ("wrong_iss", {"iss": "https://evil.example.com/auth/v1"}),
        ("wrong_aud", {"aud": "service_role"}),
        ("missing_sub", {"sub": None}),
        ("non_uuid_sub", {"sub": "not-a-valid-uuid"}),
        ("unknown_kid", {"kid": "unknown-kid-999"}),
    ],
)
async def test_invalid_claims_or_kid_rejected(
    local_es256_keys: LocalES256Keys,
    case_name: str,
    kwargs: dict,
) -> None:
    settings = get_settings()
    jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    if "sub" not in kwargs:
        kwargs["sub"] = str(uuid.uuid4())
    token = local_es256_keys.mint_token(settings=settings, **kwargs)

    with pytest.raises(AppError) as exc_info:
        await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert exc_info.value.status_code == 401, case_name
    assert exc_info.value.code == "UNAUTHENTICATED", case_name


async def test_tampered_signature_rejected(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    token = local_es256_keys.mint_token(sub=str(uuid.uuid4()), settings=settings)
    parts = token.split(".")
    flipped_sig = ("A" if parts[2][0] != "A" else "B") + parts[2][1:]
    tampered = f"{parts[0]}.{parts[1]}.{flipped_sig}"

    with pytest.raises(AppError) as exc_info:
        await verify_supabase_jwt(tampered, settings=settings, jwks_client=jwks_client)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHENTICATED"


async def test_hs256_algorithm_confusion_rejected(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
            "aud": "authenticated",
            "exp": now + 300,
        },
        "some-symmetric-secret",
        algorithm="HS256",
        headers={"kid": local_es256_keys.kid},
    )

    with pytest.raises(AppError) as exc_info:
        await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHENTICATED"


async def test_alg_none_rejected(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "none", "typ": "JWT", "kid": local_es256_keys.kid}).encode())
    payload = _b64url(
        json.dumps(
            {
                "sub": str(uuid.uuid4()),
                "iss": f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
                "aud": "authenticated",
                "exp": now + 300,
            }
        ).encode()
    )
    token = f"{header}.{payload}."

    with pytest.raises(AppError) as exc_info:
        await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHENTICATED"


async def test_jwks_fetch_failure_uses_stale_cache(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    should_fail = False

    def handler(request: httpx.Request) -> httpx.Response:
        if should_fail:
            raise httpx.ConnectError("Network down", request=request)
        return httpx.Response(200, json=local_es256_keys.jwks_payload)

    jwks_client = JWKSClient(
        "https://mock.supabase.local/auth/v1/.well-known/jwks.json",
        ttl_seconds=0.01,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    uid = str(uuid.uuid4())
    token = local_es256_keys.mint_token(sub=uid, settings=settings)

    # First call populates cache
    verified_1 = await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert str(verified_1.sub) == uid

    # Expire TTL and fail network; cached key must still succeed
    should_fail = True
    time.sleep(0.02)
    verified_2 = await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert str(verified_2.sub) == uid


async def test_iat_future_leeway_10s_accepted_120s_rejected(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    jwks_client = make_mock_jwks_client(local_es256_keys.jwks_payload)
    now = int(time.time())
    uid = str(uuid.uuid4())

    tok_10s = local_es256_keys.mint_token(
        sub=uid,
        extra_claims={"iat": now + 10},
        settings=settings,
    )
    verified = await verify_supabase_jwt(tok_10s, settings=settings, jwks_client=jwks_client)
    assert str(verified.sub) == uid

    tok_120s = local_es256_keys.mint_token(
        sub=uid,
        extra_claims={"iat": now + 120},
        settings=settings,
    )
    with pytest.raises(AppError) as exc_info:
        await verify_supabase_jwt(tok_120s, settings=settings, jwks_client=jwks_client)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHENTICATED"


async def test_malformed_jwk_returns_401_not_500(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    malformed_jwks = {
        "keys": [
            {
                "kid": local_es256_keys.kid,
                "kty": "EC",
                "crv": "P-256",
                "x": "!!!not-valid-base64!!!",
                "y": "!!!not-valid-base64!!!",
            }
        ]
    }
    jwks_client = make_mock_jwks_client(malformed_jwks)
    token = local_es256_keys.mint_token(sub=str(uuid.uuid4()), settings=settings)

    with pytest.raises(AppError) as exc_info:
        await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHENTICATED"


async def test_jwks_failure_backoff_waits_30s(local_es256_keys: LocalES256Keys) -> None:
    settings = get_settings()
    fetch_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal fetch_calls
        fetch_calls += 1
        raise httpx.ConnectError("Simulated outage", request=request)

    jwks_client = JWKSClient(
        "https://mock.supabase.local/auth/v1/.well-known/jwks.json",
        failure_cooldown_seconds=30.0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    token = local_es256_keys.mint_token(sub=str(uuid.uuid4()), settings=settings)

    for _ in range(3):
        with pytest.raises(AppError) as exc_info:
            await verify_supabase_jwt(token, settings=settings, jwks_client=jwks_client)
        assert exc_info.value.status_code == 401

    assert fetch_calls == 1
