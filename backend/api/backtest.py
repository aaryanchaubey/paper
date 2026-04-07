"""
Backtesting REST API routes.

POST /api/backtest/run          — Run a backtest
GET  /api/backtest/results/{id} — Fetch stored results (in-memory cache)
GET  /api/backtest/history      — List past backtests
POST /api/backtest/report       — Generate full backtest report (POC 08)
POST /api/backtest/monte-carlo  — Run Monte Carlo simulation
POST /api/backtest/walk-forward — Generate walk-forward windows
POST /api/backtest/approval     — Run approval gate check
GET  /api/backtest/cost-estimate — Estimate trade costs
POST /api/backtest/overfitting-check — Run overfitting detection
"""
from __future__ import annotations

import logging
import uuid
from collections import OrderedDict
from dataclasses import asdict
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.core.backtester import Backtester

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/backtest", tags=["backtest"])

# In-memory cache for backtest results (LRU, max 50)
_results_cache: OrderedDict[str, dict] = OrderedDict()
MAX_CACHED_RESULTS = 50


class BacktestRequest(BaseModel):
    strategy: str  # orb, vwap, momentum
    symbols: list[str] = ["RELIANCE", "TCS", "HDFCBANK"]
    start_date: str | None = None  # ISO date, defaults to 30 days ago
    end_date: str | None = None  # ISO date, defaults to today
    initial_capital: float = 100_000
    slippage_pct: float = 0.02  # percentage
    params: dict | None = None  # strategy param overrides


