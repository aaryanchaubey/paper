"""
Long-Term Research REST API (POC 7).

GET  /api/research/fundamentals/{symbol}     — Stock fundamentals + scores
GET  /api/research/fundamentals/compare      — Compare multiple stocks
GET  /api/research/sectors                    — Sector rotation analysis
GET  /api/research/screener                  — Run stock screener with filters
GET  /api/research/screener/presets          — List preset screener profiles
POST /api/research/screener/custom           — Run screener with custom criteria
GET  /api/research/watchlist                 — Research-scored watchlist
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.security.auth import require_auth

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/research", tags=["research"])


@router.get("/fundamentals/{symbol}")
async def get_stock_fundamentals(
    symbol: str,
    user: dict = Depends(require_auth),
) -> dict:
    """Get fundamental analysis for a single stock."""
    from backend.research.fundamentals import get_fundamentals
    try:
        data = await get_fundamentals(symbol)
        return {"status": "ok", "fundamentals": data.to_dict()}
    except Exception as exc:
        logger.error("Fundamentals fetch failed for %s: %s", symbol, exc)
        raise HTTPException(502, f"Failed to fetch fundamentals: {exc}")


@router.get("/fundamentals/compare")
async def compare_fundamentals(
    symbols: str = Query(..., description="Comma-separated symbols, e.g. RELIANCE,TCS,INFY"),
    user: dict = Depends(require_auth),
) -> dict:
    """Compare fundamentals of multiple stocks side by side."""
    from backend.research.fundamentals import get_fundamentals_batch

    symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if len(symbol_list) < 2:
        raise HTTPException(400, "At least 2 symbols required for comparison")
    if len(symbol_list) > 10:
        raise HTTPException(400, "Maximum 10 symbols for comparison")

    results = await get_fundamentals_batch(symbol_list)
    return {
        "status": "ok",
        "stocks": [r.to_dict() for r in results],
        "count": len(results),
    }


@router.get("/sectors")
async def sector_rotation(user: dict = Depends(require_auth)) -> dict:
    """Get sector rotation analysis — relative strength vs Nifty 50."""
    from backend.research.sector_rotation import get_sector_rotation

    try:
        sectors = await get_sector_rotation()
        return {
            "status": "ok",
            "sectors": [s.to_dict() for s in sectors],
            "leading": [s.name for s in sectors if s.quadrant == "Leading"],
            "improving": [s.name for s in sectors if s.quadrant == "Improving"],
            "weakening": [s.name for s in sectors if s.quadrant == "Weakening"],
            "lagging": [s.name for s in sectors if s.quadrant == "Lagging"],
        }
    except Exception as exc:
        logger.error("Sector rotation failed: %s", exc)
        raise HTTPException(502, f"Sector analysis failed: {exc}")


@router.get("/screener/presets")
async def screener_presets(user: dict = Depends(require_auth)) -> dict:
    """List available preset screener profiles."""
    from backend.research.screener import SCREENER_PRESETS

    return {
        "presets": [
            {
                "id": name,
                "name": name.replace("_", " ").title(),
                "description": {
                    "value_picks": "Undervalued stocks with low PE, high dividend, decent ROE",
                    "quality_growth": "Quality companies with strong margins and revenue growth",
                    "momentum_leaders": "Stocks near 52W high with bullish RSI and above 200 EMA",
                    "oversold_value": "Oversold (RSI<35) stocks with reasonable valuations",
                    "dividend_income": "High dividend yield stocks with strong balance sheets",
                }.get(name, ""),
            }
            for name in SCREENER_PRESETS
        ],
    }


@router.get("/screener")
async def run_preset_screener(
    preset: str = Query("quality_growth", description="Preset name"),
    limit: int = Query(20, ge=1, le=50),
    user: dict = Depends(require_auth),
) -> dict:
    """Run a preset stock screener."""
    from backend.research.screener import SCREENER_PRESETS, run_screener

    criteria = SCREENER_PRESETS.get(preset)
    if criteria is None:
        raise HTTPException(400, f"Unknown preset: {preset}. Options: {list(SCREENER_PRESETS)}")

    try:
        results = await run_screener(criteria)
        return {
            "status": "ok",
            "preset": preset,
            "results": [r.to_dict() for r in results[:limit]],
            "total_matches": len(results),
        }
    except Exception as exc:
        logger.error("Screener failed: %s", exc)
        raise HTTPException(502, f"Screener failed: {exc}")


class CustomScreenerRequest(BaseModel):
    max_pe: Optional[float] = None
    max_pb: Optional[float] = None
    min_dividend_yield: Optional[float] = None
    min_roe: Optional[float] = None
    min_net_margin: Optional[float] = None
    max_debt_to_equity: Optional[float] = None
    min_revenue_growth: Optional[float] = None
    min_earnings_growth: Optional[float] = None
    rsi_min: Optional[float] = None
    rsi_max: Optional[float] = None
    near_52w_high_pct: Optional[float] = None
    above_ema_200: Optional[bool] = None
    sectors: Optional[list[str]] = None
    market_cap_category: Optional[str] = None
    sort_by: str = "composite_score"
    limit: int = 20


@router.post("/screener/custom")
async def run_custom_screener(
    body: CustomScreenerRequest,
    user: dict = Depends(require_auth),
) -> dict:
    """Run stock screener with custom filter criteria."""
    from backend.research.screener import ScreenerCriteria, run_screener

    criteria = ScreenerCriteria(
        max_pe=body.max_pe,
        max_pb=body.max_pb,
        min_dividend_yield=body.min_dividend_yield,
        min_roe=body.min_roe,
        min_net_margin=body.min_net_margin,
        max_debt_to_equity=body.max_debt_to_equity,
        min_revenue_growth=body.min_revenue_growth,
        min_earnings_growth=body.min_earnings_growth,
        rsi_min=body.rsi_min,
        rsi_max=body.rsi_max,
        near_52w_high_pct=body.near_52w_high_pct,
        above_ema_200=body.above_ema_200,
        sectors=body.sectors,
        market_cap_category=body.market_cap_category,
        sort_by=body.sort_by,
    )

    try:
        results = await run_screener(criteria)
        return {
            "status": "ok",
            "results": [r.to_dict() for r in results[:body.limit]],
            "total_matches": len(results),
            "criteria_applied": {k: v for k, v in body.model_dump().items() if v is not None and k not in ("sort_by", "limit")},
        }
    except Exception as exc:
        logger.error("Custom screener failed: %s", exc)
        raise HTTPException(502, f"Screener failed: {exc}")


@router.get("/watchlist")
async def research_watchlist(
    limit: int = Query(20, ge=1, le=50),
    user: dict = Depends(require_auth),
) -> dict:
    """
    Get a research-scored watchlist — top stocks from Nifty 100 ranked by
    composite fundamental+technical score.

    Combines: value score (30%) + quality score (40%) + growth score (30%).
    """
    from backend.research.fundamentals import get_fundamentals_batch
    from backend.data.scanner import NIFTY_100

    try:
        results = await get_fundamentals_batch(NIFTY_100[:50])
        # Sort by composite score
        results.sort(key=lambda x: x.composite_score, reverse=True)

        return {
            "status": "ok",
            "watchlist": [
                {
                    "symbol": r.symbol,
                    "name": r.name,
                    "sector": r.sector,
                    "price": r.price,
                    "composite_score": r.composite_score,
                    "value_score": r.value_score,
                    "quality_score": r.quality_score,
                    "growth_score": r.growth_score,
                    "pe_ratio": r.pe_ratio,
                    "roe": r.roe,
                    "market_cap_category": r.market_cap_category,
                    "from_52w_high_pct": r.from_52w_high_pct,
                }
                for r in results[:limit]
            ],
            "total_scored": len(results),
        }
    except Exception as exc:
        logger.error("Watchlist generation failed: %s", exc)
        raise HTTPException(502, f"Watchlist failed: {exc}")
