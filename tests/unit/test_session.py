"""Tests for launchpad.db.session — singleton engine lifecycle."""

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from launchpad.db import session as session_mod
from launchpad.db.session import dispose_engine, get_engine, get_session_factory, init_engine

# SQLite uses a StaticPool and does not accept pool_size / max_overflow.
_SQLITE_URL = "sqlite+aiosqlite:///:memory:"
_INIT_KWARGS = {"url": _SQLITE_URL, "echo": False, "pool_size": None, "max_overflow": None}


@pytest.fixture(autouse=True)
async def _reset_engine():
    """Ensure module state is clean before and after every test."""
    await dispose_engine()
    yield
    await dispose_engine()


class TestGetSessionFactoryRaisesBeforeInit:
    def test_get_session_factory_raises_before_init(self):
        with pytest.raises(RuntimeError, match="Engine not initialized"):
            get_session_factory()


class TestGetEngineRaisesBeforeInit:
    def test_get_engine_raises_before_init(self):
        with pytest.raises(RuntimeError, match="Engine not initialized"):
            get_engine()


class TestInitEngineCreatesEngine:
    def test_init_engine_creates_engine(self):
        init_engine(**_INIT_KWARGS)

        engine = get_engine()
        assert isinstance(engine, AsyncEngine)

        factory = get_session_factory()
        assert isinstance(factory, async_sessionmaker)


class TestInitEngineRaisesIfAlreadyInitialized:
    def test_init_engine_raises_if_already_initialized(self):
        init_engine(**_INIT_KWARGS)

        with pytest.raises(RuntimeError, match="already initialized"):
            init_engine(**_INIT_KWARGS)


class TestDisposeEngineResetsState:
    async def test_dispose_engine_resets_state(self):
        init_engine(**_INIT_KWARGS)
        await dispose_engine()

        # After dispose, getters should raise again
        assert session_mod._engine is None
        assert session_mod._session_factory is None
        with pytest.raises(RuntimeError, match="Engine not initialized"):
            get_engine()


class TestDisposeEngineSafeWhenNotInitialized:
    async def test_dispose_engine_safe_when_not_initialized(self):
        # Should not raise even when engine was never initialized
        await dispose_engine()
        assert session_mod._engine is None
        assert session_mod._session_factory is None


class TestGetSessionYieldsSession:
    async def test_get_session_yields_async_session(self):
        init_engine(**_INIT_KWARGS)

        from launchpad.db.session import get_session

        async for sess in get_session():
            assert isinstance(sess, AsyncSession)
            break  # Only need one iteration to verify
