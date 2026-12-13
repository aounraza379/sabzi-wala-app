"""Per-request correlation ID context and middleware."""

from __future__ import annotations

import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

_request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)


def new_request_id() -> str:
    """Generate a deterministic-prefix request correlation ID."""
    return f"req_{uuid.uuid4().hex[:16]}"


def get_request_id() -> str:
    """Return the active request_id or generate a fallback ID."""
    rid = _request_id_ctx.get()
    return rid if rid is not None else new_request_id()


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a unique request_id (`req_<hex>`) to request.state and X-Request-ID header."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        rid = new_request_id()
        request.state.request_id = rid
        token = _request_id_ctx.set(rid)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            _request_id_ctx.reset(token)
