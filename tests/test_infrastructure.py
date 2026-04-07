"""
Infrastructure test suite — covers the testing checklist from the spec.

Run with:
    pytest tests/test_infrastructure.py -v

Requirements before running:
    pip install -r requirements.txt
    # PostgreSQL: docker compose up -d postgres
    # Set ENCRYPTION_KEY in environment (or .env)

Shared fixtures (SQLite env, singleton resets) are provided by conftest.py.
"""
import os
import pytest


# ---------------------------------------------------------------------------
# DB factory
# ---------------------------------------------------------------------------

def test_get_database_url_sqlite():
    from backend.db.factory import get_database_url
    url = get_database_url()
    assert "sqlite+aiosqlite" in url


def test_get_database_url_postgresql(monkeypatch):
    monkeypatch.setenv("DB_TYPE", "postgresql")
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_USER", "postgres")
    monkeypatch.setenv("DB_PASS", "secret")
    monkeypatch.setenv("DB_NAME", "algo_trading")
    from backend.db import factory as db_factory
    db_factory._engine = None
    db_factory._session_factory = None
    from backend.db.factory import get_database_url
    url = get_database_url()
    assert "postgresql+asyncpg" in url
    assert "localhost" in url
    assert "algo_trading" in url


def test_get_database_url_mysql(monkeypatch):
    monkeypatch.setenv("DB_TYPE", "mysql")
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_PORT", "3306")
    from backend.db import factory as db_factory
    db_factory._engine = None
    db_factory._session_factory = None
    from backend.db.factory import get_database_url
    url = get_database_url()
    assert "mysql+aiomysql" in url


@pytest.mark.asyncio
async def test_sqlite_engine_connects():
    from backend.db.factory import get_engine
    from sqlalchemy import text

    engine = get_engine()
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar() == 1
    await engine.dispose()


@pytest.mark.asyncio
async def test_all_tables_created():
    from backend.db.factory import create_all_tables, get_engine
    from sqlalchemy import text

    await create_all_tables()

    engine = get_engine()
    async with engine.connect() as conn:
        # SQLite: check tables via sqlite_master
        result = await conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        )
        tables = {row[0] for row in result.fetchall()}

    expected = {
        "settings", "broker_credentials", "strategies", "trades",
        "daily_pnl", "capital_history", "goals", "goal_milestones",
        "llm_providers", "llm_logs",
    }
    assert expected.issubset(tables), f"Missing tables: {expected - tables}"

    await engine.dispose()


@pytest.mark.asyncio
async def test_seeds_are_idempotent():
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.seeds import run_seeds
    from backend.db.models import Setting
    from sqlalchemy import select

    await create_all_tables()
    factory = get_session_factory()

    # Run twice — should not raise or duplicate rows
    async with factory() as session:
        await run_seeds(session)
    async with factory() as session:
        await run_seeds(session)

    async with factory() as session:
        result = await session.execute(select(Setting).where(Setting.key == "active_mode"))
        rows = result.scalars().all()
        assert len(rows) == 1
        assert rows[0].value == "paper"


@pytest.mark.asyncio
async def test_default_settings_values():
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.seeds import run_seeds
    from backend.db.models import Setting
    from sqlalchemy import select

    await create_all_tables()
    factory = get_session_factory()

    async with factory() as session:
        await run_seeds(session)

    async with factory() as session:
        checks = {
            "active_mode": "paper",
            "paper_provider": "internal",
            "live_provider": "dhan",
            "active_llm": "litellm",
            "paper_capital": "10000",
            "max_daily_loss_pct": "0.5",
            "max_positions": "3",
            "db_type": "postgresql",
        }
        for key, expected in checks.items():
            result = await session.execute(select(Setting).where(Setting.key == key))
            row = result.scalar_one()
            assert row.value == expected, f"Setting {key}: expected {expected!r}, got {row.value!r}"


@pytest.mark.asyncio
async def test_demo_trades_seeded():
    """Verify demo trades are created by run_seeds."""
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.seeds import run_seeds
    from backend.db.models import Trade
    from sqlalchemy import select, func

    await create_all_tables()
    factory = get_session_factory()

    async with factory() as session:
        await run_seeds(session)

    async with factory() as session:
        result = await session.execute(
            select(func.count()).select_from(Trade).where(Trade.trade_id.like("SEED-%"))
        )
        count = result.scalar()
        assert count == 10, f"Expected 10 demo trades, got {count}"

        # Verify we have both open and closed trades
        result = await session.execute(
            select(Trade.status, func.count()).where(
                Trade.trade_id.like("SEED-%")
            ).group_by(Trade.status)
        )
        status_counts = dict(result.fetchall())
        assert status_counts.get("closed") == 9
        assert status_counts.get("open") == 1


@pytest.mark.asyncio
async def test_demo_daily_pnl_seeded():
    """Verify daily P&L records are created by run_seeds."""
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.seeds import run_seeds
    from backend.db.models import DailyPnL
    from sqlalchemy import select, func

    await create_all_tables()
    factory = get_session_factory()

    async with factory() as session:
        await run_seeds(session)

    async with factory() as session:
        result = await session.execute(select(func.count()).select_from(DailyPnL))
        count = result.scalar()
        assert count == 5, f"Expected 5 daily P&L records, got {count}"


