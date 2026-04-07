"""
Prompt template for multi-trade performance review.

Input:  aggregated trade stats over a period (win rate, P&L by strategy, etc.)
Output: JSON with strengths, weaknesses, patterns_detected, actionable_tips, score
"""


def build_performance_review_prompt(stats: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for multi-trade performance review.

    ``stats`` should contain:
        period, total_trades, wins, losses, win_rate, total_pnl,
        avg_winner, avg_loser, largest_win, largest_loss,
        strategy_breakdown [{strategy, trades, wins, pnl, win_rate}],
        by_hour [{hour, trades, win_rate, pnl}],
        by_day_of_week [{day, trades, win_rate, pnl}],
        avg_hold_time_minutes, trades_after_loss_count,
        consecutive_losses_max, best_day_pnl, worst_day_pnl
    """
    system = (
        "You are an elite trading performance analyst reviewing an algorithmic "
        "trader's recent results on Indian equities (NSE). Identify patterns, "
        "strengths, weaknesses, and actionable improvements.\n\n"
        "Return a JSON object with exactly these fields:\n"
        "- strengths: array of 2-4 things the trader did well\n"
        "- weaknesses: array of 2-4 areas needing improvement\n"
        "- patterns_detected: array of 2-5 patterns found in the data "
        "(time-of-day patterns, day-of-week patterns, post-loss behavior, "
        "strategy-specific patterns, winner/loser asymmetry)\n"
        "- actionable_tips: array of 3-5 specific, actionable recommendations\n"
        "- best_strategy: name of the best-performing strategy\n"
        "- worst_strategy: name of the worst-performing strategy\n"
        "- score: float 0.0-10.0 rating overall performance quality\n"
        "- summary: 2-3 sentence executive summary\n\n"
        "Be specific. Reference actual numbers from the data. "
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    # Build data sections
    sections: list[str] = []

    period = stats.get("period", "unknown")
    sections.append(f"Period: {period}")
    sections.append(
        f"Total Trades: {stats.get('total_trades', 0)} "
        f"(Wins: {stats.get('wins', 0)}, Losses: {stats.get('losses', 0)})"
    )
    sections.append(f"Win Rate: {stats.get('win_rate', 0):.1f}%")
    sections.append(f"Total P&L: Rs.{stats.get('total_pnl', 0):,.2f}")
    sections.append(
        f"Avg Winner: Rs.{stats.get('avg_winner', 0):,.2f} | "
        f"Avg Loser: Rs.{stats.get('avg_loser', 0):,.2f}"
    )
    sections.append(
        f"Largest Win: Rs.{stats.get('largest_win', 0):,.2f} | "
        f"Largest Loss: Rs.{stats.get('largest_loss', 0):,.2f}"
    )
    sections.append(
        f"Best Day P&L: Rs.{stats.get('best_day_pnl', 0):,.2f} | "
        f"Worst Day P&L: Rs.{stats.get('worst_day_pnl', 0):,.2f}"
    )
    sections.append(
        f"Max Consecutive Losses: {stats.get('consecutive_losses_max', 0)}"
    )
    sections.append(
        f"Avg Hold Time: {stats.get('avg_hold_time_minutes', 0):.0f} minutes"
    )
    sections.append(
        f"Trades Taken Immediately After a Loss: "
        f"{stats.get('trades_after_loss_count', 0)}"
    )

    # Strategy breakdown
    breakdown = stats.get("strategy_breakdown", [])
    if breakdown:
        lines = []
        for s in breakdown:
            lines.append(
                f"  {s.get('strategy', '?')}: "
                f"{s.get('trades', 0)} trades, "
                f"{s.get('win_rate', 0):.1f}% win, "
                f"Rs.{s.get('pnl', 0):,.2f} P&L"
            )
        sections.append("Strategy Breakdown:\n" + "\n".join(lines))

    # Time-of-day breakdown
    by_hour = stats.get("by_hour", [])
    if by_hour:
        lines = []
        for h in by_hour:
            lines.append(
                f"  {h.get('hour', '?')}:00 — "
                f"{h.get('trades', 0)} trades, "
                f"{h.get('win_rate', 0):.1f}% win, "
                f"Rs.{h.get('pnl', 0):,.2f}"
            )
        sections.append("Performance by Hour:\n" + "\n".join(lines))

    # Day-of-week breakdown
    by_dow = stats.get("by_day_of_week", [])
    if by_dow:
        lines = []
        for d in by_dow:
            lines.append(
                f"  {d.get('day', '?')}: "
                f"{d.get('trades', 0)} trades, "
                f"{d.get('win_rate', 0):.1f}% win, "
                f"Rs.{d.get('pnl', 0):,.2f}"
            )
        sections.append("Performance by Day of Week:\n" + "\n".join(lines))

    context = "\n".join(sections)

    user = (
        f"Review this trader's recent performance and identify patterns:\n\n"
        f"{context}\n\n"
        f"Look for: time-of-day edges, day-of-week patterns, revenge trading "
        f"indicators (trades after losses), winner/loser size asymmetry, "
        f"strategy-specific performance gaps, and overtrading signals.\n"
        f"Return your analysis as JSON."
    )

    return user, system
