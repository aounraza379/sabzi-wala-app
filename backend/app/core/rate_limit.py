"""In-memory slowapi rate limiter and canonical rate-limit constants (`06` §2.5)."""

from __future__ import annotations

from slowapi import Limiter
from starlette.requests import Request

from app.core.config import get_settings

RATE_LIMIT_GUEST_DISCOVERY = "60/minute"
RATE_LIMIT_AUTH_ACCOUNT = "20/minute"
RATE_LIMIT_CART_WRITE = "120/minute"
RATE_LIMIT_ORDER_CREATE = "10/minute"
RATE_LIMIT_SIGNED_UPLOAD = "20/minute"


def get_client_ip(request: Request) -> str:
    """Resolve client IP, trusting X-Forwarded-For only when TRUST_PROXY_HEADERS=true."""
    settings = get_settings()
    if settings.TRUST_PROXY_HEADERS:
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            first_ip = forwarded_for.split(",", 1)[0].strip()
            if first_ip:
                return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def get_rate_limit_key(request: Request) -> str:
    """Key by authenticated user_id when present on request.state, otherwise client IP."""
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"
    return f"ip:{get_client_ip(request)}"


limiter = Limiter(
    key_func=get_rate_limit_key,
    storage_uri="memory://",
    headers_enabled=True,
)
