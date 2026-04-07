"""
Pluggable cache factory.

Backend is selected via the CACHE_BACKEND environment variable:

    memory    (default) — cachetools TTLCache, zero infrastructure
    diskcache           — file-based persistent cache via DiskCache
    redis               — async Redis via redis.asyncio, for horizontal scaling

All backends implement the CacheProtocol interface:

    from backend.cache.factory import get_cache

    cache = get_cache()
    await cache.set("key", {"data": 1}, ttl=60)
    value = await cache.get("key")   # {"data": 1}
    await cache.delete("key")
    await cache.clear()
    await cache.close()              # graceful shutdown
"""
import asyncio
import logging
import os
from typing import Any, Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Protocol — any custom backend must implement this
# ---------------------------------------------------------------------------
@runtime_checkable
class CacheProtocol(Protocol):
    async def get(self, key: str) -> Any: ...
    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None: ...
    async def delete(self, key: str) -> None: ...
    async def clear(self) -> None: ...
    async def exists(self, key: str) -> bool: ...
    async def close(self) -> None: ...


# ---------------------------------------------------------------------------
# MemoryCache — default, zero external dependencies
# ---------------------------------------------------------------------------
class MemoryCache:
    """
    In-process TTL cache with per-key TTL support.

    Uses a plain dict with (value, expire_at) tuples so each key can carry
    an independent expiry — unlike cachetools.TTLCache which applies one
    global TTL to every entry. This is essential for the market-data layer
    where quotes expire in 30 s but daily OHLCV is cached for 1 hour.

    Pros : zero infra, instant startup, per-key TTL, works in tests.
    Cons : not shared across processes/workers, lost on restart.
    """

    def __init__(self, maxsize: int = 10_000, default_ttl: int = 300) -> None:
        import time as _time
        self._store: dict[str, tuple[Any, float]] = {}  # key → (value, expire_at)
        self._maxsize = maxsize
        self._default_ttl = default_ttl
        self._time = _time
        logger.info(
            "Cache backend: memory (per-key TTL, maxsize=%d, default_ttl=%ds)",
            maxsize, default_ttl,
        )

    def _now(self) -> float:
        return self._time.monotonic()

    async def get(self, key: str) -> Any:
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expire_at = entry
        if self._now() >= expire_at:
            self._store.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        if len(self._store) >= self._maxsize and key not in self._store:
            # Evict the soonest-to-expire key to honour the maxsize cap
            oldest = min(self._store, key=lambda k: self._store[k][1])
            self._store.pop(oldest, None)
        expire_at = self._now() + (ttl if ttl is not None else self._default_ttl)
        self._store[key] = (value, expire_at)

    async def delete(self, key: str) -> None:
        self._store.pop(key, None)

    async def clear(self) -> None:
        self._store.clear()

    async def exists(self, key: str) -> bool:
        return await self.get(key) is not None

    async def close(self) -> None:
        self._store.clear()


# ---------------------------------------------------------------------------
# DiskCache — file-based persistent cache (I/O offloaded to thread executor)
# ---------------------------------------------------------------------------
class DiskCache:
    """
    File-based persistent cache backed by the diskcache library.

    All blocking I/O calls are run via asyncio.to_thread() to avoid
    blocking the FastAPI event loop.

    Pros : survives restarts, supports per-key TTL, handles large values.
    Cons : I/O overhead, single-node only.
    """

    def __init__(self, directory: str = "./cache_data", default_ttl: int = 3600) -> None:
        try:
            import diskcache
            self._cache = diskcache.Cache(directory)
        except ImportError:
            raise ImportError(
                "diskcache is required. Install it with: pip install diskcache"
            )
        self._default_ttl = default_ttl
        logger.info("Cache backend: diskcache → %s (ttl=%ds)", directory, default_ttl)

    async def get(self, key: str) -> Any:
        return await asyncio.to_thread(self._cache.get, key)

    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        expire = ttl if ttl is not None else self._default_ttl
        await asyncio.to_thread(self._cache.set, key, value, expire)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._cache.delete, key)

    async def clear(self) -> None:
        await asyncio.to_thread(self._cache.clear)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(lambda: key in self._cache)

    async def close(self) -> None:
        await asyncio.to_thread(self._cache.close)


