# POC 08 — Backtesting & Strategy Validation Framework
## Walk-Forward Testing + Monte Carlo + Overfitting Detection → Live Gate

**Implementation Order: EIGHTH — Quality gate before any strategy goes live.**
**Scope: backend/backtest/ (new module)**

---

## 1. PURPOSE

No strategy goes live without passing the backtesting gate. This framework validates
every strategy (intraday, swing, F&O, quantitative) against historical data using
rigorous walk-forward methodology, detects overfitting, and produces a standardized
scorecard that the risk system (POC 02) and capital allocator (POC 03) use to
determine how much capital a strategy deserves.

---

## 2. WHY NAIVE BACKTESTING FAILS

```
PROBLEM 1: Look-ahead bias
  Using data not available at signal time (e.g., day's close to generate a signal
  that would have been taken intraday at open).
  → Solution: Strict point-in-time data simulation

PROBLEM 2: Survivorship bias
  Backtesting only on stocks that still exist today.
  → Solution: Use delisted + active stock universe from each historical date

PROBLEM 3: Overfitting / Curve fitting
  Strategy tuned to past data; fails on new data.
  → Solution: Walk-forward validation + Monte Carlo + parameter sensitivity

PROBLEM 4: Unrealistic fills
  Assuming limit orders always fill at exact price.
  → Solution: Slippage model + bid-ask spread simulation

PROBLEM 5: Ignoring transaction costs
  Brokerage, STT, stamp duty, exchange fees add up.
  → Solution: Full cost model per trade
```

---

## 3. DATA REQUIREMENTS

```python
BACKTEST_DATA_REQUIREMENTS = {
    "intraday":    "1m or 5m OHLCV, at least 2 years",
    "swing":       "daily OHLCV, at least 5 years",
    "fo":          "daily OHLCV + options chain snapshots, at least 3 years",
    "longterm":    "daily OHLCV + quarterly fundamentals, at least 10 years",

    "minimum_trades_for_validity": 100,   # < 100 trades = statistically unreliable

    "cost_model": {
        "brokerage_per_trade":  20.0,      # ₹20 flat (Zerodha model)
        "stt_delivery":         0.001,     # 0.1% on sell side
        "stt_intraday":         0.00025,   # 0.025% on sell side
        "exchange_fee":         0.0000335, # 0.00335% both sides
        "sebi_fee":             0.0000001,
        "gst_on_brokerage":     0.18,
        "slippage_pct":         0.0005,    # 0.05% average slippage on fills
    },
}
```

---

## 4. WALK-FORWARD METHODOLOGY

```
TOTAL DATA: 5 years (60 months)
│
├── IN-SAMPLE (optimize):    First 36 months   (60%)
├── VALIDATION:              Next 12 months    (20%)
└── OUT-OF-SAMPLE (test):    Final 12 months   (20%)

Walk-Forward Process:
┌─────────────────────────────────────────────────────────────┐
│  Window 1:  Optimize on M1–M36    │  Test on M37–M39        │
│  Window 2:  Optimize on M4–M39    │  Test on M40–M42        │
│  Window 3:  Optimize on M7–M42    │  Test on M43–M45        │
│  ...        (rolling 3-month forward step)                   │
│  Window N:  Last window           │  Test on M58–M60        │
└─────────────────────────────────────────────────────────────┘

Final strategy metrics computed ONLY from the out-of-sample test windows.
```

---

## 5. PERFORMANCE METRICS (Validation Scorecard)

```python
@dataclass
class BacktestReport:
    strategy_name:       str
    period_tested:       str       # "2020-01-01 to 2024-12-31"
    total_trades:        int
    win_rate:            float     # % profitable trades

    # Return metrics
    total_return_pct:    float
    cagr_pct:            float     # Compounded Annual Growth Rate
    benchmark_return:    float     # Nifty 50 same period
    alpha:               float     # cagr - benchmark_return
    beta:                float     # correlation with benchmark

    # Risk-adjusted metrics
    sharpe_ratio:        float     # > 1.0 required for approval
    sortino_ratio:       float     # > 1.5 required for approval
    calmar_ratio:        float     # CAGR / Max Drawdown > 0.5 required
    max_drawdown_pct:    float
    avg_drawdown_pct:    float
    max_drawdown_duration_days: int

    # Trade-level
    profit_factor:       float     # > 1.5 required
    expectancy:          float     # average P&L per trade in ₹
    avg_winner_pct:      float
    avg_loser_pct:       float
    win_loss_ratio:      float     # avg_winner / abs(avg_loser)
    max_consecutive_loss: int

    # Robustness
    monte_carlo_var_95:  float     # 95th percentile worst outcome
    parameter_sensitivity: str    # "low"|"medium"|"high" (overfitting risk)
    walk_forward_efficiency: float # OOS return / IS return (> 0.5 = good)

    # Verdict
    approved_for_live:   bool
    rejection_reasons:   list[str]
```

---

## 6. APPROVAL GATE (Minimum Thresholds)

```python
APPROVAL_THRESHOLDS = {
    "total_trades":           100,    # Minimum sample size
    "sharpe_ratio":           1.0,    # Risk-adjusted return
    "sortino_ratio":          1.5,    # Downside-risk-adjusted return
    "max_drawdown_pct":       0.20,   # Never lost more than 20% of capital
    "profit_factor":          1.5,    # Made 1.5× what it lost
    "calmar_ratio":           0.5,    # CAGR/drawdown ratio
    "walk_forward_efficiency":0.5,    # OOS performs at least 50% of IS
    "alpha_vs_nifty":         0.02,   # At least 2% alpha vs benchmark
    "max_consecutive_loss":   8,      # Not more than 8 losses in a row
    "parameter_sensitivity":  "low",  # Not overfitted

    # Automatic disqualification:
    "auto_fail": [
        "sharpe < 0.5",
        "max_drawdown > 35%",
        "walk_forward_efficiency < 0.3",
        "total_trades < 50",
        "profit_factor < 1.0",
    ]
}
```

