# POC 07 — Long-Term Capital Gains Research Pipeline
## Deep Fundamental Research + Automated Buy/Hold/Review Decisions

**Implementation Order: SEVENTH — Slowest time horizon; heaviest research.**
**Scope: backend/longterm/ (new module)**

---

## 1. PURPOSE

Long-term investing (6 months to 5+ years) is fundamentally different from trading.
Price action is secondary. What matters: business quality, management integrity,
competitive moat, sector tailwinds, and valuation discipline.

The agent does NOT trade in and out of these positions. It selects companies with
the conviction to hold through volatility, compounds capital in great businesses,
and reviews quarterly — not daily. Capital gain tax advantage kicks in at 12 months
(10% LTCG above ₹1L per year in India vs 15% STCG).

---

## 2. RESEARCH FRAMEWORK — FIVE PILLARS

```
PILLAR 1: Business Quality         (Can this company sustain profits?)
PILLAR 2: Management Integrity     (Do leaders act in shareholders' interest?)
PILLAR 3: Competitive Moat         (What stops competitors from replicating this?)
PILLAR 4: Financial Health         (Is the balance sheet clean?)
PILLAR 5: Valuation                (Are we paying a fair or cheap price?)
```

---

## 3. PILLAR 1 — BUSINESS QUALITY

```python
BUSINESS_QUALITY_METRICS = {
    # Profitability consistency
    "roe_5yr_avg":          0.15,    # Return on Equity ≥ 15% for 5 years
    "roce_5yr_avg":         0.15,    # Return on Capital Employed ≥ 15%
    "net_margin_trend":     "stable_or_improving",
    "gross_margin_trend":   "stable_or_improving",

    # Revenue quality
    "revenue_cagr_5yr":     0.12,    # Revenue CAGR ≥ 12% over 5 years
    "earnings_cagr_5yr":    0.15,    # EPS CAGR ≥ 15% over 5 years
    "revenue_volatility":   0.20,    # Coefficient of variation < 20%

    # Cash flow quality (most important)
    "fcf_positive_years":   4,       # FCF positive in at least 4 of last 5 years
    "fcf_to_net_income":    0.80,    # FCF/Net Income ≥ 80% (earnings are real)
    "capex_intensity":      0.30,    # Capex/Revenue < 30% (asset-light = better)

    # Scoring: each metric contributes points; max 100
}
```

---

## 4. PILLAR 2 — MANAGEMENT INTEGRITY

```python
MANAGEMENT_SCORING = {
    # Ownership alignment
    "promoter_holding":     0.40,    # Promoters hold ≥ 40% (skin in game)
    "promoter_pledge_pct":  0.10,    # Pledged shares < 10% (not desperate for cash)
    "promoter_buying_trend":"stable_or_increasing",

    # Capital allocation track record
    "dividend_history":     True,    # Has paid dividends consistently
    "buyback_history":      "positive",  # Has done buybacks when stock cheap
    "related_party_txn":    "low",   # Minimal related-party transactions

    # Governance
    "independent_directors":0.33,    # ≥ 33% of board is independent
    "auditor_quality":      "big4_or_equivalent",
    "auditor_opinion":      "clean",    # No qualified/adverse opinion

    # LLM assessment: management commentary from last 4 earnings calls
    # Input: key quotes from MD&A + conference call transcripts
    # Output: { tone, credibility, guidance_accuracy, red_flags }
    "llm_mgmt_score":       float,    # 0–100 LLM-assigned trust score
}
```

---

## 5. PILLAR 3 — COMPETITIVE MOAT (Porter's Five Forces)

