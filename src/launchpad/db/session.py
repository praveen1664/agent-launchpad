"""Async database session factory — singleton engine pattern.

Provides a single shared engine and session factory for the entire application.
Call ``init_engine()`` once at startup and ``dispose_engine()`` at shutdown.
"""

from collections.abc import AsyncGenerator

import structlog
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from launchpad.settings import get_settings

logger = structlog.get_logger()

# Module-level singletons — set by init_engine(), cleared by dispose_engine().
_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def init_engine(
    url: str | None = None,
    *,
    echo: bool | None = None,
    pool_size: int | None = 10,
    max_overflow: int | None = 20,
) -> None:
    """Create the singleton async engine and session factory.

    Parameters
    ----------
    url:
        Database URL.  Falls back to ``get_settings().database_url``.
    echo:
        Echo SQL statements.  Falls back to ``get_settings().debug``.
    pool_size:
        Connection pool size (default 10).  Pass ``None`` to omit
        (required for dialects like SQLite that use a static pool).
    max_overflow:
        Max overflow connections beyond pool_size (default 20).
        Pass ``None`` to omit.

    Raises
    ------
    RuntimeError
        If the engine has already been initialized.  Call ``dispose_engine()``
        first if you need to reinitialize.
    """
    global _engine, _session_factory

    if _engine is not None:
        msg = "Engine already initialized. Call dispose_engine() before reinitializing."
        raise RuntimeError(msg)

    settings = get_settings()
    database_url = url or settings.database_url
    engine_echo = echo if echo is not None else settings.debug

    engine_kwargs: dict[str, object] = {"echo": engine_echo}
    if pool_size is not None:
        engine_kwargs["pool_size"] = pool_size
    if max_overflow is not None:
        engine_kwargs["max_overflow"] = max_overflow

    _engine = create_async_engine(database_url, **engine_kwargs)
    _session_factory = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False)
    logger.info("engine_initialized", pool_size=pool_size, max_overflow=max_overflow)


async def dispose_engine() -> None:
    """Dispose the singleton engine and reset module state.

    Safe to call even when the engine is not initialized (no-op).
    """
    global _engine, _session_factory

    if _engine is not None:
        await _engine.dispose()
        logger.info("engine_disposed")
    _engine = None
    _session_factory = None


def get_engine() -> AsyncEngine:
    """Return the singleton async engine.

    Raises
    ------
    RuntimeError
        If ``init_engine()`` has not been called yet.
    """
    if _engine is None:
        msg = "Engine not initialized. Call init_engine() first."
        raise RuntimeError(msg)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the singleton session factory.

    Raises
    ------
    RuntimeError
        If ``init_engine()`` has not been called yet.
    """
    if _session_factory is None:
        msg = "Engine not initialized. Call init_engine() first."
        raise RuntimeError(msg)
    return _session_factory


async def get_session() -> AsyncGenerator[AsyncSession]:
    """Yield an async database session from the singleton factory."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
