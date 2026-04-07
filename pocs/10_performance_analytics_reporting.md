# POC 10 — Performance Analytics, Attribution & Reporting
## Multi-Level Attribution + Benchmark Comparison + Automated Narrative Reports

**Implementation Order: TENTH — Output layer; depends on all other modules.**
**Scope: backend/reporting/ (new module) + backend/core/pnl_tracker.py (extend)**

---

## 1. PURPOSE

A trading system that cannot explain its own performance to itself cannot improve.
This module aggregates results across all strategies, time horizons, and capital
buckets; computes institutional-grade risk-adjusted metrics; attributes returns to
their sources; and generates human-readable reports automatically — daily, weekly,
monthly, and on demand.

---

## 2. PERFORMANCE HIERARCHY

```
TOTAL PORTFOLIO
│
├── Bucket Level
│   ├── Intraday bucket: daily/weekly/monthly metrics
│   ├── Swing bucket:    weekly/monthly metrics
│   ├── F&O bucket:      per-expiry/monthly metrics
│   └── LT bucket:       monthly/annual metrics
│
├── Strategy Level
│   ├── ORB: win rate, expectancy, Sharpe, drawdown
│   ├── VWAP: same
│   ├── Momentum: same
│   ├── Swing (per setup type): Stage2 breakout, pullback, etc.
│   ├── F&O (per options strategy): straddle, condor, etc.
│   └── Quant: factor portfolio, pairs trading, ML signal
│
└── Symbol Level
    ├── Which stocks contributed most / least
    ├── Sector attribution (was the gain sector-wide or stock-specific?)
    └── Timing attribution (was the gain from entry timing or hold quality?)
```

---

## 3. CORE METRICS (Already Partially Built in Agent 3)

### 3.1 Risk-Adjusted Return Metrics

```python
METRICS = {
    # Already implemented (POC 04 / Agent 3):
    "sharpe_ratio":       "annualized; daily returns from capital history",
    "sortino_ratio":      "downside deviation only",
    "max_drawdown_pct":   "peak to trough",
    "profit_factor":      "gross profit / gross loss",
    "expectancy":         "avg P&L per trade",
    "win_rate":           "% profitable trades",
    "avg_holding_minutes":"per trade (intraday)",
    "benchmark_comparison":"vs Nifty 50 (^NSEI)",

    # NEW — to be added:
    "calmar_ratio":       "CAGR / max_drawdown",
    "ulcer_index":        "depth and duration of drawdowns combined",
    "omega_ratio":        "probability-weighted gains vs losses above threshold",
    "serenity_ratio":     "like Sharpe but uses Ulcer Index as denominator",
    "var_95":             "Value at Risk at 95% confidence (1-day)",
    "cvar_95":            "Conditional VaR (expected loss beyond 95th percentile)",
    "recovery_factor":    "total_return / max_drawdown",
    "avg_mae":            "Average Maximum Adverse Excursion per trade",
    "avg_mfe":            "Average Maximum Favorable Excursion per trade",
    "skewness":           "return distribution skewness (positive preferred)",
    "kurtosis":           "fat tails detection",
    "tail_ratio":         "95th percentile gain / 5th percentile loss",
}
```

### 3.2 Attribution Analysis

```python
def compute_return_attribution(
    portfolio_return:    float,
    benchmark_return:    float,
    positions:           list[Position],
    sector_returns:      dict[str, float],
) -> AttributionReport:
    """
    Decomposes portfolio return into:
    - Alpha:     Return not explained by benchmark (stock picking skill)
    - Beta:      Return explained by market movement
    - Selection: Contribution from individual stock selection
    - Allocation: Contribution from sector over/underweight
    - Interaction: Combined selection + allocation effect

    Uses Brinson-Hood-Beebower attribution model.
    """
    alpha  = portfolio_return - beta * benchmark_return
    # For each sector:
    allocation_effect  = (sector_weight - benchmark_weight) × benchmark_sector_return
    selection_effect   = benchmark_weight × (stock_return - sector_return)
    interaction_effect = (sector_weight - benchmark_weight) × (stock_return - sector_return)

    return AttributionReport(
        alpha=alpha, beta=beta,
        allocation=allocation_effect.sum(),
        selection=selection_effect.sum(),
        interaction=interaction_effect.sum(),
    )
```

---

## 4. REPORT TYPES

### 4.1 Daily Report (Auto-generated at 15:45 IST)

