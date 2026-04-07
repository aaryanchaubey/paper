"""
Dhan market data adapter — uses Dhan v2 REST API for quotes and historical data.

Dhan uses numeric securityId (not trading symbols). The instrument master
is loaded once and cached for 24 hours to map symbols → IDs.

Rate limit: ~1 request/second for market feed endpoints.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from backend.cache.factory import get_cache
from backend.data.broker_data_provider import BrokerDataAdapter

logger = logging.getLogger(__name__)

INSTRUMENTS_CACHE_KEY = "dhan:instruments"
INSTRUMENTS_CACHE_TTL = 86400  # 24 hours


class DhanDataAdapter(BrokerDataAdapter):
    def __init__(self, broker) -> None:
        self._broker = broker
        self._client = broker._get_client()
        self._instrument_map: dict[str, str] = {}  # symbol → security_id

    async def _ensure_instruments(self) -> None:
        """Load Dhan instrument master if not cached."""
        if self._instrument_map:
            return
        cache = get_cache()
        cached = await cache.get(INSTRUMENTS_CACHE_KEY)
        if cached:
            self._instrument_map = cached
            return
        try:
            data = await asyncio.to_thread(self._client.fetch_security_list)
            if isinstance(data, dict):
                for sec_id, info in data.items():
                    sym = info.get("SEM_TRADING_SYMBOL", "")
                    if sym:
                        self._instrument_map[sym.upper()] = str(sec_id)
            await cache.set(INSTRUMENTS_CACHE_KEY, self._instrument_map, ttl=INSTRUMENTS_CACHE_TTL)
            logger.info("Dhan instruments loaded: %d symbols", len(self._instrument_map))
        except Exception as exc:
            logger.warning("Dhan instrument load failed: %s", exc)

    def _resolve(self, symbol: str) -> str:
        return self._instrument_map.get(symbol.upper(), symbol)

    async def get_ltp(self, symbol: str) -> Optional[float]:
        await self._ensure_instruments()
        try:
            sec_id = self._resolve(symbol)
            resp = await asyncio.to_thread(
                self._client.get_market_quote,
                security_id=sec_id,
                exchange_segment=self._client.NSE,
            )
            data = resp.get("data", {})
            return float(data.get("lastPrice", data.get("LTP", 0)))
        except Exception as exc:
            logger.debug("Dhan get_ltp failed for %s: %s", symbol, exc)
            return None

    async def get_ltp_batch(self, symbols: list[str]) -> dict[str, float]:
        await self._ensure_instruments()
        result: dict[str, float] = {}
        # Dhan supports batch via POST /v2/marketfeed/ltp
        for sym in symbols:
            try:
                ltp = await self.get_ltp(sym)
                if ltp and ltp > 0:
                    result[sym.upper()] = ltp
            except Exception:
                pass
        return result

    async def get_ohlc(self, symbol: str) -> Optional[dict]:
        await self._ensure_instruments()
        try:
            sec_id = self._resolve(symbol)
            resp = await asyncio.to_thread(
                self._client.get_market_quote,
                security_id=sec_id,
                exchange_segment=self._client.NSE,
            )
            data = resp.get("data", {})
            return {
                "ltp": float(data.get("lastPrice", 0)),
                "open": float(data.get("openPrice", 0)),
                "high": float(data.get("highPrice", 0)),
                "low": float(data.get("lowPrice", 0)),
                "close": float(data.get("closePrice", 0)),
                "volume": int(data.get("volume", 0)),
            }
        except Exception as exc:
            logger.debug("Dhan get_ohlc failed for %s: %s", symbol, exc)
            return None

    async def get_full_quote(self, symbol: str) -> Optional[dict]:
        await self._ensure_instruments()
        try:
            sec_id = self._resolve(symbol)
            resp = await asyncio.to_thread(
                self._client.get_market_quote,
                security_id=sec_id,
                exchange_segment=self._client.NSE,
            )
            data = resp.get("data", {})
            ltp = float(data.get("lastPrice", 0))
            prev_close = float(data.get("closePrice", 0))
            change = ltp - prev_close if prev_close > 0 else 0
            change_pct = (change / prev_close * 100) if prev_close > 0 else 0
            return {
                "ltp": ltp,
                "last_price": ltp,
                "open": float(data.get("openPrice", 0)),
                "high": float(data.get("highPrice", 0)),
                "low": float(data.get("lowPrice", 0)),
                "close": prev_close,
                "prev_close": prev_close,
                "change": round(change, 2),
                "change_pct": round(change_pct, 2),
                "volume": int(data.get("volume", 0)),
                "oi": int(data.get("openInterest", data.get("OI", 0))),
                "source": "dhan",
            }
        except Exception as exc:
            logger.debug("Dhan get_full_quote failed for %s: %s", symbol, exc)
            return None

    async def get_historical_daily(
        self, security_id: str, from_date: str, to_date: str
    ) -> list[dict]:
        try:
            resp = await asyncio.to_thread(
                self._client.historical_daily_data,
                security_id=security_id,
                exchange_segment=self._client.NSE,
                instrument_type=self._client.EQUITY,
                from_date=from_date,
                to_date=to_date,
            )
            candles = resp.get("data", []) if isinstance(resp, dict) else []
            return [
                {
                    "datetime": c.get("start_Time", c.get("timestamp", "")),
                    "open": float(c.get("open", 0)),
                    "high": float(c.get("high", 0)),
                    "low": float(c.get("low", 0)),
                    "close": float(c.get("close", 0)),
                    "volume": int(c.get("volume", 0)),
                }
                for c in candles
            ]
        except Exception as exc:
            logger.debug("Dhan historical_daily failed: %s", exc)
            return []

    async def get_historical_intraday(
        self, security_id: str, interval: int, from_date: str, to_date: str
    ) -> list[dict]:
        try:
            resp = await asyncio.to_thread(
                self._client.intraday_daily_candle_data,
                security_id=security_id,
                exchange_segment=self._client.NSE,
                instrument_type=self._client.EQUITY,
                interval=str(interval),
                from_date=from_date,
                to_date=to_date,
            )
            candles = resp.get("data", []) if isinstance(resp, dict) else []
            return [
                {
                    "datetime": c.get("start_Time", ""),
                    "open": float(c.get("open", 0)),
                    "high": float(c.get("high", 0)),
                    "low": float(c.get("low", 0)),
                    "close": float(c.get("close", 0)),
                    "volume": int(c.get("volume", 0)),
                }
                for c in candles
            ]
        except Exception as exc:
            logger.debug("Dhan historical_intraday failed: %s", exc)
            return []

    async def get_instruments(self) -> list[dict]:
        await self._ensure_instruments()
        return [{"symbol": k, "security_id": v} for k, v in self._instrument_map.items()]
