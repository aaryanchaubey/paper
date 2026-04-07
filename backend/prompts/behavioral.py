"""
Prompt template for behavioral bias detection.

Input:  trade sequences with timestamps, P&L, and contextual flags
Output: JSON with biases_detected, tilt_score, discipline_rating, positive_habits
"""


def build_behavioral_prompt(trade_sequences: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for behavioral bias analysis.

    ``trade_sequences`` should contain:
        period, total_trades,
        trades: [{trade_id, symbol, strategy, side, entry_time, exit_time,
                  pnl, pnl_pct, exit_reason, time_since_last_trade_minutes,
                  was_previous_trade_loss, position_size_vs_normal}],
        rapid_sequences: [{trade_ids, interval_minutes, all_losses}],
        early_exits: [{trade_id, pnl_pct, time_held_minutes, target_pct}],
        held_losers: [{trade_id, pnl_pct, time_held_minutes, sl_distance_pct}],
        size_increases_after_loss: [{trade_id, size_ratio, prev_trade_pnl}],
        win_streak_max, loss_streak_max,
        avg_winner_hold_minutes, avg_loser_hold_minutes
    """
    system = (
        "You are a trading psychologist and behavioral finance expert analyzing "
        "an algorithmic trader's behavior on Indian equities (NSE). Your job is "
        "to detect cognitive biases and emotional patterns that hurt performance.\n\n"
        "BIASES TO DETECT:\n"
        "- revenge_trading: Taking trades impulsively after a loss to 'make it back'\n"
        "- overtrading: Excessive number of trades, especially in short time spans\n"
        "- fomo: Entering trades at poor prices after missing the initial move\n"
        "- disposition_effect: Cutting winners too early, holding losers too long\n"
        "- loss_aversion: Avoiding trades after losses, even when setups are valid\n"
        "- recency_bias: Over-weighting recent results when making decisions\n"
        "- confirmation_bias: Only taking trades that confirm existing beliefs\n\n"
        "Return a JSON object with exactly these fields:\n"
        "- biases_detected: array of objects, each with:\n"
        "    - bias_type: string (one of the types above)\n"
        "    - severity: 'low' | 'medium' | 'high'\n"
        "    - evidence: string describing the specific trades/patterns\n"
        "    - suggestion: string with actionable fix\n"
        "- tilt_score: float 0.0-10.0 (0 = perfectly disciplined, 10 = tilted)\n"
        "- discipline_rating: 'EXCELLENT' | 'GOOD' | 'NEEDS_WORK' | 'POOR'\n"
        "- positive_habits: array of 1-3 good behaviors observed\n"
        "- summary: 2-3 sentence overall assessment\n\n"
        "Only flag biases you have real evidence for. Don't speculate. "
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    sections: list[str] = []
    period = trade_sequences.get("period", "unknown")
    total = trade_sequences.get("total_trades", 0)

    sections.append(f"Period: {period}")
    sections.append(f"Total Trades Analyzed: {total}")
    sections.append(
        f"Max Win Streak: {trade_sequences.get('win_streak_max', 0)} | "
        f"Max Loss Streak: {trade_sequences.get('loss_streak_max', 0)}"
    )
    sections.append(
        f"Avg Winner Hold Time: "
        f"{trade_sequences.get('avg_winner_hold_minutes', 0):.0f} min | "
        f"Avg Loser Hold Time: "
        f"{trade_sequences.get('avg_loser_hold_minutes', 0):.0f} min"
    )

    # Rapid trade sequences (potential revenge/overtrading)
    rapid = trade_sequences.get("rapid_sequences", [])
    if rapid:
        lines = []
        for seq in rapid[:5]:
            ids = ", ".join(str(t) for t in seq.get("trade_ids", [])[:4])
            lines.append(
                f"  Trades [{ids}] within "
                f"{seq.get('interval_minutes', 0):.0f} min "
                f"(all losses: {seq.get('all_losses', False)})"
            )
        sections.append(
            f"Rapid Trade Sequences ({len(rapid)} found):\n" + "\n".join(lines)
        )

    # Early exits (potential disposition effect — cutting winners)
    early = trade_sequences.get("early_exits", [])
    if early:
        lines = []
        for e in early[:5]:
            lines.append(
                f"  Trade {e.get('trade_id', '?')}: "
                f"exited at +{e.get('pnl_pct', 0):.2f}% after "
                f"{e.get('time_held_minutes', 0):.0f} min "
                f"(target was {e.get('target_pct', 0):.2f}%)"
            )
        sections.append(
            f"Early Winner Exits ({len(early)} found):\n" + "\n".join(lines)
        )

    # Held losers (potential disposition effect — holding losers)
    held = trade_sequences.get("held_losers", [])
    if held:
        lines = []
        for h in held[:5]:
            lines.append(
                f"  Trade {h.get('trade_id', '?')}: "
                f"held at {h.get('pnl_pct', 0):.2f}% for "
                f"{h.get('time_held_minutes', 0):.0f} min "
                f"(SL distance: {h.get('sl_distance_pct', 0):.2f}%)"
            )
        sections.append(
            f"Held Losers Beyond SL ({len(held)} found):\n" + "\n".join(lines)
        )

    # Size increases after losses (potential revenge trading)
    size_ups = trade_sequences.get("size_increases_after_loss", [])
    if size_ups:
        lines = []
        for s in size_ups[:5]:
            lines.append(
                f"  Trade {s.get('trade_id', '?')}: "
                f"size {s.get('size_ratio', 1):.1f}x normal "
                f"after prev loss of Rs.{s.get('prev_trade_pnl', 0):,.2f}"
            )
        sections.append(
            f"Position Size Increases After Losses ({len(size_ups)} found):\n"
            + "\n".join(lines)
        )

    # Recent trade sequence (for pattern detection)
    trades = trade_sequences.get("trades", [])
    if trades:
        lines = []
        for t in trades[:15]:
            loss_flag = " [AFTER LOSS]" if t.get("was_previous_trade_loss") else ""
            lines.append(
                f"  {t.get('entry_time', '?')} {t.get('symbol', '?')} "
                f"{t.get('strategy', '?')} {t.get('side', '?')} "
                f"Rs.{t.get('pnl', 0):+,.2f} ({t.get('pnl_pct', 0):+.2f}%) "
                f"[{t.get('exit_reason', '?')}] "
                f"gap={t.get('time_since_last_trade_minutes', 0):.0f}min"
                f"{loss_flag}"
            )
        sections.append("Recent Trade Sequence:\n" + "\n".join(lines))

    context = "\n".join(sections)

    user = (
        f"Analyze this trader's behavior for cognitive biases:\n\n"
        f"{context}\n\n"
        f"Look for revenge trading (rapid entries after losses), "
        f"disposition effect (cutting winners / holding losers), "
        f"overtrading (too many trades per session), FOMO entries, "
        f"and position sizing discipline.\n"
        f"Return your analysis as JSON."
    )

    return user, system
