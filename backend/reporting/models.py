"""
Report data models — structured output for all report types.

Each report model can serialize to dict (for JSON API) or be used
to generate PDF/CSV exports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TradeEntry:
    """Single trade in a report."""
    trade_id: str
    symbol: str
    strategy: str
    side: str
    quantity: int
    entry_price: float
    exit_price: float
    pnl: float
    net_pnl: float
    pnl_pct: float
    brokerage: float
    entry_time: str
    exit_time: str
    exit_reason: str
    holding_minutes: int = 0

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class DailyReport:
    """End-of-day trading report."""
    date: str
    mode: str
    # Summary
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0
    gross_pnl: float = 0
    total_charges: float = 0
    net_pnl: float = 0
    net_pnl_pct: float = 0
    capital_start: float = 0
    capital_end: float = 0
    # Risk
    max_drawdown_intraday: float = 0
    max_concurrent_positions: int = 0
    # Best / worst
    best_trade: Optional[TradeEntry] = None
    worst_trade: Optional[TradeEntry] = None
    # Breakdown
    by_strategy: dict = field(default_factory=dict)
    by_hour: dict = field(default_factory=dict)
    trades: list[TradeEntry] = field(default_factory=list)
    # Market context
    market_mood: str = ""
    nifty_change_pct: float = 0

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k not in ("trades", "best_trade", "worst_trade")}
        d["trades"] = [t.to_dict() for t in self.trades]
        d["best_trade"] = self.best_trade.to_dict() if self.best_trade else None
        d["worst_trade"] = self.worst_trade.to_dict() if self.worst_trade else None
        return d


@dataclass
class WeeklyReport:
    """Weekly trading performance summary."""
    week_start: str
    week_end: str
    mode: str
    trading_days: int = 0
    total_trades: int = 0
    wins: int = 0
    win_rate: float = 0
    net_pnl: float = 0
    net_pnl_pct: float = 0
    capital_start: float = 0
    capital_end: float = 0
    best_day: str = ""
    best_day_pnl: float = 0
    worst_day: str = ""
    worst_day_pnl: float = 0
    streak_info: str = ""
    by_strategy: dict = field(default_factory=dict)
    by_day: list[dict] = field(default_factory=list)
    daily_reports: list[DailyReport] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "daily_reports"}
        d["daily_reports"] = [dr.to_dict() for dr in self.daily_reports]
        return d


@dataclass
class MonthlyReport:
    """Monthly trading + financial summary."""
    month: str  # YYYY-MM
    mode: str
    trading_days: int = 0
    total_trades: int = 0
    wins: int = 0
    win_rate: float = 0
    gross_pnl: float = 0
    total_charges: float = 0
    net_pnl: float = 0
    net_pnl_pct: float = 0
    capital_start: float = 0
    capital_end: float = 0
    peak_capital: float = 0
    max_drawdown_pct: float = 0
    sharpe_ratio: float = 0
    profit_factor: float = 0
    # Charges breakdown
    charges_brokerage: float = 0
    charges_stt: float = 0
    charges_gst: float = 0
    charges_exchange: float = 0
    charges_stamp: float = 0
    charges_sebi: float = 0
    # Turnover (for tax)
    turnover: float = 0
    turnover_crore: float = 0
    # Strategy breakdown
    by_strategy: dict = field(default_factory=dict)
    # Week summaries
    weekly_pnl: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


@dataclass
class StrategyReport:
    """Deep-dive performance report for a single strategy."""
    strategy_name: str
    period: str
    mode: str
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0
    gross_pnl: float = 0
    net_pnl: float = 0
    avg_win: float = 0
    avg_loss: float = 0
    risk_reward: float = 0
    profit_factor: float = 0
    sharpe_ratio: float = 0
    max_drawdown_pct: float = 0
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0
    avg_holding_minutes: float = 0
    best_symbol: str = ""
    worst_symbol: str = ""
    best_hour: str = ""
    worst_hour: str = ""
    by_symbol: dict = field(default_factory=dict)
    by_hour: dict = field(default_factory=dict)
    equity_curve: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


@dataclass
class TaxReport:
    """Financial year tax computation report."""
    fy: str  # e.g. "2024-25"
    mode: str
    # Classification
    intraday_trades: int = 0
    intraday_pnl: float = 0
    intraday_turnover: float = 0
    delivery_trades: int = 0
    delivery_pnl: float = 0
    fo_trades: int = 0
    fo_pnl: float = 0
    fo_turnover: float = 0
    # Totals
    total_turnover: float = 0
    total_turnover_crore: float = 0
    total_pnl: float = 0
    total_charges: float = 0
    net_income: float = 0
    # Tax
    classification: str = ""
    profit_pct_of_turnover: float = 0
    tax_audit_required: bool = False
    tax_audit_reason: str = ""
    estimated_tax: float = 0
    advance_tax_schedule: list[dict] = field(default_factory=list)
    # Charges breakdown
    charges_detail: dict = field(default_factory=dict)
    # Monthly breakdown
    monthly_pnl: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


@dataclass
class PortfolioReport:
    """Portfolio health and allocation report."""
    date: str
    mode: str
    total_capital: float = 0
    allocated_capital: float = 0
    cash_reserve: float = 0
    open_positions: int = 0
    unrealized_pnl: float = 0
    realized_pnl_today: float = 0
    portfolio_heat_pct: float = 0
    regime: str = ""
    regime_confidence: float = 0
    drawdown_pct: float = 0
    # Allocation
    strategy_allocations: dict = field(default_factory=dict)
    # Sector exposure
    sector_exposure: dict = field(default_factory=dict)
    # Risk metrics
    var_95: float = 0  # Value at Risk 95%
    beta: float = 0
    # Top holdings
    top_holdings: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}
