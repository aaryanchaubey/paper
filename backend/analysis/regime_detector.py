"""
F7 — Market regime detection service.

Classifies current market environment and recommends strategy adjustments.
"""
import json
import logging

from backend.llm.base import MarketRegime
from backend.llm.factory import get_llm_client
from backend.prompts.regime import build_regime_prompt

logger = logging.getLogger(__name__)


async def detect_market_regime() -> MarketRegime:
    """
    Classify the current market regime using available market data.
    """
    market_data: dict = {}

    # Gather Nifty data
    try:
        from backend.data.fetcher import MarketDataFetcher

        fetcher = MarketDataFetcher()
        quote = await fetcher.get_quote("NIFTY 50")
        if quote:
            market_data["nifty_close"] = quote.get("close", 0)
            market_data["nifty_change_5d_pct"] = quote.get("change_pct", 0)

        # Historical for SMA calculation
        hist = await fetcher.get_historical("NIFTY 50", days=60)
        if hist is not None and len(hist) > 0:
            closes = hist["Close"].values
            if len(closes) >= 20:
                market_data["nifty_sma_20"] = round(float(closes[-20:].mean()), 2)
                market_data["nifty_above_sma20"] = float(closes[-1]) > market_data["nifty_sma_20"]
            if len(closes) >= 50:
                market_data["nifty_sma_50"] = round(float(closes[-50:].mean()), 2)
            if len(closes) >= 20:
                market_data["nifty_change_20d_pct"] = round(
                    (float(closes[-1]) - float(closes[-20])) / float(closes[-20]) * 100,
                    2,
                )
            # Daily ranges
            if "High" in hist.columns and "Low" in hist.columns:
                recent = hist.tail(5)
                market_data["recent_daily_ranges"] = [
                    {
                        "date": str(idx.date()) if hasattr(idx, "date") else str(idx),
                        "range_pct": round(
                            (float(row["High"]) - float(row["Low"]))
                            / float(row["Close"]) * 100,
                            2,
                        ),
                    }
                    for idx, row in recent.iterrows()
                ]
    except Exception:
        logger.debug("Could not fetch Nifty data for regime", exc_info=True)

    # VIX
    try:
        from backend.data.fetcher import MarketDataFetcher

        fetcher = MarketDataFetcher()
        vix_quote = await fetcher.get_quote("INDIA VIX")
        if vix_quote:
            market_data["vix"] = vix_quote.get("close", 0)
    except Exception:
        logger.debug("Could not fetch VIX for regime", exc_info=True)

    # Check cache for additional data
    try:
        from backend.cache.factory import get_cache

        cache = get_cache()
        breadth = await cache.get("market:breadth")
        if breadth:
            market_data["breadth_pct"] = breadth
        fii = await cache.get("market:fii_dii")
        if fii:
            market_data["fii_dii_flow"] = fii
    except Exception:
        pass

    # Call LLM
    user_prompt, system_prompt = build_regime_prompt(market_data)
    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=800,
        temperature=0.2,
    )

    try:
        parsed = json.loads(response.content)
    except json.JSONDecodeError:
        parsed = {}

    return MarketRegime(
        regime=parsed.get("regime", "range_bound"),
        confidence=float(parsed.get("confidence", 0.5)),
        duration_days=int(parsed.get("duration_days", 0)),
        strategy_recommendations=parsed.get("strategy_recommendations", {}),
        key_indicators=parsed.get("key_indicators", []),
        summary=parsed.get("summary", response.content[:300]),
    )