---

## 7. MONTE CARLO SIMULATION

```python
def run_monte_carlo(
    trade_returns:  list[float],   # historical P&L per trade (%)
    num_simulations: int = 10000,
    num_trades:      int = 252,    # simulate 1 year of trading
) -> MonteCarloResult:
    """
    Randomly resample trade returns (with replacement) to simulate
    possible future equity curves. Answers: what's the worst we could
    realistically experience?
    """
    import numpy as np

    starting_capital = 10_000.0
    results = []

    for _ in range(num_simulations):
        sampled = np.random.choice(trade_returns, size=num_trades, replace=True)
        equity  = [starting_capital]
        for r in sampled:
            equity.append(equity[-1] * (1 + r))
        results.append(equity[-1])

    results = np.array(results)
    return MonteCarloResult(
        median_return    = np.percentile(results, 50),
        var_95           = np.percentile(results, 5),    # 5th percentile (95% VaR)
        var_99           = np.percentile(results, 1),
        probability_loss = (results < starting_capital).mean(),
        best_case        = np.percentile(results, 95),
    )
```

---

## 8. OVERFITTING DETECTION

```python
def detect_overfitting(
    is_sharpe:    float,    # in-sample Sharpe
    oos_sharpe:   float,    # out-of-sample Sharpe
    num_params:   int,      # number of optimizable parameters
    num_trades:   int,
) -> str:
    """
    Walk-Forward Efficiency + Degrees of Freedom check.
    """
    wfe = oos_sharpe / is_sharpe if is_sharpe > 0 else 0

    # Too many params vs trades = overfitting
    params_per_trade = num_params / num_trades

    if wfe < 0.3 or params_per_trade > 0.05:
        return "high"    # Severely overfitted; reject
    elif wfe < 0.5 or params_per_trade > 0.02:
        return "medium"  # Possibly overfitted; reduce live allocation
    else:
        return "low"     # Robust; full allocation approved
```

### Parameter Sensitivity Test

```python
def parameter_sensitivity_test(
    strategy_class,
    base_params:    dict,
    param_ranges:   dict,    # e.g., {"atr_multiplier": [1.0, 1.5, 2.0, 2.5]}
    data:           pd.DataFrame,
) -> pd.DataFrame:
    """
    Run backtest for every combination of parameter values.
    If performance changes dramatically with small parameter changes → overfit.
    If performance is stable across a wide range → robust.
    """
    results = []
    for params in product(*param_ranges.values()):
        param_dict = dict(zip(param_ranges.keys(), params))
        result = run_backtest(strategy_class, {**base_params, **param_dict}, data)
        results.append({**param_dict, "sharpe": result.sharpe_ratio})

    df = pd.DataFrame(results)
    # Measure coefficient of variation of Sharpe across parameter space
    sharpe_cv = df["sharpe"].std() / df["sharpe"].mean()
    # Low CV = robust; High CV = sensitive = overfitted
    return df, sharpe_cv
```

---

## 9. REALISTIC SIMULATION ENGINE

```python
class BacktestEngine:
    """
    Point-in-time simulation with realistic fills.
    """

    def simulate_trade(
        self,
        candles:     list[dict],     # price bars
        signal:      Signal,
        cost_model:  dict,
    ) -> TradeResult:

        # Fill price: signal price + slippage
        fill_price = signal.price * (1 + cost_model["slippage_pct"])
        if signal.action == "SELL":
            fill_price = signal.price * (1 - cost_model["slippage_pct"])

        # Never fill at better than high or worse than low of the bar
        bar = candles[signal_bar_index]
        fill_price = max(bar["low"], min(bar["high"], fill_price))

        # Compute costs
        brokerage = cost_model["brokerage_per_trade"] * 2   # entry + exit
        stt       = fill_price * signal.quantity * cost_model["stt_intraday"]
        total_cost = brokerage + stt + (brokerage * cost_model["gst_on_brokerage"])

        return TradeResult(fill_price=fill_price, total_cost=total_cost)
```

---

## 10. COMPONENT MAP

```
backend/backtest/
├── __init__.py
├── engine.py               # Main simulation loop (point-in-time, realistic fills)
├── data_loader.py          # Historical OHLCV with cost of carry, adj. splits/dividends
├── walk_forward.py         # Walk-forward window management
├── monte_carlo.py          # Monte Carlo simulation
├── overfitting_detector.py # WFE + parameter sensitivity
├── cost_model.py           # Brokerage, STT, slippage calculator
├── reporter.py             # BacktestReport generation + PDF/JSON export
├── approval_gate.py        # Threshold checks → approved_for_live flag
└── models.py               # BacktestReport, MonteCarloResult, TradeResult
```

---

## 11. INTEGRATION WITH OTHER MODULES

```
BacktestEngine.run(strategy, data)
      │
      ▼
BacktestReport (with approval_gate flag)
      │
      ├── If APPROVED:
      │   └── CapitalAllocator (POC 03) uses Sharpe/Calmar to size allocation
      │       RiskManager (POC 02) uses max_drawdown to set position limits
      │
      └── If REJECTED:
          └── Strategy flagged; not deployed; engineer notified
              StrategyRegistry shows "backtest_failed" status
```
