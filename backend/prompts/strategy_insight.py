"""
Prompt template for AI strategy analysis and optimization suggestions.

Input:  strategy performance data with market context
Output: JSON with conditions analysis, parameter suggestions, regime suitability
"""


def build_strategy_insight_prompt(data: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for strategy optimization insights.

    ``data`` should contain:
        strategy_name, params (current config), period,
        total_trades, wins, losses, win_rate, total_pnl, avg_pnl,
        avg_winner, avg_loser, max_drawdown_pct,
        by_market_condition [{condition, trades, win_rate, pnl}],
        by_gap_direction [{direction, trades, win_rate, pnl}],
        by_volatility [{vix_range, trades, win_rate, pnl}],
        recent_streak (last 5-10 trade results),
        current_market_context {nifty_trend, vix, breadth}
    """
    system = (
        "You are a quantitative strategy consultant specializing in intraday "
        "algo trading on Indian equities (NSE). Analyze the strategy's recent "
        "performance and suggest optimizations.\n\n"
        "Return a JSON object with exactly these fields:\n"
        "- best_conditions: string describing when the strategy works best\n"
        "- worst_conditions: string describing when it fails\n"
        "- parameter_suggestions: array of 2-4 specific parameter changes "
        "(e.g. 'Reduce stop_loss from 0.5% to 0.4%', 'Increase lookback from 15 to 20 candles')\n"
        "- regime_suitability: which market regimes suit this strategy "
        "(trending/range-bound/volatile)\n"
        "- verdict: 'CONTINUE' | 'PAUSE' | 'TUNE_PARAMETERS' | 'REVIEW'\n"
        "- summary: 2-3 sentence assessment with the single most important insight\n\n"
        "Be data-driven. Reference specific numbers. "
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    sections: list[str] = []

    name = data.get("strategy_name", "unknown")
    sections.append(f"Strategy: {name}")
    sections.append(f"Period: {data.get('period', 'unknown')}")

    # Current params
    params = data.get("params", {})
    if params:
        param_lines = [f"  {k}: {v}" for k, v in params.items()]
        sections.append("Current Parameters:\n" + "\n".join(param_lines))

    # Overall stats
    sections.append(
        f"Total Trades: {data.get('total_trades', 0)} "
        f"(W: {data.get('wins', 0)}, L: {data.get('losses', 0)})"
    )
    sections.append(f"Win Rate: {data.get('win_rate', 0):.1f}%")
    sections.append(f"Total P&L: Rs.{data.get('total_pnl', 0):,.2f}")
    sections.append(f"Avg P&L per trade: Rs.{data.get('avg_pnl', 0):,.2f}")
    sections.append(
        f"Avg Winner: Rs.{data.get('avg_winner', 0):,.2f} | "
        f"Avg Loser: Rs.{data.get('avg_loser', 0):,.2f}"
    )
    sections.append(
        f"Max Drawdown: {data.get('max_drawdown_pct', 0):.2f}%"
    )

    # Performance by market condition
    by_condition = data.get("by_market_condition", [])
    if by_condition:
        lines = []
        for c in by_condition:
            lines.append(
                f"  {c.get('condition', '?')}: "
                f"{c.get('trades', 0)} trades, "
                f"{c.get('win_rate', 0):.1f}% win, "
                f"Rs.{c.get('pnl', 0):,.2f}"
            )
        sections.append("By Market Condition:\n" + "\n".join(lines))

    # Performance by gap direction
    by_gap = data.get("by_gap_direction", [])
    if by_gap:
        lines = []
        for g in by_gap:
            lines.append(
                f"  {g.get('direction', '?')}: "
                f"{g.get('trades', 0)} trades, "
                f"{g.get('win_rate', 0):.1f}% win, "
                f"Rs.{g.get('pnl', 0):,.2f}"
            )
        sections.append("By Gap Direction:\n" + "\n".join(lines))

    # Performance by volatility
    by_vol = data.get("by_volatility", [])
    if by_vol:
        lines = []
        for v in by_vol:
            lines.append(
                f"  VIX {v.get('vix_range', '?')}: "
                f"{v.get('trades', 0)} trades, "
                f"{v.get('win_rate', 0):.1f}% win, "
                f"Rs.{v.get('pnl', 0):,.2f}"
            )
        sections.append("By Volatility (VIX):\n" + "\n".join(lines))

    # Recent streak
    streak = data.get("recent_streak", [])
    if streak:
        results = " ".join(
            "W" if r.get("pnl", 0) > 0 else "L" for r in streak
        )
        sections.append(f"Recent Streak (latest right): {results}")

    # Current market context
    ctx = data.get("current_market_context", {})
    if ctx:
        sections.append(
            f"Current Market: "
            f"Nifty trend={ctx.get('nifty_trend', '?')}, "
            f"VIX={ctx.get('vix', '?')}, "
            f"Breadth={ctx.get('breadth', '?')}"
        )

    context = "\n".join(sections)

    user = (
        f"Analyze the {name} strategy's performance and suggest optimizations:\n\n"
        f"{context}\n\n"
        f"Consider: Are the current parameters optimal? Should the strategy be "
        f"paused in current market conditions? What market conditions favor it? "
        f"What specific parameter changes would improve results?\n"
        f"Return your analysis as JSON."
    )

    return user, system
