"""
Broker-native market data provider.

Routes data requests to the active broker's API first, falls back to yfinance
if no broker is connected or the broker call fails.
"""
from __future__ import annotations

import logging
from typing import Optional

from backend.brokers.factory import get_active_brokers

logger = logging.getLogger(__name__)


class BrokerDataAdapter:
    """Abstract interface for broker-specific data methods."""

    async def get_ltp(self, symbol: str) -> Optional[float]:
        raise NotImplementedError

    async def get_ltp_batch(self, symbols: list[str]) -> dict[str, float]:
        raise NotImplementedError

    async def get_ohlc(self, symbol: str) -> Optional[dict]:
        raise NotImplementedError

    async def get_full_quote(self, symbol: str) -> Optional[dict]:
        """Full quote with market depth, OI, volume."""
        raise NotImplementedError

    async def get_historical_daily(
        self, security_id: str, from_date: str, to_date: str
    ) -> list[dict]:
        raise NotImplementedError

    async def get_historical_intraday(
        self, security_id: str, interval: int, from_date: str, to_date: str
    ) -> list[dict]:
        raise NotImplementedError

    async def get_instruments(self) -> list[dict]:
        """Return all tradeable instruments (for symbol lookup)."""
        raise NotImplementedError


class BrokerDataProvider:
    """
    Wraps broker-specific data adapters. Provides a uniform interface
    that MarketDataFetcher calls before falling back to yfinance.
    """

    def __init__(self) -> None:
        self._adapters: dict[str, BrokerDataAdapter] = {}

    def get_adapter(self) -> Optional[BrokerDataAdapter]:
        """Return the data adapter for the currently active live broker, or None."""
        try:
            brokers = get_active_brokers()
            live = brokers.get("live")
            if live is None:
                return None

            broker_name = live.get_capabilities().name
            if broker_name not in self._adapters:
                self._adapters[broker_name] = _create_adapter(broker_name, live)
            return self._adapters.get(broker_name)
        except Exception:
            return None


def _create_adapter(name: str, broker) -> BrokerDataAdapter:
    """Factory: create the right adapter based on broker name."""
    if name == "dhan":
        from backend.data.adapters.dhan_data import DhanDataAdapter
        return DhanDataAdapter(broker)
    elif name == "zerodha":
        from backend.data.adapters.zerodha_data import ZerodhaDataAdapter
        return ZerodhaDataAdapter(broker)
    elif name == "shoonya":
        from backend.data.adapters.shoonya_data import ShoonyaDataAdapter
        return ShoonyaDataAdapter(broker)
    return BrokerDataAdapter()  # no-op fallback