@pytest.mark.asyncio
async def test_demo_capital_history_seeded():
    """Verify capital history records are created by run_seeds."""
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.seeds import run_seeds
    from backend.db.models import CapitalHistory
    from sqlalchemy import select, func

    await create_all_tables()
    factory = get_session_factory()

    async with factory() as session:
        await run_seeds(session)

    async with factory() as session:
        result = await session.execute(select(func.count()).select_from(CapitalHistory))
        count = result.scalar()
        assert count == 5, f"Expected 5 capital history records, got {count}"


# ---------------------------------------------------------------------------
# Encryption
# ---------------------------------------------------------------------------

def test_encrypt_decrypt_roundtrip():
    from backend.security.encryption import get_encryption_service

    svc = get_encryption_service()
    plaintext = "super-secret-api-key-12345"
    ciphertext = svc.encrypt(plaintext)

    assert ciphertext != plaintext
    assert len(ciphertext) > 0
    assert svc.decrypt(ciphertext) == plaintext


def test_encrypt_empty_string():
    from backend.security.encryption import get_encryption_service

    svc = get_encryption_service()
    assert svc.encrypt("") == ""
    assert svc.decrypt("") == ""


def test_api_keys_never_plain_in_ciphertext():
    from backend.security.encryption import get_encryption_service

    svc = get_encryption_service()
    secret = "my-broker-api-key"
    ciphertext = svc.encrypt(secret)
    assert secret not in ciphertext


def test_is_encrypted_heuristic():
    from backend.security.encryption import get_encryption_service

    svc = get_encryption_service()
    ciphertext = svc.encrypt("test-value")
    assert svc.is_encrypted(ciphertext)
    assert not svc.is_encrypted("plaintext-value")
    assert not svc.is_encrypted("")


def test_wrong_key_raises():
    from backend.security.encryption import EncryptionService, EncryptionError

    svc1 = EncryptionService()
    ciphertext = svc1.encrypt("secret")

    # Temporarily set a different key
    original = os.environ.get("ENCRYPTION_KEY")
    os.environ["ENCRYPTION_KEY"] = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    svc2 = EncryptionService()
    os.environ["ENCRYPTION_KEY"] = original  # restore

    with pytest.raises(EncryptionError):
        svc2.decrypt(ciphertext)


def test_generate_key_produces_valid_fernet_key():
    from backend.security.encryption import EncryptionService

    new_key = EncryptionService.generate_key()
    assert len(new_key) > 0

    os.environ["ENCRYPTION_KEY"] = new_key
    svc = EncryptionService()
    assert svc.encrypt("hello") != "hello"
    # Restore original
    os.environ["ENCRYPTION_KEY"] = "XMDcFnf3jBRHBPn8yV-OHm4fT3Rq7K6KvtUhqnGEtCk="


# ---------------------------------------------------------------------------
# Cache factory
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_memory_cache_get_set_delete():
    from backend.cache.factory import get_cache

    c = get_cache()
    await c.set("foo", {"bar": 42}, ttl=60)
    assert await c.get("foo") == {"bar": 42}
    await c.delete("foo")
    assert await c.get("foo") is None


@pytest.mark.asyncio
async def test_memory_cache_miss_returns_none():
    from backend.cache.factory import get_cache

    c = get_cache()
    assert await c.get("nonexistent_key_xyz") is None


@pytest.mark.asyncio
async def test_memory_cache_clear():
    from backend.cache.factory import get_cache

    c = get_cache()
    await c.set("a", 1)
    await c.set("b", 2)
    await c.clear()
    assert await c.get("a") is None
    assert await c.get("b") is None


def test_cache_backend_selection_memory(monkeypatch):
    from backend.cache import factory as cf
    cf._cache_instance = None
    monkeypatch.setenv("CACHE_BACKEND", "memory")
    from backend.cache.factory import get_cache, MemoryCache
    assert isinstance(get_cache(), MemoryCache)


def test_cache_backend_selection_diskcache(monkeypatch, tmp_path):
    pytest.importorskip("diskcache")
    from backend.cache import factory as cf
    cf._cache_instance = None
    monkeypatch.setenv("CACHE_BACKEND", "diskcache")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path))
    from backend.cache.factory import get_cache, DiskCache
    assert isinstance(get_cache(), DiskCache)


# ---------------------------------------------------------------------------
# Model sanity checks
# ---------------------------------------------------------------------------

def test_all_models_importable():
    from backend.db.models import (
        Setting, BrokerCredential, Strategy, Trade, DailyPnL,
        CapitalHistory, Goal, GoalMilestone, LLMProvider, LLMLog,
    )
    assert Setting.__tablename__ == "settings"
    assert BrokerCredential.__tablename__ == "broker_credentials"
    assert Strategy.__tablename__ == "strategies"
    assert Trade.__tablename__ == "trades"
    assert DailyPnL.__tablename__ == "daily_pnl"
    assert CapitalHistory.__tablename__ == "capital_history"
    assert Goal.__tablename__ == "goals"
    assert GoalMilestone.__tablename__ == "goal_milestones"
    assert LLMProvider.__tablename__ == "llm_providers"
    assert LLMLog.__tablename__ == "llm_logs"
