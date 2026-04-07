"""
F10 — AI backtest interpretation service.

Analyzes backtest results and provides plain-English assessment
with overfitting detection and improvement suggestions.
"""
import json
import logging

from backend.llm.base import BacktestInsight
from backend.llm.factory import get_llm_client
from backend.prompts.backtest_review import build_backtest_review_prompt

logger = logging.getLogger(__name__)


async def analyze_backtest(results: dict) -> BacktestInsight:
    """
    AI interpretation of backtest results.

    ``results`` should come from the backtester (Agent 2) and contain:
        strategy_name, period_start, period_end, initial_capital,
        final_capital, total_return_pct, total_trades, win_rate,
        max_drawdown_pct, sharpe_ratio, etc.
    """
    strategy_name = results.get("strategy_name", "unknown")

    user_prompt, system_prompt = build_backtest_review_prompt(results)
    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=1200,
        temperature=0.3,
    )

    try:
        parsed = json.loads(response.content)
    except json.JSONDecodeError:
        parsed = {}

    return BacktestInsight(
        strategy_name=strategy_name,
        period=f"{results.get('period_start', '?')} to {results.get('period_end', '?')}",
        total_trades=results.get("total_trades", 0),
        win_rate=results.get("win_rate", 0),
        total_return_pct=results.get("total_return_pct", 0),
        max_drawdown_pct=results.get("max_drawdown_pct", 0),
        sharpe_ratio=results.get("sharpe_ratio", 0),
        overfitting_risk=parsed.get("overfitting_risk", "unknown"),
        overfitting_reasons=parsed.get("overfitting_reasons", []),
        strengths=parsed.get("strengths", []),
        weaknesses=parsed.get("weaknesses", []),
        improvement_suggestions=parsed.get("improvement_suggestions", []),
        regime_analysis=parsed.get("regime_analysis", ""),
        verdict=parsed.get("verdict", "REVIEW"),
        summary=parsed.get("summary", response.content[:500]),
    )
