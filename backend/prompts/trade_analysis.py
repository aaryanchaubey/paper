"""
Prompt template for post-trade AI review.

Input:  trade dict with entry/exit prices, strategy, P&L, etc.
Output: JSON with verdict, what_worked, what_failed, improvement, pattern, score
"""


def build_trade_review_prompt(trade: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for trade review.
    """
    system = (
        "You are a professional trading coach reviewing intraday trades on Indian equities (NSE). "
        "Analyze the trade and return a JSON object with exactly these fields:\n"
        "- verdict: one of 'GOOD', 'AVERAGE', or 'POOR'\n"
        "- what_worked: string describing what the trader did right (empty if nothing)\n"
        "- what_failed: string describing mistakes or bad luck (empty if nothing)\n"
        "- improvement: one actionable suggestion for next time\n"
        "- pattern: identify the market pattern (e.g. 'Clean ORB breakout', 'False breakout', "
        "'VWAP reversion', 'Gap fade')\n"
        "- score: float from 0.0 (terrible) to 10.0 (perfect execution)\n\n"
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    # Build a readable trade summary
    symbol = trade.get("symbol", "UNKNOWN")
    strategy = trade.get("strategy", "unknown")
    side = trade.get("side", "BUY")
    entry = trade.get("entry_price", 0)
    exit_price = trade.get("exit_price", 0)
    stop_loss = trade.get("stop_loss", 0)
    target = trade.get("target", 0)
    pnl = trade.get("pnl", 0)
    pnl_pct = trade.get("pnl_pct", 0)
    exit_reason = trade.get("exit_reason", "unknown")
    confidence = trade.get("signal_confidence", 0)
    quantity = trade.get("quantity", 0)

    user = (
        f"Review this intraday trade:\n\n"
        f"Symbol: {symbol}\n"
        f"Strategy: {strategy}\n"
        f"Side: {side}\n"
        f"Quantity: {quantity}\n"
        f"Entry Price: Rs.{entry:.2f}\n"
        f"Exit Price: Rs.{exit_price:.2f}\n"
        f"Stop Loss: Rs.{stop_loss:.2f}\n"
        f"Target: Rs.{target:.2f}\n"
        f"P&L: Rs.{pnl:.2f} ({pnl_pct:.2f}%)\n"
        f"Exit Reason: {exit_reason}\n"
        f"Signal Confidence: {confidence:.0%}\n\n"
        f"Evaluate the entry timing, risk management, and execution quality. "
        f"Return your analysis as JSON."
    )

    return user, system
