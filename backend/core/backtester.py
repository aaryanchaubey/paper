"""
Backtesting Engine — replay historical candles through strategies.

Usage:
    bt = Backtester(strategy_name="ORB", symbols=["RELIANCE"], ...)
    result = await bt.run()

The engine:
1. Fetches historical OHLCV via MarketDataFetcher
2. Builds simulated market_data dicts per candle
3. Calls strategy.scan() on each candle window
4. Validates signals through RiskManager
5. Simulates fills with configurable slippage
6. Computes full performance metrics
7. Returns BacktestResult matching frontend type
"""
from __future__ import annotations

import logging
import math
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from backend.core.risk_manager import RiskManager
from backend.strategies.base import BaseStrategy
from backend.strategies.registry import get_strategy_class

logger = logging.getLogger(__name__)


@dataclass
class BacktestTrade:
    symbol: str
    side: str
    entry_price: float
    exit_price: float
    quantity: int
    pnl: float
    pnl_pct: float
    entry_time: str
    exit_time: str
    exit_reason: str


@dataclass
class BacktestResult:
    strategy: str
    symbols: list[str]
    period: str
    initial_capital: float
    final_capital: float
    total_trades: int
    win_count: int
    loss_count: int
    win_rate: float
    total_pnl: float
    avg_pnl: float
    profit_factor: float | None
    sharpe_ratio: float
    max_drawdown: float
    max_drawdown_pct: float
    trades: list[dict]
    equity_curve: list[dict]
    monthly_returns: list[dict]


