"""
Prompt template for market regime detection.

Input:  market data with trend, volatility, breadth indicators
Output: JSON with regime, confidence, strategy_recommendations
"""


def build_regime_prompt(market_data: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for market regime classification.

    ``market_data`` should contain:
        nifty_close, nifty_change_5d_pct, nifty_change_20d_pct,
        nifty_sma_20, nifty_sma_50, nifty_above_sma20 (bool),
        vix, vix_change_5d_pct,
        advance_decline_ratio, breadth_pct,
        sector_leaders [], sector_laggards [],
        fii_dii_flow (if available),
        recent_daily_ranges [{date, range_pct}]
    """
    system = (
        "You are a market regime classification engine for Indian equities (NSE). "
        "Classify the current market environment to help an algo trading system "
        "decide which strategies to enable.\n\n"
        "REGIME TYPES:\n"
        "- trending_up: Clear uptrend, higher highs and lows, price above SMAs\n"
        "- trending_down: Clear downtrend, lower highs and lows, price below SMAs\n"
        "- range_bound: Sideways, no clear trend, tight daily ranges\n"
        "- volatile: Wide swings, high VIX, mixed signals\n"
        "- crash: Sharp sell-off, VIX spike, broad-based decline\n\n"
        "STRATEGY MAPPING:\n"
        "- ORB: Best in trending + volatile. Avoid in range_bound.\n"
        "- VWAP: Best in range_bound + mild trending. Avoid in crash.\n"
        "- Momentum: Best in strong trending. Avoid in range_bound + crash.\n\n"
        "Return a JSON object with:\n"
        "- regime: one of the 5 types above\n"
        "- confidence: float 0.0-1.0\n"
        "- duration_days: estimated days in this regime\n"
        "- strategy_recommendations: object mapping strategy names to "
        "'enable' | 'pause' | 'reduce_size'\n"
        "- key_indicators: array of 2-4 indicators defining the regime\n"
        "- summary: 1-2 sentence assessment\n\n"
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    sections: list[str] = []

    sections.append(f"Nifty Close: {market_data.get('nifty_close', 'N/A')}")
    sections.append(
        f"Nifty 5-Day Change: {market_data.get('nifty_change_5d_pct', 0):+.2f}%"
    )
    sections.append(
        f"Nifty 20-Day Change: {market_data.get('nifty_change_20d_pct', 0):+.2f}%"
    )
    sections.append(
        f"Nifty SMA-20: {market_data.get('nifty_sma_20', 'N/A')} | "
        f"SMA-50: {market_data.get('nifty_sma_50', 'N/A')}"
    )
    above = market_data.get("nifty_above_sma20")
    if above is not None:
        sections.append(
            f"Price vs SMA-20: {'ABOVE' if above else 'BELOW'}"
        )

    sections.append(f"India VIX: {market_data.get('vix', 'N/A')}")
    sections.append(
        f"VIX 5-Day Change: {market_data.get('vix_change_5d_pct', 0):+.2f}%"
    )

    if market_data.get("advance_decline_ratio") is not None:
        sections.append(
            f"Advance/Decline Ratio: {market_data['advance_decline_ratio']:.2f}"
        )
    if market_data.get("breadth_pct") is not None:
        sections.append(f"Market Breadth: {market_data['breadth_pct']:.1f}%")

    leaders = market_data.get("sector_leaders", [])
    if leaders:
        sections.append(f"Sector Leaders: {', '.join(leaders[:4])}")
    laggards = market_data.get("sector_laggards", [])
    if laggards:
        sections.append(f"Sector Laggards: {', '.join(laggards[:4])}")

    fii = market_data.get("fii_dii_flow")
    if fii:
        sections.append(f"FII/DII Flow: {fii}")

    ranges = market_data.get("recent_daily_ranges", [])
    if ranges:
        lines = []
        for r in ranges[:5]:
            lines.append(
                f"  {r.get('date', '?')}: {r.get('range_pct', 0):.2f}%"
            )
        sections.append("Recent Daily Ranges:\n" + "\n".join(lines))

    context = "\n".join(sections)

    user = (
        f"Classify the current market regime based on this data:\n\n"
        f"{context}\n\n"
        f"Determine: Is the market trending, range-bound, or volatile? "
        f"Which strategies should be enabled or paused? "
        f"Return your classification as JSON."
    )

    return user, system
