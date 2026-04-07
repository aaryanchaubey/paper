"""
Live Option Chain Provider (Phase 4).

Fetches real-time option chain from the active broker and normalizes it
to OptionsChainRow format used by backend/fo/.

Supports: Dhan (POST /v2/optionchain), Zerodha (instruments + quotes), Shoonya.
Falls back to empty chain if no live broker connected.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Optional

from backend.brokers.factory import get_active_brokers
from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

CHAIN_CACHE_TTL = 10  # 10 seconds for live chain data
EXPIRY_CACHE_TTL = 3600  # 1 hour for expiry list


class OptionChainProvider:
    """Fetches and normalizes live option chain data."""

    async def get_chain(
        self,
        symbol: str,
        expiry: Optional[date] = None,
    ) -> list[dict]:
        """Fetch live option chain for symbol, normalized to standard format."""
        cache = get_cache()
        expiry_str = expiry.isoformat() if expiry else "nearest"
        cache_key = f"live_chain:{symbol}:{expiry_str}"

        cached = await cache.get(cache_key)
        if cached:
            return cached

        brokers = get_active_brokers()
        live = brokers.get("live")
        if live is None:
            return []

        broker_name = live.get_capabilities().name
        chain = []

        try:
            if broker_name == "dhan":
                chain = await self._fetch_dhan(live, symbol, expiry)
            elif broker_name == "zerodha":
                chain = await self._fetch_zerodha(live, symbol, expiry)
            elif broker_name == "shoonya":
                chain = await self._fetch_shoonya(live, symbol, expiry)
        except Exception as exc:
            logger.warning("Option chain fetch failed [%s]: %s", broker_name, exc)

        if chain:
            await cache.set(cache_key, chain, ttl=CHAIN_CACHE_TTL)
        return chain

    async def get_expiry_list(self, symbol: str) -> list[str]:
        """Get available expiry dates for an underlying."""
        cache = get_cache()
        cache_key = f"expiry_list:{symbol}"
        cached = await cache.get(cache_key)
        if cached:
            return cached

        brokers = get_active_brokers()
        live = brokers.get("live")
        if live is None:
            # Return default weekly expiries from expiry_manager
            try:
                from backend.fo.expiry_manager import get_next_weekly_expiry, get_monthly_expiry
                weekly = get_next_weekly_expiry()
                monthly = get_monthly_expiry()
                expiries = [weekly.isoformat()]
                if monthly and monthly != weekly:
                    expiries.append(monthly.isoformat())
                return expiries
            except Exception:
                return []

        try:
            broker_name = live.get_capabilities().name
            if broker_name == "dhan":
                client = live._get_client()
                resp = await asyncio.to_thread(
                    client.option_chain_expirylist, symbol=symbol
                )
                expiries = resp.get("data", []) if isinstance(resp, dict) else []
                result = [str(e) for e in expiries]
            else:
                result = []

            if result:
                await cache.set(cache_key, result, ttl=EXPIRY_CACHE_TTL)
            return result
        except Exception as exc:
            logger.warning("Expiry list fetch failed: %s", exc)
            return []

    async def _fetch_dhan(self, broker, symbol: str, expiry: Optional[date]) -> list[dict]:
        """Fetch option chain from Dhan API."""
        client = broker._get_client()
        kwargs = {"symbol": symbol}
        if expiry:
            kwargs["expiry_date"] = expiry.isoformat()

        resp = await asyncio.to_thread(client.option_chain, **kwargs)
        rows = resp.get("data", []) if isinstance(resp, dict) else []

        chain = []
        for row in rows:
            chain.append({
                "strike": float(row.get("strikePrice", 0)),
                "ce_ltp": float(row.get("ce_ltp", 0)),
                "pe_ltp": float(row.get("pe_ltp", 0)),
                "ce_oi": int(row.get("ce_oi", 0)),
                "pe_oi": int(row.get("pe_oi", 0)),
                "ce_volume": int(row.get("ce_volume", 0)),
                "pe_volume": int(row.get("pe_volume", 0)),
                "ce_iv": float(row.get("ce_iv", 0)),
                "pe_iv": float(row.get("pe_iv", 0)),
                "ce_delta": float(row.get("ce_delta", 0)),
                "pe_delta": float(row.get("pe_delta", 0)),
                "ce_bid": float(row.get("ce_bid", 0)),
                "ce_ask": float(row.get("ce_ask", 0)),
                "pe_bid": float(row.get("pe_bid", 0)),
                "pe_ask": float(row.get("pe_ask", 0)),
                "ce_change": float(row.get("ce_change", 0)),
                "pe_change": float(row.get("pe_change", 0)),
            })
        return chain

    async def _fetch_zerodha(self, broker, symbol: str, expiry: Optional[date]) -> list[dict]:
        """Build option chain from Zerodha instruments + quotes."""
        kite = broker._get_kite()

        # Get NFO instruments for the symbol
        instruments = await asyncio.to_thread(kite.instruments, "NFO")
        filtered = [
            i for i in instruments
            if i.get("name") == symbol.upper()
            and i.get("instrument_type") in ("CE", "PE")
        ]

        if expiry:
            filtered = [i for i in filtered if str(i.get("expiry", "")) == expiry.isoformat()]
        else:
            # Use nearest expiry
            expiries = sorted(set(str(i.get("expiry", "")) for i in filtered))
            if expiries:
                filtered = [i for i in filtered if str(i.get("expiry", "")) == expiries[0]]

        if not filtered:
            return []

        # Fetch quotes for all filtered instruments (max 500)
        instrument_keys = [f"NFO:{i['tradingsymbol']}" for i in filtered[:500]]
        quotes = await asyncio.to_thread(kite.quote, instrument_keys)

        # Group by strike
        strikes: dict[float, dict] = {}
        for inst in filtered:
            strike = float(inst.get("strike", 0))
            if strike not in strikes:
                strikes[strike] = {"strike": strike}

            key = f"NFO:{inst['tradingsymbol']}"
            q = quotes.get(key, {})
            prefix = "ce" if inst["instrument_type"] == "CE" else "pe"

            strikes[strike][f"{prefix}_ltp"] = float(q.get("last_price", 0))
            strikes[strike][f"{prefix}_oi"] = int(q.get("oi", 0))
            strikes[strike][f"{prefix}_volume"] = int(q.get("volume", 0))
            depth = q.get("depth", {})
            buy = depth.get("buy", [{}])
            sell = depth.get("sell", [{}])
            strikes[strike][f"{prefix}_bid"] = float(buy[0].get("price", 0)) if buy else 0
            strikes[strike][f"{prefix}_ask"] = float(sell[0].get("price", 0)) if sell else 0

        return sorted(strikes.values(), key=lambda x: x["strike"])

    async def _fetch_shoonya(self, broker, symbol: str, expiry: Optional[date]) -> list[dict]:
        """Fetch option chain from Shoonya API."""
        api = broker._get_api()
        try:
            # Shoonya's option chain API
            resp = await asyncio.to_thread(
                api.get_option_chain,
                exchange="NFO", tradingsymbol=symbol,
                strikeprice="", count=30,
            )
            if not resp or not isinstance(resp, list):
                return []

            chain = []
            for row in resp:
                chain.append({
                    "strike": float(row.get("strprc", 0)),
                    "ce_ltp": float(row.get("celtp", 0)),
                    "pe_ltp": float(row.get("peltp", 0)),
                    "ce_oi": int(row.get("ceoi", 0)),
                    "pe_oi": int(row.get("peoi", 0)),
                    "ce_volume": int(row.get("cevol", 0)),
                    "pe_volume": int(row.get("pevol", 0)),
                })
            return chain
        except Exception as exc:
            logger.debug("Shoonya option chain failed: %s", exc)
            return []
