"""
Prompt template for AI signal confidence scoring.

Input:  strategy signal + market context
Output: JSON with ai_confidence, adjustment_reason, recommendation
"""


def build_signal_validation_prompt(signal: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for AI signal scoring.

    ``signal`` should contain:
        symbol, strategy, side, entry_price, stop_loss, target,
        original_confidence, timeframe,
        market_context {nifty_trend, nifty_change_pct, vix, sector_perf},
        recent_strategy_performance {win_rate_last_10, pnl_last_10},
        recent_symbol_trades [{pnl, exit_reason}],
        scanner_rank (if from scanner), gap_pct, volume_ratio
    """
    system = (
        "You are a risk-aware trading signal validator for an intraday algo system "
        "on Indian equities (NSE). A strategy has generated a trade signal. Your "
        "job is to assess whether the signal should proceed, be reduced, or be "
        "skipped based on the broader context.\n\n"
        "Return a JSON object with exactly these fields:\n"
        "- ai_confidence: float 0.0-1.0 (your adjusted confidence)\n"
        "- adjustment_reason: string explaining why you adjusted up or down\n"
        "- market_context: one-sentence market assessment\n"
        "- risk_factors: array of 1-3 specific risk factors\n"
        "- recommendation: 'PROCEED' | 'REDUCE_SIZE' | 'SKIP' | 'WAIT'\n\n"
        "Guidelines:\n"
        "- If VIX > 20, reduce confidence by 10-15%\n"
        "- If strategy win rate (last 10) < 40%, reduce confidence by 15-20%\n"
        "- If same symbol had 2+ recent losses, reduce confidence by 10%\n"
        "- If market trend opposes trade direction, reduce confidence by 10-15%\n"
        "- If gap > 1% and strategy is ORB, slightly increase confidence\n"
        "- Never set ai_confidence above 0.95 or below 0.05\n\n"
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    sections: list[str] = []

    sections.append(f"Symbol: {signal.get('symbol', '?')}")
    sections.append(f"Strategy: {signal.get('strategy', '?')}")
    sections.append(f"Side: {signal.get('side', '?')}")
    sections.append(f"Entry Price: Rs.{signal.get('entry_price', 0):.2f}")
    sections.append(f"Stop Loss: Rs.{signal.get('stop_loss', 0):.2f}")
    sections.append(f"Target: Rs.{signal.get('target', 0):.2f}")
    sections.append(
        f"Strategy Confidence: {signal.get('original_confidence', 0):.0%}"
    )
    sections.append(f"Timeframe: {signal.get('timeframe', '5m')}")

    if signal.get("gap_pct") is not None:
        sections.append(f"Gap %: {signal['gap_pct']:+.2f}%")
    if signal.get("volume_ratio") is not None:
        sections.append(f"Volume Ratio: {signal['volume_ratio']:.1f}x avg")
    if signal.get("scanner_rank") is not None:
        sections.append(f"Scanner Rank: #{signal['scanner_rank']}")

    # Market context
    ctx = signal.get("market_context", {})
    if ctx:
        sections.append(
            f"\nMARKET CONTEXT:\n"
            f"  Nifty Trend: {ctx.get('nifty_trend', '?')}\n"
            f"  Nifty Change: {ctx.get('nifty_change_pct', 0):+.2f}%\n"
            f"  VIX: {ctx.get('vix', '?')}\n"
            f"  Sector: {ctx.get('sector_perf', '?')}"
        )

    # Recent strategy performance
    strat_perf = signal.get("recent_strategy_performance", {})
    if strat_perf:
        sections.append(
            f"\nSTRATEGY RECENT PERFORMANCE:\n"
            f"  Win Rate (last 10): {strat_perf.get('win_rate_last_10', 0):.0f}%\n"
            f"  P&L (last 10): Rs.{strat_perf.get('pnl_last_10', 0):+,.2f}"
        )

    # Recent symbol trades
    symbol_trades = signal.get("recent_symbol_trades", [])
    if symbol_trades:
        lines = []
        for t in symbol_trades[:5]:
            lines.append(
                f"  Rs.{t.get('pnl', 0):+,.2f} [{t.get('exit_reason', '?')}]"
            )
        sections.append(
            f"RECENT TRADES ON THIS SYMBOL:\n" + "\n".join(lines)
        )

    context = "\n".join(sections)

    user = (
        f"Validate this trading signal and assign an AI confidence score:\n\n"
        f"{context}\n\n"
        f"Should this trade proceed? Return your assessment as JSON."
    )

    return user, system
