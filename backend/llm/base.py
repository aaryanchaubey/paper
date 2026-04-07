"""
Abstract base class for LLM clients and structured response models.

All concrete LLM implementations (LiteLLM, direct provider SDKs, etc.)
must subclass BaseLLMClient and implement its abstract methods.
"""
from abc import ABC, abstractmethod
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Core response envelope
# ---------------------------------------------------------------------------
class LLMResponse(BaseModel):
    """Standardised response envelope returned by every LLM call."""

    content: str
    provider: str                        # e.g. "claude", "gpt", "deepseek(fallback)"
    model: str                           # e.g. "anthropic/claude-opus-4-6"
    tokens_used: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    response_time_ms: int = 0


# ---------------------------------------------------------------------------
# Existing analysis models
# ---------------------------------------------------------------------------
class SentimentResult(BaseModel):
    """Structured output from sentiment analysis."""

    symbol: str
    sentiment: str = Field(description="bullish | bearish | neutral")
    score: float = Field(ge=-1.0, le=1.0, description="-1 (very bearish) to +1 (very bullish)")
    confidence: float = Field(ge=0.0, le=1.0)
    key_factors: list[str] = Field(default_factory=list)
    summary: str = ""


class TradeReview(BaseModel):
    """Structured output from post-trade AI review."""

    trade_id: str
    verdict: str = Field(description="GOOD | AVERAGE | POOR")
    what_worked: str = ""
    what_failed: str = ""
    improvement: str = ""
    pattern: str = ""
    score: float = Field(ge=0.0, le=10.0, default=5.0)


class DailyBriefing(BaseModel):
    """Structured output from daily market briefing."""

    date: str
    mood: str = Field(description="bullish | bearish | neutral | mixed")
    expected_range: str = ""
    key_levels: str = ""
    sectors_to_watch: list[str] = Field(default_factory=list)
    stocks_to_watch: list[str] = Field(default_factory=list)
    summary: str = ""


# ---------------------------------------------------------------------------
# F3 — Multi-trade performance insights
# ---------------------------------------------------------------------------
class PerformanceReview(BaseModel):
    """AI-generated review of trading performance over a period."""

    period: str = Field(description="e.g. 'last_7_days', 'this_month'")
    total_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    best_strategy: str = ""
    worst_strategy: str = ""
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    patterns_detected: list[str] = Field(
        default_factory=list,
        description="Patterns across trades: time-of-day, day-of-week, etc.",
    )
    actionable_tips: list[str] = Field(default_factory=list)
    summary: str = ""
    score: float = Field(ge=0.0, le=10.0, default=5.0)


# ---------------------------------------------------------------------------
# F4 — Behavioral bias detection
# ---------------------------------------------------------------------------
class BiasInstance(BaseModel):
    """A single detected behavioral bias."""

    bias_type: str = Field(
        description="revenge_trading | overtrading | fomo | disposition_effect "
        "| loss_aversion | recency_bias | confirmation_bias"
    )
    severity: str = Field(description="low | medium | high")
    evidence: str = Field(description="Specific trades/patterns that triggered detection")
    suggestion: str = ""


class BehavioralReport(BaseModel):
    """AI-generated behavioral bias analysis."""

    period: str = ""
    total_trades_analyzed: int = 0
    biases_detected: list[BiasInstance] = Field(default_factory=list)
    tilt_score: float = Field(
        ge=0.0, le=10.0, default=0.0,
        description="0 = perfectly disciplined, 10 = completely tilted",
    )
    discipline_rating: str = Field(
        default="UNKNOWN",
        description="EXCELLENT | GOOD | NEEDS_WORK | POOR",
    )
    positive_habits: list[str] = Field(default_factory=list)
    summary: str = ""


# ---------------------------------------------------------------------------
# F5 — Strategy insights & optimization
# ---------------------------------------------------------------------------
class StrategyInsight(BaseModel):
    """AI-generated strategy analysis and optimization suggestions."""

    strategy_name: str
    period: str = ""
    trades_analyzed: int = 0
    win_rate: float = 0.0
    avg_pnl: float = 0.0
    best_conditions: str = Field(
        default="", description="Market conditions where strategy excels",
    )
    worst_conditions: str = Field(
        default="", description="Market conditions where strategy struggles",
    )
    parameter_suggestions: list[str] = Field(
        default_factory=list,
        description="Specific parameter tuning recommendations",
    )
    regime_suitability: str = Field(
        default="",
        description="Which market regimes suit this strategy",
    )
    verdict: str = Field(
        default="CONTINUE",
        description="CONTINUE | PAUSE | TUNE_PARAMETERS | REVIEW",
    )
    summary: str = ""


