"""
Backtest Models — dataclasses for backtesting framework.

All backtesting-specific data structures live here. Pure data — no business logic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


# ---------------------------------------------------------------------------
# Cost model constants (India — Zerodha-style flat brokerage)
# ---------------------------------------------------------------------------
COST_MODEL: dict[str, float] = {
    "brokerage_per_order": 20.0,        # ₹20 flat per executed order
    "stt_delivery_buy": 0.0,            # No STT on buy side for delivery
    "stt_delivery_sell": 0.001,         # 0.1% on sell side for delivery
    "stt_intraday_sell": 0.00025,       # 0.025% on sell side for intraday
    "stt_fo_sell": 0.000625,            # 0.0625% on sell side for F&O
    "exchange_txn_charge": 0.0000335,   # 0.00335% both sides
    "sebi_fee": 0.0000001,             # 0.00001% both sides
    "gst_rate": 0.18,                  # 18% GST on brokerage + exchange fees
    "stamp_duty_buy": 0.00003,         # 0.003% on buy side (delivery)
    "stamp_duty_intraday": 0.00003,    # 0.003% on buy side (intraday)
    "slippage_pct": 0.0005,            # 0.05% average slippage
}


# ---------------------------------------------------------------------------
# Backtest data requirements
# ---------------------------------------------------------------------------
DATA_REQUIREMENTS: dict[str, object] = {
    "intraday": "1m or 5m OHLCV, at least 2 years",
    "swing": "daily OHLCV, at least 5 years",
    "fo": "daily OHLCV + options chain snapshots, at least 3 years",
    "longterm": "daily OHLCV + quarterly fundamentals, at least 10 years",
    "minimum_trades_for_validity": 100,
}


# ---------------------------------------------------------------------------
# Trade Result
# ---------------------------------------------------------------------------
@dataclass
class TradeResult:
    """Result of a single simulated trade."""
    symbol: str = ""
    side: str = "BUY"                  # BUY or SELL
    entry_price: float = 0.0
    exit_price: float = 0.0
    quantity: int = 0
    entry_date: Optional[date] = None
    exit_date: Optional[date] = None
    gross_pnl: float = 0.0            # before costs
    total_cost: float = 0.0            # brokerage + STT + slippage
    net_pnl: float = 0.0              # after costs
    return_pct: float = 0.0           # net return %
    holding_days: int = 0
    exit_reason: str = ""
    strategy: str = ""

    @property
    def is_winner(self) -> bool:
        return self.net_pnl > 0

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "entry_price": round(self.entry_price, 2),
            "exit_price": round(self.exit_price, 2),
            "quantity": self.quantity,
            "entry_date": self.entry_date.isoformat() if self.entry_date else None,
            "exit_date": self.exit_date.isoformat() if self.exit_date else None,
            "gross_pnl": round(self.gross_pnl, 2),
            "total_cost": round(self.total_cost, 2),
            "net_pnl": round(self.net_pnl, 2),
            "return_pct": round(self.return_pct, 4),
            "holding_days": self.holding_days,
            "exit_reason": self.exit_reason,
        }


# ---------------------------------------------------------------------------
# Walk-Forward Window
# ---------------------------------------------------------------------------
@dataclass
class WalkForwardWindow:
    """A single walk-forward train/test window."""
    window_id: int
    train_start: date
    train_end: date
    test_start: date
    test_end: date
    train_sharpe: float = 0.0
    test_sharpe: float = 0.0
    train_trades: int = 0
    test_trades: int = 0


# ---------------------------------------------------------------------------
# Monte Carlo Result
# ---------------------------------------------------------------------------
@dataclass
class MonteCarloResult:
    """Result from Monte Carlo bootstrap simulation."""
    num_simulations: int = 10000
    num_trades_per_sim: int = 252
    median_return: float = 0.0         # 50th percentile final equity
    var_95: float = 0.0                # 5th percentile (95% VaR)
    var_99: float = 0.0                # 1st percentile (99% VaR)
    probability_loss: float = 0.0      # P(final < starting)
    best_case: float = 0.0             # 95th percentile
    worst_case: float = 0.0            # 1st percentile
    starting_capital: float = 10000.0

    def to_dict(self) -> dict:
        return {
            "num_simulations": self.num_simulations,
            "median_return": round(self.median_return, 2),
            "var_95": round(self.var_95, 2),
            "var_99": round(self.var_99, 2),
            "probability_loss": round(self.probability_loss, 4),
            "best_case": round(self.best_case, 2),
            "worst_case": round(self.worst_case, 2),
        }


# ---------------------------------------------------------------------------
# Backtest Report (full scorecard)
# ---------------------------------------------------------------------------
@dataclass
class BacktestReport:
    """Complete backtest validation scorecard."""
    strategy_name: str = ""
    period_start: Optional[date] = None
    period_end: Optional[date] = None

    # Trade counts
    total_trades: int = 0
    win_count: int = 0
    loss_count: int = 0
    win_rate: float = 0.0              # % profitable trades

    # Return metrics
    total_return_pct: float = 0.0
    cagr_pct: float = 0.0
    benchmark_return_pct: float = 0.0  # Nifty 50 same period
    alpha: float = 0.0                 # CAGR - benchmark
    beta: float = 0.0                  # correlation with benchmark

    # Risk-adjusted metrics
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0          # CAGR / Max Drawdown
    max_drawdown_pct: float = 0.0
    avg_drawdown_pct: float = 0.0
    max_drawdown_duration_days: int = 0

    # Trade-level metrics
    profit_factor: float = 0.0         # gross wins / gross losses
    expectancy: float = 0.0            # avg net P&L per trade (₹)
    avg_winner_pct: float = 0.0
    avg_loser_pct: float = 0.0
    win_loss_ratio: float = 0.0        # avg_winner / abs(avg_loser)
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0

    # Robustness
    monte_carlo: Optional[MonteCarloResult] = None
    parameter_sensitivity: str = "unknown"  # "low"|"medium"|"high"
    walk_forward_efficiency: float = 0.0
    walk_forward_windows: list[WalkForwardWindow] = field(default_factory=list)

    # Costs
    total_costs: float = 0.0
    total_slippage: float = 0.0

    # Verdict
    approved_for_live: bool = False
    rejection_reasons: list[str] = field(default_factory=list)

    # Raw trades
    trades: list[TradeResult] = field(default_factory=list)
    equity_curve: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "strategy_name": self.strategy_name,
            "period": f"{self.period_start} to {self.period_end}" if self.period_start else "",
            "total_trades": self.total_trades,
            "win_rate": round(self.win_rate, 2),
            "total_return_pct": round(self.total_return_pct, 4),
            "cagr_pct": round(self.cagr_pct, 4),
            "alpha": round(self.alpha, 4),
            "sharpe_ratio": round(self.sharpe_ratio, 4),
            "sortino_ratio": round(self.sortino_ratio, 4),
            "calmar_ratio": round(self.calmar_ratio, 4),
            "max_drawdown_pct": round(self.max_drawdown_pct, 4),
            "profit_factor": round(self.profit_factor, 4),
            "expectancy": round(self.expectancy, 2),
            "win_loss_ratio": round(self.win_loss_ratio, 4),
            "max_consecutive_losses": self.max_consecutive_losses,
            "walk_forward_efficiency": round(self.walk_forward_efficiency, 4),
            "parameter_sensitivity": self.parameter_sensitivity,
            "monte_carlo": self.monte_carlo.to_dict() if self.monte_carlo else None,
            "approved_for_live": self.approved_for_live,
            "rejection_reasons": self.rejection_reasons,
            "total_costs": round(self.total_costs, 2),
        }
