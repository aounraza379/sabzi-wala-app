"""Async SQLAlchemy engine and session dependency (`04` §4.1, Supavisor :6543)."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def _normalize_psycopg_async_url(raw_url: str) -> str:
    """Normalize DATABASE_URL to postgresql+psycopg:// and drop asyncpg-only query params."""
    url = raw_url.strip()
    if url.startswith("postgresql+asyncpg://"):
        url = "postgresql+psycopg://" + url[len("postgresql+asyncpg://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]

    parsed = urlparse(url)
    query_items = [(k, v) for k, v in parse_qsl(parsed.query) if k != "prepared_statement_cache_size"]
    return urlunparse(parsed._replace(query=urlencode(query_items)))


def create_db_engine(settings: Settings) -> AsyncEngine:
    """Create the pure-Python psycopg async engine configured for Supavisor pooling (:6543)."""
    return create_async_engine(
        _normalize_psycopg_async_url(settings.DATABASE_URL),
        isolation_level="READ COMMITTED",
        connect_args={"prepare_threshold": None},
        pool_pre_ping=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create an async session factory bound to the shared engine."""
    return async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession inside one transaction per request.

    Commits automatically when the request succeeds and rolls back on any error.
    """
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        async with session.begin():
            yield session
