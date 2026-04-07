"""
Signal Resolver — uses LLM to rank conflicting scanner signals.

When the scanner produces multiple signals for the same symbol (e.g., RSI oversold
but death cross), the resolver ranks them by probability of success.

Budget: Standard tier — max 3 calls/day.
Cache: 1-hour TTL.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.llm_analyst import LLMAnalyst

logger = logging.getLogger(__name__)

RESOLVE_PROMPT = """SIGNAL_RESOLVER:
SYMBOL: {symbol} | PRICE: {price}
CONFLICTING SIGNALS:
{signals}

Rank these signals by probability of success. Return JSON:
{{"symbol": "{symbol}", "primary_signal": "signal_name",
  "direction": "buy|sell|hold", "confidence": 0.0-1.0,
  "rationale": "<20 words>"}}"""


class SignalResolver:
    """Resolves conflicting scanner signals using LLM analysis."""

    def __init__(self) -> None:
        self._analyst = LLMAnalyst()
        self._cache = get_cache()

    async def resolve(
        self, symbol: str, price: float, signals: list[dict]
    ) -> Optional[dict]:
        """
        Resolve conflicting signals for a symbol.

        Args:
            symbol: Trading symbol
            price: Current price
            signals: List of signal dicts with name, direction, strength

        Returns:
            {symbol, primary_signal, direction, confidence, rationale}
        """
        if not signals:
            return None

        if len(signals) == 1:
            # No conflict — return the single signal
            s = signals[0]
            return {
                "symbol": symbol,
                "primary_signal": s.get("name", "unknown"),
                "direction": s.get("direction", "hold"),
                "confidence": s.get("strength", 0.5),
                "rationale": "Single signal, no conflict to resolve",
            }

        signal_text = "\n".join(
            f"- {s.get('name', '?')}: {s.get('direction', '?')} "
            f"(strength: {s.get('strength', 0):.1f})"
            for s in signals
        )
        cache_key = f"llm:signal_resolve:{symbol}:{hash(signal_text)}"

        cached = await self._cache.get(cache_key)
        if cached:
            return cached

        if not await self._analyst.can_call():
            logger.warning("LLM budget exhausted for signal resolution")
            return None

        prompt = RESOLVE_PROMPT.format(
            symbol=symbol, price=price, signals=signal_text
        )

        try:
            response = await self._analyst._call_llm(prompt, "signal_resolve")
            result = json.loads(response) if isinstance(response, str) else response
            await self._cache.set(cache_key, result, ttl=3600)  # 1 hour
            return result
        except Exception as e:
            logger.error("Signal resolver failed for %s: %s", symbol, e)
            return None
