"""
Quant Research REST API routes.

Endpoints for factor analysis, stat-arb pairs, ML signals,
regime rotation, and mean-reversion signals.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/quant", tags=["quant"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class FactorRankingsRequest(BaseModel):
    factor: str = Field(..., description="momentum, value, quality, or low_vol")
    stocks: list[str] = Field(..., description="List of stock symbols")
    scores: list[float] = Field(..., description="Raw factor scores (same order as stocks)")
    top_n: int = Field(20, description="Number of top stocks to return")


class CompositePortfolioRequest(BaseModel):
    stocks: list[str]
    factor_scores: dict[str, list[float]] = Field(
        ..., description="{factor_name: [score_per_stock]}"
    )
    factor_weights: dict[str, float] = Field(
        ..., description="{factor_name: weight}"
    )
    top_n: int = 20


class FindPairsRequest(BaseModel):
    symbols: list[str] = Field(..., description="Universe of symbols")
    prices: dict[str, list[float]] = Field(
        ..., description="{symbol: [price_series]}"
    )
    min_correlation: float = 0.7
    max_half_life: float = 30.0


class PairSignalRequest(BaseModel):
    prices_a: list[float]
    prices_b: list[float]
    hedge_ratio: float = 1.0
    z_entry: float = 2.0
    z_exit: float = 0.5
    lookback: int = 60


class MLFeaturesRequest(BaseModel):
    prices: list[float] = Field(..., description="Price series")
    volumes: list[float] | None = None


class MLScoreRequest(BaseModel):
    features: dict[str, float]
    bias: str = Field("neutral", description="bullish, bearish, neutral")


# ---------------------------------------------------------------------------
# Factor endpoints
# ---------------------------------------------------------------------------
@router.post("/factor-rankings")
async def factor_rankings(body: FactorRankingsRequest) -> dict:
    """Rank stocks by a single factor."""
    try:
        ranked = list(zip(body.stocks, body.scores))
        if body.factor == "low_vol":
            ranked.sort(key=lambda x: x[1])  # lower vol = better
        else:
            ranked.sort(key=lambda x: x[1], reverse=True)

        top = ranked[:body.top_n]
        return {
            "status": "ok",
            "factor": body.factor,
            "rankings": [{"symbol": s, "score": round(sc, 4)} for s, sc in top],
            "total": len(body.stocks),
        }
    except Exception as exc:
        logger.error("Factor rankings failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Factor rankings failed: {exc}")


@router.post("/composite-portfolio")
async def composite_portfolio(body: CompositePortfolioRequest) -> dict:
    """Multi-factor portfolio construction."""
    from backend.quant.factors.factor_portfolio import build_composite_scores, select_top_n

    try:
        composites = build_composite_scores(
            body.stocks, body.factor_scores, body.factor_weights,
        )
        selected = select_top_n(composites, body.top_n)
        return {
            "status": "ok",
            "portfolio": selected,
            "scores": [{"symbol": s, "score": round(sc, 4)} for s, sc in composites[:body.top_n]],
            "total_universe": len(body.stocks),
        }
    except Exception as exc:
        logger.error("Composite portfolio failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Composite portfolio failed: {exc}")


# ---------------------------------------------------------------------------
# Stat-arb endpoints
# ---------------------------------------------------------------------------
@router.post("/find-pairs")
async def find_pairs(body: FindPairsRequest) -> dict:
    """Find cointegrated stat-arb pairs."""
    from backend.quant.stat_arb.cointegration import (
        compute_correlation, compute_hedge_ratio, check_spread_stationarity,
    )
    from backend.quant.stat_arb.half_life import compute_half_life, is_fast_reverting

    try:
        pairs = []
        symbols = body.symbols
        for i in range(len(symbols)):
            for j in range(i + 1, len(symbols)):
                a, b = symbols[i], symbols[j]
                pa = body.prices.get(a, [])
                pb = body.prices.get(b, [])
                if not pa or not pb or len(pa) != len(pb):
                    continue
                corr = compute_correlation(pa, pb)
                if corr < body.min_correlation:
                    continue
                hr = compute_hedge_ratio(pa, pb)
                spread = [pa[k] - hr * pb[k] for k in range(len(pa))]
                stationary = check_spread_stationarity(spread)
                if not stationary:
                    continue
                hl = compute_half_life(spread)
                if hl > body.max_half_life:
                    continue
                pairs.append({
                    "symbol_a": a,
                    "symbol_b": b,
                    "correlation": round(corr, 4),
                    "hedge_ratio": round(hr, 4),
                    "half_life": round(hl, 2),
                    "is_fast_reverting": is_fast_reverting(hl),
                })
        return {"status": "ok", "pairs": pairs, "total_found": len(pairs)}
    except Exception as exc:
        logger.error("Find pairs failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Find pairs failed: {exc}")


@router.post("/pair-signal")
async def pair_signal(body: PairSignalRequest) -> dict:
    """Generate signal for a stat-arb pair."""
    from backend.quant.stat_arb.pairs_trader import compute_zscore, generate_pair_signal
    from backend.quant.stat_arb.cointegration import compute_hedge_ratio

    try:
        spread = [
            body.prices_a[i] - body.hedge_ratio * body.prices_b[i]
            for i in range(min(len(body.prices_a), len(body.prices_b)))
        ]
        zscore = compute_zscore(spread, body.lookback)
        signal = generate_pair_signal(zscore, body.z_entry, body.z_exit)
        return {
            "status": "ok",
            "zscore": round(zscore, 4),
            "signal": signal,
            "hedge_ratio": body.hedge_ratio,
        }
    except Exception as exc:
        logger.error("Pair signal failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Pair signal failed: {exc}")


# ---------------------------------------------------------------------------
# Regime rotation endpoints
# ---------------------------------------------------------------------------
@router.get("/regime-factors")
async def regime_factors(
    regime: str = Query(..., description="trending_up, trending_down, ranging, volatile"),
    vix: float = Query(15.0, description="India VIX value"),
) -> dict:
    """Active factors for a given regime."""
    from backend.quant.regime_rotation import get_active_factors, get_factor_weights

    try:
        factors = get_active_factors(regime, vix)
        weights = get_factor_weights(regime, vix)
        return {"status": "ok", "regime": regime, "vix": vix, "factors": factors, "weights": weights}
    except Exception as exc:
        logger.error("Regime factors failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Regime factors failed: {exc}")


@router.get("/rebalance-check")
async def rebalance_check(
    current_regime: str = Query(...),
    previous_regime: str = Query(...),
    current_vix: float = Query(...),
    previous_vix: float = Query(...),
) -> dict:
    """Check if rebalance is needed based on regime change."""
    from backend.quant.regime_rotation import should_rebalance

    try:
        needed = should_rebalance(current_regime, previous_regime, current_vix, previous_vix)
        return {"status": "ok", "rebalance_needed": needed}
    except Exception as exc:
        logger.error("Rebalance check failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Rebalance check failed: {exc}")


# ---------------------------------------------------------------------------
# ML endpoints
# ---------------------------------------------------------------------------
@router.post("/ml-features")
async def ml_features(body: MLFeaturesRequest) -> dict:
    """Compute ML features from price data."""
    from backend.quant.ml.feature_engineer import compute_features

    try:
        features = compute_features(body.prices)
        return {"status": "ok", "features": features}
    except Exception as exc:
        logger.error("ML features failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"ML features failed: {exc}")


@router.post("/ml-score")
async def ml_score(body: MLScoreRequest) -> dict:
    """Score ML features for actionability."""
    from backend.quant.ml.signal_scorer import score_features, is_actionable

    try:
        score = score_features(body.features, body.bias)
        actionable = is_actionable(score)
        return {
            "status": "ok",
            "score": score,
            "actionable": actionable,
            "bias": body.bias,
        }
    except Exception as exc:
        logger.error("ML score failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"ML score failed: {exc}")


# ---------------------------------------------------------------------------
# Mean reversion endpoints
# ---------------------------------------------------------------------------
@router.get("/mean-reversion/rsi")
async def mean_reversion_rsi(
    rsi: float = Query(..., description="Current RSI(14)"),
    return_52w: float = Query(..., description="52-week return as fraction"),
    side: str = Query("buy", description="buy or sell"),
) -> dict:
    """RSI extreme buy/sell signal."""
    from backend.quant.mean_reversion import check_rsi_extreme_buy, check_rsi_extreme_sell

    try:
        if side == "buy":
            triggered, reason = check_rsi_extreme_buy(rsi, return_52w)
        else:
            triggered, reason = check_rsi_extreme_sell(rsi, return_52w)
        return {"status": "ok", "signal": triggered, "reason": reason, "side": side}
    except Exception as exc:
        logger.error("RSI signal failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"RSI signal failed: {exc}")


@router.get("/mean-reversion/bb")
async def mean_reversion_bb(
    price: float = Query(...),
    lower_bb: float = Query(...),
    middle_bb: float = Query(...),
    volume: int = Query(...),
    avg_volume: float = Query(...),
) -> dict:
    """Bollinger reversion signal."""
    from backend.quant.mean_reversion import check_bollinger_reversion

    try:
        triggered, reason = check_bollinger_reversion(price, lower_bb, middle_bb, volume, avg_volume)
        return {"status": "ok", "signal": triggered, "reason": reason}
    except Exception as exc:
        logger.error("Bollinger signal failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Bollinger signal failed: {exc}")


@router.get("/mean-reversion/gap")
async def mean_reversion_gap(
    current_price: float = Query(...),
    prev_close: float = Query(...),
    sector_change_pct: float = Query(0.0),
) -> dict:
    """Gap fill signal."""
    from backend.quant.mean_reversion import check_gap_fill

    try:
        triggered, details = check_gap_fill(current_price, prev_close, sector_change_pct)
        return {"status": "ok", "signal": triggered, "details": details}
    except Exception as exc:
        logger.error("Gap fill signal failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Gap fill signal failed: {exc}")
