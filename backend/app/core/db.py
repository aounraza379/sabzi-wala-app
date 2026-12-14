"""Async SQLAlchemy engine and session dependency (`04` §4.1, Supavisor :6543)."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings


def create_db_engine(settings: Settings) -> AsyncEngine:
    """Create the asyncpg engine configured for Supavisor transaction pooling (:6543)."""
    return create_async_engine(
        settings.DATABASE_URL,
        isolation_level="READ COMMITTED",
        connect_args={"statement_cache_size": 0},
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