@router.post("/run")
async def run_backtest(body: BacktestRequest) -> dict:
    start = body.start_date or (date.today() - timedelta(days=30)).isoformat()
    end = body.end_date or date.today().isoformat()

    try:
        bt = Backtester(
            strategy_name=body.strategy,
            symbols=body.symbols,
            start_date=start,
            end_date=end,
            initial_capital=body.initial_capital,
            slippage_pct=body.slippage_pct,
            params=body.params,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    result = await bt.run()
    result_dict = asdict(result)

    # Cache with unique ID
    result_id = uuid.uuid4().hex[:12]
    result_dict["id"] = result_id

    _results_cache[result_id] = result_dict
    if len(_results_cache) > MAX_CACHED_RESULTS:
        _results_cache.popitem(last=False)

    return result_dict


@router.get("/results/{result_id}")
async def get_backtest_result(result_id: str) -> dict:
    result = _results_cache.get(result_id)
    if result is None:
        raise HTTPException(404, f"Backtest result {result_id} not found or expired")
    return result


@router.get("/history")
async def backtest_history() -> list[dict]:
    """Return summary of all cached backtest results (most recent first)."""
    summaries = []
    for rid, r in reversed(_results_cache.items()):
        summaries.append({
            "id": rid,
            "strategy": r.get("strategy"),
            "symbols": r.get("symbols"),
            "period": r.get("period"),
            "total_trades": r.get("total_trades"),
            "total_pnl": r.get("total_pnl"),
            "win_rate": r.get("win_rate"),
            "sharpe_ratio": r.get("sharpe_ratio"),
            "max_drawdown_pct": r.get("max_drawdown_pct"),
        })
    return summaries


# ---------------------------------------------------------------------------
# POC 08 — Advanced Backtest Endpoints
# ---------------------------------------------------------------------------
class ReportRequest(BaseModel):
    strategy_name: str
    trades: list[dict] = Field(..., description="List of trade dicts with symbol/side/entry_price/exit_price/quantity/return_pct fields")
    initial_capital: float = 1_000_000
    mc_simulations: int = 10000
    mc_trades: int = 252
    benchmark_return_pct: float = 0.0
    num_params: int = 3
    sharpe_grid: list[float] | None = None


class MonteCarloRequest(BaseModel):
    trade_returns: list[float] = Field(..., description="Per-trade return fractions")
    num_simulations: int = 10000
    num_trades: int = 252
    starting_capital: float = 10000.0
    seed: int | None = None


class WalkForwardRequest(BaseModel):
    data_start: str  # ISO date
    data_end: str    # ISO date
    train_months: int | None = None
    test_months: int | None = None
    step_months: int | None = None


class ApprovalRequest(BaseModel):
    metrics: dict = Field(..., description="Metrics dict for approval gate check")


class OverfittingRequest(BaseModel):
    is_sharpe: float
    oos_sharpe: float
    num_params: int = 3
    num_trades: int = 100
    sharpe_grid: list[float] | None = None


@router.post("/report")
async def generate_report(body: ReportRequest) -> dict:
    """Generate full backtest report (POC 08) with approval verdict."""
    from backend.backtest.models import TradeResult
    from backend.backtest.reporter import generate_report as _generate_report

    try:
        trades = [
            TradeResult(
                symbol=t.get("symbol", ""),
                side=t.get("side", "BUY"),
                entry_price=t.get("entry_price", 0),
                exit_price=t.get("exit_price", 0),
                quantity=t.get("quantity", 0),
                entry_date=date.fromisoformat(t["entry_date"]) if t.get("entry_date") else None,
                exit_date=date.fromisoformat(t["exit_date"]) if t.get("exit_date") else None,
                gross_pnl=t.get("gross_pnl", 0),
                total_cost=t.get("total_cost", 0),
                net_pnl=t.get("net_pnl", 0),
                return_pct=t.get("return_pct", 0),
                holding_days=t.get("holding_days", 0),
                exit_reason=t.get("exit_reason", ""),
            )
            for t in body.trades
        ]
        report = _generate_report(
            strategy_name=body.strategy_name,
            trades=trades,
            initial_capital=body.initial_capital,
            mc_simulations=body.mc_simulations,
            mc_trades=body.mc_trades,
            benchmark_return_pct=body.benchmark_return_pct,
            num_params=body.num_params,
            sharpe_grid=body.sharpe_grid,
        )
        return {"status": "ok", "report": report.to_dict()}
    except Exception as exc:
        logger.error("Report generation failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Report generation failed: {exc}")


@router.post("/monte-carlo")
async def monte_carlo(body: MonteCarloRequest) -> dict:
    """Run Monte Carlo simulation on trade returns."""
    from backend.backtest.monte_carlo import run_monte_carlo, compute_max_drawdown_distribution

    try:
        result = run_monte_carlo(
            body.trade_returns,
            num_simulations=body.num_simulations,
            num_trades=body.num_trades,
            starting_capital=body.starting_capital,
            seed=body.seed,
        )
        dd_dist = compute_max_drawdown_distribution(
            body.trade_returns,
            num_simulations=min(body.num_simulations, 5000),
            num_trades=body.num_trades,
            seed=body.seed,
        )
        return {
            "status": "ok",
            "monte_carlo": result.to_dict(),
            "drawdown_distribution": dd_dist,
        }
    except Exception as exc:
        logger.error("Monte Carlo failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Monte Carlo simulation failed: {exc}")


@router.post("/walk-forward")
async def walk_forward(body: WalkForwardRequest) -> dict:
    """Generate walk-forward windows."""
    from backend.backtest.walk_forward import generate_windows, classify_wfe

    try:
        start = date.fromisoformat(body.data_start)
        end = date.fromisoformat(body.data_end)
        windows = generate_windows(
            start, end,
            train_months=body.train_months,
            test_months=body.test_months,
            step_months=body.step_months,
        )
        return {
            "status": "ok",
            "windows": [
                {
                    "window_id": w.window_id,
                    "train_start": w.train_start.isoformat(),
                    "train_end": w.train_end.isoformat(),
                    "test_start": w.test_start.isoformat(),
                    "test_end": w.test_end.isoformat(),
                }
                for w in windows
            ],
            "total_windows": len(windows),
        }
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        logger.error("Walk-forward failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Walk-forward failed: {exc}")


@router.post("/approval")
async def approval(body: ApprovalRequest) -> dict:
    """Run approval gate check against metrics."""
    from backend.backtest.approval_gate import get_approval_summary

    try:
        summary = get_approval_summary(body.metrics)
        return {"status": "ok", **summary}
    except Exception as exc:
        logger.error("Approval gate failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Approval gate failed: {exc}")


@router.get("/cost-estimate")
async def cost_estimate(
    entry_price: float = Query(..., description="Entry price"),
    exit_price: float = Query(..., description="Exit price"),
    quantity: int = Query(100, description="Number of shares"),
    trade_type: str = Query("intraday", description="intraday, delivery, or fo"),
) -> dict:
    """Estimate trade costs (Indian market)."""
    from backend.backtest.cost_model import compute_trade_costs

    try:
        costs = compute_trade_costs(entry_price, exit_price, quantity, trade_type)
        return {"status": "ok", **costs}
    except Exception as exc:
        logger.error("Cost estimate failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Cost estimate failed: {exc}")


@router.post("/overfitting-check")
async def overfitting_check(body: OverfittingRequest) -> dict:
    """Run overfitting detection."""
    from backend.backtest.overfitting_detector import (
        detect_overfitting, compute_parameter_sensitivity,
        compute_degrees_of_freedom_ratio, combined_overfitting_score,
    )

    try:
        risk = detect_overfitting(
            body.is_sharpe, body.oos_sharpe, body.num_params, body.num_trades,
        )
        dof_label, dof_ratio = compute_degrees_of_freedom_ratio(body.num_params, body.num_trades)

        param_sens = "unknown"
        param_cv = 0.0
        if body.sharpe_grid and len(body.sharpe_grid) >= 2:
            param_sens, param_cv = compute_parameter_sensitivity(body.sharpe_grid)

        wfe = body.oos_sharpe / body.is_sharpe if body.is_sharpe > 0 else 0.0
        combined = combined_overfitting_score(wfe, param_sens, dof_label)

        return {
            "status": "ok",
            "overfitting_risk": risk,
            "dof_risk": dof_label,
            "dof_ratio": dof_ratio,
            "param_sensitivity": param_sens,
            "param_cv": param_cv,
            "combined_score": combined,
            "wfe": round(wfe, 4),
        }
    except Exception as exc:
        logger.error("Overfitting check failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Overfitting check failed: {exc}")
