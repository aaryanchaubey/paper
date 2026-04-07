# Phase 7 — LLM-Powered Decision Engine

> **Assigned To:** Agent 1
> **Priority:** Medium
> **Dependencies:** Phase 6 (data pipeline for cleaned data)
> **Sprint:** 4

---

## Objective

Expand LLM integration beyond the current news-sentiment-only usage (5 calls/day) into a full decision support engine. The LLM should:
1. Summarize cleaned market data into actionable intelligence
2. Recommend trading strategies given regime, portfolio state, and constraints
3. Review completed trades to identify patterns and mistakes
4. Generate natural language risk reports
5. Resolve conflicting signals from the scanner

---

## Current State

### `backend/intelligence/llm_analyst.py` (222 lines)
- `LLMAnalyst` class with budget tracking (5 calls/day, 5000 tokens)
- `analyze_batch(items)` — batch news sentiment analysis
- `analyze_earnings(symbol, headline, snippet)` — earnings result interpretation
- `_call_llm(prompt, call_type)` — calls `backend.llm.factory.get_llm_client()` via LiteLLM
- Cache: 4-hour TTL per analysis result
- **Limitations:** Only used for Tier 3 intelligence (ambiguous news). No strategy advice, no trade review, no data summarization.

### `backend/llm/factory.py` — LLM client factory
- Supports: OpenAI, Anthropic (Claude), DeepSeek, Gemini, Mistral, LiteLLM proxy
- Configuration via environment variables

### `backend/intelligence/intel_aggregator.py` — Tiered intelligence
- Tier 1: Rule-based (keyword matching)
- Tier 2: NLP/VADER sentiment
- Tier 3: LLM (via `LLMAnalyst`) — used only when Tiers 1+2 disagree

---

## Architecture

```
                    ┌──────────────────────────┐
                    │     LLM Decision Engine    │
                    │     (Expanded LLMAnalyst)  │
                    └──────────┬───────────────┘
                               │
        ┌──────────────────────┼──────────────────────┐
        │                      │                      │
   ┌────▼─────┐         ┌─────▼──────┐        ┌──────▼─────┐
   │ Strategy  │         │   Trade    │        │    Risk    │
   │ Advisor   │         │  Reviewer  │        │  Narrator  │
   └──────────┘         └────────────┘        └────────────┘
        │                      │                      │
   ┌────▼─────┐         ┌─────▼──────┐        ┌──────▼─────┐
   │ Data      │         │   Signal   │        │   Budget   │
   │Summarizer │         │  Resolver  │        │  Manager   │
   └──────────┘         └────────────┘        └────────────┘
```

---

## Files to Create/Modify (7)

### 1. NEW `backend/intelligence/strategy_advisor.py`

LLM-based strategy recommendation given market context.

