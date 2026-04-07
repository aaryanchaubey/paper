"""
Prompt templates for AI-powered smart alerts.

Generates contextual, actionable alert messages instead of plain
mechanical notifications like "SL hit" or "trade executed".
"""


def build_trade_alert_prompt(event: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for a trade-event alert.

    ``event`` should contain:
        event_type (trade_executed | sl_hit | target_hit | trade_closed),
        trade {symbol, strategy, side, entry_price, exit_price, pnl, pnl_pct,
               exit_reason, signal_confidence},
        day_stats {trades_today, pnl_today, wins_today, losses_today,
                   daily_loss_limit_pct, current_drawdown_pct},
        market_context {nifty_change_pct, vix}
    """
    system = (
        "You are a trading alert system. Generate a concise, contextual alert "
        "message for the trader. Include relevant context (day's performance, "
        "market conditions) to make the alert actionable.\n\n"
        "Return a JSON object with:\n"
        "- headline: short alert title (max 60 chars)\n"
        "- body: 1-2 sentence contextual message\n"
        "- urgency: 'info' | 'warning' | 'critical'\n"
        "- action: optional suggested action (empty string if none)\n\n"
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    trade = event.get("trade", {})
    day = event.get("day_stats", {})
    market = event.get("market_context", {})
    evt = event.get("event_type", "unknown")

    sections = [
        f"Event: {evt}",
        f"Symbol: {trade.get('symbol', '?')}",
        f"Strategy: {trade.get('strategy', '?')}",
        f"Side: {trade.get('side', '?')}",
    ]

    if evt == "trade_executed":
        sections.append(f"Entry: Rs.{trade.get('entry_price', 0):.2f}")
        sections.append(f"SL: Rs.{trade.get('stop_loss', 0):.2f}")
        sections.append(f"Target: Rs.{trade.get('target', 0):.2f}")
        sections.append(
            f"Confidence: {trade.get('signal_confidence', 0):.0%}"
        )
    else:
        sections.append(f"Entry: Rs.{trade.get('entry_price', 0):.2f}")
        sections.append(f"Exit: Rs.{trade.get('exit_price', 0):.2f}")
        sections.append(
            f"P&L: Rs.{trade.get('pnl', 0):+,.2f} "
            f"({trade.get('pnl_pct', 0):+.2f}%)"
        )
        sections.append(f"Exit Reason: {trade.get('exit_reason', '?')}")

    sections.append(
        f"\nDay Stats: {day.get('trades_today', 0)} trades, "
        f"Rs.{day.get('pnl_today', 0):+,.2f} P&L, "
        f"{day.get('wins_today', 0)}W/{day.get('losses_today', 0)}L"
    )
    sections.append(
        f"Drawdown: {day.get('current_drawdown_pct', 0):.2f}% "
        f"(limit: {day.get('daily_loss_limit_pct', 0):.2f}%)"
    )
    sections.append(
        f"Nifty: {market.get('nifty_change_pct', 0):+.2f}%, "
        f"VIX: {market.get('vix', '?')}"
    )

    user = (
        f"Generate a smart alert for this trading event:\n\n"
        f"{chr(10).join(sections)}\n\n"
        f"Return your alert as JSON."
    )

    return user, system


def build_risk_alert_prompt(risk_data: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for a risk-warning alert.

    ``risk_data`` should contain:
        alert_type (approaching_daily_limit | drawdown_warning |
                    strategy_underperforming | high_volatility),
        current_value, threshold_value, details (str)
    """
    system = (
        "You are a risk management alert system. Generate a clear, urgent "
        "warning message that helps the trader protect their capital.\n\n"
        "Return a JSON object with:\n"
        "- headline: short alert title (max 60 chars)\n"
        "- body: 1-2 sentence explanation with specific numbers\n"
        "- urgency: 'warning' | 'critical'\n"
        "- action: specific suggested action\n\n"
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    user = (
        f"Generate a risk alert:\n\n"
        f"Alert Type: {risk_data.get('alert_type', '?')}\n"
        f"Current Value: {risk_data.get('current_value', '?')}\n"
        f"Threshold: {risk_data.get('threshold_value', '?')}\n"
        f"Details: {risk_data.get('details', 'N/A')}\n\n"
        f"Return your alert as JSON."
    )

    return user, system
