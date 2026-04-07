"""
Phase 7 — Intelligence REST endpoints.

Exposes LLM-powered strategy advice, trade review, risk reporting,
data summarization, signal resolution, and budget monitoring.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/intelligence", tags=["intelligence"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class StrategyAdviceRequest(BaseModel):
    regime: str  # bullish, bearish, sideways, volatile
    vix: float
    trend: str  # uptrend, downtrend, ranging
    portfolio_summary: str = "100% cash"
    constraints: str = "Max 5% per position, intraday only"
    available_strategies: list[str] | None = None


class TradeReviewRequest(BaseModel):
    trades: list[dict]
    count: int = 10


class RiskReportRequest(BaseModel):
    capital: float = 0
    positions_count: int = 0
    day_pnl: float = 0
    max_dd: float = 0
    var95: float = 0
    sharpe: float = 0
    top_sector: str = "N/A"
    sector_pct: float = 0
    cb_state: str = "inactive"


class SymbolSummaryRequest(BaseModel):
    symbol: str
    price: float = 0
    change_pct: float = 0


class SignalResolveRequest(BaseModel):
    symbol: str
    price: float
    signals: list[dict]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/strategy-advice")
async def strategy_advice(req: StrategyAdviceRequest):
    """Get LLM strategy recommendation based on market context."""
    from backend.intelligence.strategy_advisor import StrategyAdvisor

    advisor = StrategyAdvisor()
    result = await advisor.recommend(
        regime=req.regime,
        vix=req.vix,
        trend=req.trend,
        portfolio_summary=req.portfolio_summary,
        constraints=req.constraints,
        available_strategies=req.available_strategies,
    )
    if result is None:
        raise HTTPException(503, "LLM budget exhausted or service unavailable")
    return result


@router.post("/trade-review")
async def trade_review(req: TradeReviewRequest):
    """Get LLM analysis of recent trades."""
    from backend.intelligence.trade_reviewer import TradeReviewer

    reviewer = TradeReviewer()
    result = await reviewer.review_recent_trades(req.trades, req.count)
    if result is None:
        raise HTTPException(503, "LLM budget exhausted or no trades to review")
    return result


@router.post("/risk-report")
async def risk_report(req: RiskReportRequest):
    """Generate natural language risk summary."""
    from backend.intelligence.risk_narrator import RiskNarrator

    narrator = RiskNarrator()
    result = await narrator.generate_daily_report(req.model_dump())
    if result is None:
        raise HTTPException(503, "LLM budget exhausted or service unavailable")
    return result


@router.post("/summarize-data")
async def summarize_data(req: SymbolSummaryRequest):
    """Compress symbol data into token-efficient text summary."""
    from backend.intelligence.data_summarizer import DataSummarizer

    summarizer = DataSummarizer()
    summary = summarizer.summarize_symbol(
        symbol=req.symbol,
        df=None,  # No DataFrame from API — uses quote only
        quote={"price": req.price, "change_pct": req.change_pct},
    )
    return {"symbol": req.symbol, "summary": summary}


@router.post("/resolve-signals")
async def resolve_signals(req: SignalResolveRequest):
    """Resolve conflicting scanner signals using LLM."""
    from backend.intelligence.signal_resolver import SignalResolver

    resolver = SignalResolver()
    result = await resolver.resolve(req.symbol, req.price, req.signals)
    if result is None:
        raise HTTPException(503, "LLM budget exhausted or no signals to resolve")
    return result


@router.get("/budget")
async def get_budget():
    """Return current LLM budget status."""
    from backend.intelligence.llm_analyst import LLMAnalyst

    analyst = LLMAnalyst()
    return await analyst.get_budget_status()
