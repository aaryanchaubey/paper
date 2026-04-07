"""
F8 — Earnings & event impact analysis service.

Analyzes upcoming market events and their potential impact on positions.
"""
import json
import logging
from datetime import date, timedelta

from backend.llm.base import EventImpact
from backend.llm.factory import get_llm_client
from backend.prompts.event_analysis import build_event_analysis_prompt

logger = logging.getLogger(__name__)

# Known recurring Indian market events
RECURRING_EVENTS = [
    {"name": "Monthly F&O Expiry", "type": "expiry", "description": "Last Thursday of each month"},
    {"name": "Weekly Bank Nifty Expiry", "type": "expiry", "description": "Every Wednesday"},
]


async def get_upcoming_events(
    symbols: list[str] | None = None,
) -> list[EventImpact]:
    """
    Analyze upcoming events that may impact trading.

    ``symbols``: specific symbols to check, or None for general market events.
    """
    # Gather open positions
    open_positions: list[dict] = []
    watchlist: list[str] = symbols or []

    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(Trade).where(Trade.status == "OPEN")
            )
            trades = result.scalars().all()

        for t in trades:
            open_positions.append({
                "symbol": t.symbol,
                "side": t.side,
                "entry_price": float(t.entry_price or 0),
                "pnl": float(t.pnl or 0),
            })
            if t.symbol and t.symbol not in watchlist:
                watchlist.append(t.symbol)
    except Exception:
        logger.debug("Could not fetch positions for event analysis", exc_info=True)

    # Build event list
    today = date.today()
    events: list[dict] = []

    # Check for weekly expiry (Wednesday)
    days_to_wed = (2 - today.weekday()) % 7
    if days_to_wed <= 2:
        wed = today + timedelta(days=days_to_wed)
        events.append({
            "name": "Weekly Bank Nifty Expiry",
            "date": str(wed),
            "type": "expiry",
            "description": "Bank Nifty weekly options expiry — expect increased volatility in banking stocks",
        })

    # Check for monthly expiry (last Thursday)
    import calendar
    year, month = today.year, today.month
    last_day = calendar.monthrange(year, month)[1]
    last_date = date(year, month, last_day)
    # Find last Thursday
    while last_date.weekday() != 3:
        last_date -= timedelta(days=1)
    if 0 <= (last_date - today).days <= 5:
        events.append({
            "name": "Monthly F&O Expiry",
            "date": str(last_date),
            "type": "expiry",
            "description": "Nifty & Bank Nifty monthly options expiry — high volatility expected, "
                           "rollovers and unwinding of positions",
        })

    # Try to get earnings from cache
    try:
        from backend.cache.factory import get_cache

        cache = get_cache()
        earnings = await cache.get("market:upcoming_earnings")
        if earnings and isinstance(earnings, list):
            for e in earnings[:10]:
                events.append({
                    "name": f"{e.get('symbol', '?')} Q{e.get('quarter', '?')} Results",
                    "date": e.get("date", str(today)),
                    "type": "earnings",
                    "description": f"Quarterly results for {e.get('symbol', '?')}",
                })
    except Exception:
        pass

    if not events:
        events.append({
            "name": "No major events identified",
            "date": str(today),
            "type": "global_macro",
            "description": "No significant scheduled events in the near term",
        })

    event_data = {
        "events": events,
        "open_positions": open_positions,
        "watchlist_symbols": watchlist[:20],
    }

    # Call LLM
    user_prompt, system_prompt = build_event_analysis_prompt(event_data)
    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=1200,
        temperature=0.3,
    )

    try:
        parsed = json.loads(response.content)
        if isinstance(parsed, dict):
            parsed = [parsed]
    except json.JSONDecodeError:
        parsed = []

    results: list[EventImpact] = []
    for item in parsed:
        try:
            results.append(EventImpact(
                event_name=item.get("event_name", "Unknown"),
                event_date=item.get("event_date", str(today)),
                event_type=item.get("event_type", "global_macro"),
                affected_symbols=item.get("affected_symbols", []),
                expected_impact=item.get("expected_impact", "medium"),
                historical_avg_move_pct=float(item.get("historical_avg_move_pct", 0)),
                risk_assessment=item.get("risk_assessment", ""),
                action_items=item.get("action_items", []),
                summary=item.get("summary", ""),
            ))
        except Exception:
            pass

    return results
