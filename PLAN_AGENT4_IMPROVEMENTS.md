# Agent 4 — Improvement Plan

## Phase 1: Bugs / Must Fix

### 1. Fix JSONB type resolution (models.py)
- Replace import-time `os.getenv` conditional with SQLAlchemy's `with_variant`:
  ```python
  from sqlalchemy import JSON
  from sqlalchemy.dialects.postgresql import JSONB
  _JsonType = JSON().with_variant(JSONB(), "postgresql")
  ```
- Remove the `_DB_TYPE` / `try/except` block at module top
- This is SQLAlchemy's official mechanism — works at DDL render time per dialect

### 2. Fix seed crash on multiple goals (seeds.py)
- Change `select(Goal)` to `select(Goal).where(Goal.name == "10 Crore Journey")`
- Or use `select(Goal).limit(1)` with `first()` instead of `scalar_one_or_none()`

### 3. Create .dockerignore
- Exclude: `.env`, `.git/`, `__pycache__/`, `node_modules/`, `*.db`, `backups/`,
  `cache_data/`, `.pytest_cache/`, `htmlcov/`, `frontend/node_modules/`, `docs/`

### 4. Fix DiskCache blocking I/O (cache/factory.py)
- Wrap all `diskcache.Cache` calls in `asyncio.get_event_loop().run_in_executor(None, ...)`
- Or use `asyncio.to_thread()` (Python 3.9+)

## Phase 2: Security & Correctness

### 5. Replace pickle with orjson in RedisCache
- Replace `pickle.dumps/loads` with `orjson.dumps/loads`
- orjson is already in requirements.txt, faster, and can't execute arbitrary code
- Handles: dict, list, str, int, float, bool, None, datetime, Decimal
- Fall back to JSON for unsupported types

### 6. Switch from aioredis to redis.asyncio
- Replace `import aioredis` with `from redis.asyncio import Redis`
- Update `requirements.txt`: remove `aioredis`, add `redis>=5.0.0`
- API is nearly identical: `Redis.from_url(url)`

## Phase 3: Docker & DevOps

### 7. Remove deprecated `version` key from docker-compose.yml

### 8. Add backend healthcheck to docker-compose.yml
- Add healthcheck hitting `/health` endpoint
- Add `curl` to Dockerfile production stage (or use python http check)

## Phase 4: Performance & Indexes

### 9. Remove redundant session.close() in factory.py get_db()

### 10. Add composite indexes + DESC index on trades
- Add: `Index("ix_trades_mode_status_entry", "mode", "status", entry_time.desc())`
- Add: `Index("ix_trades_mode_entry_time", "mode", entry_time.desc())`
- Create Alembic migration for the new indexes

### 11. Move logging from get_database_url() to get_engine()
- Remove logger.info from get_database_url()
- Add single log line in get_engine() after engine creation

## Phase 5: Interface Consistency

### 12. Add __repr__ to key models
- Setting, Trade, Strategy, LLMProvider, LLMLog

### 13. Add CacheProtocol using typing.Protocol
- Define get/set/delete/clear/exists/close methods
- All three backends implement it

### 14. Add close() to MemoryCache and DiskCache

## Phase 6: Testing & DX

### 15. Extract conftest.py from test_infrastructure.py
- Move SQLite env fixture, singleton resets to tests/conftest.py
- Other agents' tests will auto-inherit

### 16. Switch backup.sh to custom format
- Change `--format=plain` to `--format=custom` (`-Fc`)
- Update restore to use `pg_restore` instead of `psql`
- Add `--jobs=4` for parallel restore

### 17. Close cache on app shutdown (main.py on_shutdown)

### 18. Add asyncpg connection/query timeouts
- Add `timeout=10` and `command_timeout=5` to connect_args for PostgreSQL

### 19. Clean up unused imports
- models.py: remove `func`
- seeds.py: remove `datetime`
- test_infrastructure.py: remove `asyncio`
