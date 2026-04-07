"""
F&O REST API routes.

Endpoints for strategy selection, Greeks, IV analysis, options chain,
strike selection, expiry management, futures sizing, and risk validation.
"""
from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/fo", tags=["fo"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class PortfolioGreeksRequest(BaseModel):
    positions: list[dict] = Field(
        ..., description="List of position dicts with spot/strike/dte/iv/type/lots fields"
    )


class RiskValidateRequest(BaseModel):
    strategy_name: str
    symbol: str
    expiry: str  # ISO date
    iv_rank: float = 50.0
    required_margin: float = 0.0
    is_overnight: bool = False


class ChainRow(BaseModel):
    strike: float
    ce_oi: int = 0
    pe_oi: int = 0
    ce_volume: int = 0
    pe_volume: int = 0
    ce_iv: float = 0.0
    pe_iv: float = 0.0
    ce_ltp: float = 0.0
    pe_ltp: float = 0.0


class ChainAnalysisRequest(BaseModel):
    chain: list[ChainRow]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.get("/strategy-picker")
async def strategy_picker(
    regime: str = Query(..., description="trending_up, trending_down, ranging, volatile"),
    vix: float = Query(..., description="India VIX value"),
    bias: str = Query("neutral", description="bullish, bearish, neutral, hedge"),
) -> dict:
    """Select F&O strategy by regime/VIX/bias."""
    from backend.fo.strategy_selector import select_strategy, get_strategy_spec

    try:
        name = select_strategy(regime, vix, bias)
        if not name:
            return {"status": "ok", "strategy": None, "message": "No matching strategy found"}
        spec = get_strategy_spec(name)
        return {"status": "ok", "strategy": name, "spec": spec}
    except Exception as exc:
        logger.error("Strategy picker failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Strategy selection failed: {exc}")


@router.get("/strategy-spec/{name}")
async def strategy_spec(name: str) -> dict:
    """Get full strategy specification + legs."""
    from backend.fo.strategy_selector import get_strategy_spec

    spec = get_strategy_spec(name)
    if not spec:
        raise HTTPException(404, f"Strategy '{name}' not found")
    return {"status": "ok", "name": name, "spec": spec}


@router.get("/greeks")
async def greeks(
    spot: float = Query(..., description="Underlying spot price"),
    strike: float = Query(..., description="Option strike price"),
    dte: int = Query(..., description="Days to expiry"),
    iv: float = Query(..., description="Implied volatility (e.g. 0.20 for 20%)"),
    option_type: str = Query("CE", description="CE or PE"),
    risk_free_rate: float = Query(0.065, description="Annual risk-free rate"),
    lot_size: int = Query(1, description="Contract lot size"),
) -> dict:
    """Compute Greeks for a single option."""
    from backend.fo.greeks_engine import compute_greeks

    try:
        g = compute_greeks(spot, strike, dte, iv, option_type, risk_free_rate, lot_size)
        return {"status": "ok", "greeks": g.to_dict()}
    except Exception as exc:
        logger.error("Greeks computation failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Greeks computation failed: {exc}")


@router.post("/portfolio-greeks")
async def portfolio_greeks(body: PortfolioGreeksRequest) -> dict:
    """Aggregate Greeks across multiple positions."""
    from backend.fo.greeks_engine import compute_greeks

    try:
        results = []
        total = {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}
        for pos in body.positions:
            g = compute_greeks(
                spot=pos["spot"],
                strike=pos["strike"],
                dte=pos["dte"],
                iv=pos["iv"],
                option_type=pos.get("type", "CE"),
                lot_size=pos.get("lots", 1),
            )
            gd = g.to_dict()
            multiplier = -1.0 if pos.get("action", "BUY") == "SELL" else 1.0
            for k in total:
                total[k] += gd[k] * multiplier
            results.append(gd)

        total = {k: round(v, 4) for k, v in total.items()}
        return {"status": "ok", "per_leg": results, "portfolio": total}
    except Exception as exc:
        logger.error("Portfolio Greeks failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Portfolio Greeks failed: {exc}")