```python
"""
Strategy Advisor — LLM-powered strategy selection.

Given the current market regime, VIX level, portfolio state, and constraints,
recommends which strategy to deploy with entry/exit parameters.

Budget: Premium tier — max 3 calls/day, ~800 tokens each.
Cache: 2-hour TTL (regime doesn't change fast).
"""
import json
import logging
from typing import Optional
from backend.intelligence.llm_analyst import LLMAnalyst
from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

STRATEGY_PROMPT = """STRATEGY_ADVISOR:
REGIME: {regime} | VIX: {vix} | TREND: {trend}
PORTFOLIO: {portfolio_summary}
CONSTRAINTS: {constraints}
AVAILABLE_STRATEGIES: {strategies}

Select the best strategy. Return JSON only:
{{"strategy": "name", "confidence": 0.0-1.0, "rationale": "<30 words>",
  "entry_criteria": "<20 words>", "position_size_pct": 0-100,
  "risk_level": "low|medium|high"}}"""


class StrategyAdvisor:
    """Recommends trading strategies using LLM analysis."""

    def __init__(self):
        self._analyst = LLMAnalyst()
        self._cache = get_cache()

    async def recommend(
        self,
        regime: str,
        vix: float,
        trend: str,
        portfolio_summary: str,
        constraints: str = "Max 5% per position, intraday only",
        available_strategies: list[str] | None = None,
    ) -> Optional[dict]:
        """
        Get LLM strategy recommendation.

        Args:
            regime: "bullish", "bearish", "sideways", "volatile"
            vix: Current India VIX level
            trend: "uptrend", "downtrend", "ranging"
            portfolio_summary: "60% equity, 20% F&O, 20% cash"
            constraints: Risk/size constraints
            available_strategies: List of strategy names to choose from

        Returns:
            {strategy, confidence, rationale, entry_criteria, position_size_pct, risk_level}
        """
        cache_key = f"llm:strategy:{regime}:{vix:.0f}:{trend}"
        cached = await self._cache.get(cache_key)
        if cached:
            return cached

        if not await self._analyst.can_call():
            logger.warning("LLM budget exhausted for strategy advice")
            return None

        strategies = available_strategies or [
            "ORB", "VWAP_Bounce", "Momentum", "Mean_Reversion",
            "Bull_Call_Spread", "Iron_Condor", "Straddle",
        ]

        prompt = STRATEGY_PROMPT.format(
            regime=regime, vix=vix, trend=trend,
            portfolio_summary=portfolio_summary,
            constraints=constraints,
            strategies=", ".join(strategies),
        )

        try:
            response = await self._analyst._call_llm(prompt, "strategy_advice")
            result = json.loads(response) if isinstance(response, str) else response
            await self._cache.set(cache_key, result, ttl=7200)  # 2 hours
            return result
        except Exception as e:
            logger.error("Strategy advisor failed: %s", e)
            return None
```

---

### 2. NEW `backend/intelligence/trade_reviewer.py`

Post-trade analysis — identifies patterns, mistakes, improvement areas.

```python
"""
Trade Reviewer — LLM-powered post-trade analysis.

Analyzes completed trades to identify:
- Trading pattern (mean-reversion, breakout, trend-following, etc.)
- Entry/exit quality (early, late, optimal)
- Common mistakes across recent trades
- Improvement suggestions

Budget: Standard tier — max 2 calls/day, ~1000 tokens each.
Cache: 8-hour TTL.
"""

REVIEW_PROMPT = """TRADE_REVIEW:
TRADES (last {count}):
{trade_data}

Analyze these trades. Return JSON only:
{{"patterns": ["<pattern1>", ...],
  "entry_quality": "early|optimal|late",
  "exit_quality": "early|optimal|late",
  "win_rate_assessment": "<15 words>",
  "top_mistake": "<20 words>",
  "improvement": "<25 words>",
  "overall_grade": "A|B|C|D|F"}}"""

class TradeReviewer:
    async def review_recent_trades(self, trades: list[dict], count: int = 10) -> Optional[dict]:
        """Analyze recent trades and return LLM assessment."""
        ...

    def _format_trades(self, trades: list[dict]) -> str:
        """Compress trade data into token-efficient format."""
        lines = []
        for t in trades:
            lines.append(
                f"{t['symbol']} {t['side']} {t['quantity']}@{t['entry_price']}"
                f"→{t.get('exit_price','open')} PnL:{t.get('pnl',0):.0f} "
                f"({t.get('strategy','?')})"
            )
        return "\n".join(lines)
```

---

### 3. NEW `backend/intelligence/risk_narrator.py`

Generates natural language daily risk summaries.

```python
"""
Risk Narrator — converts portfolio risk metrics to readable narratives.

Takes the raw output from risk_manager, portfolio_risk, and capital_allocator
and generates a human-friendly risk summary.

Budget: Standard tier — 1 call/day, ~600 tokens.
Cache: 4-hour TTL.
"""

RISK_PROMPT = """RISK_REPORT:
PORTFOLIO: Capital {capital} | Positions {positions_count} | Day PnL {day_pnl}
RISK METRICS: Max DD {max_dd}% | VaR95 {var95} | Sharpe {sharpe}
CONCENTRATION: Top sector {top_sector} at {sector_pct}%
CIRCUIT BREAKER: {cb_state}

Generate a 3-sentence risk summary. Return JSON:
{{"summary": "<3 sentences>", "risk_level": "low|moderate|elevated|high|critical",
  "action_needed": true|false, "action": "<action if needed, else empty>"}}"""

class RiskNarrator:
    async def generate_daily_report(self, risk_data: dict) -> Optional[dict]:
        """Generate natural language risk report from metrics."""
        ...
```

