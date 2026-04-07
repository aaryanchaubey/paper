"""
LLM API routes.

Endpoints (original):
  GET  /api/llm/daily-briefing           — Daily market briefing
  POST /api/llm/sentiment                — Sentiment analysis for a symbol
  GET  /api/llm/trade-reviews            — AI reviews for recent trades
  GET  /api/llm/trade-reviews/{trade_id} — AI review for a specific trade
  GET  /api/llm/usage                    — Token/cost usage statistics
  POST /api/llm/complete                 — Generic LLM completion (debug)

Endpoints (new — gap analysis features):
  POST /api/llm/chat                     — F1. AI copilot chat
  POST /api/llm/score-signal             — F2. AI signal scoring
  GET  /api/llm/performance-review       — F3. Multi-trade insights
  GET  /api/llm/behavioral-report        — F4. Behavioral bias detection
  GET  /api/llm/strategy-insights        — F5. Strategy optimization
  GET  /api/llm/market-regime            — F7. Market regime detection
  GET  /api/llm/upcoming-events          — F8. Event impact analysis
  POST /api/llm/analyze-backtest         — F10. AI backtest interpreter
  POST /api/llm/build-strategy           — F9. NL strategy builder
"""
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/llm", tags=["llm"])


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------
class SentimentRequest(BaseModel):
    symbol: str = Field(description="NSE stock symbol, e.g. RELIANCE")
    news: list[str] = Field(
        default_factory=list,
        description="List of news headlines or snippets to analyze",
    )


class CompleteRequest(BaseModel):
    prompt: str
    system: str = ""
    max_tokens: int = 2000
    temperature: float = 0.3


class ChatRequest(BaseModel):
    question: str = Field(description="Natural language question")
    mode: str = Field(default="paper", description="paper | live")
    conversation_history: list[dict] = Field(
        default_factory=list,
        description="Previous messages [{role, content}, ...]",
    )


class SignalScoreRequest(BaseModel):
    symbol: str
    strategy: str
    side: str = Field(description="BUY | SELL")
    entry_price: float
    stop_loss: float
    target: float
    original_confidence: float = Field(ge=0.0, le=1.0)
    timeframe: str = "5m"
    gap_pct: Optional[float] = None
    volume_ratio: Optional[float] = None
    scanner_rank: Optional[int] = None


class BacktestAnalysisRequest(BaseModel):
    strategy_name: str
    period_start: str = ""
    period_end: str = ""
    initial_capital: float = 100000
    final_capital: float = 100000
    total_return_pct: float = 0.0
    annualized_return_pct: float = 0.0
    total_trades: int = 0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    max_drawdown_pct: float = 0.0
    max_drawdown_duration_days: int = 0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    avg_winner_pct: float = 0.0
    avg_loser_pct: float = 0.0
    largest_win_pct: float = 0.0
    largest_loss_pct: float = 0.0
    avg_trades_per_day: float = 0.0
    winning_months: int = 0
    losing_months: int = 0
    monthly_returns: list[dict] = Field(default_factory=list)
    params: dict = Field(default_factory=dict)