@router.get("/iv-analysis")
async def iv_analysis(
    current_iv: float = Query(..., description="Current implied volatility"),
    iv_high_52w: float = Query(..., description="52-week IV high"),
    iv_low_52w: float = Query(..., description="52-week IV low"),
) -> dict:
    """IV rank, percentile, regime, bias recommendation."""
    from backend.fo.iv_calculator import compute_iv_rank, iv_regime
    from backend.fo.iv_calculator import recommend_bias

    try:
        rank = compute_iv_rank(current_iv, iv_high_52w, iv_low_52w)
        regime = iv_regime(rank)
        bias = recommend_bias(rank)
        return {
            "status": "ok",
            "iv_rank": rank,
            "regime": regime,
            "bias": bias,
            "current_iv": current_iv,
            "iv_high_52w": iv_high_52w,
            "iv_low_52w": iv_low_52w,
        }
    except Exception as exc:
        logger.error("IV analysis failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"IV analysis failed: {exc}")


@router.get("/strike")
async def strike(
    spot_price: float = Query(..., description="Current spot price"),
    expiry_date: str = Query(..., description="Expiry date ISO format"),
    option_type: str = Query("CE", description="CE or PE"),
    position: str = Query("ATM", description="ATM, ATM+1, OTM+2, etc."),
    symbol: str = Query("NIFTY", description="Underlying symbol"),
) -> dict:
    """Select strike for given params."""
    from backend.fo.strike_selector import select_strike

    try:
        exp = date.fromisoformat(expiry_date)
        s = select_strike(spot_price, exp, option_type, position, symbol)
        return {"status": "ok", "strike": s, "position": position, "symbol": symbol}
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        logger.error("Strike selection failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Strike selection failed: {exc}")


@router.get("/strike-range")
async def strike_range(
    spot_price: float = Query(..., description="Current spot price"),
    symbol: str = Query("NIFTY", description="Underlying symbol"),
    num_strikes: int = Query(5, description="Strikes above and below ATM"),
) -> dict:
    """Range of strikes centered on ATM."""
    from backend.fo.strike_selector import get_strike_range, get_atm_strike

    try:
        atm = get_atm_strike(spot_price, symbol)
        strikes = get_strike_range(spot_price, symbol, num_strikes)
        return {"status": "ok", "atm": atm, "strikes": strikes, "symbol": symbol}
    except Exception as exc:
        logger.error("Strike range failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Strike range failed: {exc}")


@router.get("/expiry")
async def expiry(
    symbol: str = Query("NIFTY", description="NIFTY, BANKNIFTY, or FINNIFTY"),
) -> dict:
    """Next weekly/monthly expiry + DTE."""
    from backend.fo.expiry_manager import (
        get_next_weekly_expiry, get_next_monthly_expiry, compute_dte,
    )

    try:
        weekly = get_next_weekly_expiry(symbol)
        monthly = get_next_monthly_expiry()
        return {
            "status": "ok",
            "weekly_expiry": weekly.isoformat(),
            "weekly_dte": compute_dte(weekly),
            "monthly_expiry": monthly.isoformat(),
            "monthly_dte": compute_dte(monthly),
            "symbol": symbol,
        }
    except Exception as exc:
        logger.error("Expiry lookup failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Expiry lookup failed: {exc}")


@router.get("/futures-size")
async def futures_size(
    fo_capital: float = Query(..., description="F&O bucket capital"),
    spot_price: float = Query(..., description="Current spot price"),
    symbol: str = Query(..., description="Underlying symbol"),
    max_lots: int | None = Query(None, description="Override max lots"),
) -> dict:
    """Compute futures position size."""
    from backend.fo.futures_manager import compute_futures_size

    try:
        result = compute_futures_size(fo_capital, spot_price, symbol, max_lots)
        return {"status": "ok", **result}
    except Exception as exc:
        logger.error("Futures sizing failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Futures sizing failed: {exc}")


@router.get("/basis")
async def basis(
    spot: float = Query(..., description="Spot price"),
    futures: float = Query(..., description="Futures price"),
) -> dict:
    """Futures basis (contango/backwardation)."""
    from backend.fo.futures_manager import compute_basis

    try:
        result = compute_basis(spot, futures)
        return {"status": "ok", **result}
    except Exception as exc:
        logger.error("Basis computation failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Basis computation failed: {exc}")


@router.post("/risk-validate")
async def risk_validate(body: RiskValidateRequest) -> dict:
    """Validate a new F&O position against risk rules."""
    from backend.fo.fo_risk_manager import FoRiskManager

    try:
        exp = date.fromisoformat(body.expiry)
        rm = FoRiskManager()
        verdict = rm.validate_new_position(
            strategy_name=body.strategy_name,
            symbol=body.symbol,
            expiry=exp,
            iv_rank=body.iv_rank,
            required_margin=body.required_margin,
            is_overnight=body.is_overnight,
        )
        return {
            "status": "ok",
            "approved": verdict.approved,
            "reason": verdict.reason,
            "alerts": verdict.alerts,
        }
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        logger.error("Risk validation failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Risk validation failed: {exc}")


@router.post("/chain-analysis")
async def chain_analysis(body: ChainAnalysisRequest) -> dict:
    """Analyze options chain: PCR, max pain, support/resistance, IV skew."""
    from backend.fo.options_chain import analyze_chain
    from backend.fo.models import OptionsChainRow

    try:
        chain = [
            OptionsChainRow(
                strike=r.strike,
                ce_oi=r.ce_oi,
                pe_oi=r.pe_oi,
                ce_volume=r.ce_volume,
                pe_volume=r.pe_volume,
                ce_iv=r.ce_iv,
                pe_iv=r.pe_iv,
                ce_ltp=r.ce_ltp,
                pe_ltp=r.pe_ltp,
            )
            for r in body.chain
        ]
        result = analyze_chain(chain)
        return {"status": "ok", **result.to_dict()}
    except Exception as exc:
        logger.error("Chain analysis failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Chain analysis failed: {exc}")
