"""
LLM Analyst — batched LLM calls for intelligence that cannot be resolved
by Tier 1 (rules) or Tier 2 (NLP/VADER).

Budget: max 5 calls/day, ~5000 tokens total.
Use cases: earnings result interpretation, ambiguous merger/regulatory analysis,
conflicting signal resolution.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Budget tracking
# ---------------------------------------------------------------------------
_DAILY_CALL_LIMIT = 5
_DAILY_TOKEN_BUDGET = 5000
_BUDGET_CACHE_KEY = "intel:llm:budget:today"
_BUDGET_TTL = 86400  # 24 hours

# ---------------------------------------------------------------------------
# Prompt templates (compressed for token efficiency)
# ---------------------------------------------------------------------------
INTEL_PROMPT = """MARKET_INTEL_BATCH:
{items}
→ JSON only: [{{"symbol":"X","direction":"buy|sell|neutral","confidence":0.0-1.0,"reason":"<15 words"}}]"""

EARNINGS_PROMPT = """EARNINGS_ANALYSIS:
{symbol}: {headline}
DATA: {snippet}
→ JSON only: {{"symbol":"{symbol}","direction":"buy|sell|neutral","confidence":0.0-1.0,"reason":"<20 words","beat_miss":"beat|miss|inline"}}"""


class LLMAnalyst:
    """
    Manages LLM calls for intelligence pipeline with strict daily budget.

    All calls are:
    - Batched (up to 5 articles per call → 1 JSON response)
    - Cached (4-hour TTL — same catalyst doesn't need re-analysis)
    - Budget-tracked (max 5 calls/day, logged)
    """

    def __init__(self) -> None:
        self._cache = get_cache()

    async def _get_budget(self) -> dict:
        """Get today's LLM budget usage."""
        budget = await self._cache.get(_BUDGET_CACHE_KEY)
        if budget is None:
            budget = {"calls": 0, "tokens": 0, "date": datetime.now(timezone.utc).date().isoformat()}
        # Reset if new day
        today = datetime.now(timezone.utc).date().isoformat()
        if budget.get("date") != today:
            budget = {"calls": 0, "tokens": 0, "date": today}
        return budget

    async def _update_budget(self, calls: int = 1, tokens: int = 0) -> None:
        """Increment budget counters."""
        budget = await self._get_budget()
        budget["calls"] += calls
        budget["tokens"] += tokens
        await self._cache.set(_BUDGET_CACHE_KEY, budget, ttl=_BUDGET_TTL)

    async def can_call(self) -> bool:
        """Check if we have remaining LLM budget for today."""
        budget = await self._get_budget()
        return (
            budget["calls"] < _DAILY_CALL_LIMIT
            and budget["tokens"] < _DAILY_TOKEN_BUDGET
        )

    async def get_budget_status(self) -> dict:
        """Return current budget usage for monitoring."""
        budget = await self._get_budget()
        return {
            "calls_used": budget["calls"],
            "calls_remaining": _DAILY_CALL_LIMIT - budget["calls"],
            "tokens_used": budget["tokens"],
            "tokens_remaining": _DAILY_TOKEN_BUDGET - budget["tokens"],
        }

    async def analyze_batch(
        self,
        items: list[dict],
    ) -> list[dict]:
        """
        Send a batch of intel items to LLM for analysis.

        Each item should have: {symbol, headline, snippet, catalyst_type}
        Returns: [{symbol, direction, confidence, reason}]

        Budget: ~1800 tokens per call, max 5 items per batch.
        """
        if not items:
            return []

        if not await self.can_call():
            logger.warning("LLM daily budget exhausted; skipping batch analysis")
            return []

        # Check cache for each item
        uncached: list[dict] = []
        cached_results: list[dict] = []
        for item in items[:5]:  # cap at 5 per batch
            cache_key = f"intel:llm:result:{item.get('symbol', '')}:{item.get('catalyst_type', '')}"
            cached = await self._cache.get(cache_key)
            if cached is not None:
                cached_results.append(cached)
            else:
                uncached.append(item)

        if not uncached:
            return cached_results

        # Build prompt
        items_text = "\n".join(
            f"{it.get('symbol', '?')}: [{it.get('catalyst_type', 'generic')}] {it.get('headline', '')}"
            for it in uncached
        )
        prompt = INTEL_PROMPT.format(items=items_text)

        # Call LLM
        try:
            response = await self._call_llm(prompt, "intel_batch")
            results = self._parse_response(response)

            # Cache each result
            for r in results:
                cache_key = f"intel:llm:result:{r.get('symbol', '')}:{r.get('catalyst_type', '')}"
                await self._cache.set(cache_key, r, ttl=14400)  # 4 hours

            return cached_results + results

        except Exception as e:
            logger.error("LLM batch analysis failed: %s", e)
            return cached_results

    async def analyze_earnings(self, symbol: str, headline: str, snippet: str) -> Optional[dict]:
        """
        Dedicated earnings analysis call.

        Returns: {symbol, direction, confidence, reason, beat_miss}
        Budget: ~600 tokens per call.
        """
        if not await self.can_call():
            logger.warning("LLM daily budget exhausted; skipping earnings analysis")
            return None

        cache_key = f"intel:llm:earnings:{symbol}"
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return cached

        prompt = EARNINGS_PROMPT.format(
            symbol=symbol,
            headline=headline,
            snippet=snippet[:200],
        )

        try:
            response = await self._call_llm(prompt, "earnings_analysis")
            result = json.loads(response) if isinstance(response, str) else response
            await self._cache.set(cache_key, result, ttl=14400)
            return result
        except Exception as e:
            logger.error("LLM earnings analysis failed for %s: %s", symbol, e)
            return None

    async def _call_llm(self, prompt: str, call_type: str) -> str:
        """
        Make an LLM call via the existing litellm client.
        Updates budget tracking on success.
        """
        from backend.llm.factory import get_llm_client

        client = get_llm_client()
        if client is None:
            raise RuntimeError("LLM client not configured")

        response = await client.chat(
            messages=[{"role": "user", "content": prompt}],
            call_type=call_type,
            temperature=0.1,
            max_tokens=300,
        )

        # Track budget
        tokens_used = getattr(response, "total_tokens", 500)
        await self._update_budget(calls=1, tokens=tokens_used)

        return response.content if hasattr(response, "content") else str(response)

    @staticmethod
    def _parse_response(response: str) -> list[dict]:
        """Parse LLM JSON response. Robust against markdown wrapping."""
        text = response.strip()
        # Strip markdown code fences if present
        if text.startswith("```"):
            text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        text = text.strip()

        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                return [parsed]
            return []
        except json.JSONDecodeError:
            logger.warning("LLM response not valid JSON: %s", text[:100])
            return []