```
DAILY TRADING REPORT — {date}
═══════════════════════════════════════════════

PORTFOLIO SNAPSHOT
  Capital Today:    ₹{capital:,.0f}
  Daily P&L:        ₹{pnl:+,.0f}  ({pnl_pct:+.2f}%)
  Benchmark (Nifty):{bench:+.2f}%
  Alpha Today:      {alpha:+.2f}%
  Circuit Breaker:  {state} (used {used:.2f}% of 0.25% limit)

TODAY'S TRADES
  Intraday:  {intra_trades} trades | Win: {intra_wins} | P&L: ₹{intra_pnl:+,.0f}
  Swing:     {swing_open} open | {swing_closed} closed today
  F&O:       {fo_positions} positions | Net Greeks: Δ{delta:.1f} Θ{theta:.0f}

STRATEGY BREAKDOWN
  {best_strategy}: {best_pnl:+.2f}%  ← top performer
  {worst_strategy}: {worst_pnl:+.2f}%  ← worst performer

INTELLIGENCE HIGHLIGHTS
  {llm_summary_3_bullets}

TOMORROW'S WATCHLIST
  {watchlist_symbols_with_scores}

RISK STATUS
  Max Drawdown (rolling 30d): {max_dd:.2f}%
  Consecutive Losses:         {loss_streak}
  VIX:                       {vix:.1f}
  Market Regime:             {regime}
═══════════════════════════════════════════════
```

### 4.2 Weekly Report (Auto-generated Monday 06:00 IST)

```python
WEEKLY_REPORT_SECTIONS = [
    "weekly_pnl_vs_benchmark",      # Return chart: portfolio vs Nifty
    "strategy_attribution",         # Which strategies drove gains/losses
    "sector_exposure",              # Sector weights vs benchmark
    "win_rate_by_strategy",         # Batting average per strategy
    "best_worst_trades",            # Top 3 wins + top 3 losses (learn from both)
    "risk_metrics",                 # Sharpe, Sortino, Max DD (rolling)
    "capital_bucket_performance",   # Intraday / Swing / F&O / LT
    "swing_position_review",        # Open swing positions: thesis, age, P&L
    "options_expiry_summary",       # Last week's expiry outcomes
    "next_week_plan",               # Regime prediction + strategy adjustments
    "llm_narrative",                # 5-sentence human-readable summary
]
```

### 4.3 Monthly Report (Auto-generated 1st of month 06:00 IST)

```python
MONTHLY_REPORT_SECTIONS = [
    "monthly_return_vs_benchmark",  # Absolute + relative performance
    "year_to_date_performance",     # Cumulative from Jan 1
    "rolling_metrics_chart",        # 3-month rolling Sharpe, Sortino, DD
    "strategy_performance_table",   # Full scorecard per strategy
    "factor_attribution",           # Momentum/value/quality factor contribution
    "capital_allocation_review",    # Was allocation optimal? Suggestions.
    "goal_progress_update",         # ₹X of ₹10M goal; estimated completion
    "risk_review",                  # VaR, correlation, concentration analysis
    "swing_portfolio_review",       # Full fundamentals check on all swing holdings
    "lt_portfolio_review",          # LT holdings: thesis intact? Valuation?
    "improvements_implemented",     # What the agent changed in its approach
    "llm_monthly_narrative",        # Paragraph summary: what worked, what didn't
]
```

---

## 5. LLM NARRATIVE GENERATION

```python
DAILY_NARRATIVE_PROMPT = """DAILY_REPORT_SUMMARY:
DATE: {date}
P&L: {pnl_pct:+.2f}% | Nifty: {bench:+.2f}% | Alpha: {alpha:+.2f}%
TRADES: {trade_summary}
TOP_WIN: {best_trade}
TOP_LOSS: {worst_trade}
REGIME: {regime} | VIX: {vix}
→ 3 bullet points: what worked, what didn't, what to watch tomorrow.
Format: • [point 1]\n• [point 2]\n• [point 3]"""

# Input: ~300 tokens | Output: ~120 tokens | 1 call/day

MONTHLY_NARRATIVE_PROMPT = """MONTHLY_ANALYSIS:
RETURN: {monthly_pct:+.2f}% vs Nifty {bench_pct:+.2f}%
SHARPE: {sharpe} | MAX_DD: {max_dd}% | WIN_RATE: {win_rate}%
BEST_STRATEGY: {best} | WORST_STRATEGY: {worst}
CAPITAL: ₹{capital:,.0f} ({goal_pct:.2f}% of ₹1Cr goal)
→ 1 paragraph (5 sentences): performance, attribution, risk, improvement, outlook.
No markdown. Plain text only."""

# Input: ~400 tokens | Output: ~200 tokens | 1 call/month
```

---

## 6. BENCHMARKS

