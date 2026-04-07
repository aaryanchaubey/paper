# POC 09 — Quantitative Research & Factor Models
## Statistical Edge Generation: Factor Investing, Stat-Arb, ML Signals

**Implementation Order: NINTH — Research layer that generates new alpha signals.**
**Scope: backend/quant/ (new module)**

---

## 1. PURPOSE

Quant research discovers systematic, repeatable edges that the rule-based strategies
(POC 04–06) cannot capture. It operates as a research-to-production pipeline:
signals proven in research are packaged as strategy plugins and validated through
the backtesting gate (POC 08) before live deployment.

This module runs in two modes:
- **Research mode**: Offline, data-heavy, produces signal hypotheses
- **Production mode**: Lightweight real-time signal scoring that feeds the engine

---

## 2. FACTOR INVESTING (Systematic Alpha)

### 2.1 The Five Classic Factors (Fama-French Extended)

```python
FACTOR_DEFINITIONS = {
    "momentum": {
        "definition": "12-month return minus last 1-month (skip-month momentum)",
        "calculation": "(price_today / price_12m_ago) - (price_today / price_1m_ago)",
        "rebalance":   "monthly",
        "evidence":    "Works in India: NSE 500 top momentum decile beats index",
        "risk":        "Momentum crash during sharp reversals (2020 March)",
    },

    "value": {
        "definition": "Low P/B, low P/E, low EV/EBITDA relative to sector peers",
        "calculation": "Z-score of (1/PE + 1/PB + 1/EV_EBITDA) vs sector",
        "rebalance":   "quarterly (after earnings)",
        "evidence":    "Value factor works long-term; underperforms in growth rallies",
        "risk":        "Value traps — cheap for good reason",
    },

    "quality": {
        "definition": "High ROE, stable earnings, low leverage, high FCF yield",
        "calculation": "Z-score of (ROE + FCF_yield - D/E) normalized per sector",
        "rebalance":   "quarterly",
        "evidence":    "Best risk-adjusted factor in Indian markets",
        "risk":        "Quality companies rarely cheap; valuation premium",
    },

    "low_volatility": {
        "definition": "Stocks with lowest 252-day return volatility",
        "calculation": "252-day std dev of daily returns; rank ascending",
        "rebalance":   "monthly",
        "evidence":    "Low-vol anomaly: lower risk, higher risk-adjusted return",
        "risk":        "Underperforms in strong bull markets",
    },

    "size": {
        "definition": "Small-cap premium (small-caps outperform large-caps long-term)",
        "calculation": "Market cap rank (ascending)",
        "rebalance":   "monthly",
        "evidence":    "Works in India but with high liquidity risk",
        "risk":        "Small-caps illiquid; hard to execute at scale",
    },
}
```

### 2.2 Multi-Factor Portfolio Construction

```python
def build_factor_portfolio(
    universe:    pd.DataFrame,    # Nifty 500 fundamentals + prices
    factors:     list[str],       # e.g., ["momentum", "quality", "value"]
    weights:     list[float],     # e.g., [0.4, 0.4, 0.2]
    top_n:       int = 20,        # Select top 20 stocks by composite score
) -> list[str]:
    """
    For each factor: z-score normalize, then combine with weights.
    Select top N stocks. Rebalance monthly.
    """
    scores = pd.DataFrame(index=universe.index)

    for factor, weight in zip(factors, weights):
        raw = compute_factor_score(universe, factor)
        scores[factor] = (raw - raw.mean()) / raw.std() * weight

    scores["composite"] = scores.sum(axis=1)
    return scores.nlargest(top_n, "composite").index.tolist()
```

---

## 3. STATISTICAL ARBITRAGE

### 3.1 Pairs Trading

```python
def find_cointegrated_pairs(
    price_data:    pd.DataFrame,    # Columns = symbols, rows = dates
    min_history:   int = 252,       # At least 1 year of data
    p_value_threshold: float = 0.05,
) -> list[tuple[str, str, float]]:
    """
    Test all pairs in the universe for cointegration using Engle-Granger.
    Returns pairs where the spread is stationary (reverts to mean).
    """
    from statsmodels.tsa.stattools import coint

    pairs = []
    symbols = price_data.columns.tolist()

    for i, s1 in enumerate(symbols):
        for s2 in symbols[i+1:]:
            _, p_value, _ = coint(price_data[s1], price_data[s2])
            if p_value < p_value_threshold:
                # Compute hedge ratio via OLS
                from numpy.linalg import lstsq
                hedge_ratio = lstsq(
                    price_data[[s1]].values,
                    price_data[s2].values, rcond=None
                )[0][0]
                pairs.append((s1, s2, hedge_ratio))

    return pairs

# Examples of historically cointegrated pairs in India:
# HDFCBANK ↔ ICICIBANK (banking sector)
# TCS ↔ INFY (IT sector)
# ONGC ↔ RELIANCE (energy sector)
```

### 3.2 Pairs Trade Execution

```python
PAIRS_TRADE_RULES = {
    "entry_zscore":    2.0,   # Enter when spread is 2 std devs from mean
    "exit_zscore":     0.5,   # Exit when spread reverts to 0.5 std devs
    "stop_loss_z":     3.5,   # Stop if spread widens to 3.5 (relationship broken)
    "holding_limit":   20,    # Max 20 trading days; exit regardless
    "position_sizing": "equal_dollar_neutral",  # Long ₹X of one, short ₹X of other

    "cointegration_check":   "weekly",   # Re-check if pair still cointegrated
    "half_life_max":         15,         # Only trade pairs with half-life < 15 days
}
```

---

## 4. MEAN REVERSION SIGNALS

