from __future__ import annotations
from contextlib import asynccontextmanager
from typing import AsyncIterator
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from app.core.config import get_settings


def build_engine(database_url: str | None = None) -> AsyncEngine:
    url = database_url or get_settings().database_url
    return create_async_engine(url, pool_pre_ping=True, future=True)


_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = build_engine()
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(
            bind=get_engine(), expire_on_commit=False, autoflush=False
        )
    return _sessionmaker


def configure(engine: AsyncEngine) -> None:
    """Point the module at a specific engine (used by tests)."""
    global _engine, _sessionmaker
    _engine = engine
    _sessionmaker = async_sessionmaker(
        bind=engine, expire_on_commit=False, autoflush=False
    )


class UnitOfWork:
    """Wraps a single AsyncSession == one transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session


@asynccontextmanager
async def unit_of_work() -> AsyncIterator[UnitOfWork]:
    """One atomic transaction. Commits on clean exit, rolls back on error."""
    session = get_sessionmaker()()
    try:
        yield UnitOfWork(session)
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()
