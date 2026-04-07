"""
Prompt template for event impact analysis.

Input:  upcoming event details + historical context
Output: JSON with expected_impact, affected_symbols, risk_assessment, action_items
"""


def build_event_analysis_prompt(event_data: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for event impact analysis.

    ``event_data`` should contain:
        events: [{name, date, type, description}],
        open_positions: [{symbol, side, entry_price, pnl}],
        watchlist_symbols: [],
        historical_reactions (optional): [{event, date, nifty_move_pct, sector_moves}]
    """
    system = (
        "You are a market event analyst for Indian equities (NSE). Analyze "
        "upcoming events that could impact the trader's positions and strategies.\n\n"
        "EVENT TYPES:\n"
        "- earnings: Quarterly results for individual companies\n"
        "- rbi_policy: RBI monetary policy decisions\n"
        "- budget: Union budget / interim budget\n"
        "- global_macro: US Fed, geopolitical events, crude oil\n"
        "- corporate_action: Splits, bonuses, dividends, M&A\n"
        "- expiry: Monthly/weekly F&O expiry\n\n"
        "Return a JSON array, one object per event, each with:\n"
        "- event_name: string\n"
        "- event_date: string\n"
        "- event_type: one of the types above\n"
        "- affected_symbols: array of NSE symbols that may be affected\n"
        "- expected_impact: 'high' | 'medium' | 'low'\n"
        "- historical_avg_move_pct: expected move in percentage (float)\n"
        "- risk_assessment: 1-2 sentence risk summary\n"
        "- action_items: array of 1-3 specific actions for open positions\n"
        "- summary: 1 sentence summary\n\n"
        "Focus on actionable intelligence. What should the trader DO? "
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    sections: list[str] = []

    events = event_data.get("events", [])
    if events:
        lines = []
        for e in events:
            lines.append(
                f"  {e.get('date', '?')} — {e.get('name', '?')} "
                f"[{e.get('type', '?')}]: {e.get('description', '')}"
            )
        sections.append("UPCOMING EVENTS:\n" + "\n".join(lines))
    else:
        sections.append("UPCOMING EVENTS: None identified")

    positions = event_data.get("open_positions", [])
    if positions:
        lines = []
        for p in positions:
            lines.append(
                f"  {p.get('symbol', '?')} {p.get('side', '?')} "
                f"entry=Rs.{p.get('entry_price', 0):.2f} "
                f"P&L=Rs.{p.get('pnl', 0):+,.2f}"
            )
        sections.append("OPEN POSITIONS:\n" + "\n".join(lines))

    watchlist = event_data.get("watchlist_symbols", [])
    if watchlist:
        sections.append(f"WATCHLIST: {', '.join(watchlist[:20])}")

    hist = event_data.get("historical_reactions", [])
    if hist:
        lines = []
        for h in hist[:5]:
            lines.append(
                f"  {h.get('date', '?')} — {h.get('event', '?')}: "
                f"Nifty {h.get('nifty_move_pct', 0):+.2f}%"
            )
        sections.append("HISTORICAL REACTIONS:\n" + "\n".join(lines))

    context = "\n".join(sections)

    user = (
        f"Analyze these upcoming market events and their potential impact:\n\n"
        f"{context}\n\n"
        f"For each event: What is the expected impact? Which positions are at risk? "
        f"What specific actions should the trader take?\n"
        f"Return your analysis as a JSON array."
    )

    return user, system