```python
MOAT_ASSESSMENT = {
    # Agent assesses each force from research; LLM summarizes
    "moat_type": [
        "cost_advantage",      # e.g., largest steel plant → lowest cost/ton
        "switching_costs",     # e.g., ERP software; expensive to change
        "network_effect",      # e.g., payment platform; more users = more value
        "intangible_assets",   # e.g., brand, patent, regulatory license
        "efficient_scale",     # e.g., only viable toll road in a corridor
        "none",                # commodity business; avoid or buy very cheap
    ],

    # Supplier power
    "supplier_concentration":   "low_preferred",
    "raw_material_dependency":  "low_preferred",

    # Customer power
    "customer_concentration":   "diversified_preferred",  # top 10 < 40% of revenue
    "pricing_power":            "has_pricing_power",

    # Threat of substitutes
    "substitute_threat":        "low",

    # Competitive intensity
    "market_share_trend":       "stable_or_growing",
    "entry_barriers":           "high",

    # LLM moat rating: narrow / wide / none
    "llm_moat_rating":  str,    # from LLM analysis of company, industry, competitors
}
```

---

## 6. PILLAR 4 — FINANCIAL HEALTH

```python
FINANCIAL_HEALTH_METRICS = {
    # Debt
    "debt_to_equity":         1.0,    # D/E < 1.0 (low leverage)
    "interest_coverage":      5.0,    # EBIT / Interest Expense > 5×
    "net_debt_to_ebitda":     2.5,    # < 2.5× (can repay debt in 2.5 years)

    # Liquidity
    "current_ratio":          1.5,    # Current Assets / Current Liabilities > 1.5
    "cash_ratio":             0.5,    # Cash / Current Liabilities > 0.5

    # Working capital quality
    "debtor_days":            60,     # Receivables outstanding < 60 days
    "inventory_days":         90,     # Inventory turnover < 90 days (for mfg)
    "cash_conversion_cycle":  "improving_or_stable",

    # Red flags (auto-reject):
    "red_flags": [
        "contingent_liabilities > 50% of net worth",
        "auditor_changed_3_times_in_5_years",
        "promoter_pledge > 50%",
        "negative_net_worth",
        "forensic_accounting_flag",   # Use Moneylife / SEBI orders database
    ],
}
```

---

## 7. PILLAR 5 — VALUATION MODELS

### 7.1 DCF (Discounted Cash Flow)

```python
def compute_dcf_value(
    current_fcf:      float,    # Last year's Free Cash Flow
    growth_rate_5yr:  float,    # Conservative: half of 5yr historical CAGR
    terminal_growth:  float,    # 0.06 (6% — slightly above India GDP growth)
    wacc:             float,    # Weighted Average Cost of Capital (12–15%)
    shares:           int,
) -> float:
    """
    Intrinsic value per share via DCF.
    Uses conservative assumptions — always err on the side of caution.
    """
    projected_fcf = [current_fcf * (1 + growth_rate_5yr) ** i for i in range(1, 6)]
    terminal_value = projected_fcf[-1] * (1 + terminal_growth) / (wacc - terminal_growth)
    total_pv = sum(fcf / (1 + wacc) ** i for i, fcf in enumerate(projected_fcf, 1))
    total_pv += terminal_value / (1 + wacc) ** 5
    return total_pv / shares
```

### 7.2 Relative Valuation

```python
RELATIVE_VALUATION = {
    # Compare vs sector median and 5-year historical
    "pe_vs_sector":           "discount_or_inline",   # not premium
    "pe_vs_historical_5yr":   "below_median",
    "ev_ebitda_vs_sector":    "discount_or_inline",
    "peg_ratio":              1.5,    # PEG < 1.5 (not overpriced for growth)
    "price_to_fcf":           25,     # P/FCF < 25

    # Margin of safety
    "margin_of_safety":       0.20,   # Buy at ≥ 20% discount to intrinsic value
}
```

---

## 8. PEOPLE SENTIMENT ANALYSIS

```python
LT_SENTIMENT_SOURCES = {
    "glassdoor": {
        "method": "web scrape company reviews",
        "extract": ["overall_rating", "ceo_approval", "recommend_to_friend"],
        "signal": "rating < 3.0 AND declining → management concerns",
    },
    "linkedin_hiring": {
        "method": "LinkedIn job posting trends",
        "extract": ["hiring_pace", "roles_being_filled"],
        "signal": "high engineering/sales hiring → growth; admin hiring → overhead",
    },
    "twitter_x_management": {
        "method": "Twitter/X posts by CEO/founders",
        "extract": ["tone", "vision_clarity", "employee_shoutouts"],
        "llm_call": True,   # LLM reads last 20 tweets → executive tone score
    },
    "annual_report_tone": {
        "method": "LLM reads letter to shareholders",
        "extract": ["honest_about_challenges", "forward_guidance_quality"],
        "llm_call": True,   # One call per company per year
    },
    "conference_call_sentiment": {
        "method": "LLM reads earnings call transcript",
        "extract": ["mgmt_confidence", "analyst_tone", "guidance_consistency"],
        "llm_call": True,   # Per quarter
    },
}
```