```python
MEAN_REVERSION_SIGNALS = {
    "rsi_extreme": {
        "buy_when":  "RSI(14) < 25 AND 52-week return > 20%",
        "sell_when": "RSI(14) > 75 AND 52-week return < -20%",
        "rationale": "Short-term oversold in structurally strong stocks",
    },

    "bollinger_reversion": {
        "buy_when":  "Price touches lower Bollinger (2.5σ) AND volume < avg",
        "sell_when": "Price returns to middle band",
        "rationale": "Low-volume touches are exhaustion, not breakdowns",
    },

    "gap_fill": {
        "buy_when":  "Stock gaps down > 3% on no news AND sector flat",
        "target":    "Fill 50–100% of gap (gap fill probability ~70%)",
        "rationale": "Institutional orders create temporary imbalance",
    },

    "opening_drive_fade": {
        "buy_when":  "Stock sells off sharply in first 15 min to VWAP-1% with declining volume",
        "sell_when": "Price + volume surge → momentum confirmed (don't fade)",
        "rationale": "Opening panic often reverses after stop-running",
    },
}
```

---

## 5. MACHINE LEARNING SIGNALS

### 5.1 Feature Engineering

```python
ML_FEATURES = {
    # Price-derived
    "return_1d":    "1-day return",
    "return_5d":    "5-day return",
    "return_20d":   "20-day return",
    "rsi_14":       "RSI",
    "atr_14":       "ATR normalized by price",
    "vol_ratio":    "Volume / 20-day avg volume",
    "bb_position":  "(price - lower_bb) / (upper_bb - lower_bb)",
    "vwap_deviation": "(price - vwap) / vwap",

    # Sector-relative
    "rs_rank":      "Relative strength vs Nifty 500",
    "sector_beta":  "Beta vs sector index",
    "sector_return_5d": "Sector index 5-day return",

    # Fundamental (updated quarterly)
    "pe_z_score":   "PE z-score vs 5yr history",
    "eps_surprise": "Last earnings beat/miss %",
    "revenue_yoy":  "Revenue growth YoY",

    # Sentiment (from Intel pipeline)
    "news_sentiment":    "VADER score, 7-day",
    "reddit_momentum":   "Reddit mention velocity",
    "fii_flow_5d":       "FII net 5-day rolling",
}

# Target variable:
# CLASSIFICATION: Will price be +2% or more in next 5 days? (1=yes, 0=no)
# REGRESSION: Predict 5-day return (used for ranking, not absolute prediction)
```

### 5.2 Model Pipeline

```python
ML_PIPELINE = {
    "models": [
        "XGBoost",          # Best for tabular financial data
        "LightGBM",         # Faster; handles missing values well
        "Random Forest",    # Ensemble; good for regime robustness
        "Logistic Regression",  # Baseline; interpretable
    ],

    "validation": "time_series_cross_validation",  # Never future-peek
    "train_test_split": "expanding_window",        # Always test on unseen future

    "ensemble": True,       # Average predictions from all models
    "calibrate": True,      # Platt scaling → calibrated probabilities

    "feature_importance": "SHAP",    # Understand why each signal fires
    "retrain_frequency": "monthly",  # Retrain on latest 2 years of data

    # Output:
    "signal_threshold": 0.60,   # Only act when model confidence > 60%
}
```

---

## 6. REGIME-BASED FACTOR ROTATION

```python
REGIME_FACTOR_ROTATION = {
    # When to use which factor:
    "trending_up_low_vix":  ["momentum", "quality"],     # Ride winners
    "trending_up_high_vix": ["quality", "low_volatility"],
    "ranging":              ["value", "low_volatility"],  # Buy cheap, stable
    "trending_down":        ["quality", "low_volatility"],# Defensive factors
    "volatile":             ["low_volatility", "quality"],# Safety first

    # Factor rotation signal:
    # Use regime detector from POC 01 + VIX level → pick factor combination
    # Rebalance factor weights monthly based on regime changes
}
```

---

## 7. RESEARCH TO PRODUCTION PIPELINE

```
RESEARCH PHASE (offline)
│
├── Data Collection: historical OHLCV + fundamentals + sentiment
├── Signal Hypothesis: define factor or pattern to test
├── Feature Engineering: compute all ML features
├── Backtest: run through POC 08 backtesting engine
│   → Must pass all approval gates
├── Monte Carlo: validate distribution of outcomes
├── Paper Trading: run in paper mode for 30 trading days
│   → Must show Sharpe > 0.8 on paper before going live
└── Deploy: package as strategy plugin → register in engine

PRODUCTION PHASE (real-time)
│
├── Feature Computation: compute ML features every 5 min tick
├── Model Inference: XGBoost/LightGBM predict signal probability
├── Signal Threshold: only pass to engine if confidence > 60%
├── Position Sizing: from capital allocator (POC 03)
└── Execution: via strategy engine (POC 04 or 05)
```

---

## 8. COMPONENT MAP

```
backend/quant/
├── __init__.py
├── factors/
│   ├── momentum.py          # 12-1 momentum score
│   ├── value.py             # P/E, P/B, EV/EBITDA z-scores
│   ├── quality.py           # ROE, FCF yield, D/E composite
│   ├── low_vol.py           # 252-day vol rank
│   └── factor_portfolio.py  # Multi-factor portfolio builder
├── stat_arb/
│   ├── cointegration.py     # Engle-Granger pair finding
│   ├── pairs_trader.py      # Entry/exit on spread z-score
│   └── half_life.py         # OU process half-life calculation
├── ml/
│   ├── feature_engineer.py  # All feature computation
│   ├── model_trainer.py     # XGBoost/LightGBM training
│   ├── model_ensemble.py    # Model combination + calibration
│   └── signal_server.py    # Real-time inference endpoint
├── regime_rotation.py       # Factor selection by regime
└── research_runner.py       # Offline research pipeline orchestrator
```