# ---------------------------------------------------------------------------
# RedisCache — async Redis via redis.asyncio
#
# Serialisation uses orjson (fast, safe). Pickle is NOT used because
# deserializing untrusted pickle data enables arbitrary code execution.
# ---------------------------------------------------------------------------
def _orjson_serialize(value: Any) -> bytes:
    """Serialize to JSON bytes. Handles Decimal, datetime, date."""
    import orjson
    from datetime import datetime, date
    from decimal import Decimal

    def _default(obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return str(obj)
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        raise TypeError(f"Type {type(obj).__name__} is not JSON serializable")

    return orjson.dumps(value, default=_default)


def _orjson_deserialize(raw: bytes) -> Any:
    import orjson
    return orjson.loads(raw)


class RedisCache:
    """
    Async Redis cache via redis-py (redis.asyncio).

    Values are serialised with orjson for safety and speed.
    The Redis URL is sanitised in log messages (password masked).

    Pros : shared across workers/processes, persistent, scalable.
    Cons : requires Redis infra, extra latency vs memory.
    """

    def __init__(self, url: str, default_ttl: int = 300) -> None:
        self._url = url
        self._default_ttl = default_ttl
        self._client: Any = None
        # Mask password in log output
        safe_url = url
        if "@" in url:
            proto, rest = url.split("://", 1)
            safe_url = f"{proto}://***@{rest.split('@', 1)[1]}"
        logger.info("Cache backend: redis → %s (ttl=%ds)", safe_url, default_ttl)

    async def _get_client(self) -> Any:
        if self._client is None:
            try:
                from redis.asyncio import Redis
                self._client = Redis.from_url(
                    self._url,
                    decode_responses=False,  # we handle bytes via orjson
                )
            except ImportError:
                raise ImportError(
                    "redis is required. Install it with: pip install redis>=5.0.0"
                )
        return self._client

    async def get(self, key: str) -> Any:
        client = await self._get_client()
        raw = await client.get(key)
        if raw is None:
            return None
        try:
            return _orjson_deserialize(raw)
        except Exception:
            return raw.decode("utf-8") if isinstance(raw, bytes) else raw

    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        client = await self._get_client()
        serialised = _orjson_serialize(value)
        await client.set(key, serialised, ex=ttl if ttl is not None else self._default_ttl)

    async def delete(self, key: str) -> None:
        client = await self._get_client()
        await client.delete(key)

    async def clear(self) -> None:
        client = await self._get_client()
        await client.flushdb()

    async def exists(self, key: str) -> bool:
        client = await self._get_client()
        return bool(await client.exists(key))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None


# ---------------------------------------------------------------------------
# Singleton factory
# ---------------------------------------------------------------------------
_cache_instance: Optional[CacheProtocol] = None


def get_cache() -> CacheProtocol:
    """
    Return the process-wide cache singleton.

    Selection (CACHE_BACKEND env var):
        memory     → MemoryCache   (default, zero config)
        diskcache  → DiskCache     (file-based, persistent)
        redis      → RedisCache    (distributed, requires REDIS_URL)
    """
    global _cache_instance

    if _cache_instance is not None:
        return _cache_instance

    backend = os.getenv("CACHE_BACKEND", "memory").lower()
    ttl     = int(os.getenv("CACHE_TTL", "300"))

    if backend == "redis":
        url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        _cache_instance = RedisCache(url=url, default_ttl=ttl)

    elif backend == "diskcache":
        directory = os.getenv("CACHE_DIR", "./cache_data")
        _cache_instance = DiskCache(directory=directory, default_ttl=ttl)

    else:  # memory (default)
        maxsize = int(os.getenv("CACHE_MAXSIZE", "10000"))
        _cache_instance = MemoryCache(maxsize=maxsize, default_ttl=ttl)

    return _cache_instance


def reset_cache() -> None:
    """Reset singleton — useful in tests to switch backends between test cases."""
    global _cache_instance
    _cache_instance = None


# Convenience alias
cache = get_cache
