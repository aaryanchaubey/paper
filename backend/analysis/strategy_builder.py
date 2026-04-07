"""
F9 — Natural language strategy builder service.

Translates natural language strategy descriptions into platform config.
"""
import json
import logging

from backend.llm.factory import get_llm_client
from backend.prompts.strategy_builder import build_strategy_builder_prompt

logger = logging.getLogger(__name__)

# Available indicators on the platform
AVAILABLE_INDICATORS = [
    "SMA", "EMA", "RSI", "ATR", "VWAP",
    "Bollinger Bands", "MACD", "Volume",
]


async def build_strategy_from_description(description: str) -> dict:
    """
    Convert a natural language strategy description into platform config.

    Returns a dict with:
        strategy_type, params, entry_conditions, exit_conditions,
        risk_params, feasibility, feasibility_notes, name_suggestion
    """
    # Get available strategies and their params
    available_strategies: list[dict] = []
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Strategy
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(select(Strategy))
            strategies = result.scalars().all()

        for s in strategies:
            available_strategies.append({
                "name": s.name,
                "params_schema": s.params if s.params else {},
            })
    except Exception:
        logger.debug("Could not load strategies from DB", exc_info=True)
        # Fallback defaults
        available_strategies = [
            {
                "name": "ORB",
                "params_schema": {
                    "orb_minutes": "int (default 15)",
                    "breakout_buffer_pct": "float (default 0.1)",
                    "stop_loss_pct": "float (default 0.5)",
                    "target_pct": "float (default 1.0)",
                },
            },
            {
                "name": "VWAP",
                "params_schema": {
                    "vwap_deviation_pct": "float (default 0.3)",
                    "confirmation_candles": "int (default 2)",
                    "stop_loss_pct": "float (default 0.4)",
                    "target_pct": "float (default 0.8)",
                },
            },
            {
                "name": "Momentum",
                "params_schema": {
                    "rsi_period": "int (default 14)",
                    "rsi_oversold": "float (default 30)",
                    "rsi_overbought": "float (default 70)",
                    "volume_surge_ratio": "float (default 2.0)",
                    "stop_loss_pct": "float (default 0.5)",
                    "target_pct": "float (default 1.0)",
                },
            },
        ]

    user_prompt, system_prompt = build_strategy_builder_prompt(
        description=description,
        available_strategies=available_strategies,
        available_indicators=AVAILABLE_INDICATORS,
    )

    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=800,
        temperature=0.3,
    )

    try:
        parsed = json.loads(response.content)
    except json.JSONDecodeError:
        parsed = {
            "strategy_type": "unknown",
            "feasibility": "low",
            "feasibility_notes": "Could not parse AI response.",
            "summary": response.content[:500],
        }

    return {
        "strategy_type": parsed.get("strategy_type", "unknown"),
        "params": parsed.get("params", {}),
        "entry_conditions": parsed.get("entry_conditions", ""),
        "exit_conditions": parsed.get("exit_conditions", ""),
        "risk_params": parsed.get("risk_params", {}),
        "feasibility": parsed.get("feasibility", "low"),
        "feasibility_notes": parsed.get("feasibility_notes", ""),
        "name_suggestion": parsed.get("name_suggestion", "custom_strategy"),
    }
