"""
Value at Risk (VaR) Calculator — portfolio risk measurement.

Parametric VaR using 252-day historical daily returns.
Computes 1-day and N-day VaR at 95% and 99% confidence levels.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

_CACHE_KEY = "risk:portfolio_var"
_CACHE_TTL = 1800  # 30 min

# Z-scores for parametric VaR
_Z_SCORES = {
    0.95: 1.645,
    0.99: 2.326,
}


class VaRCalculator:
    """
    Computes portfolio-level Value at Risk (VaR) using the
    parametric (variance-covariance) approach.

    VaR answers: "What is the maximum expected loss over N days
    at X% confidence?"
    """

    def __init__(self) -> None:
        self._cache = get_cache()

    async def compute_var(
        self,
        positions: list[dict],
        total_capital: float,
        confidence: float = 0.95,
        horizon_days: int = 1,
    ) -> dict:
        """
        Compute portfolio VaR.

        Args:
            positions: [{symbol, quantity, ltp}]
            total_capital: total portfolio value
            confidence: 0.95 or 0.99
            horizon_days: risk horizon (1 for daily VaR)

        Returns:
            {var_amount, var_pct, confidence, horizon_days, positions_count}
        """
        if not positions or total_capital <= 0:
            return self._empty_result(confidence, horizon_days)

        result = await asyncio.to_thread(
            self._compute_sync, positions, total_capital, confidence, horizon_days
        )

        await self._cache.set(_CACHE_KEY, result, ttl=_CACHE_TTL)
        return result

    def _compute_sync(
        self,
        positions: list[dict],
        total_capital: float,
        confidence: float,
        horizon_days: int,
    ) -> dict:
        """Blocking VaR computation — run in thread."""
        try:
            import numpy as np
            import yfinance as yf
            import pandas as pd

            # Fetch 252-day returns for all symbols
            symbols = [p["symbol"] for p in positions]
            tickers_str = " ".join(f"{s}.NS" for s in symbols)

            data = yf.download(
                tickers_str,
                period="252d",
                interval="1d",
                progress=False,
                auto_adjust=True,
            )

            if data.empty:
                return self._empty_result(confidence, horizon_days)

            # Extract close and compute returns
            if isinstance(data.columns, pd.MultiIndex):
                closes = data["Close"]
            else:
                closes = data[["Close"]]
                closes.columns = symbols[:1]

            returns = closes.pct_change().dropna()

            if returns.empty or len(returns) < 30:
                return self._empty_result(confidence, horizon_days)

            # Portfolio weights
            total_value = sum(
                p.get("quantity", 0) * p.get("ltp", 0) for p in positions
            )
            if total_value == 0:
                return self._empty_result(confidence, horizon_days)

            weights = []
            for p in positions:
                sym = p["symbol"]
                col = f"{sym}.NS" if f"{sym}.NS" in returns.columns else sym
                if col not in returns.columns:
                    continue
                w = (p.get("quantity", 0) * p.get("ltp", 0)) / total_value
                weights.append((col, w))

            if not weights:
                return self._empty_result(confidence, horizon_days)

            # Weighted portfolio return series
            portfolio_returns = sum(
                returns[col] * w for col, w in weights
            )

            mean_r = float(portfolio_returns.mean())
            std_r = float(portfolio_returns.std())
            z = _Z_SCORES.get(confidence, 1.645)

            # Parametric VaR: VaR = -(mean - z * std) * portfolio_value
            var_1d = abs(mean_r - z * std_r) * total_value
            var_nd = var_1d * np.sqrt(horizon_days)

            return {
                "var_amount": round(float(var_nd), 2),
                "var_pct": round(float(var_nd / total_capital * 100), 4),
                "confidence": confidence,
                "horizon_days": horizon_days,
                "positions_count": len(positions),
                "portfolio_std_daily": round(std_r * 100, 4),
            }

        except Exception as e:
            logger.error("VaR computation failed: %s", e)
            return self._empty_result(confidence, horizon_days)

    @staticmethod
    def _empty_result(confidence: float, horizon_days: int) -> dict:
        return {
            "var_amount": 0.0,
            "var_pct": 0.0,
            "confidence": confidence,
            "horizon_days": horizon_days,
            "positions_count": 0,
            "portfolio_std_daily": 0.0,
        }
