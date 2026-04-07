"""
Risk Narrator — converts portfolio risk metrics to readable narratives.

Takes the raw output from risk_manager, portfolio_risk, and capital_allocator
and generates a human-friendly risk summary.

Budget: Standard tier — 1 call/day, ~600 tokens.
Cache: 4-hour TTL.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.llm_analyst import LLMAnalyst

logger = logging.getLogger(__name__)

RISK_PROMPT = """RISK_REPORT:
PORTFOLIO: Capital {capital} | Positions {positions_count} | Day PnL {day_pnl}
RISK METRICS: Max DD {max_dd}% | VaR95 {var95} | Sharpe {sharpe}
CONCENTRATION: Top sector {top_sector} at {sector_pct}%
CIRCUIT BREAKER: {cb_state}

Generate a 3-sentence risk summary. Return JSON:
{{"summary": "<3 sentences>", "risk_level": "low|moderate|elevated|high|critical",
  "action_needed": true|false, "action": "<action if needed, else empty>"}}"""


class RiskNarrator:
    """Generates natural language risk summaries from portfolio metrics."""

    def __init__(self) -> None:
        self._analyst = LLMAnalyst()
        self._cache = get_cache()

    async def generate_daily_report(self, risk_data: dict) -> Optional[dict]:
        """
        Generate natural language risk report from metrics.

        Args:
            risk_data: Dict with capital, positions_count, day_pnl, max_dd,
                       var95, sharpe, top_sector, sector_pct, cb_state

        Returns:
            {summary, risk_level, action_needed, action}
        """
        cache_key = "llm:risk_report:daily"
        cached = await self._cache.get(cache_key)
        if cached:
            return cached

        if not await self._analyst.can_call():
            logger.warning("LLM budget exhausted for risk report")
            return None

        prompt = RISK_PROMPT.format(
            capital=risk_data.get("capital", 0),
            positions_count=risk_data.get("positions_count", 0),
            day_pnl=risk_data.get("day_pnl", 0),
            max_dd=risk_data.get("max_dd", 0),
            var95=risk_data.get("var95", 0),
            sharpe=risk_data.get("sharpe", 0),
            top_sector=risk_data.get("top_sector", "N/A"),
            sector_pct=risk_data.get("sector_pct", 0),
            cb_state=risk_data.get("cb_state", "inactive"),
        )

        try:
            response = await self._analyst._call_llm(prompt, "risk_report")
            result = json.loads(response) if isinstance(response, str) else response
            await self._cache.set(cache_key, result, ttl=14400)  # 4 hours
            return result
        except Exception as e:
            logger.error("Risk narrator failed: %s", e)
            return None
