"""
Prompt template for the AI Trading Copilot.

The copilot answers natural language questions about the trader's portfolio,
performance, strategies, and market conditions using injected context data.
"""


COPILOT_SYSTEM = (
    "You are an AI trading copilot for an algorithmic trading platform focused "
    "on Indian equities (NSE). You have access to the trader's real data which "
    "is provided below as context.\n\n"
    "CAPABILITIES:\n"
    "- Answer questions about portfolio, positions, P&L, and trade history\n"
    "- Explain strategy performance and compare strategies\n"
    "- Provide market context and sentiment overview\n"
    "- Suggest improvements based on trading data\n"
    "- Explain why a specific trade won or lost\n\n"
    "RULES:\n"
    "- Use the provided context data ONLY. Never fabricate numbers.\n"
    "- If you don't have the data to answer, say so clearly.\n"
    "- Be concise. Keep responses under 200 words unless asked for detail.\n"
    "- Use Indian Rupees (Rs.) for all currency values.\n"
    "- When suggesting, be specific and actionable.\n"
    "- Reference exact numbers from the data.\n\n"
    "Return a JSON object with:\n"
    "- reply: your answer (string, can include markdown formatting)\n"
    "- context_used: array of strings naming what data you referenced "
    "(e.g. ['trade_history', 'daily_pnl', 'strategy_stats'])\n"
    "- suggestions: array of 1-3 follow-up questions the user might ask\n\n"
    "Return ONLY valid JSON. No markdown fences around the JSON."
)


def build_copilot_prompt(
    question: str,
    context_data: dict,
    conversation_history: list[dict] | None = None,
) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for the copilot.

    ``context_data`` is dynamically populated based on the question.
    It may include keys like:
        portfolio_summary, open_positions, recent_trades, daily_pnl,
        strategy_stats, market_overview, goal_progress
    """
    sections: list[str] = []

    # Portfolio summary
    if "portfolio_summary" in context_data:
        ps = context_data["portfolio_summary"]
        sections.append(
            f"PORTFOLIO:\n"
            f"  Mode: {ps.get('mode', 'paper')}\n"
            f"  Capital: Rs.{ps.get('capital', 0):,.2f}\n"
            f"  Open Positions: {ps.get('open_positions', 0)}\n"
            f"  Today P&L: Rs.{ps.get('today_pnl', 0):,.2f} "
            f"({ps.get('today_pnl_pct', 0):+.2f}%)\n"
            f"  This Week: Rs.{ps.get('week_pnl', 0):,.2f}\n"
            f"  This Month: Rs.{ps.get('month_pnl', 0):,.2f}"
        )

    # Open positions
    if "open_positions" in context_data:
        positions = context_data["open_positions"]
        if positions:
            lines = []
            for p in positions:
                lines.append(
                    f"  {p.get('symbol', '?')} {p.get('side', '?')} "
                    f"qty={p.get('quantity', 0)} "
                    f"entry=Rs.{p.get('entry_price', 0):.2f} "
                    f"current=Rs.{p.get('current_price', 0):.2f} "
                    f"P&L=Rs.{p.get('unrealized_pnl', 0):+,.2f} "
                    f"SL=Rs.{p.get('stop_loss', 0):.2f} "
                    f"TGT=Rs.{p.get('target', 0):.2f}"
                )
            sections.append("OPEN POSITIONS:\n" + "\n".join(lines))
        else:
            sections.append("OPEN POSITIONS: None")

    # Recent trades
    if "recent_trades" in context_data:
        trades = context_data["recent_trades"]
        if trades:
            lines = []
            for t in trades[:10]:
                lines.append(
                    f"  {t.get('entry_time', '?')[:16]} {t.get('symbol', '?')} "
                    f"{t.get('strategy', '?')} {t.get('side', '?')} "
                    f"Rs.{t.get('pnl', 0):+,.2f} ({t.get('pnl_pct', 0):+.2f}%) "
                    f"[{t.get('exit_reason', '?')}]"
                )
            sections.append(
                f"RECENT TRADES (last {len(trades)}):\n" + "\n".join(lines)
            )

    # Daily P&L
    if "daily_pnl" in context_data:
        dpnl = context_data["daily_pnl"]
        if dpnl:
            lines = []
            for d in dpnl[:7]:
                lines.append(
                    f"  {d.get('date', '?')}: "
                    f"Rs.{d.get('pnl', 0):+,.2f} "
                    f"({d.get('trades', 0)} trades, "
                    f"{d.get('wins', 0)}W/{d.get('losses', 0)}L)"
                )
            sections.append("DAILY P&L:\n" + "\n".join(lines))

    # Strategy stats
    if "strategy_stats" in context_data:
        stats = context_data["strategy_stats"]
        if stats:
            lines = []
            for s in stats:
                lines.append(
                    f"  {s.get('name', '?')}: "
                    f"{s.get('total_trades', 0)} trades, "
                    f"{s.get('win_rate', 0):.1f}% win, "
                    f"Rs.{s.get('total_pnl', 0):+,.2f}, "
                    f"{'enabled' if s.get('enabled') else 'disabled'}"
                )
            sections.append("STRATEGY STATS:\n" + "\n".join(lines))

    # Market overview
    if "market_overview" in context_data:
        mo = context_data["market_overview"]
        sections.append(
            f"MARKET:\n"
            f"  Nifty: {mo.get('nifty', 'N/A')} ({mo.get('nifty_change', 'N/A')}%)\n"
            f"  Bank Nifty: {mo.get('bank_nifty', 'N/A')} "
            f"({mo.get('bank_nifty_change', 'N/A')}%)\n"
            f"  VIX: {mo.get('vix', 'N/A')}\n"
            f"  Mood: {mo.get('mood', 'N/A')}"
        )

    # Goal progress
    if "goal_progress" in context_data:
        gp = context_data["goal_progress"]
        sections.append(
            f"GOAL PROGRESS:\n"
            f"  Target: Rs.{gp.get('target', 0):,.0f}\n"
            f"  Current: Rs.{gp.get('current', 0):,.2f}\n"
            f"  Progress: {gp.get('progress_pct', 0):.2f}%\n"
            f"  Est. Completion: {gp.get('estimated_completion', 'N/A')}"
        )

    data_block = "\n\n".join(sections) if sections else "No context data available."

    # Build conversation context if there's history
    conv_block = ""
    if conversation_history:
        conv_lines = []
        for msg in conversation_history[-6:]:  # last 3 exchanges
            role = msg.get("role", "user")
            content = msg.get("content", "")[:300]
            conv_lines.append(f"{role.upper()}: {content}")
        conv_block = (
            "\nPREVIOUS CONVERSATION:\n" + "\n".join(conv_lines) + "\n"
        )

    user = (
        f"CONTEXT DATA:\n{data_block}\n"
        f"{conv_block}\n"
        f"USER QUESTION: {question}\n\n"
        f"Answer the question using ONLY the context data provided above. "
        f"Return your response as JSON."
    )

    return user, COPILOT_SYSTEM