class StrategyBuilderRequest(BaseModel):
    description: str = Field(
        description="Natural language strategy description, e.g. "
        "'Buy when RSI crosses below 30 and price is above VWAP'"
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.get("/daily-briefing")
async def daily_briefing() -> dict:
    """Generate or return the cached daily market briefing."""
    try:
        from backend.analysis.ai_insights import get_daily_briefing
        result = await get_daily_briefing()
        return {"status": "ok", "briefing": result.model_dump()}
    except Exception as exc:
        logger.error("Daily briefing failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


@router.post("/sentiment")
async def sentiment(request: SentimentRequest) -> dict:
    """Analyze market sentiment for a symbol."""
    if not request.symbol:
        raise HTTPException(status_code=400, detail="symbol is required")

    try:
        from backend.analysis.ai_insights import get_sentiment
        result = await get_sentiment(request.symbol, request.news)
        return {"status": "ok", "sentiment": result.model_dump()}
    except Exception as exc:
        logger.error("Sentiment analysis failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


@router.get("/trade-reviews")
async def trade_reviews(limit: int = 5) -> dict:
    """Get AI reviews for the most recent closed trades."""
    limit = min(max(limit, 1), 20)
    try:
        from backend.analysis.ai_insights import get_recent_trade_reviews
        reviews = await get_recent_trade_reviews(limit=limit)
        return {
            "status": "ok",
            "reviews": [r.model_dump() for r in reviews],
            "count": len(reviews),
        }
    except Exception as exc:
        logger.error("Trade reviews failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


@router.get("/trade-reviews/{trade_id}")
async def trade_review(trade_id: str) -> dict:
    """Get AI review for a specific trade."""
    try:
        from backend.analysis.ai_insights import get_trade_review
        result = await get_trade_review(trade_id)
        if result is None:
            raise HTTPException(status_code=404, detail=f"Trade {trade_id} not found")
        return {"status": "ok", "review": result.model_dump()}
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Trade review failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


@router.get("/usage")
async def usage() -> dict:
    """Return LLM usage statistics (today, this month, by provider)."""
    try:
        from backend.analysis.ai_insights import get_llm_usage
        stats = await get_llm_usage()
        return {"status": "ok", **stats}
    except Exception as exc:
        logger.error("Usage stats failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/complete")
async def complete(request: CompleteRequest) -> dict:
    """
    Generic LLM completion endpoint (for debugging / admin use).

    Sends a raw prompt to the active LLM provider and returns the response.
    """
    try:
        from backend.llm.factory import get_llm_client
        client = get_llm_client()
        response = await client.complete(
            prompt=request.prompt,
            system=request.system,
            max_tokens=request.max_tokens,
            temperature=request.temperature,
        )
        return {
            "status": "ok",
            "response": response.model_dump(),
        }
    except Exception as exc:
        logger.error("LLM complete failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F1 — AI Copilot / Chat
# ---------------------------------------------------------------------------
@router.post("/chat")
async def chat(request: ChatRequest) -> dict:
    """Conversational AI copilot — ask anything about your trading."""
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="question is required")

    try:
        from backend.llm.copilot import chat as copilot_chat
        result = await copilot_chat(
            question=request.question,
            mode=request.mode,
            conversation_history=request.conversation_history or None,
        )
        return {"status": "ok", "chat": result.model_dump()}
    except Exception as exc:
        logger.error("Copilot chat failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F2 — AI Signal Confidence Scoring
# ---------------------------------------------------------------------------
@router.post("/score-signal")
async def score_signal(request: SignalScoreRequest) -> dict:
    """AI-enhanced confidence scoring for a strategy signal."""
    try:
        from backend.analysis.signal_enhancer import score_signal as do_score
        result = await do_score(request.model_dump())
        return {"status": "ok", "signal_score": result.model_dump()}
    except Exception as exc:
        logger.error("Signal scoring failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F3 — Multi-Trade Performance Insights
# ---------------------------------------------------------------------------
@router.get("/performance-review")
async def performance_review(
    period: str = "last_7_days",
    mode: str = "paper",
) -> dict:
    """AI-generated performance review across multiple trades."""
    valid_periods = {"last_7_days", "last_30_days", "this_month", "all_time"}
    if period not in valid_periods:
        raise HTTPException(
            status_code=400,
            detail=f"period must be one of {valid_periods}",
        )

    try:
        from backend.analysis.performance_insights import get_performance_review
        result = await get_performance_review(period=period, mode=mode)
        return {"status": "ok", "review": result.model_dump()}
    except Exception as exc:
        logger.error("Performance review failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F4 — Behavioral Bias Detection
# ---------------------------------------------------------------------------
@router.get("/behavioral-report")
async def behavioral_report(
    period: str = "last_7_days",
    mode: str = "paper",
) -> dict:
    """Detect behavioral biases (revenge trading, FOMO, etc.) from trade history."""
    valid_periods = {"last_7_days", "last_30_days", "this_month", "all_time"}
    if period not in valid_periods:
        raise HTTPException(
            status_code=400,
            detail=f"period must be one of {valid_periods}",
        )

    try:
        from backend.analysis.behavioral_analyzer import get_behavioral_report
        result = await get_behavioral_report(period=period, mode=mode)
        return {"status": "ok", "report": result.model_dump()}
    except Exception as exc:
        logger.error("Behavioral report failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F5 — Strategy Insights & Optimization
# ---------------------------------------------------------------------------
@router.get("/strategy-insights")
async def strategy_insights(
    strategy: Optional[str] = None,
    period: str = "last_30_days",
    mode: str = "paper",
) -> dict:
    """AI-powered strategy analysis and optimization suggestions."""
    try:
        from backend.analysis.strategy_advisor import get_strategy_insights
        results = await get_strategy_insights(
            strategy_name=strategy,
            period=period,
            mode=mode,
        )
        return {
            "status": "ok",
            "insights": [r.model_dump() for r in results],
            "count": len(results),
        }
    except Exception as exc:
        logger.error("Strategy insights failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F7 — Market Regime Detection
# ---------------------------------------------------------------------------
@router.get("/market-regime")
async def market_regime() -> dict:
    """Classify the current market regime and recommend strategy adjustments."""
    try:
        from backend.analysis.regime_detector import detect_market_regime
        result = await detect_market_regime()
        return {"status": "ok", "regime": result.model_dump()}
    except Exception as exc:
        logger.error("Market regime detection failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F8 — Event Impact Analysis
# ---------------------------------------------------------------------------
@router.get("/upcoming-events")
async def upcoming_events(symbols: Optional[str] = None) -> dict:
    """Analyze upcoming events that may impact trading positions."""
    try:
        from backend.analysis.event_analyzer import get_upcoming_events
        symbol_list = symbols.split(",") if symbols else None
        results = await get_upcoming_events(symbols=symbol_list)
        return {
            "status": "ok",
            "events": [e.model_dump() for e in results],
            "count": len(results),
        }
    except Exception as exc:
        logger.error("Event analysis failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F10 — AI Backtest Interpreter
# ---------------------------------------------------------------------------
@router.post("/analyze-backtest")
async def analyze_backtest(request: BacktestAnalysisRequest) -> dict:
    """AI interpretation of backtest results with overfitting detection."""
    try:
        from backend.analysis.backtest_insights import analyze_backtest as do_analyze
        result = await do_analyze(request.model_dump())
        return {"status": "ok", "insight": result.model_dump()}
    except Exception as exc:
        logger.error("Backtest analysis failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")


# ---------------------------------------------------------------------------
# F9 — Natural Language Strategy Builder
# ---------------------------------------------------------------------------
@router.post("/build-strategy")
async def build_strategy(request: StrategyBuilderRequest) -> dict:
    """Translate a natural language strategy description into platform config."""
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="description is required")

    try:
        from backend.analysis.strategy_builder import build_strategy_from_description
        result = await build_strategy_from_description(request.description)
        return {"status": "ok", "strategy": result}
    except Exception as exc:
        logger.error("Strategy builder failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"LLM call failed: {exc}")
