"""
Strategy Advisor — LLM-powered strategy selection.

Given the current market regime, VIX level, portfolio state, and constraints,
recommends which strategy to deploy with entry/exit parameters.

Budget: Premium tier — max 3 calls/day, ~800 tokens each.
Cache: 2-hour TTL (regime doesn't change fast).
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.llm_analyst import LLMAnalyst

logger = logging.getLogger(__name__)

STRATEGY_PROMPT = """STRATEGY_ADVISOR:
REGIME: {regime} | VIX: {vix} | TREND: {trend}
PORTFOLIO: {portfolio_summary}
CONSTRAINTS: {constraints}
AVAILABLE_STRATEGIES: {strategies}

Select the best strategy. Return JSON only:
{{"strategy": "name", "confidence": 0.0-1.0, "rationale": "<30 words",
  "entry_criteria": "<20 words>", "position_size_pct": 0-100,
  "risk_level": "low|medium|high"}}"""


class StrategyAdvisor:
    """Recommends trading strategies using LLM analysis."""

    def __init__(self) -> None:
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
