"""
Correlation Engine — prevents hidden concentration risk.

Computes a 60-day daily return correlation matrix and blocks new
positions in stocks highly correlated (>0.80) with existing holdings.
Matrix is computed weekly and cached.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

_CACHE_KEY = "risk:correlation_matrix"
_CACHE_TTL = 604800  # 7 days (recomputed weekly)
_DEFAULT_THRESHOLD = 0.80
_LOOKBACK_DAYS = 60


class CorrelationEngine:
    """
    Computes and caches pairwise return correlations between NSE stocks.
    Used to prevent hidden concentration — e.g., holding both HDFCBANK
    and ICICIBANK (typically >0.85 correlated) counts as double exposure.
    """

    def __init__(self, threshold: float = _DEFAULT_THRESHOLD) -> None:
        self._cache = get_cache()
        self._threshold = threshold

    async def check_correlation(
        self,
        symbol: str,
        open_symbols: list[str],
    ) -> tuple[bool, str]:
        """
        Check if adding `symbol` creates hidden concentration
        with any existing open position.

        Returns:
            (allowed, reason)
        """
        if not open_symbols:
            return True, "ok"

        matrix = await self._get_matrix()
        if not matrix:
            # No matrix available → allow (fail open, not fail closed)
            return True, "ok"

        for existing in open_symbols:
            pair_key = self._pair_key(symbol, existing)
            corr = matrix.get(pair_key, 0.0)
            if abs(corr) > self._threshold:
                return (
                    False,
                    f"{symbol} is {abs(corr):.0%} correlated with open {existing} "
                    f"(threshold {self._threshold:.0%})"
                )
        return True, "ok"

    async def compute_matrix(self, symbols: list[str]) -> dict[str, float]:
        """
        Compute pairwise correlation matrix for given symbols.
        Uses yfinance 60-day daily returns.
        """
        if len(symbols) < 2:
            return {}

        matrix = await asyncio.to_thread(self._compute_sync, symbols)
        await self._cache.set(_CACHE_KEY, matrix, ttl=_CACHE_TTL)
        logger.info(
            "Correlation matrix computed: %d symbols, %d pairs",
            len(symbols), len(matrix),
        )
        return matrix

    def _compute_sync(self, symbols: list[str]) -> dict[str, float]:
        """Blocking computation — run in thread."""
        try:
            import yfinance as yf
            import pandas as pd

            # Fetch daily close prices for all symbols
            tickers_str = " ".join(f"{s}.NS" for s in symbols)
            data = yf.download(
                tickers_str,
                period=f"{_LOOKBACK_DAYS}d",
                interval="1d",
                progress=False,
                auto_adjust=True,
            )

            if data.empty:
                return {}

            # Extract close prices
            if isinstance(data.columns, pd.MultiIndex):
                closes = data["Close"]
            else:
                closes = data[["Close"]]
                closes.columns = symbols[:1]

            # Compute daily returns
            returns = closes.pct_change().dropna()

            if returns.empty or len(returns) < 20:
                return {}

            # Compute correlation matrix
            corr = returns.corr()

            # Flatten to dict
            matrix: dict[str, float] = {}
            cols = corr.columns.tolist()
            for i, s1 in enumerate(cols):
                for j, s2 in enumerate(cols):
                    if i < j:
                        pair = self._pair_key(s1.replace(".NS", ""), s2.replace(".NS", ""))
                        matrix[pair] = round(float(corr.iloc[i, j]), 4)

            return matrix

        except Exception as e:
            logger.error("Correlation matrix computation failed: %s", e)
            return {}

    async def _get_matrix(self) -> dict[str, float]:
        """Get cached correlation matrix."""
        matrix = await self._cache.get(_CACHE_KEY)
        return matrix or {}

    @staticmethod
    def _pair_key(s1: str, s2: str) -> str:
        """Canonical pair key (alphabetically sorted)."""
        a, b = sorted([s1.upper(), s2.upper()])
        return f"{a}:{b}"