```python
BENCHMARKS = {
    "primary":   "^NSEI",      # Nifty 50 — main benchmark for all strategies
    "secondary": "^NSMIDCP",   # Nifty Midcap 150 — benchmark for swing/LT
    "sector":    {
        "Banking":  "^NSEBANK",
        "IT":       "^CNXIT",
        "Pharma":   "^CNXPHARMA",
        "Auto":     "^CNXAUTO",
        "FMCG":     "^CNXFMCG",
    },
    "inflation": 0.065,        # 6.5% India CPI — real return computation
    "risk_free": 0.068,        # 6.8% 10-yr G-Sec yield
}
```

---

## 7. EQUITY CURVE COMPONENTS

```python
EQUITY_CURVE_FIELDS = {
    # Per day, per bucket, per strategy:
    "date":                 date,
    "capital":              float,
    "daily_return_pct":     float,
    "cumulative_return_pct":float,
    "benchmark_return_pct": float,
    "alpha":                float,
    "drawdown_pct":         float,     # from rolling peak
    "vix":                  float,
    "regime":               str,

    # Derived for charts:
    "rolling_sharpe_30d":   float,
    "rolling_sortino_30d":  float,
    "rolling_win_rate_30d": float,
    "calmar_ratio_ytd":     float,
}
```

---

## 8. TRADE JOURNAL (Auto-Populated)

```python
TRADE_JOURNAL_SCHEMA = {
    # Every closed trade logged with:
    "trade_id":         str,
    "date":             date,
    "symbol":           str,
    "strategy":         str,
    "bucket":           str,     # intraday/swing/fo/lt
    "entry_price":      float,
    "exit_price":       float,
    "quantity":         int,
    "holding_period":   str,     # "2h 15m" or "12 days"
    "gross_pnl":        float,
    "net_pnl":          float,
    "pnl_pct":          float,
    "exit_reason":      str,     # "target"|"stop_loss"|"trail_sl"|"eod"|"time_exit"
    "initial_sl":       float,
    "final_sl":         float,   # last trailing SL value
    "initial_target":   float,
    "intel_score":      float,   # pre-market score at time of trade
    "regime":           str,
    "mfe_pct":          float,   # max favorable excursion
    "mae_pct":          float,   # max adverse excursion
    "r_multiple":       float,   # pnl / initial_risk_amount (e.g., 2.3R = 2.3× risk)
}
```

---

## 9. AUTOMATED IMPROVEMENT LOOP

```python
SELF_IMPROVEMENT_RULES = {
    # After each week, the system reviews its own performance:

    "if_win_rate < 40% for 10 consecutive trades":
        "increase min_signal_confidence threshold by 0.05",

    "if_best_strategy_sharpe > 2.0 for 30 days":
        "increase allocation to that strategy by 5% (capped at 50%)",

    "if_worst_strategy_sharpe < 0.3 for 30 days":
        "reduce allocation to that strategy by 10%; flag for review",

    "if_max_drawdown > 10% in any bucket":
        "trigger backtesting re-run; validate parameters still valid",

    "if_alpha < -2% vs benchmark for 30 days":
        "halt all active strategy additions; run full attribution analysis",

    # These rules execute automatically; changes logged for transparency
}
```

---

## 10. COMPONENT MAP

```
backend/reporting/
├── __init__.py
├── metrics_engine.py        # All metric computations (Sharpe, Calmar, VaR, etc.)
├── attribution.py           # Brinson-Hood-Beebower attribution model
├── equity_curve.py          # Equity curve builder + derived metrics
├── report_builder.py        # Daily/weekly/monthly report assembly
├── narrative_generator.py   # LLM narrative calls
├── trade_journal.py         # Auto-journal population on trade close
├── benchmark_fetcher.py     # Nifty/sector index return fetch
├── self_improver.py         # Automated rule-based parameter adjustments
└── models.py                # AttributionReport, EquityCurve, TradeJournal

backend/core/pnl_tracker.py  ← extend with new metrics (calmar, ulcer, omega)
backend/db/models.py         ← add: TradeJournal, AttributionRecord, EquityCurveSnapshot
backend/api/routes/          ← add: /reports/daily, /reports/weekly, /reports/monthly
```

---

## 11. TOKEN BUDGET (Reporting)

```
OPERATION                              TOKENS    FREQUENCY
──────────────────────────────────────────────────────────
All metric computations                0         Daily
Attribution analysis                   0         Weekly
Trade journal population               0         Per trade
Daily narrative (LLM)                  ~420      Daily
Weekly narrative (LLM)                 ~600      Weekly
Monthly narrative (LLM)               ~600      Monthly
Self-improvement rule evaluation       0         Weekly
──────────────────────────────────────────────────────────
TOTAL LLM/MONTH (reporting only)       ~14,220
TOTAL LLM/MONTH (all modules)         ~40,000   (well within budget)
──────────────────────────────────────────────────────────
```
