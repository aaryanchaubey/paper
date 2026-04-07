"""
Zerodha (Kite Connect v3) market data adapter.

Uses instrument_token for historical data, exchange:tradingsymbol for quotes.
All Kite SDK calls are synchronous — wrapped in asyncio.to_thread.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from backend.cache.factory import get_cache
from backend.data.broker_data_provider import BrokerDataAdapter

logger = logging.getLogger(__name__)

INSTRUMENTS_CACHE_KEY = "zerodha:instruments"
INSTRUMENTS_CACHE_TTL = 86400


class ZerodhaDataAdapter(BrokerDataAdapter):
    def __init__(self, broker) -> None:
        self._kite = broker._get_kite()
        self._token_map: dict[str, int] = {}  # symbol → instrument_token

    async def _ensure_instruments(self) -> None:
        if self._token_map:
            return
        cache = get_cache()
        cached = await cache.get(INSTRUMENTS_CACHE_KEY)
        if cached:
            self._token_map = cached
            return
        try:
            instruments = await asyncio.to_thread(self._kite.instruments, "NSE")
            self._token_map = {
                i["tradingsymbol"]: i["instrument_token"]
                for i in instruments
            }
            await cache.set(INSTRUMENTS_CACHE_KEY, self._token_map, ttl=INSTRUMENTS_CACHE_TTL)
            logger.info("Zerodha instruments loaded: %d symbols", len(self._token_map))
        except Exception as exc:
            logger.warning("Zerodha instrument load failed: %s", exc)

    def _kite_symbol(self, symbol: str) -> str:
        return f"NSE:{symbol.upper()}"

    async def get_ltp(self, symbol: str) -> Optional[float]:
        try:
            instruments = [self._kite_symbol(symbol)]
            data = await asyncio.to_thread(self._kite.ltp, instruments)
            return float(data.get(instruments[0], {}).get("last_price", 0))
        except Exception as exc:
            logger.debug("Zerodha get_ltp failed for %s: %s", symbol, exc)
            return None

    async def get_ltp_batch(self, symbols: list[str]) -> dict[str, float]:
        try:
            instruments = [self._kite_symbol(s) for s in symbols]
            # Kite supports up to 1000 instruments per call
            data = await asyncio.to_thread(self._kite.ltp, instruments)
            result: dict[str, float] = {}
            for sym in symbols:
                key = self._kite_symbol(sym)
                if key in data:
                    result[sym.upper()] = float(data[key].get("last_price", 0))
            return result
        except Exception as exc:
            logger.debug("Zerodha get_ltp_batch failed: %s", exc)
            return {}

    async def get_ohlc(self, symbol: str) -> Optional[dict]:
        try:
            instruments = [self._kite_symbol(symbol)]
            data = await asyncio.to_thread(self._kite.ohlc, instruments)
            q = data.get(instruments[0], {})
            ohlc = q.get("ohlc", {})
            return {
                "ltp": float(q.get("last_price", 0)),
                "open": float(ohlc.get("open", 0)),
                "high": float(ohlc.get("high", 0)),
                "low": float(ohlc.get("low", 0)),
                "close": float(ohlc.get("close", 0)),
                "volume": 0,
            }
        except Exception as exc:
            logger.debug("Zerodha get_ohlc failed for %s: %s", symbol, exc)
            return None

    async def get_full_quote(self, symbol: str) -> Optional[dict]:
        try:
            instruments = [self._kite_symbol(symbol)]
            data = await asyncio.to_thread(self._kite.quote, instruments)
            q = data.get(instruments[0], {})
            ohlc = q.get("ohlc", {})
            ltp = float(q.get("last_price", 0))
            prev_close = float(ohlc.get("close", 0))
            change = ltp - prev_close if prev_close > 0 else 0
            change_pct = (change / prev_close * 100) if prev_close > 0 else 0
            return {
                "ltp": ltp,
                "last_price": ltp,
                "open": float(ohlc.get("open", 0)),
                "high": float(ohlc.get("high", 0)),
                "low": float(ohlc.get("low", 0)),
                "close": prev_close,
                "prev_close": prev_close,
                "change": round(change, 2),
                "change_pct": round(change_pct, 2),
                "volume": int(q.get("volume", 0)),
                "oi": int(q.get("oi", 0)),
                "high_52w": float(q.get("ohlc", {}).get("high", 0)),
                "low_52w": float(q.get("ohlc", {}).get("low", 0)),
                "source": "zerodha",
            }
        except Exception as exc:
            logger.debug("Zerodha get_full_quote failed for %s: %s", symbol, exc)
            return None

    async def get_historical_daily(
        self, security_id: str, from_date: str, to_date: str
    ) -> list[dict]:
        await self._ensure_instruments()
        token = self._token_map.get(security_id.upper(), 0)
        if not token:
            return []
        try:
            from datetime import datetime
            fd = datetime.fromisoformat(from_date)
            td = datetime.fromisoformat(to_date)
            data = await asyncio.to_thread(
                self._kite.historical_data, token, fd, td, "day"
            )
            return [
                {
                    "datetime": str(c["date"]),
                    "open": float(c["open"]),
                    "high": float(c["high"]),
                    "low": float(c["low"]),
                    "close": float(c["close"]),
                    "volume": int(c["volume"]),
                }
                for c in data
            ]
        except Exception as exc:
            logger.debug("Zerodha historical_daily failed: %s", exc)
            return []

    async def get_historical_intraday(
        self, security_id: str, interval: int, from_date: str, to_date: str
    ) -> list[dict]:
        await self._ensure_instruments()
        token = self._token_map.get(security_id.upper(), 0)
        if not token:
            return []
        interval_map = {1: "minute", 3: "3minute", 5: "5minute", 10: "10minute",
                        15: "15minute", 30: "30minute", 60: "60minute"}
        kite_interval = interval_map.get(interval, "5minute")
        try:
            from datetime import datetime
            fd = datetime.fromisoformat(from_date)
            td = datetime.fromisoformat(to_date)
            data = await asyncio.to_thread(
                self._kite.historical_data, token, fd, td, kite_interval
            )
            return [
                {
                    "datetime": str(c["date"]),
                    "open": float(c["open"]),
                    "high": float(c["high"]),
                    "low": float(c["low"]),
                    "close": float(c["close"]),
                    "volume": int(c["volume"]),
                }
                for c in data
            ]
        except Exception as exc:
            logger.debug("Zerodha historical_intraday failed: %s", exc)
            return []

    async def get_instruments(self) -> list[dict]:
        await self._ensure_instruments()
        return [{"symbol": k, "instrument_token": v} for k, v in self._token_map.items()]
