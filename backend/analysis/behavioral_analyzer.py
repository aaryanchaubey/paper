"""
F4 — Behavioral bias detection service.

Analyzes trade sequences for cognitive biases: revenge trading, overtrading,
FOMO, disposition effect, loss aversion, etc.
"""
import json
import logging
from collections import defaultdict
from datetime import date, timedelta

from backend.llm.base import BehavioralReport, BiasInstance
from backend.llm.factory import get_llm_client
from backend.prompts.behavioral import build_behavioral_prompt

logger = logging.getLogger(__name__)


async def get_behavioral_report(
    period: str = "last_7_days",
    mode: str = "paper",
) -> BehavioralReport:
    """
    Detect behavioral biases from trade history.
    """
    from backend.db.factory import get_session_factory
    from backend.db.models import Trade
    from sqlalchemy import select, func

    today = date.today()
    if period == "last_7_days":
        start_date = today - timedelta(days=7)
    elif period == "last_30_days":
        start_date = today - timedelta(days=30)
    elif period == "this_month":
        start_date = today.replace(day=1)
    else:
        start_date = date(2020, 1, 1)

    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(Trade)
            .where(
                Trade.mode == mode,
                Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                func.date(Trade.exit_time) >= start_date,
            )
            .order_by(Trade.entry_time.asc())
        )
        trades = result.scalars().all()

    if not trades:
        return BehavioralReport(
            period=period,
            discipline_rating="UNKNOWN",
            summary="No trades found for behavioral analysis.",
        )

    # Compute average position size for baseline
    quantities = [t.quantity or 0 for t in trades]
    avg_quantity = sum(quantities) / len(quantities) if quantities else 1

    # Build trade sequence with behavioral flags
    trade_list = []
    rapid_sequences = []
    early_exits = []
    held_losers = []
    size_increases_after_loss = []

    prev_trade = None
    rapid_buffer: list[dict] = []

    for t in trades:
        entry_time = t.entry_time
        exit_time = t.exit_time
        pnl = float(t.pnl or 0)
        pnl_pct = float(t.pnl_pct or 0)

        # Time since last trade
        gap_minutes = 0
        was_prev_loss = False
        if prev_trade and entry_time and prev_trade.get("exit_time"):
            delta = (entry_time - prev_trade["exit_time_raw"]).total_seconds() / 60
            gap_minutes = max(delta, 0)
            was_prev_loss = prev_trade.get("pnl", 0) < 0

        # Hold time
        hold_minutes = 0
        if entry_time and exit_time:
            hold_minutes = (exit_time - entry_time).total_seconds() / 60

        # Position size vs normal
        size_ratio = (t.quantity or 0) / avg_quantity if avg_quantity else 1

        trade_info = {
            "trade_id": t.trade_id,
            "symbol": t.symbol,
            "strategy": t.strategy,
            "side": t.side,
            "entry_time": str(entry_time)[:16] if entry_time else "?",
            "exit_time": str(exit_time)[:16] if exit_time else "?",
            "exit_time_raw": exit_time,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "exit_reason": t.exit_reason or "unknown",
            "time_since_last_trade_minutes": gap_minutes,
            "was_previous_trade_loss": was_prev_loss,
            "position_size_vs_normal": round(size_ratio, 1),
        }
        trade_list.append(trade_info)

        # Detect rapid sequences (< 5 min gap)
        if gap_minutes < 5 and prev_trade:
            if not rapid_buffer:
                rapid_buffer.append(prev_trade["trade_id"])
            rapid_buffer.append(t.trade_id)
        else:
            if len(rapid_buffer) >= 2:
                rapid_sequences.append({
                    "trade_ids": rapid_buffer[:],
                    "interval_minutes": gap_minutes,
                    "all_losses": all(
                        ti.get("pnl", 0) < 0
                        for ti in trade_list[-len(rapid_buffer):]
                    ),
                })
            rapid_buffer = []

        # Detect early exits (closed winner at < 50% of target distance)
        target_pct = float(t.target or 0)
        entry_price = float(t.entry_price or 0)
        if entry_price and target_pct and pnl > 0:
            target_distance = abs(target_pct - entry_price) / entry_price * 100
            if target_distance > 0 and pnl_pct < target_distance * 0.5:
                early_exits.append({
                    "trade_id": t.trade_id,
                    "pnl_pct": pnl_pct,
                    "time_held_minutes": hold_minutes,
                    "target_pct": target_distance,
                })

        # Detect held losers (held > 2x average hold time while losing)
        if pnl < 0 and hold_minutes > 0:
            sl_price = float(t.stop_loss or 0)
            sl_distance = abs(sl_price - entry_price) / entry_price * 100 if entry_price and sl_price else 0
            if abs(pnl_pct) > sl_distance * 1.2 and sl_distance > 0:
                held_losers.append({
                    "trade_id": t.trade_id,
                    "pnl_pct": pnl_pct,
                    "time_held_minutes": hold_minutes,
                    "sl_distance_pct": sl_distance,
                })

        # Detect size increases after losses
        if was_prev_loss and size_ratio > 1.3:
            size_increases_after_loss.append({
                "trade_id": t.trade_id,
                "size_ratio": size_ratio,
                "prev_trade_pnl": prev_trade.get("pnl", 0),
            })

        prev_trade = trade_info

    # Flush remaining rapid buffer
    if len(rapid_buffer) >= 2:
        rapid_sequences.append({
            "trade_ids": rapid_buffer,
            "interval_minutes": 0,
            "all_losses": True,
        })

    # Win/loss streaks
    win_streak = loss_streak = max_win_streak = max_loss_streak = 0
    for t in trades:
        if (t.pnl or 0) > 0:
            win_streak += 1
            loss_streak = 0
            max_win_streak = max(max_win_streak, win_streak)
        else:
            loss_streak += 1
            win_streak = 0
            max_loss_streak = max(max_loss_streak, loss_streak)

    # Average hold times for winners vs losers
    winner_holds = []
    loser_holds = []
    for t in trades:
        if t.entry_time and t.exit_time:
            mins = (t.exit_time - t.entry_time).total_seconds() / 60
            if (t.pnl or 0) > 0:
                winner_holds.append(mins)
            else:
                loser_holds.append(mins)

    sequences = {
        "period": period,
        "total_trades": len(trades),
        "win_streak_max": max_win_streak,
        "loss_streak_max": max_loss_streak,
        "avg_winner_hold_minutes": (
            sum(winner_holds) / len(winner_holds) if winner_holds else 0
        ),
        "avg_loser_hold_minutes": (
            sum(loser_holds) / len(loser_holds) if loser_holds else 0
        ),
        "trades": [
            {k: v for k, v in t.items() if k != "exit_time_raw"}
            for t in trade_list
        ],
        "rapid_sequences": rapid_sequences,
        "early_exits": early_exits,
        "held_losers": held_losers,
        "size_increases_after_loss": size_increases_after_loss,
    }

    # Call LLM
    user_prompt, system_prompt = build_behavioral_prompt(sequences)
    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=1500,
        temperature=0.3,
    )

    try:
        parsed = json.loads(response.content)
    except json.JSONDecodeError:
        parsed = {}

    biases = []
    for b in parsed.get("biases_detected", []):
        try:
            biases.append(BiasInstance(**b))
        except Exception:
            pass

    return BehavioralReport(
        period=period,
        total_trades_analyzed=len(trades),
        biases_detected=biases,
        tilt_score=float(parsed.get("tilt_score", 0)),
        discipline_rating=parsed.get("discipline_rating", "UNKNOWN"),
        positive_habits=parsed.get("positive_habits", []),
        summary=parsed.get("summary", response.content[:500]),
    )