class Backtester:
    """Replays historical data through a strategy to compute performance."""

    def __init__(
        self,
        strategy_name: str,
        symbols: list[str],
        start_date: str,
        end_date: str,
        initial_capital: float = 100_000,
        slippage_pct: float = 0.02,
        params: dict | None = None,
    ) -> None:
        self.strategy_name = strategy_name.lower()
        self.symbols = symbols
        self.start_date = start_date
        self.end_date = end_date
        self.initial_capital = initial_capital
        self.slippage_pct = slippage_pct / 100
        self.params = params

        cls = get_strategy_class(strategy_name)
        self.strategy: BaseStrategy = cls(params)
        self.risk_manager = RiskManager(
            capital=initial_capital,
            initial_capital=initial_capital,
        )

    async def run(self) -> BacktestResult:
        """Execute the backtest and return results."""
        from backend.data.fetcher import MarketDataFetcher

        fetcher = MarketDataFetcher()
        all_candles: dict[str, list[dict]] = {}

        # Fetch historical data for all symbols
        for symbol in self.symbols:
            try:
                candles = await fetcher.get_ohlcv(symbol, "15m", 5000)
                if candles:
                    all_candles[symbol] = candles
            except Exception as exc:
                logger.warning("Backtest: failed to fetch %s: %s", symbol, exc)

        if not all_candles:
            return self._empty_result()

        # Filter candles to date range
        start_dt = datetime.fromisoformat(self.start_date)
        end_dt = datetime.fromisoformat(self.end_date)

        for sym in all_candles:
            all_candles[sym] = [
                c for c in all_candles[sym]
                if start_dt <= datetime.fromisoformat(c["datetime"].replace("Z", "+00:00").split("+")[0]) <= end_dt
            ]

        # Simulate trading
        capital = self.initial_capital
        trades: list[BacktestTrade] = []
        open_positions: list[dict] = []
        equity_points: list[dict] = []
        daily_pnl: dict[str, float] = defaultdict(float)

        # Get the union of all timestamps
        all_times: set[str] = set()
        for candles in all_candles.values():
            for c in candles:
                all_times.add(c["datetime"])
        sorted_times = sorted(all_times)

        candle_idx: dict[str, dict[str, dict]] = {}
        for sym, candles in all_candles.items():
            candle_idx[sym] = {c["datetime"]: c for c in candles}

        for i, ts in enumerate(sorted_times):
            # Build market data snapshot
            market_data: dict[str, dict] = {}
            for sym in self.symbols:
                c = candle_idx.get(sym, {}).get(ts)
                if c is None:
                    continue

                # Look back for opening range (first candle of day)
                day_str = ts[:10]
                day_candles = [
                    cc for cc in all_candles.get(sym, [])
                    if cc["datetime"][:10] == day_str
                ]
                or_high = day_candles[0]["high"] if day_candles else c["high"]
                or_low = day_candles[0]["low"] if day_candles else c["low"]

                # Approximate avg volume from last 20 candles
                sym_candles = all_candles.get(sym, [])
                idx_in_list = next(
                    (j for j, cc in enumerate(sym_candles) if cc["datetime"] == ts), -1
                )
                vol_slice = sym_candles[max(0, idx_in_list - 20):idx_in_list]
                avg_vol = (
                    sum(cc["volume"] for cc in vol_slice) / len(vol_slice)
                    if vol_slice else c["volume"]
                )

                market_data[sym] = {
                    "ltp": c["close"],
                    "price": c["close"],
                    "open": c["open"],
                    "high": c["high"],
                    "low": c["low"],
                    "close": c["close"],
                    "prev_close": c["open"],
                    "volume": c["volume"],
                    "avg_volume": avg_vol,
                    "vwap": (c["high"] + c["low"] + c["close"]) / 3,
                    "opening_range_high": or_high,
                    "opening_range_low": or_low,
                    "rsi": 50,
                }

            if not market_data:
                continue

            # Check exits on open positions
            for pos in list(open_positions):
                ltp = market_data.get(pos["symbol"], {}).get("ltp", 0)
                if ltp <= 0:
                    continue
                should_exit, reason = await self.strategy.should_exit(pos, ltp)
                if should_exit:
                    exit_price = ltp * (1 - self.slippage_pct) if pos["side"] == "BUY" else ltp * (1 + self.slippage_pct)
                    pnl = (exit_price - pos["entry_price"]) * pos["quantity"] if pos["side"] == "BUY" else (pos["entry_price"] - exit_price) * pos["quantity"]
                    capital += exit_price * pos["quantity"]
                    trades.append(BacktestTrade(
                        symbol=pos["symbol"], side=pos["side"],
                        entry_price=pos["entry_price"], exit_price=round(exit_price, 2),
                        quantity=pos["quantity"], pnl=round(pnl, 2),
                        pnl_pct=round((pnl / (pos["entry_price"] * pos["quantity"])) * 100, 2),
                        entry_time=pos["entry_time"], exit_time=ts,
                        exit_reason=reason,
                    ))
                    daily_pnl[ts[:10]] += pnl
                    open_positions.remove(pos)

            # Generate signals
            try:
                signals = await self.strategy.scan(list(market_data.keys()), market_data)
            except Exception:
                continue

            for signal in signals:
                result = self.risk_manager.validate_signal(signal)
                if not result.approved:
                    continue

                qty = result.quantity
                fill_price = signal.price * (1 + self.slippage_pct) if signal.action == "BUY" else signal.price * (1 - self.slippage_pct)
                trade_value = fill_price * qty

                if trade_value > capital:
                    continue

                capital -= trade_value
                open_positions.append({
                    "symbol": signal.symbol,
                    "side": signal.action,
                    "entry_price": round(fill_price, 2),
                    "quantity": qty,
                    "stop_loss": signal.stop_loss,
                    "target": signal.target,
                    "entry_time": ts,
                })
                self.risk_manager.update_positions(len(open_positions))

            # Track equity
            unrealized = sum(
                (market_data.get(p["symbol"], {}).get("ltp", p["entry_price"]) - p["entry_price"]) * p["quantity"]
                for p in open_positions
            )
            equity_points.append({
                "date": ts[:10],
                "equity": round(capital + unrealized + sum(p["entry_price"] * p["quantity"] for p in open_positions), 2),
            })

        # Compute metrics
        trade_dicts = [
            {"date": t.exit_time[:10], "symbol": t.symbol, "pnl": t.pnl, "pnl_pct": t.pnl_pct}
            for t in trades
        ]
        pnls = [t.pnl for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        total_pnl = sum(pnls)
        gp = sum(wins)
        gl = abs(sum(losses))
        final_cap = self.initial_capital + total_pnl

        # Max drawdown
        max_dd = 0.0
        peak = 0.0
        running = 0.0
        for p in pnls:
            running += p
            if running > peak:
                peak = running
            dd = peak - running
            if dd > max_dd:
                max_dd = dd
        max_dd_pct = (max_dd / self.initial_capital) * 100 if self.initial_capital > 0 else 0

        # Sharpe
        daily_rets = list(daily_pnl.values())
        sharpe = 0.0
        if len(daily_rets) >= 2:
            mean = sum(daily_rets) / len(daily_rets)
            var = sum((r - mean) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
            std = math.sqrt(var) if var > 0 else 0
            sharpe = (mean / std) * math.sqrt(252) if std > 0 else 0

        # Monthly returns
        monthly: dict[str, float] = defaultdict(float)
        for d, pnl_val in daily_pnl.items():
            monthly[d[:7]] += pnl_val
        monthly_list = [{"month": k, "pnl": round(v, 2)} for k, v in sorted(monthly.items())]

        # Deduplicate equity curve by date
        eq_by_date: dict[str, float] = {}
        for ep in equity_points:
            eq_by_date[ep["date"]] = ep["equity"]
        eq_list = [{"date": k, "equity": v} for k, v in sorted(eq_by_date.items())]

        return BacktestResult(
            strategy=self.strategy_name,
            symbols=self.symbols,
            period=f"{self.start_date} to {self.end_date}",
            initial_capital=self.initial_capital,
            final_capital=round(final_cap, 2),
            total_trades=len(trades),
            win_count=len(wins),
            loss_count=len(losses),
            win_rate=round((len(wins) / len(trades) * 100), 2) if trades else 0,
            total_pnl=round(total_pnl, 2),
            avg_pnl=round(total_pnl / len(trades), 2) if trades else 0,
            profit_factor=round(gp / gl, 2) if gl > 0 else None,
            sharpe_ratio=round(sharpe, 2),
            max_drawdown=round(max_dd, 2),
            max_drawdown_pct=round(max_dd_pct, 2),
            trades=trade_dicts,
            equity_curve=eq_list,
            monthly_returns=monthly_list,
        )

    def _empty_result(self) -> BacktestResult:
        return BacktestResult(
            strategy=self.strategy_name, symbols=self.symbols,
            period=f"{self.start_date} to {self.end_date}",
            initial_capital=self.initial_capital, final_capital=self.initial_capital,
            total_trades=0, win_count=0, loss_count=0, win_rate=0,
            total_pnl=0, avg_pnl=0, profit_factor=None, sharpe_ratio=0,
            max_drawdown=0, max_drawdown_pct=0, trades=[], equity_curve=[],
            monthly_returns=[],
        )