# ---------------------------------------------------------------------------
# F1 — AI copilot / chat
# ---------------------------------------------------------------------------
class ChatMessage(BaseModel):
    """A single message in a copilot conversation."""

    role: str = Field(description="user | assistant | system")
    content: str


class ChatResponse(BaseModel):
    """Response from the AI copilot."""

    reply: str
    context_used: list[str] = Field(
        default_factory=list,
        description="What data sources the copilot consulted",
    )
    suggestions: list[str] = Field(
        default_factory=list,
        description="Follow-up questions the user might ask",
    )


# ---------------------------------------------------------------------------
# F2 — AI signal confidence scoring
# ---------------------------------------------------------------------------
class SignalScore(BaseModel):
    """AI-enhanced confidence score for a strategy signal."""

    symbol: str
    strategy: str
    original_confidence: float = Field(
        ge=0.0, le=1.0, description="Confidence from the strategy engine",
    )
    ai_confidence: float = Field(
        ge=0.0, le=1.0, description="Adjusted confidence after AI review",
    )
    adjustment_reason: str = ""
    market_context: str = ""
    risk_factors: list[str] = Field(default_factory=list)
    recommendation: str = Field(
        default="PROCEED",
        description="PROCEED | REDUCE_SIZE | SKIP | WAIT",
    )


# ---------------------------------------------------------------------------
# F7 — Market regime detection
# ---------------------------------------------------------------------------
class MarketRegime(BaseModel):
    """AI-classified market regime."""

    regime: str = Field(
        description="trending_up | trending_down | range_bound | volatile | crash",
    )
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    duration_days: int = Field(
        default=0, description="How many days the current regime has persisted",
    )
    strategy_recommendations: dict[str, str] = Field(
        default_factory=dict,
        description="Strategy name → recommendation (enable/pause/tune)",
    )
    key_indicators: list[str] = Field(
        default_factory=list,
        description="Indicators that define the current regime",
    )
    summary: str = ""


# ---------------------------------------------------------------------------
# F8 — Event impact analysis
# ---------------------------------------------------------------------------
class EventImpact(BaseModel):
    """AI analysis of upcoming market-moving event."""

    event_name: str
    event_date: str
    event_type: str = Field(
        description="earnings | rbi_policy | budget | global_macro | corporate_action",
    )
    affected_symbols: list[str] = Field(default_factory=list)
    expected_impact: str = Field(
        description="high | medium | low",
    )
    historical_avg_move_pct: float = 0.0
    risk_assessment: str = ""
    action_items: list[str] = Field(
        default_factory=list,
        description="Specific actions for open positions",
    )
    summary: str = ""


# ---------------------------------------------------------------------------
# F10 — AI backtest interpretation
# ---------------------------------------------------------------------------
class BacktestInsight(BaseModel):
    """AI interpretation of backtest results."""

    strategy_name: str
    period: str = ""
    total_trades: int = 0
    win_rate: float = 0.0
    total_return_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe_ratio: float = 0.0
    overfitting_risk: str = Field(
        default="unknown",
        description="low | medium | high",
    )
    overfitting_reasons: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    improvement_suggestions: list[str] = Field(default_factory=list)
    regime_analysis: str = Field(
        default="",
        description="How the strategy performed across different market regimes",
    )
    verdict: str = Field(
        default="REVIEW",
        description="DEPLOY | OPTIMIZE | REVIEW | REJECT",
    )
    summary: str = ""


# ---------------------------------------------------------------------------
# Abstract base client
# ---------------------------------------------------------------------------
class BaseLLMClient(ABC):
    """
    Abstract LLM client.

    Concrete implementations handle provider-specific details (auth,
    model selection, cost calculation) behind this uniform interface.
    """

    @abstractmethod
    async def complete(
        self,
        prompt: str,
        system: str = "",
        max_tokens: int = 2000,
        temperature: float = 0.3,
    ) -> LLMResponse:
        """Generic completion — send prompt, get response."""

    @abstractmethod
    async def analyze_sentiment(
        self,
        symbol: str,
        news: list[str],
    ) -> SentimentResult:
        """Analyze market sentiment from a list of news headlines/snippets."""

    @abstractmethod
    async def analyze_trade(self, trade: dict) -> TradeReview:
        """Post-trade AI review — what worked, what failed, improvements."""

    @abstractmethod
    async def generate_briefing(self, market_data: dict) -> DailyBriefing:
        """Generate the daily market briefing."""
