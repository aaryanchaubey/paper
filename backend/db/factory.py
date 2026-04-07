"""
Pluggable async database factory.

Reads DB_TYPE from the environment and builds the appropriate connection URL
for asyncpg (PostgreSQL), aiosqlite (SQLite), or aiomysql (MySQL).

Usage
-----
    from backend.db.factory import get_db, get_engine

    # FastAPI dependency
    async def my_route(db: AsyncSession = Depends(get_db)):
        ...

    # One-off usage
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
"""
import logging
import os
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level singletons — initialised lazily on first call
# ---------------------------------------------------------------------------
_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker | None = None


# ---------------------------------------------------------------------------
# URL builder
# ---------------------------------------------------------------------------
def get_database_url() -> str:
    """Return the async SQLAlchemy URL for the configured DB_TYPE."""
    db_type = os.getenv("DB_TYPE", "postgresql").lower()

    if db_type == "sqlite":
        path = os.getenv("DB_PATH", "./algo_trading.db")
        return f"sqlite+aiosqlite:///{path}"

    if db_type == "mysql":
        host   = os.getenv("DB_HOST", "localhost")
        port   = os.getenv("DB_PORT", "3306")
        user   = os.getenv("DB_USER", "root")
        passwd = os.getenv("DB_PASS", "")
        name   = os.getenv("DB_NAME", "algo_trading")
        return f"mysql+aiomysql://{user}:{passwd}@{host}:{port}/{name}"

    # Default: PostgreSQL
    host   = os.getenv("DB_HOST", "localhost")
    port   = os.getenv("DB_PORT", "5432")
    user   = os.getenv("DB_USER", "postgres")
    passwd = os.getenv("DB_PASS", "password")
    name   = os.getenv("DB_NAME", "algo_trading")
    return f"postgresql+asyncpg://{user}:{passwd}@{host}:{port}/{name}"


# ---------------------------------------------------------------------------
# Engine factory
# ---------------------------------------------------------------------------
def get_engine() -> AsyncEngine:
    """Return (and lazily create) the singleton async engine."""
    global _engine, _session_factory

    if _engine is not None:
        return _engine

    db_type = os.getenv("DB_TYPE", "postgresql").lower()
    url = get_database_url()
    echo = os.getenv("DB_ECHO", "false").lower() == "true"

    connect_args: dict = {}
    engine_kwargs: dict = {
        "echo": echo,
        "pool_pre_ping": True,  # detect stale connections
    }

    if db_type == "sqlite":
        # aiosqlite requires check_same_thread=False for async use
        connect_args["check_same_thread"] = False
        # SQLite doesn't support connection pooling — use StaticPool
        from sqlalchemy.pool import StaticPool
        engine_kwargs["poolclass"] = StaticPool
        engine_kwargs["connect_args"] = connect_args
    elif db_type == "postgresql":
        # Tune pool for PostgreSQL
        engine_kwargs["pool_size"]    = int(os.getenv("DB_POOL_SIZE", "10"))
        engine_kwargs["max_overflow"] = int(os.getenv("DB_MAX_OVERFLOW", "20"))
        engine_kwargs["pool_timeout"] = int(os.getenv("DB_POOL_TIMEOUT", "30"))
        engine_kwargs["pool_recycle"] = int(os.getenv("DB_POOL_RECYCLE", "1800"))
        # asyncpg connection and query timeouts
        connect_args["timeout"] = int(os.getenv("DB_CONNECT_TIMEOUT", "10"))
        connect_args["command_timeout"] = int(os.getenv("DB_COMMAND_TIMEOUT", "5"))
        engine_kwargs["connect_args"] = connect_args
    else:
        # MySQL / others — pool tuning only
        engine_kwargs["pool_size"]    = int(os.getenv("DB_POOL_SIZE", "10"))
        engine_kwargs["max_overflow"] = int(os.getenv("DB_MAX_OVERFLOW", "20"))
        engine_kwargs["pool_timeout"] = int(os.getenv("DB_POOL_TIMEOUT", "30"))
        engine_kwargs["pool_recycle"] = int(os.getenv("DB_POOL_RECYCLE", "1800"))

    _engine = create_async_engine(url, **engine_kwargs)

    _session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    logger.info("DB engine created: %s", db_type)

    return _engine


def get_session_factory() -> async_sessionmaker:
    """Return the session factory, initialising the engine if needed."""
    if _session_factory is None:
        get_engine()
    return _session_factory  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Async generator yielding a database session.

    Commits on clean exit, rolls back on exception.
    The ``async with factory()`` context manager handles session.close()
    automatically, so no explicit close is needed.

    Use as a FastAPI dependency:

        async def route(db: AsyncSession = Depends(get_db)):
            ...
    """
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Helper: create all tables (useful for tests / SQLite dev mode)
# ---------------------------------------------------------------------------
async def create_all_tables() -> None:
    """Create all tables defined in models.py. Idempotent (IF NOT EXISTS)."""
    from backend.db.models import Base  # local import avoids circular deps at module level

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("All tables created (or already exist).")


# ---------------------------------------------------------------------------
# Helper: dispose engine (useful in tests / graceful shutdown)
# ---------------------------------------------------------------------------
async def dispose_engine() -> None:
    """Close all pooled connections and reset singletons."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
