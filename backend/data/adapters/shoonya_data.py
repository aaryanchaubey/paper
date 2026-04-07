"""
Shoonya / Finvasia market data adapter.

No batch quote endpoint — must loop with rate limiting.
All SDK calls are synchronous — wrapped in asyncio.to_thread.
Uses exchange token (numeric) for API calls.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from backend.data.broker_data_provider import BrokerDataAdapter

logger = logging.getLogger(__name__)


class ShoonyaDataAdapter(BrokerDataAdapter):
    def __init__(self, broker) -> None:
        self._api = broker._get_api()
        self._token_map: dict[str, str] = {}  # symbol → exchange token

    async def _resolve_token(self, symbol: str) -> str:
        """Resolve trading symbol to Shoonya exchange token."""
        if symbol.upper() in self._token_map:
            return self._token_map[symbol.upper()]
        try:
            result = await asyncio.to_thread(
                self._api.searchscrip, exchange="NSE", searchtext=symbol
            )
            if result and isinstance(result, list) and result:
                token = result[0].get("token", symbol)
                self._token_map[symbol.upper()] = token
                return token
        except Exception:
            pass
        return symbol

    async def get_ltp(self, symbol: str) -> Optional[float]:
        try:
            token = await self._resolve_token(symbol)
            ret = await asyncio.to_thread(
                self._api.get_quotes, exchange="NSE", token=token
            )
            if ret:
                return float(ret.get("lp", 0))
        except Exception as exc:
            logger.debug("Shoonya get_ltp failed for %s: %s", symbol, exc)
        return None

    async def get_ltp_batch(self, symbols: list[str]) -> dict[str, float]:
        """No batch endpoint — loop with semaphore."""
        result: dict[str, float] = {}
        sem = asyncio.Semaphore(3)  # rate limit

        async def _fetch(sym: str) -> None:
            async with sem:
                ltp = await self.get_ltp(sym)
                if ltp and ltp > 0:
                    result[sym.upper()] = ltp

        await asyncio.gather(*[_fetch(s) for s in symbols], return_exceptions=True)
        return result

    async def get_ohlc(self, symbol: str) -> Optional[dict]:
        try:
            token = await self._resolve_token(symbol)
            ret = await asyncio.to_thread(
                self._api.get_quotes, exchange="NSE", token=token
            )
            if ret:
                return {
                    "ltp": float(ret.get("lp", 0)),
                    "open": float(ret.get("o", 0)),
                    "high": float(ret.get("h", 0)),
                    "low": float(ret.get("l", 0)),
                    "close": float(ret.get("c", 0)),
                    "volume": int(ret.get("v", 0)),
                }
        except Exception as exc:
            logger.debug("Shoonya get_ohlc failed for %s: %s", symbol, exc)
        return None

    async def get_full_quote(self, symbol: str) -> Optional[dict]:
        try:
            token = await self._resolve_token(symbol)
            ret = await asyncio.to_thread(
                self._api.get_quotes, exchange="NSE", token=token
            )
            if not ret:
                return None
            ltp = float(ret.get("lp", 0))
            prev_close = float(ret.get("c", 0))
            change = ltp - prev_close if prev_close > 0 else 0
            change_pct = (change / prev_close * 100) if prev_close > 0 else 0
            return {
                "ltp": ltp,
                "last_price": ltp,
                "open": float(ret.get("o", 0)),
                "high": float(ret.get("h", 0)),
                "low": float(ret.get("l", 0)),
                "close": prev_close,
                "prev_close": prev_close,
                "change": round(change, 2),
                "change_pct": round(change_pct, 2),
                "volume": int(ret.get("v", 0)),
                "oi": int(ret.get("oi", 0)),
                "source": "shoonya",
            }
        except Exception as exc:
            logger.debug("Shoonya get_full_quote failed for %s: %s", symbol, exc)
        return None

    async def get_historical_daily(
        self, security_id: str, from_date: str, to_date: str
    ) -> list[dict]:
        try:
            token = await self._resolve_token(security_id)
            ret = await asyncio.to_thread(
                self._api.get_daily_price_series,
                exchange="NSE", tradingsymbol=security_id,
                startdate=from_date, enddate=to_date,
            )
            if not ret or not isinstance(ret, list):
                return []
            return [
                {
                    "datetime": c.get("ssboe", c.get("time", "")),
                    "open": float(c.get("into", 0)),
                    "high": float(c.get("inth", 0)),
                    "low": float(c.get("intl", 0)),
                    "close": float(c.get("intc", 0)),
                    "volume": int(c.get("v", c.get("intv", 0))),
                }
                for c in ret
            ]
        except Exception as exc:
            logger.debug("Shoonya historical_daily failed: %s", exc)
            return []

    async def get_historical_intraday(
        self, security_id: str, interval: int, from_date: str, to_date: str
    ) -> list[dict]:
        try:
            token = await self._resolve_token(security_id)
            ret = await asyncio.to_thread(
                self._api.get_time_price_series,
                exchange="NSE", token=token,
                starttime=from_date, endtime=to_date,
                interval=str(interval),
            )
            if not ret or not isinstance(ret, list):
                return []
            return [
                {
                    "datetime": c.get("ssboe", c.get("time", "")),
                    "open": float(c.get("into", 0)),
                    "high": float(c.get("inth", 0)),
                    "low": float(c.get("intl", 0)),
                    "close": float(c.get("intc", 0)),
                    "volume": int(c.get("v", c.get("intv", 0))),
                }
                for c in ret
            ]
        except Exception as exc:
            logger.debug("Shoonya historical_intraday failed: %s", exc)
            return []

    async def get_instruments(self) -> list[dict]:
        return [{"symbol": k, "token": v} for k, v in self._token_map.items()]