---

### 4. NEW `backend/intelligence/data_summarizer.py`

Compresses cleaned OHLCV + indicators into LLM-digestible summaries.

```python
"""
Data Summarizer — compresses market data into compact text for LLM consumption.

Instead of feeding raw OHLCV to the LLM (expensive, token-heavy),
this module creates 2-3 sentence summaries of each symbol's current state.

NOT an LLM call itself — this is a data compression step that runs BEFORE LLM calls.
"""
import pandas as pd


class DataSummarizer:
    def summarize_symbol(self, symbol: str, df: pd.DataFrame, quote: dict) -> str:
        """
        Compress a symbol's data into a compact text summary.

        Example output:
        "RELIANCE: ₹2500 (+1.2%), RSI 65 (neutral), above SMA200,
         volume 1.5× avg, ATR ₹45, near 52w high (₹2520)"
        """
        if df.empty:
            return f"{symbol}: No data"

        last = df.iloc[-1]
        parts = [f"{symbol}: ₹{quote.get('price', 0):.0f}"]

        # Change
        chg = quote.get("change_pct", 0)
        parts.append(f"({'+'if chg>=0 else ''}{chg:.1f}%)")

        # RSI
        rsi = last.get("RSI_14")
        if pd.notna(rsi):
            zone = "oversold" if rsi < 30 else "overbought" if rsi > 70 else "neutral"
            parts.append(f"RSI {rsi:.0f} ({zone})")

        # SMA position
        sma200 = last.get("SMA_200")
        close = last.get("Close", 0)
        if pd.notna(sma200) and close > 0:
            parts.append("above SMA200" if close > sma200 else "below SMA200")

        # Volume
        vol_ratio = last.get("Volume_Ratio")
        if pd.notna(vol_ratio):
            parts.append(f"vol {vol_ratio:.1f}× avg")

        # ATR
        atr = last.get("ATR_14")
        if pd.notna(atr):
            parts.append(f"ATR ₹{atr:.0f}")

        return ", ".join(parts)

    def summarize_portfolio(self, positions: list[dict]) -> str:
        """Compress portfolio state into compact text."""
        if not positions:
            return "No open positions"

        total_pnl = sum(p.get("pnl", 0) for p in positions)
        count = len(positions)
        winners = sum(1 for p in positions if p.get("pnl", 0) > 0)

        return (
            f"{count} positions, {winners} winning, "
            f"total PnL ₹{total_pnl:+,.0f}"
        )
```

---

### 5. NEW `backend/intelligence/signal_resolver.py`

Resolves conflicting scanner signals using LLM.

```python
"""
Signal Resolver — uses LLM to rank conflicting scanner signals.

When the scanner produces multiple signals for the same symbol (e.g., RSI oversold
but death cross), the resolver ranks them by probability of success.

Budget: Standard tier — max 3 calls/day.
Cache: 1-hour TTL.
"""

RESOLVE_PROMPT = """SIGNAL_RESOLVER:
SYMBOL: {symbol} | PRICE: {price}
CONFLICTING SIGNALS:
{signals}

Rank these signals by probability of success. Return JSON:
{{"symbol": "{symbol}", "primary_signal": "signal_name",
  "direction": "buy|sell|hold", "confidence": 0.0-1.0,
  "rationale": "<20 words>"}}"""

class SignalResolver:
    async def resolve(self, symbol: str, price: float, signals: list[dict]) -> Optional[dict]:
        """Resolve conflicting signals for a symbol."""
        ...
```

---

