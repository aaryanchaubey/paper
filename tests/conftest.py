"""
Shared test fixtures for the entire test suite.

Forces SQLite in-memory DB, memory cache, and a test Fernet key.
Resets all singletons between tests to prevent state leakage.

All agents' test files automatically inherit these fixtures via pytest
autodiscovery of conftest.py.
"""
import pytest


@pytest.fixture(autouse=True)
def _reset_env_and_singletons(monkeypatch):
    """
    Set test-safe environment variables and reset all module-level singletons.

    Runs before every test, tears down after.
    """
    # --- Environment ---
    monkeypatch.setenv("DB_TYPE", "sqlite")
    monkeypatch.setenv("DB_PATH", ":memory:")
    monkeypatch.setenv("CACHE_BACKEND", "memory")
    monkeypatch.setenv("ENCRYPTION_KEY", "XMDcFnf3jBRHBPn8yV-OHm4fT3Rq7K6KvtUhqnGEtCk=")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ENABLE_SCHEDULER", "false")

    # --- Reset singletons so env changes take effect ---
    from backend.db import factory as db_factory
    db_factory._engine = None
    db_factory._session_factory = None

    from backend.security import encryption as enc_mod
    enc_mod._service = None

    from backend.cache import factory as cache_mod
    cache_mod._cache_instance = None

    yield

    # Teardown: nothing extra needed — monkeypatch restores env automatically
