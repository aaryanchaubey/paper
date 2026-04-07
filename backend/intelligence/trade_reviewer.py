"""
Trade Reviewer — LLM-powered post-trade analysis.

Analyzes completed trades to identify:
- Trading pattern (mean-reversion, breakout, trend-following, etc.)
- Entry/exit quality (early, late, optimal)
- Common mistakes across recent trades
- Improvement suggestions

Budget: Standard tier — max 2 calls/day, ~1000 tokens each.
Cache: 8-hour TTL.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.llm_analyst import LLMAnalyst

logger = logging.getLogger(__name__)

REVIEW_PROMPT = """TRADE_REVIEW:
TRADES (last {count}):
{trade_data}

Analyze these trades. Return JSON only:
{{"patterns": ["<pattern1>", ...],
  "entry_quality": "early|optimal|late",
  "exit_quality": "early|optimal|late",
  "win_rate_assessment": "<15 words>",
  "top_mistake": "<20 words>",
  "improvement": "<25 words>",
  "overall_grade": "A|B|C|D|F"}}"""


class TradeReviewer:
    """Analyzes recent trades using LLM for pattern detection and grading."""

    def __init__(self) -> None:
        self._analyst = LLMAnalyst()
        self._cache = get_cache()

    async def review_recent_trades(
        self, trades: list[dict], count: int = 10
    ) -> Optional[dict]:
        """
        Analyze recent trades and return LLM assessment.

        Args:
            trades: List of trade dicts with symbol, side, quantity, entry_price, exit_price, pnl, strategy
            count: Max trades to include

        Returns:
            {patterns, entry_quality, exit_quality, win_rate_assessment, top_mistake, improvement, overall_grade}
        """
        if not trades:
            return None

        recent = trades[:count]
        trade_text = self._format_trades(recent)
        cache_key = f"llm:trade_review:{hash(trade_text)}"

        cached = await self._cache.get(cache_key)
        if cached:
            return cached

        if not await self._analyst.can_call():
            logger.warning("LLM budget exhausted for trade review")
            return None

        prompt = REVIEW_PROMPT.format(count=len(recent), trade_data=trade_text)

        try:
            response = await self._analyst._call_llm(prompt, "trade_review")
            result = json.loads(response) if isinstance(response, str) else response
            await self._cache.set(cache_key, result, ttl=28800)  # 8 hours
            return result
        except Exception as e:
            logger.error("Trade review failed: %s", e)
            return None

    @staticmethod
    def _format_trades(trades: list[dict]) -> str:
        """Compress trade data into token-efficient format."""
        lines = []
        for t in trades:
            lines.append(
                f"{t.get('symbol', '?')} {t.get('side', '?')} "
                f"{t.get('quantity', 0)}@{t.get('entry_price', 0)}"
                f"→{t.get('exit_price', 'open')} PnL:{t.get('pnl', 0):.0f} "
                f"({t.get('strategy', '?')})"
            )
        return "\n".join(lines)