### 6. EDIT `backend/intelligence/llm_analyst.py`

**Expand budget management to support tiered limits:**

```python
# Replace flat budget with tiered system:
BUDGET_TIERS = {
    "premium": {"daily_calls": 3, "max_tokens_per_call": 800},    # strategy advice
    "standard": {"daily_calls": 5, "max_tokens_per_call": 1000},  # trade review, risk
    "basic": {"daily_calls": 10, "max_tokens_per_call": 500},     # signal resolution, sentiment
}

# Update _get_budget and can_call to accept tier parameter:
async def can_call(self, tier: str = "basic") -> bool:
    budget = await self._get_budget()
    tier_config = BUDGET_TIERS.get(tier, BUDGET_TIERS["basic"])
    tier_usage = budget.get(f"{tier}_calls", 0)
    return tier_usage < tier_config["daily_calls"]
```

---

### 7. NEW `backend/api/intelligence.py`

REST endpoints exposing LLM decision capabilities.

```python
from fastapi import APIRouter, Depends
from backend.api.auth import require_auth
import logging

logger = logging.getLogger(__name__)
intelligence_router = APIRouter(prefix="/intelligence", tags=["intelligence"])

# POST /intelligence/strategy-advice     → StrategyAdvisor.recommend()
# POST /intelligence/trade-review        → TradeReviewer.review_recent_trades()
# GET  /intelligence/risk-report         → RiskNarrator.generate_daily_report()
# POST /intelligence/resolve-signals     → SignalResolver.resolve()
# POST /intelligence/summarize-data      → DataSummarizer.summarize_symbol()
# GET  /intelligence/budget              → LLMAnalyst.get_budget_status() (expanded)
```

**Register in `backend/main.py`:**
```python
from backend.api.intelligence import intelligence_router
app.include_router(intelligence_router, prefix="/api", dependencies=[Depends(require_auth)])
```

---

## Frontend Integration

### EDIT `frontend/src/pages/LLMConsole.tsx`

Add tabs to the existing LLM Console page:

- **Strategy Advisor**: Regime/VIX/trend/portfolio inputs → LLM recommendation card
- **Trade Review**: Select date range → LLM analysis of recent trades with grade
- **Risk Report**: One-click daily risk summary in natural language
- **Signal Resolver**: Show conflicting signals → LLM ranking with confidence
- **Budget Monitor**: Tiered budget usage dashboard (premium/standard/basic)

### NEW hooks in `frontend/src/services/queries/useIntelligence.ts`

```typescript
useStrategyAdvice(regime, vix, trend, portfolio) → mutation
useTradeReview(dateRange) → mutation
useRiskReport() → query (auto-refresh every 4h)
useResolveSignals(symbol, signals) → mutation
useLLMBudget() → query
```

---

## Tests to Write

### File: `tests/test_intelligence_engine.py`

```
test_strategy_advisor_returns_valid_json
test_strategy_advisor_caches_result
test_strategy_advisor_budget_exhausted
test_trade_reviewer_formats_trades
test_trade_reviewer_returns_grade
test_risk_narrator_generates_summary
test_data_summarizer_symbol
test_data_summarizer_portfolio
test_data_summarizer_empty_data
test_signal_resolver_ranks_signals
test_budget_tiers_independent
test_budget_tier_premium_limit
test_budget_tier_basic_limit
```

---

## Verification Checklist

- [ ] `StrategyAdvisor` recommends strategy with confidence and rationale
- [ ] `TradeReviewer` grades recent trades A-F
- [ ] `RiskNarrator` generates 3-sentence risk summary
- [ ] `DataSummarizer` compresses symbol data to <100 tokens
- [ ] `SignalResolver` ranks conflicting signals
- [ ] Budget system supports 3 tiers (premium/standard/basic)
- [ ] 6 REST endpoints in `intelligence_router`
- [ ] LLM Console page has 5 tabs
- [ ] All LLM calls cached with appropriate TTLs
- [ ] `pytest tests/ -q` passes with 0 failures
