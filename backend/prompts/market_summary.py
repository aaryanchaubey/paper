"""
Prompt template for daily market briefing.

Input:  market_data dict with index levels, sector performance, scanner results, etc.
Output: JSON with mood, expected_range, key_levels, sectors_to_watch,
        stocks_to_watch, summary
"""


def build_briefing_prompt(market_data: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for the daily briefing.
    """
    system = (
        "You are a senior market strategist preparing a concise daily briefing for "
        "an algorithmic trading platform focused on Indian equities (NSE). "
        "Return a JSON object with exactly these fields:\n"
        "- mood: one of 'bullish', 'bearish', 'neutral', or 'mixed'\n"
        "- expected_range: string like 'Nifty 22,400 - 22,800'\n"
        "- key_levels: string with support and resistance levels\n"
        "- sectors_to_watch: array of 2-4 sector names\n"
        "- stocks_to_watch: array of 3-6 NSE stock symbols\n"
        "- summary: 2-3 sentence market outlook\n\n"
        "Be concise. Return ONLY valid JSON. No markdown fences, no extra text."
    )

    # Build context from available market data
    sections: list[str] = []

    if "nifty" in market_data:
        n = market_data["nifty"]
        sections.append(
            f"Nifty 50: {n.get('close', 'N/A')} "
            f"(change: {n.get('change_pct', 'N/A')}%)"
        )

    if "bank_nifty" in market_data:
        bn = market_data["bank_nifty"]
        sections.append(
            f"Bank Nifty: {bn.get('close', 'N/A')} "
            f"(change: {bn.get('change_pct', 'N/A')}%)"
        )

    if "global_cues" in market_data:
        sections.append(f"Global cues: {market_data['global_cues']}")

    if "scanner_results" in market_data:
        top = market_data["scanner_results"][:5]
        symbols = [s.get("symbol", "") for s in top if s.get("symbol")]
        if symbols:
            sections.append(f"Top scanner picks: {', '.join(symbols)}")

    if "sector_performance" in market_data:
        perf = market_data["sector_performance"]
        if isinstance(perf, dict):
            lines = [f"  {k}: {v}%" for k, v in list(perf.items())[:6]]
            sections.append("Sector performance:\n" + "\n".join(lines))

    if "vix" in market_data:
        sections.append(f"India VIX: {market_data['vix']}")

    context = "\n".join(sections) if sections else "No market data available yet."

    user = (
        f"Generate the daily market briefing based on this data:\n\n"
        f"{context}\n\n"
        f"Provide actionable insights for intraday strategies (ORB, VWAP, Momentum). "
        f"Return your briefing as JSON."
    )

    return user, system
