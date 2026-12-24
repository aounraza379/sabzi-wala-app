"""Sabzi Wala FastAPI application entrypoint."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.gzip import GZipMiddleware

from app.api.v1.router import v1_router
from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory, get_db
from app.core.errors import AppError, register_exception_handlers
from app.core.rate_limit import limiter
from app.core.request_context import RequestContextMiddleware
from app.core.security import JWKSClient


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create and dispose the shared async DB engine and JWKS client."""
    settings: Settings = get_settings()
    engine = create_db_engine(settings)
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.jwks_client = JWKSClient(settings.SUPABASE_JWKS_URL)
    try:
        yield
    finally:
        await engine.dispose()


def build_cors_origins(settings: Settings) -> list[str]:
    """Return deduplicated, normalized CORS allow-list origins."""
    raw_items: list[str] = [settings.ADMIN_WEB_URL]
    if settings.CORS_ORIGINS:
        raw_items.extend(settings.CORS_ORIGINS.split(","))
    origins: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            origins.append(cleaned)
    return origins


def build_cors_origin_regex(settings: Settings) -> str | None:
    """Allow localhost/tunnel dev origins only outside production."""
    if settings.APP_ENV.strip().lower() == "production":
        return None
    return (
        r"^https://[a-zA-Z0-9-]+\.trycloudflare\.com$"
        r"|^http://(localhost|127\.0\.0\.1)(:\d+)?$"
    )


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="Sabzi Wala API",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    register_exception_handlers(app)

    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=build_cors_origins(settings),
        allow_origin_regex=build_cors_origin_regex(settings),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

    @app.get("/health", tags=["health"])
    async def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/db", tags=["health"])
    async def health_db_check(session: AsyncSession = Depends(get_db)) -> dict[str, str]:
        current_user = (await session.execute(text("SELECT current_user"))).scalar_one()
        if current_user != "sabziwala_api_role":
            raise AppError(500, "INTERNAL_ERROR", "Unexpected database role.")
        return {"status": "ok", "db_role": str(current_user)}

    app.include_router(v1_router)
    return app


app = create_app()