---

## 9. SCORING MODEL

```python
LT_SCORING = {
    "pillar_weights": {
        "business_quality":   0.25,
        "management":         0.25,
        "moat":               0.20,
        "financial_health":   0.15,
        "valuation":          0.15,
    },

    "thresholds": {
        "buy":    80,   # Score ≥ 80 → initiate position
        "hold":   65,   # Score 65–79 → hold existing
        "review": 50,   # Score 50–64 → schedule detailed review
        "exit":   40,   # Score < 50 → consider exit (thesis broken)
    },

    # Auto-reject regardless of score:
    "hard_rejects": [
        "promoter_pledge > 50%",
        "negative_fcf_3_consecutive_years",
        "qualified_audit_opinion",
        "sebi_enforcement_action",
        "moat == none AND roe < 12%",
    ],
}
```

---

## 10. REVIEW CYCLE

```python
REVIEW_SCHEDULE = {
    "quarterly_review": {
        "trigger": "after_earnings",
        "check": [
            "thesis_intact?",           # Revenue/EPS on track
            "moat_eroding?",            # New competitor / market share loss
            "management_change?",       # CEO/CFO change
            "valuation_stretched?",     # P/E > 2× sector median
        ],
        "action_if_broken": "reduce_to_zero_over_3_sessions",  # exit gradually
    },

    "annual_review": {
        "trigger": "every_january",
        "check": "full 5-pillar rescore",
        "action": "rebalance LT portfolio to top 10 by score",
    },

    "event_driven_review": {
        "triggers": [
            "promoter_sell > 5% of holding",
            "earnings_miss > 20%",
            "key_management_departure",
            "regulatory_action",
            "acquisition_of_unrelated_business",
        ],
        "action": "immediate LLM re-analysis → decide hold/reduce/exit",
    },
}
```

---

## 11. LLM CALL BUDGET

```
OPERATION                                  TOKENS    FREQUENCY
──────────────────────────────────────────────────────────────
Initial company research (per stock)       ~5,000    Once
Quarterly review (per stock in portfolio)  ~2,000    4× per year
Annual report letter analysis              ~3,000    Annually
Earnings call transcript analysis         ~2,500    Quarterly
Management Twitter tone                    ~500      Quarterly
Event-driven re-analysis                  ~3,000    As needed
──────────────────────────────────────────────────────────────
Portfolio of 10 stocks:
  Initial research:     50,000 tokens (one-time)
  Quarterly per year:   80,000 tokens
  Annual:               30,000 tokens
  TOTAL ANNUAL:        ~160,000 tokens (well within budget)
──────────────────────────────────────────────────────────────
```

---

## 12. COMPONENT MAP

```
backend/longterm/
├── __init__.py
├── screener.py             # NSE 500 filter by ROE, revenue CAGR, FCF
├── business_quality.py     # Pillar 1 scoring
├── management_scorer.py    # Pillar 2: promoter, governance, LLM mgmt analysis
├── moat_analyzer.py        # Pillar 3: Porter's forces, LLM moat rating
├── financial_health.py     # Pillar 4: debt, liquidity, working capital
├── valuation.py            # Pillar 5: DCF, relative valuation, margin of safety
├── sentiment_collector.py  # Glassdoor, LinkedIn, Twitter, conference calls
├── lt_scorer.py            # Weighted composite score
├── review_scheduler.py     # Quarterly/annual/event-driven review trigger
├── portfolio_manager.py    # Buy/hold/exit decisions + gradual execution
└── models.py               # LtCandidate, LtPosition, ResearchReport dataclasses
```
